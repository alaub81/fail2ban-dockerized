#!/usr/bin/env python3
"""Scan local image IDs, then publish only those exact configs and platform digests."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from release_plan import build_paths
from release_tags import select_tags

ROOT = Path(__file__).resolve().parents[1]
ARCHES = ("amd64", "arm64")


def run(*args, **kwargs):
    return subprocess.check_output(args, text=True, **kwargs).strip()


def local_tag(entry, arch):
    return f"release-{entry['image']}:{arch}"


def identity(tag, arch, execute=run):
    image = json.loads(execute("docker", "image", "inspect", tag))[0]
    local_id = image["Id"]
    descriptor = image.get("Descriptor")
    if descriptor:
        # Containerd-backed Docker stores expose manifest/index IDs. Select the
        # platform manifest explicitly instead of confusing that ID with a config.
        image = json.loads(
            execute("docker", "image", "inspect", "--platform", f"linux/{arch}", tag)
        )[0]
        descriptor = image.get("Descriptor", {})
        if not descriptor.get("mediaType", "").endswith("manifest.v1+json") and not descriptor.get(
            "mediaType", ""
        ).endswith("manifest.v2+json"):
            raise ValueError(f"Expected a single-platform manifest for {tag}")
    if image["Os"] != "linux" or image["Architecture"] != arch:
        raise ValueError(f"Wrong platform for {tag}")
    return {"id": image["Id"], "local_id": local_id, "kind": "manifest" if descriptor else "config"}


def prepare(entry, source, arches=ARCHES):
    context, dockerfile = build_paths(source, entry["image"])
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as output:
        output.write(f"context={context}\ndockerfile={dockerfile}\n")
        modern = re.search(r"(?im)^FROM .* AS os-packages$", Path(dockerfile).read_text())
        output.write(f"full_refresh={str(not bool(modern)).lower()}\n")
    if entry["mode"] == "reuse":
        for arch in arches:
            run("docker", "pull", "--platform", f"linux/{arch}", entry["source"])
            run("docker", "tag", entry["source"], local_tag(entry, arch))
            identity(local_tag(entry, arch), arch)


def scan(entry, reports, execute=run, source=None, arches=ARCHES):
    reports = Path(reports).resolve()
    reports.mkdir(parents=True, exist_ok=True)
    receipt = reports / "checked-images.json"
    receipt.unlink(missing_ok=True)
    checked = {}
    failures = []
    for arch in arches:
        try:
            tag = local_tag(entry, arch)
            checked_identity = identity(tag, arch, execute)
            image_id = checked_identity["local_id"]
            execute(
                sys.executable,
                str(ROOT / "tests/container_check.py"),
                image_id,
                "--platform",
                f"linux/{arch}",
            )
            target = f"{entry['image']}-{arch}={image_id}"
            execute(
                "bash",
                str(ROOT / "tests/scan-images.sh"),
                str(reports),
                target,
                cwd=ROOT,
                env=dict(
                    os.environ,
                    SCAN_CATEGORY=f"{entry['ref']}-{arch}",
                    SCAN_PLATFORM=f"linux/{arch}",
                ),
            )
            # Refuse a changed tag even if a concurrent local operation retagged it.
            if identity(tag, arch, execute) != checked_identity:
                raise ValueError(f"Image changed during scanning: {tag}")
            checked[arch] = checked_identity
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            failures.append(f"{arch}: {error}")
    if failures:
        raise ValueError("Image validation failed: " + "; ".join(failures))
    receipt.write_text(json.dumps({"entry": entry, "images": checked}, indent=2) + "\n")


def stage(entry, reports, execute=run, arches=ARCHES):
    """Push checked native platform images without moving any release aliases."""
    receipt = json.loads((Path(reports) / "checked-images.json").read_text())
    if receipt["entry"] != entry or set(receipt["images"]) != set(arches):
        raise ValueError("No complete scan receipt for this release plan")
    for arch in arches:
        if identity(local_tag(entry, arch), arch, execute) != receipt["images"][arch]:
            raise ValueError("The local image differs from the successfully scanned image")
    repository = entry["repository"]
    sources = {}
    for arch in arches:
        # Staging tags are unique to the run and are never public release aliases.
        tag = f"{repository}:{staging_name(entry)}-{arch}"
        execute("docker", "tag", receipt["images"][arch]["local_id"], tag)
        if receipt["images"][arch]["kind"] == "manifest":
            execute("docker", "push", "--platform", f"linux/{arch}", tag)
        else:
            execute("docker", "push", tag)
        manifest = json.loads(
            execute(
                "docker", "buildx", "imagetools", "inspect", tag, "--format", "{{json .Manifest}}"
            )
        )
        digest = manifest.get("digest", "")
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
            raise ValueError("Invalid pushed platform digest")
        reference = f"{repository}@{digest}"
        verify_remote(entry, reference, receipt["images"][arch], execute)
        sources[arch] = {"reference": reference, "checked": receipt["images"][arch]}
    (Path(reports) / "staged-images.json").write_text(
        json.dumps({"entry": entry, "images": sources}, indent=2) + "\n"
    )
    return sources


def staging_name(entry):
    return f"checked-{os.environ['GITHUB_RUN_ID']}-{os.environ.get('GITHUB_RUN_ATTEMPT', '1')}-{entry['ref'][1:]}"


def verify_remote(entry, reference, checked, execute=run):
    prefix = entry["repository"] + "@"
    if not reference.startswith(prefix) or not re.fullmatch(
        r"sha256:[a-f0-9]{64}", reference[len(prefix) :]
    ):
        raise ValueError("Invalid staged platform reference")
    raw = json.loads(execute("docker", "buildx", "imagetools", "inspect", reference, "--raw"))
    observed = (
        reference[len(prefix) :]
        if checked["kind"] == "manifest"
        else raw.get("config", {}).get("digest")
    )
    if observed != checked["id"]:
        raise ValueError("Registry image config/manifest differs from scanned image ID")


def publish(entry, reports, execute=run):
    """Local integration path when both platforms can be tested on this machine."""
    (Path(reports) / "published.json").unlink(missing_ok=True)
    sources = stage(entry, reports, execute)
    publish_index(entry, reports, [sources[arch]["reference"] for arch in ARCHES], execute)


def publish_staged(entry, reports, platform_reports, execute=run):
    """Require both native scan receipts before exposing a complete release index."""
    reports = Path(reports)
    reports.mkdir(parents=True, exist_ok=True)
    (reports / "published.json").unlink(missing_ok=True)
    images = {}
    sources = {}
    receipts = list(Path(platform_reports).rglob("staged-images.json"))
    if len(receipts) != len(ARCHES):
        raise ValueError("Expected exactly two native platform receipts")
    for path in receipts:
        staged = json.loads(path.read_text())
        checked = json.loads((path.parent / "checked-images.json").read_text())
        if staged["entry"] != entry or checked["entry"] != entry:
            raise ValueError("Native receipt does not match the release plan")
        if len(staged["images"]) != 1 or staged["images"].keys() != checked["images"].keys():
            raise ValueError("Expected one matching native scan receipt per worker")
        arch = next(iter(staged["images"]))
        if arch not in ARCHES or arch in images:
            raise ValueError("Unexpected or duplicate native architecture")
        image = staged["images"][arch]
        if image["checked"] != checked["images"][arch]:
            raise ValueError("Staged identity differs from native scan receipt")
        verify_remote(entry, image["reference"], image["checked"], execute)
        images[arch] = image["checked"]
        sources[arch] = image["reference"]
        for suffix in ("json", "sarif", "gate.json"):
            name = f"{entry['image']}-{arch}.{suffix}"
            source = path.parent / name
            if not source.is_file():
                raise ValueError(f"Missing native scan evidence: {name}")
            shutil.copyfile(source, reports / name)
    if set(images) != set(ARCHES):
        raise ValueError("Missing native architecture")
    (reports / "checked-images.json").write_text(
        json.dumps({"entry": entry, "images": images}, indent=2) + "\n"
    )
    publish_index(entry, reports, [sources[arch] for arch in ARCHES], execute)


def publish_index(entry, reports, sources, execute=run):
    repository = entry["repository"]
    # Verify the candidate index before moving any stable aliases.
    candidate = f"{repository}:{staging_name(entry)}"
    execute("docker", "buildx", "imagetools", "create", "--tag", candidate, *sources)
    manifest = json.loads(
        execute(
            "docker", "buildx", "imagetools", "inspect", candidate, "--format", "{{json .Manifest}}"
        )
    )
    found = {m.get("digest") for m in manifest.get("manifests", [])}
    platforms = {
        (m.get("platform", {}).get("os"), m.get("platform", {}).get("architecture"))
        for m in manifest.get("manifests", [])
    }
    if (
        found != {source.split("@", 1)[1] for source in sources}
        or len(manifest.get("manifests", [])) != 2
        or platforms != {("linux", arch) for arch in ARCHES}
        or not re.fullmatch(r"sha256:[a-f0-9]{64}", manifest.get("digest", ""))
    ):
        raise ValueError("Candidate index does not contain exactly the checked platform digests")
    aliases = publication_aliases(entry, execute)
    args = ["docker", "buildx", "imagetools", "create"]
    for alias in aliases:
        args.extend(("--tag", f"{repository}:{alias}"))
    execute(*args, f"{repository}@{manifest['digest']}")
    for alias in aliases:
        observed = json.loads(
            execute(
                "docker",
                "buildx",
                "imagetools",
                "inspect",
                f"{repository}:{alias}",
                "--format",
                "{{json .Manifest}}",
            )
        )
        if observed.get("digest") != manifest["digest"]:
            raise ValueError(f"Published alias verification failed: {alias}")
    (Path(reports) / "published.json").write_text(json.dumps(manifest, indent=2) + "\n")


def publication_aliases(entry, execute=run):
    """Re-read remote tags immediately before moving any stable aliases."""
    repository = os.environ["GITHUB_REPOSITORY"]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise ValueError("Invalid repository")
    refs = {}
    for line in execute(
        "git", "ls-remote", "--tags", f"https://github.com/{repository}.git"
    ).splitlines():
        sha, ref = line.split("\t", 1)
        refs[ref] = sha
    tag_ref = f"refs/tags/{entry['ref']}"
    if refs.get(tag_ref + "^{}", refs.get(tag_ref)) != entry["sha"]:
        raise ValueError("Release tag changed or disappeared during validation")
    tags = [ref.removeprefix("refs/tags/") for ref in refs if not ref.endswith("^{}")]
    current = select_tags(tags, entry["ref"])[0]["aliases"]
    return [alias for alias in entry["aliases"] if alias in current]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "operation", choices=("prepare", "scan", "stage", "publish", "publish-staged")
    )
    parser.add_argument("--entry", default=os.environ.get("RELEASE_ENTRY"), required=False)
    parser.add_argument("--source", default="source")
    parser.add_argument("--reports", default="reports")
    parser.add_argument("--arch", choices=ARCHES)
    parser.add_argument("--platform-reports", default="platforms")
    args = parser.parse_args()
    arches = (args.arch,) if args.arch else ARCHES
    entry = json.loads(args.entry)
    if args.operation == "prepare":
        prepare(entry, args.source, arches)
    elif args.operation == "scan":
        scan(entry, args.reports, source=args.source, arches=arches)
    elif args.operation == "stage":
        stage(entry, args.reports, arches=arches)
    elif args.operation == "publish-staged":
        publish_staged(entry, args.reports, args.platform_reports)
    else:
        publish(entry, args.reports)


if __name__ == "__main__":
    main()
