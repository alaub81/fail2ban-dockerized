#!/usr/bin/env python3
"""Exercise bans and persistent state in an isolated container network namespace."""

import argparse
import datetime
import json
from pathlib import Path
import subprocess
import tempfile
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
TEST_IP = "203.0.113.77"


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True, timeout=90).strip()


def wait_for(probe, description, timeout=60):
    deadline = time.monotonic() + timeout
    while True:
        try:
            if probe():
                return
        except subprocess.CalledProcessError:
            pass
        if time.monotonic() >= deadline:
            raise ValueError(f"Timed out waiting for {description}")
        time.sleep(1)


def check(image, platform):
    name = "f2b-test-" + uuid.uuid4().hex[:12]
    volume = name + "-state"
    with tempfile.TemporaryDirectory() as directory:
        jail = Path(directory) / "99-test.local"
        jail.write_text(
            "[DEFAULT]\naction = %(action_)s\n"
            "[sshd]\nenabled = false\n"
            "[sshd-test]\nenabled = true\nfilter = sshd\nbackend = polling\n"
            "logpath = /tmp/test-auth.log\nmaxretry = 1\nbantime = 300\nfindtime = 60\n"
            "banaction = iptables-multiport\nchain = INPUT\nport = ssh\n"
        )
        try:
            # No host networking: NET_ADMIN affects only this disposable namespace.
            docker("volume", "create", volume)
            docker(
                "run",
                "-d",
                "--name",
                name,
                "--platform",
                platform,
                "--network",
                "none",
                "--cap-add",
                "NET_ADMIN",
                "--cap-add",
                "NET_RAW",
                "--security-opt",
                "no-new-privileges:true",
                "-e",
                "F2B_REQUIRED_JAILS=sshd-test",
                "-e",
                "F2B_MAIL_ENABLED=off",
                "-v",
                f"{jail}:/etc/fail2ban/jail.d/99-test.local:ro",
                "-v",
                f"{volume}:/var/lib/fail2ban",
                "--entrypoint",
                "/bin/sh",
                image,
                "-c",
                "touch /tmp/test-auth.log; exec /usr/local/bin/fail2ban-entrypoint.sh",
            )

            def ready():
                return "sshd-test" in docker("exec", name, "fail2ban-client", "status")

            wait_for(ready, "test jail readiness")
            docker("exec", name, "fail2ban-client", "-t")
            docker("exec", name, "/usr/local/bin/healthcheck.sh")
            stamp = docker("exec", name, "date", "+%b %e %T")
            message = f"{stamp} test sshd[42]: Failed password for invalid user test from {TEST_IP} port 4242 ssh2\n"
            docker(
                "exec", name, "sh", "-c", 'printf "%s" "$1" >> /tmp/test-auth.log', "sh", message
            )

            def banned():
                return TEST_IP in docker("exec", name, "iptables", "-n", "-L", "f2b-sshd-test")

            wait_for(banned, "ban rule")
            docker("exec", name, "sh", "-c", ": > /tmp/test-auth.log")
            docker("restart", name)
            wait_for(ready, "jail after restart")
            wait_for(banned, "persistent ban restoration")
            docker("exec", name, "fail2ban-client", "set", "sshd-test", "unbanip", TEST_IP)
            wait_for(lambda: not banned(), "unban rule removal")
            # Empty-jail health must fail for the current image. Legacy image health
            # is covered by the explicit jail/status/firewall assertions above.
            modern = (
                subprocess.run(
                    [
                        "docker",
                        "exec",
                        name,
                        "test",
                        "-f",
                        "/usr/local/lib/fail2ban/render_config.py",
                    ],
                    capture_output=True,
                    check=False,
                ).returncode
                == 0
            )
            docker("exec", name, "fail2ban-client", "stop", "sshd-test")
            if modern:
                health = subprocess.run(
                    ["docker", "exec", name, "/usr/local/bin/healthcheck.sh"],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if health.returncode == 0:
                    raise ValueError("An empty jail set must fail readiness")
            print(
                json.dumps(
                    {
                        "image": image,
                        "platform": platform,
                        "result": "passed",
                        "time": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    }
                )
            )
        except Exception:
            subprocess.run(["docker", "logs", name], check=False)
            raise
        finally:
            subprocess.run(["docker", "rm", "-f", name], check=False, capture_output=True)
            subprocess.run(
                ["docker", "volume", "rm", "-f", volume], check=False, capture_output=True
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image")
    parser.add_argument("--platform", choices=("linux/amd64", "linux/arm64"), required=True)
    args = parser.parse_args()
    check(args.image, args.platform)
