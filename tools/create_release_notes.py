#!/usr/bin/env python3
"""Generate notes from reachable history and verified publication receipts."""

import argparse
import html
import json
import os
from pathlib import Path
import re
import subprocess

from change_plan import IMAGES

ROOT = Path(__file__).resolve().parents[1]
STABLE = re.compile(r"v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)")
DIGEST = re.compile(r"sha256:[a-f0-9]{64}")
SHA = re.compile(r"[a-f0-9]{40,64}")


def version(tag):
    match = STABLE.fullmatch(tag)
    if not match:
        raise ValueError("Expected a stable vMAJOR.MINOR.PATCH tag")
    return tuple(map(int, match.groups()))


def previous_tag(tag, reachable):
    current = version(tag)
    candidates = [item for item in reachable if STABLE.fullmatch(item) and version(item) < current]
    return max(candidates, key=version) if candidates else None


def markdown_text(value):
    value = html.escape(" ".join(value.split()), quote=False)
    return re.sub(r"([\\`*_{}\[\]()#!|])", r"\\\1", value).replace("@", "&#64;")


def command(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True, timeout=120).strip()


def publication_images(tag, repository, sha, matrix, receipts):
    """Require every image, including reused images, to have a matching receipt."""
    version(tag)
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository) or not SHA.fullmatch(sha):
        raise ValueError("Invalid repository or commit")
    entries = matrix["include"]
    expected = {entry["image"]: entry for entry in entries}
    if len(entries) != len(IMAGES) or set(expected) != set(IMAGES):
        raise ValueError("Expected a complete single-image release plan")
    latest = set()
    for image, entry in expected.items():
        if (
            entry["ref"] != tag
            or entry["sha"] != sha
            or entry["repository"] != f"ghcr.io/{repository.split('/')[0].lower()}/{image}"
            or tag[1:] not in entry["aliases"]
        ):
            raise ValueError("Release plan does not match the tag, commit or image")
        latest.add("latest" in entry["aliases"])
    if len(latest) != 1:
        raise ValueError("Inconsistent latest aliases")
    images = {}
    for receipt in Path(receipts).rglob("checked-images.json"):
        checked = json.loads(receipt.read_text(encoding="utf-8"))
        entry = checked["entry"]
        image = entry["image"]
        if image in images or expected.get(image) != entry:
            raise ValueError("Unexpected, duplicate or mismatched publication receipt")
        if set(checked["images"]) != {"amd64", "arm64"}:
            raise ValueError("Missing architecture scan receipt")
        published = json.loads((receipt.parent / "published.json").read_text(encoding="utf-8"))
        manifests = published.get("manifests", [])
        platforms = {
            (item.get("platform", {}).get("os"), item.get("platform", {}).get("architecture"))
            for item in manifests
        }
        if (
            not DIGEST.fullmatch(published.get("digest", ""))
            or len(manifests) != 2
            or platforms != {("linux", "amd64"), ("linux", "arm64")}
            or any(not DIGEST.fullmatch(item.get("digest", "")) for item in manifests)
        ):
            raise ValueError("Invalid published multi-platform manifest")
        images[image] = (entry["repository"], published["digest"])
    if set(images) != set(expected):
        raise ValueError("Not all images were published successfully")
    return images, latest.pop()


def render(tag, previous, commits, repository, images, migration="", guides=()):
    base = f"https://github.com/{repository}"
    lines = [f"# Fail2ban Dockerized {tag}", "", "## Changes", ""]
    for sha, subject in commits:
        if not SHA.fullmatch(sha) or not subject.strip():
            raise ValueError("Invalid commit metadata")
        lines.append(f"- {markdown_text(subject)} ([{sha[:7]}]({base}/commit/{sha}))")
    if not commits:
        lines.append("- No new non-merge commits since the preceding stable release.")
    if migration:
        lines += ["", "## Compatibility and migration", "", migration.strip()]
    lines += ["", "## Published images", "", "Platforms: `linux/amd64`, `linux/arm64`.", ""]
    for image in IMAGES:
        name, digest = images[image]
        lines += [f"- `{name}:{tag[1:]}`", f"  - Published index: `{name}@{digest}`"]
    lines += [
        "",
        "## Install or update",
        "",
        f"Follow the [README for this release]({base}/blob/{tag}/README.md).",
        "Review configuration changes and back up persistent data before updating.",
        "",
    ]
    for label, path in guides:
        lines.append(f"- [{label}]({base}/blob/{tag}/{path})")
    if guides:
        lines.append("")
    if previous:
        lines.append(f"[Full changelog]({base}/compare/{previous}...{tag})")
    else:
        lines.append(f"[Release source]({base}/tree/{tag})")
    return "\n".join(lines) + "\n"


def migration_fragment(tag, previous=None, execute=command):
    paths = [f"docs/release-notes/{tag}.md", "docs/release-notes/standard-v1.md"]
    for path in paths:
        exists = path in execute("git", "ls-tree", "--name-only", tag, "--", path).splitlines()
        if not exists:
            continue
        if path.endswith("standard-v1.md") and previous:
            if path in execute("git", "ls-tree", "--name-only", previous, "--", path).splitlines():
                continue
        return execute("git", "show", f"{tag}:{path}")
    return ""


def versioned_guides(tag, execute=command):
    guides = [
        ("Migration", "docs/migration.md"),
        ("Update, backup and restore", "docs/operation.md"),
        ("Local builds and release checks", "docs/development.md"),
    ]
    return [
        (label, path)
        for label, path in guides
        if path in execute("git", "ls-tree", "--name-only", tag, "--", path).splitlines()
    ]


def publish_notes(tag, repository, notes, latest, execute=command):
    """Preserve existing drafts/notes; propagate API failures instead of guessing absence."""
    version(tag)
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise ValueError("Invalid repository")
    releases = execute(
        "gh", "api", "--paginate", f"repos/{repository}/releases", "--jq", ".[].tag_name"
    )
    if tag in releases.splitlines():
        print(f"Preserving existing release {tag}")
        return
    execute(
        "gh",
        "release",
        "create",
        tag,
        "--repo",
        repository,
        "--verify-tag",
        "--title",
        f"Fail2ban Dockerized {tag}",
        "--notes-file",
        str(notes),
        f"--latest={str(latest).lower()}",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True)
    parser.add_argument(
        "--repository", default=os.environ.get("GITHUB_REPOSITORY", "alaub81/fail2ban-dockerized")
    )
    parser.add_argument("--receipts", required=True, type=Path)
    parser.add_argument("--matrix", default=os.environ.get("RELEASE_MATRIX"), required=False)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--publish", action="store_true", help="Create the GitHub release after generation"
    )
    args = parser.parse_args()
    version(args.tag)
    sha = command("git", "rev-parse", f"refs/tags/{args.tag}^{{commit}}")
    images, latest = publication_images(
        args.tag, args.repository, sha, json.loads(args.matrix or "{}"), args.receipts
    )
    previous = previous_tag(args.tag, command("git", "tag", "--merged", sha).splitlines())
    revision = f"{previous}..{sha}" if previous else sha
    history = command("git", "log", "--no-merges", "--format=%H%x09%s", revision)
    commits = [tuple(line.split("\t", 1)) for line in history.splitlines()]
    args.output.write_text(
        render(
            args.tag,
            previous,
            commits,
            args.repository,
            images,
            migration_fragment(args.tag, previous),
            versioned_guides(args.tag),
        ),
        encoding="utf-8",
    )
    if args.publish:
        publish_notes(args.tag, args.repository, args.output, latest)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        raise SystemExit(f"Release notes failed: {error}") from error
