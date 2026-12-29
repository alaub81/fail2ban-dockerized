"""Exercise secret rendering and readiness without root, SMTP or Docker."""

import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "render_config", ROOT / "resources/fail2ban/render_config.py"
)
renderer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(renderer)


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env = {
            "F2B_MAIL_ENABLED": "on",
            "MSMTP_HOST": "smtp.example.invalid",
            "MSMTP_FROM": "root@example.invalid",
            "MSMTP_USER": "user",
            "MSMTP_PASSWORD": 'a secret "with" \\ escapes',
            "F2B_DESTEMAIL": "admin@example.invalid",
        }

    def test_minimal_defaults_need_no_smtp(self):
        renderer.render(self.root, {})
        self.assertIn("%(action_)s", (self.root / "etc/fail2ban/jail.local").read_text())
        self.assertFalse((self.root / "etc/msmtprc").exists())

    def test_mail_rendering_and_private_permissions(self):
        renderer.render(self.root, self.env)
        config = self.root / "etc/msmtprc"
        self.assertEqual(config.stat().st_mode & 0o777, 0o600)
        self.assertIn('password "a secret \\"with\\" \\\\ escapes"', config.read_text())
        self.assertIn("logfile /dev/stdout", config.read_text())
        self.assertIn("%(action_mwl)s", (self.root / "etc/fail2ban/jail.local").read_text())

    def test_file_secret_with_terminal_newline(self):
        secret = self.root / "password"
        secret.write_text("file-only-password\n")
        self.env.pop("MSMTP_PASSWORD")
        self.env["MSMTP_PASSWORD_FILE"] = str(secret)
        renderer.render(self.root, self.env)
        self.assertIn('password "file-only-password"', (self.root / "etc/msmtprc").read_text())
        for content in ("", "two\nlines", "bad\rvalue"):
            secret.write_text(content)
            with self.assertRaises(ValueError):
                renderer.render(self.root, self.env)
        secret.unlink()
        with self.assertRaisesRegex(ValueError, "Cannot read"):
            renderer.render(self.root, self.env)

    def test_ambiguous_password_injection_and_invalid_switches_fail(self):
        for changes in (
            {"MSMTP_PASSWORD_FILE": "/unused"},
            {"MSMTP_HOST": "host\npassword injected"},
            {"MSMTP_PORT": "0"},
            {"MSMTP_TLS": "maybe"},
            {"MSMTP_PASSWORD": ""},
            {"F2B_MAIL_ENABLED": "yes"},
            {"F2B_WAIT_BEFORE_START": "-1"},
            {"F2B_WAIT_BEFORE_START": "3601"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                renderer.render(self.root, dict(self.env, **changes))

    def test_custom_jails_preserved_and_mail_can_be_disabled(self):
        jail = self.root / "etc/fail2ban/jail.d/custom.local"
        jail.parent.mkdir(parents=True)
        jail.write_text("[sshd]\nport = 2222\n")
        renderer.render(self.root, self.env)
        renderer.render(self.root, {})
        self.assertEqual(jail.read_text(), "[sshd]\nport = 2222\n")
        self.assertFalse((self.root / "etc/msmtprc").exists())

    def health(self, count="1", ping="0", required="sshd", jail="0"):
        binary = self.root / "fail2ban-client"
        binary.write_text(
            '#!/bin/sh\ncase "$1" in\nping) exit "$PING";;\nstatus) if [ "$#" -gt 1 ]; then exit "$JAIL"; fi; printf "Number of jail: %s\\nJail list: sshd\\n" "$COUNT";;\nesac\n'
        )
        binary.chmod(0o755)
        return subprocess.run(
            ["sh", str(ROOT / "resources/fail2ban/healthcheck.sh")],
            env=dict(
                os.environ,
                PATH=f"{self.root}:{os.environ['PATH']}",
                COUNT=count,
                PING=ping,
                JAIL=jail,
                F2B_REQUIRED_JAILS=required,
                MSMTP_HOST="unreachable.invalid",
                MSMTP_PORT="587",
            ),
            text=True,
            capture_output=True,
        )

    def test_health_requires_daemon_and_jails_without_contacting_smtp(self):
        self.assertEqual(self.health().returncode, 0)
        for changes in ({"ping": "1"}, {"count": "0"}, {"count": ""}, {"jail": "1"}):
            with self.subTest(changes=changes):
                self.assertNotEqual(self.health(**changes).returncode, 0)
        self.assertEqual(self.health(jail="1", required="").returncode, 0)
