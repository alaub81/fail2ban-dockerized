#!/usr/bin/env python3
"""Resolve public examples without reading or creating operator configuration."""

import copy
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def configurations():
    with tempfile.TemporaryDirectory() as directory:
        temporary = Path(directory)
        (temporary / "fail2ban.env").write_bytes((ROOT / "fail2ban.env.example").read_bytes())
        results = []
        for name in ("compose.yml", "compose.dev.yml"):
            (temporary / name).write_bytes((ROOT / name).read_bytes())
            results.append(
                json.loads(
                    subprocess.check_output(
                        [
                            "docker",
                            "compose",
                            "--project-directory",
                            directory,
                            "-f",
                            str(temporary / name),
                            "config",
                            "--format",
                            "json",
                        ],
                        text=True,
                    )
                )
            )
        production, development = copy.deepcopy(results)
        for config in (production, development):
            config["services"]["fail2ban"].pop("image", None)
            config["services"]["fail2ban"].pop("build", None)
        if production != development:
            raise ValueError("Production and development runtime configuration differs")
        # Resolve the optional secret override against a disposable placeholder.
        text = (
            (ROOT / "compose.smtp.yml")
            .read_text()
            .replace("./secrets/msmtp_password", "./password")
        )
        (temporary / "compose.smtp.yml").write_text(text)
        (temporary / "password").write_text("test-placeholder\n")
        subprocess.run(
            [
                "docker",
                "compose",
                "--project-directory",
                directory,
                "-f",
                str(temporary / "compose.yml"),
                "-f",
                str(temporary / "compose.smtp.yml"),
                "config",
                "--quiet",
            ],
            check=True,
        )
        return results


if __name__ == "__main__":
    configurations()
    print("Compose examples resolve and production/development runtime settings match")
