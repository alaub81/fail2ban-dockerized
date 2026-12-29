#!/usr/bin/env python3
"""Conservatively select the single image's checks from an explicit Git diff."""

import json
import os
from pathlib import Path
import subprocess

IMAGES = ("fail2ban-dockerized",)
CHECK_ONLY = {
    "test-images.json",
    "tests/dependency-check.sh",
    "tests/renovate-extract.cjs",
    "renovate.json",
    ".github/dependabot.yml",
    "lint-tools.json",
    "ruff.toml",
    ".hadolint.yaml",
    ".yamllint.yaml",
    ".editorconfig",
    ".gitignore",
    "tests/linter-check.sh",
    "tests/lint.py",
    "tests/requirements-lint.txt",
    "tests/install_lint_tools.py",
    "tests/test_install_lint_tools.py",
    "tests/test_dependency_config.py",
}


def changed_files(base, head="HEAD", directory=None):
    if not base or set(base) == {"0"}:
        return None
    result = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", "-z", base, head, "--"],
        cwd=directory,
        capture_output=True,
        check=False,
    )
    return result.stdout.decode().strip("\0").split("\0") if result.returncode == 0 else None


def docs_file(name):
    # Markdown shipped into an image must still invalidate its build context.
    return (
        (name.endswith(".md") and not name.startswith(("resources/", "tests/", "tools/")))
        or name == "LICENSE"
        or name.startswith(".vscode/")
        or name.startswith(".github/ISSUE_TEMPLATE/")
        or name == ".github/FUNDING.yml"
    )


def affected_images(files):
    if files is None:
        return list(IMAGES)
    if all(not name or docs_file(name) or name in CHECK_ONLY for name in files):
        return []
    return list(IMAGES)


def ci_plan(files):
    affected = affected_images(files)
    docs_only = files is not None and all(not name or docs_file(name) for name in files)
    return {"runtime": bool(affected), "tests": not docs_only, "affected": affected}


def required(plan, results):
    expected = {"plan", "lint", "secrets"}
    if plan["tests"]:
        expected.add("tests")
    if plan["runtime"]:
        expected.add("image")
    return (
        all(
            state == "success" if name in expected else state == "skipped"
            for name, state in results.items()
        )
        and expected <= results.keys()
    )


def main():
    plan = ci_plan(changed_files(os.environ.get("BASE_SHA"), os.environ.get("HEAD_SHA") or "HEAD"))
    print(json.dumps(plan, indent=2))
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as output:
        for key, value in plan.items():
            output.write(f"{key}={json.dumps(value, separators=(',', ':'))}\n")


if __name__ == "__main__":
    main()
