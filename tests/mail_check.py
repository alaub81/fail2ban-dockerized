#!/usr/bin/env python3
"""Check real msmtp parsing of a mounted file secret without contacting a relay."""

import argparse
import subprocess
import tempfile
from pathlib import Path


def check(image, platform):
    with tempfile.TemporaryDirectory() as directory:
        secret = Path(directory) / "password"
        secret.write_text('fixture with spaces "quotes" and \\ backslash\n')
        secret.chmod(0o600)
        # Only a synthetic credential enters this container; never print config.
        script = """
set -eu
python3 /usr/local/lib/fail2ban/render_config.py
test "$(stat -c %a /etc/msmtprc)" = 600
msmtp --pretend -- root < /dev/null > /tmp/pretend
! grep -F 'fixture with spaces' /tmp/pretend
"""
        result = subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "--network",
                "none",
                "--platform",
                platform,
                "-v",
                f"{secret}:/run/secrets/password:ro",
                "-e",
                "F2B_MAIL_ENABLED=on",
                "-e",
                "F2B_DESTEMAIL=admin@example.invalid",
                "-e",
                "MSMTP_HOST=relay.example.invalid",
                "-e",
                "MSMTP_FROM=f2b@example.invalid",
                "-e",
                "MSMTP_USER=test",
                "-e",
                "MSMTP_PASSWORD_FILE=/run/secrets/password",
                "--entrypoint",
                "/bin/sh",
                image,
                "-c",
                script,
            ],
            text=True,
            capture_output=True,
            timeout=60,
        )
        if result.returncode:
            # Parser errors are useful; never include synthetic or real password output.
            raise ValueError(f"SMTP configuration check failed: {result.stderr}")
        print(f"SMTP file-secret rendering and msmtp parsing passed: {platform}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image")
    parser.add_argument("--platform", required=True, choices=("linux/amd64", "linux/arm64"))
    args = parser.parse_args()
    check(args.image, args.platform)
