#!/usr/bin/env python3
"""Require exact-commit CI and plan per-image builds or immutable image reuse."""

import json
import os
from pathlib import Path
import re
import subprocess
import time
import urllib.parse
import urllib.error
import urllib.request

from change_plan import IMAGES, affected_images, changed_files
from release_tags import select_tags


def command(*args):
    return subprocess.check_output(args, text=True).strip()


def latest_ci(runs, sha, branch="main"):
    """Select only the newest trusted default-branch push CI for this commit."""
    eligible = [
        run
        for run in runs
        if run.get("head_sha") == sha
        and run.get("event") == "push"
        and run.get("head_branch") == branch
    ]
    if not eligible:
        return None
    return max(eligible, key=lambda run: (run.get("run_number", 0), run.get("run_attempt", 0)))


def require_ci(runs, sha, branch="main"):
    latest = latest_ci(runs, sha, branch)
    if latest is None:
        raise ValueError(f"No trusted {branch}-branch CI run for {sha}; push and finish CI first")
    if latest.get("status") != "completed" or latest.get("conclusion") != "success":
        raise ValueError(f"CI did not succeed for {sha}: {latest.get('html_url', '')}")


def wait_for_ci(
    fetch, sha, branch="main", timeout=2700, interval=30, sleep=time.sleep, clock=time.monotonic
):
    """Wait for exact-commit CI; terminal failures and API errors stay fatal."""
    if timeout < 0 or interval <= 0:
        raise ValueError("CI wait timeout must be nonnegative and interval must be positive")
    deadline = clock() + timeout
    while True:
        runs = fetch()
        latest = latest_ci(runs, sha, branch)
        if latest is not None and latest.get("status") == "completed":
            require_ci(runs, sha, branch)
            return
        remaining = deadline - clock()
        if remaining <= 0:
            link = latest.get("html_url", "") if latest else "no trusted run registered"
            raise ValueError(f"Timed out waiting for CI of {sha}: {link}")
        state = latest.get("status") if latest else "not registered yet"
        print(f"Waiting for CI of {sha} ({state}) ...", flush=True)
        sleep(min(interval, remaining))


