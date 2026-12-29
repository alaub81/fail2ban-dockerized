"""Exercise real Trivy conversions offline, including report retention and errors."""

import copy
import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from scan_policy import gate_report

ROOT = Path(__file__).resolve().parents[1]


def fixture(severity="CRITICAL", status="fixed", fixed="2"):
    return {
        "SchemaVersion": 2,
        "ArtifactName": "test",
        "ArtifactType": "container_image",
        "Results": [
            {
                "Target": "debian",
                "Class": "os-pkgs",
                "Type": "debian",
                "Vulnerabilities": [
                    {
                        "VulnerabilityID": "CVE-2099-12345",
                        "PkgName": "test",
                        "InstalledVersion": "1",
                        "FixedVersion": fixed,
                        "Status": status,
                        "Severity": severity,
                        "Title": "Policy test",
                    }
                ],
            }
        ],
    }


class ScanPolicyTests(unittest.TestCase):
    def test_scoped_expiring_exceptions_do_not_modify_full_report(self):
        report = fixture()
        original = copy.deepcopy(report)
        exception = {
            "id": "CVE-2099-12345",
            "package": "test",
            "version": "1",
            "target": "debian",
            "reason": "Fixture only",
            "owner": "test",
            "expires": "2099-01-01",
        }
        self.assertEqual(gate_report(report, [exception])["Results"][0]["Vulnerabilities"], [])
        self.assertEqual(report, original)
        for field in ("id", "package", "version", "target"):
            changed = dict(exception, **{field: "different"})
            self.assertTrue(gate_report(report, [changed])["Results"][0]["Vulnerabilities"])
        self.assertTrue(
            gate_report(report, [exception], datetime.date(2099, 1, 2))["Results"][0][
                "Vulnerabilities"
            ]
        )
        with self.assertRaises(ValueError):
            gate_report(report, [{"id": "incomplete"}])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        real = shutil.which("trivy")
        self.assertIsNotNone(real, "Run ./tests/test-check.sh to install the pinned Trivy")
        binary = self.root / "bin/trivy"
        binary.parent.mkdir()
        binary.write_text(
            f"#!{sys.executable}\n"
            "import json, os, pathlib, sys\n"
            "stage = 'scan' if sys.argv[1] in ('image', 'fs') else ('sarif' if 'sarif' in sys.argv else sys.argv[sys.argv.index('--severity')+1])\n"
            "if stage == os.environ.get('FAIL_STAGE'): sys.exit(2)\n"
            "if stage == 'scan':\n"
            "    pathlib.Path(sys.argv[sys.argv.index('--output')+1]).write_text(os.environ['SCAN_FIXTURE'])\n"
            "else:\n"
            f"    os.execv({real!r}, [{real!r}, *sys.argv[1:]])\n"
        )
        binary.chmod(0o755)

    def scan(self, report, stage=""):
        reports = self.root / "reports"
        return subprocess.run(
            ["bash", str(ROOT / "tests/scan-images.sh"), str(reports), "fixture=unused:test"],
            cwd=ROOT,
            text=True,
            capture_output=True,
            env=dict(
                os.environ,
                PATH=f"{self.root / 'bin'}:{os.environ['PATH']}",
                SCAN_FIXTURE=json.dumps(report),
                FAIL_STAGE=stage,
                SCAN_CATEGORY="test",
            ),
        ), reports

    def test_high_is_advisory_fixable_critical_blocks_and_reports_are_complete(self):
        cases = [
            ("HIGH", "fixed", "2", 0),
            ("HIGH", "affected", "", 0),
            ("CRITICAL", "fixed", "2", 1),
            ("CRITICAL", "affected", "", 0),
            ("CRITICAL", None, "2", 1),
            ("CRITICAL", None, "", 0),
            ("CRITICAL", "affected", "2", 0),
            ("LOW", "fixed", "2", 0),
            ("MEDIUM", "fixed", "2", 0),
        ]
        for severity, status, fixed, expected in cases:
            with self.subTest(severity=severity, status=status, fixed=fixed):
                report = fixture(severity, status, fixed)
                result, reports = self.scan(report)
                self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
                self.assertEqual(json.loads((reports / "fixture.json").read_text()), report)
                sarif = json.loads((reports / "fixture.sarif").read_text())
                self.assertEqual(len(sarif["runs"][0]["results"]), 1)
                self.assertEqual(sarif["runs"][0]["automationDetails"]["id"], "fixture-test/")
                if severity == "HIGH":
                    self.assertIn("CVE-2099-12345", result.stdout)

    def test_base_and_application_layers_follow_same_policy(self):
        for layer in ("1", "2"):
            for severity, code in (("HIGH", 0), ("CRITICAL", 1)):
                report = fixture(severity)
                report["Results"][0]["Vulnerabilities"][0]["Layer"] = {
                    "DiffID": "sha256:" + layer * 64
                }
                result, _ = self.scan(report)
                self.assertEqual(result.returncode, code, result.stdout + result.stderr)

    def test_scan_and_every_conversion_error_remain_fatal(self):
        for stage in ("scan", "sarif", "HIGH", "CRITICAL"):
            with self.subTest(stage=stage):
                result, _ = self.scan(fixture("HIGH"), stage)
                self.assertNotEqual(result.returncode, 0)

    def test_bad_json_is_fatal(self):
        with self.assertRaises(ValueError):
            gate_report({}, [])

    def test_exception_reaches_only_gate_copy(self):
        # The filter's file entrypoint uses the same policy function.
        exception = {
            "id": "CVE-2099-12345",
            "package": "test",
            "version": "1",
            "target": "debian",
            "reason": "Fixture",
            "owner": "test",
            "expires": "2099-01-01",
        }
        filtered = gate_report(fixture(), [exception])
        self.assertEqual(filtered["Results"][0]["Vulnerabilities"], [])
        self.assertTrue(fixture()["Results"][0]["Vulnerabilities"])
