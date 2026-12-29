#!/usr/bin/env python3
"""Retry notes from a trusted release run's complete publication receipts, without builds."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess

from create_release_notes import (
    publication_images,
    publish_notes,
    render,
    previous_tag,
    migration_fragment,
    versioned_guides,
)
from release_tags import select_tags

ROOT = Path(__file__).resolve().parents[1]


def command(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True, timeout=120).strip()


def verify_run(run, repository):
    if (
        run.get("path") != ".github/workflows/release.yml"
        or run.get("event") not in {"push", "workflow_dispatch", "schedule"}
        or run.get("status") != "completed"
        or run.get("head_repository", {}).get("full_name") != repository
    ):
        raise ValueError("Notes retry requires a completed trusted release workflow run")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--directory", required=True, type=Path)
    args = parser.parse_args()
    repository = os.environ["GITHUB_REPOSITORY"]
    if not re.fullmatch(r"[1-9][0-9]*", args.run):
        raise ValueError("Invalid run ID")
    tags = command("git", "tag", "--list").splitlines()
    selected = select_tags(tags, args.tag)[0]
    sha = command("git", "rev-parse", f"refs/tags/{args.tag}^{{commit}}")
    run = json.loads(command("gh", "api", f"repos/{repository}/actions/runs/{args.run}"))
    verify_run(run, repository)
    if args.directory.exists():
        raise ValueError("Receipt download directory must be new")
    command(
        "gh",
        "run",
        "download",
        args.run,
        "--repo",
        repository,
        "--pattern",
        f"trivy-{args.tag}-*",
        "--dir",
        str(args.directory),
    )
    entries = [
        json.loads(p.read_text())["entry"] for p in args.directory.rglob("checked-images.json")
    ]
    images, _ = publication_images(args.tag, repository, sha, {"include": entries}, args.directory)
    previous = previous_tag(args.tag, command("git", "tag", "--merged", sha).splitlines())
    revision = f"{previous}..{sha}" if previous else sha
    history = command("git", "log", "--no-merges", "--format=%H%x09%s", revision)
    commits = [tuple(line.split("\t", 1)) for line in history.splitlines()]
    notes = args.directory / "release-notes.md"
    notes.write_text(
        render(
            args.tag,
            previous,
            commits,
            repository,
            images,
            migration_fragment(args.tag, previous),
            versioned_guides(args.tag),
        )
    )
    publish_notes(args.tag, repository, notes, "latest" in selected["aliases"])


if __name__ == "__main__":
    main()