def fetch_ci(repository, sha):
    query = urllib.parse.urlencode({"head_sha": sha, "event": "push", "per_page": 100})
    request = urllib.request.Request(
        f"https://api.github.com/repos/{repository}/actions/workflows/ci.yml/runs?{query}",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {os.environ['GH_TOKEN']}",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        runs = json.load(response)["workflow_runs"]
    if not isinstance(runs, list):
        raise ValueError("Invalid workflow run response")
    for run in runs:
        if (
            not isinstance(run, dict)
            or run.get("head_repository", {}).get("full_name") != repository
            or not isinstance(run.get("run_number"), int)
            or not isinstance(run.get("run_attempt"), int)
            or run.get("status")
            not in {"requested", "waiting", "pending", "queued", "in_progress", "completed"}
        ):
            raise ValueError("Unverifiable workflow run response")
    return runs


def confirm_missing_manifest(reference):
    """Distinguish a structured GHCR missing-manifest response from access errors."""
    match = re.fullmatch(r"ghcr\.io/([a-z0-9._/-]+):([^/:]+)", reference)
    if not match:
        raise ValueError("Cannot verify missing registry source")
    name, tag = match.groups()
    query = urllib.parse.urlencode({"service": "ghcr.io", "scope": f"repository:{name}:pull"})
    with urllib.request.urlopen(f"https://ghcr.io/token?{query}", timeout=30) as response:
        token = json.load(response)["token"]
    request = urllib.request.Request(
        f"https://ghcr.io/v2/{name}/manifests/{urllib.parse.quote(tag, safe='')}",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30):
            pass
    except urllib.error.HTTPError as error:
        if error.code == 404:
            errors = json.load(error).get("errors", [])
            if errors and all(
                item.get("code") in {"MANIFEST_UNKNOWN", "NAME_UNKNOWN"} for item in errors
            ):
                return True
        raise ValueError("Cannot verify registry source; access/API error") from error
    raise ValueError("Registry lookup disagrees with Docker; refusing build fallback")


def registry_source(reference):
    """Only an actually missing source image permits a build fallback."""
    result = subprocess.run(
        ["docker", "buildx", "imagetools", "inspect", reference, "--format", "{{json .Manifest}}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        failure = result.stderr.lower()
        if any(word in failure for word in ("unauthorized", "forbidden", "denied")):
            raise ValueError(
                "Cannot verify the source image; registry authentication/network error"
            )
        if any(word in failure for word in ("manifest unknown", "name unknown")):
            return None
        if "not found" in failure and confirm_missing_manifest(reference):
            return None
        raise ValueError("Cannot verify the source image; registry authentication/network error")
    manifest = json.loads(result.stdout)
    digest = manifest.get("digest", "")
    platforms = {
        m.get("platform", {}).get("architecture")
        for m in manifest.get("manifests", [])
        if m.get("platform", {}).get("os") == "linux"
    }
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
        raise ValueError("Registry returned an invalid image digest")
    if not {"amd64", "arm64"} <= platforms:
        return None
    return reference.rsplit(":", 1)[0] + "@" + digest


def plan_images(release, sha, previous, files, owner, inspect=registry_source, refresh=False):
    affected = set(IMAGES if refresh or not previous else affected_images(files))
    entries = []
    for image in IMAGES:
        repository = f"ghcr.io/{owner.lower()}/{image}"
        source = None if image in affected else inspect(f"{repository}:{previous[1:]}")
        entries.append(
            {
                **release,
                "sha": sha,
                "image": image,
                "repository": repository,
                "source": source or "",
                "mode": "reuse" if source else "build",
            }
        )
    return entries


def build_paths(root, image):
    root = Path(root)
    path = root / "resources" / "fail2ban" / "Dockerfile"
    if path.is_file():
        return str(path.parent), str(path)
    path = root / "Dockerfile-fail2ban"
    if path.is_file():
        return str(root), str(path)
    raise ValueError(f"No Dockerfile for {image} in the selected source commit")


def release_selection(tags, event, requested=None, count=1):
    return select_tags(
        tags, None if event == "schedule" else requested, 1 if event == "schedule" else count
    )


def main():
    tags = command("git", "tag", "--list").splitlines()
    requested = os.environ.get("RELEASE_TAG") or None
    count = (
        1
        if os.environ.get("GITHUB_EVENT_NAME") == "schedule"
        else int(os.environ.get("REBUILD_COUNT") or "1")
    )
    if os.environ.get("GITHUB_EVENT_NAME") == "schedule":
        requested = None
    selected = release_selection(tags, os.environ.get("GITHUB_EVENT_NAME"), requested, count)
    stable = sorted(
        (
            tag
            for tag in tags
            if re.fullmatch(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", tag)
        ),
        key=lambda tag: tuple(map(int, tag[1:].split("."))),
    )
    entries = []
    ci_deadline = time.monotonic() + int(os.environ.get("CI_WAIT_MINUTES") or "45") * 60
    for release in selected:
        ref = release["ref"]
        sha = command("git", "rev-parse", f"{ref}^{{commit}}")
        wait_for_ci(
            lambda sha=sha: fetch_ci(os.environ["GITHUB_REPOSITORY"], sha),
            sha,
            os.environ.get("DEFAULT_BRANCH", "main"),
            timeout=max(0, ci_deadline - time.monotonic()),
        )
        index = stable.index(ref)
        reachable = set(command("git", "tag", "--merged", sha).splitlines())
        previous = next((tag for tag in reversed(stable[:index]) if tag in reachable), None)
        files = changed_files(previous, ref) if previous else None
        entries.extend(
            plan_images(
                release,
                sha,
                previous,
                files,
                os.environ["GITHUB_REPOSITORY_OWNER"],
                refresh=os.environ.get("RELEASE_REFRESH", "true") == "true",
            )
        )
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as output:
        output.write("matrix=" + json.dumps({"include": entries}, separators=(",", ":")) + "\n")
        output.write(f"has_images={'true' if entries else 'false'}\n")
    summary = "## Release plan\n\n" + "\n".join(
        f"- {entry['ref']} / {entry['image']}: {entry['mode']} ({entry['sha']})"
        for entry in entries
    )
    print(summary)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a") as output:
            output.write(summary + "\n")


if __name__ == "__main__":
    main()
