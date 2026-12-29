"""Validate bot ownership and exact native tool versions/checksums."""

import json
from pathlib import Path
import unittest

from install_lint_tools import tool_version

ROOT = Path(__file__).resolve().parents[1]


class DependencyConfigTests(unittest.TestCase):
    def test_native_assets_have_consistent_versions_and_digests(self):
        tools = json.loads((ROOT / "lint-tools.json").read_text())
        for name, spec in tools.items():
            with self.subTest(tool=name):
                version = tool_version(spec)
                self.assertIn("linux-x86_64", spec["assets"])
                self.assertIn("linux-arm64", spec["assets"])
                for asset in spec["assets"].values():
                    self.assertRegex(asset["sha256"], r"^[a-f0-9]{64}$")
                    self.assertNotIn("{", asset["filenameTemplate"].format(version=version))

    def test_renovate_ownership_limits_and_automerge_allowlist(self):
        config = json.loads((ROOT / "renovate.json").read_text())
        self.assertEqual(config["minimumReleaseAge"], "3 days")
        self.assertEqual(config["prConcurrentLimit"], 3)
        self.assertFalse(config["vulnerabilityAlerts"]["enabled"])
        self.assertFalse(config["automerge"])
        for rule in config["packageRules"]:
            if rule.get("automerge"):
                self.assertTrue(rule["matchPackageNames"])
                self.assertNotIn("major", rule["matchUpdateTypes"])
                self.assertFalse(rule["platformAutomerge"])
