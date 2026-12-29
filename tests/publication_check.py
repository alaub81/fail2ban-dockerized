#!/usr/bin/env python3
"""Exercise the real scan/push/index pipeline against a loopback-only registry."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import time
import uuid

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from release_image import local_tag, publish_staged, run, scan, stage  # noqa: E402


def check(amd64, arm64, port):
    name = "f2b-registry-" + uuid.uuid4().hex[:12]
    sha = "a" * 40
    entry = {
        "image": "fail2ban-dockerized",
        "ref": "v1.0.0",
        "sha": sha,
        "repository": f"localhost:{port}/fail2ban-test",
        "aliases": ["1.0.0", "1.0", "1", "latest"],
        "mode": "build",
        "source": "",
    }
    os.environ["GITHUB_REPOSITORY"] = "local/test"
    os.environ["GITHUB_RUN_ID"] = name
    os.environ["GITHUB_RUN_ATTEMPT"] = "1"

    def execute(*args, **kwargs):
        # Fake only the remote GitHub tag inventory; every image command is real.
        if args[:3] == ("git", "ls-remote", "--tags"):
            return f"{sha}\trefs/tags/v1.0.0"
        return run(*args, **kwargs)

    registry = json.loads((Path(__file__).resolve().parents[1] / "test-images.json").read_text())[
        "registry"
    ]
    try:
        run("docker", "run", "-d", "--name", name, "-p", f"127.0.0.1:{port}:5000", registry)
        for arch, image in (("amd64", amd64), ("arm64", arm64)):
            run("docker", "tag", image, local_tag(entry, arch))
        time.sleep(1)
        reports = Path(os.environ.get("PUBLICATION_REPORTS", "reports/local-publication")).resolve()
        platforms = reports / "native"
        for arch in ("amd64", "arm64"):
            native = platforms / arch
            scan(entry, native, execute, arches=(arch,))
            stage(entry, native, execute, arches=(arch,))
        publish_staged(entry, reports, platforms, execute)
        receipt = json.loads((reports / "published.json").read_text())
        print(f"Local publication passed: {entry['repository']}@{receipt['digest']}")
    finally:
        subprocess.run(["docker", "rm", "-fv", name], capture_output=True, check=False)
        for arch in ("amd64", "arm64"):
            subprocess.run(
                ["docker", "image", "rm", local_tag(entry, arch)], capture_output=True, check=False
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--amd64", required=True)
    parser.add_argument("--arm64", required=True)
    parser.add_argument("--port", type=int, default=5057)
    args = parser.parse_args()
    check(args.amd64, args.arm64, args.port)
