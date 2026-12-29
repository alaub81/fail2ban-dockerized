"""Verify conservative planning and the aggregate status, including skip handling."""

import tempfile
import unittest

from change_plan import changed_files, ci_plan, required


class ChangePlanTests(unittest.TestCase):
    def test_docs_and_check_only_changes_skip_image_builds(self):
        for files in (
            [],
            ["README.md", "docs/guide.md"],
            ["renovate.json"],
            [".github/FUNDING.yml"],
        ):
            with self.subTest(files=files):
                self.assertFalse(ci_plan(files)["runtime"])
        self.assertFalse(ci_plan(["README.md"])["tests"])
        self.assertTrue(ci_plan(["renovate.json"])["tests"])

    def test_unknown_automation_context_and_test_changes_require_image(self):
        for files in (
            None,
            ["unclassified"],
            ["resources/fail2ban/.dockerignore"],
            ["resources/fail2ban/README.md"],
            ["tools/change_plan.py"],
            ["tests/container_check.py"],
            [".github/workflows/ci.yml"],
            ["compose.yml"],
        ):
            with self.subTest(files=files):
                self.assertTrue(ci_plan(files)["runtime"])
                self.assertTrue(ci_plan(files)["tests"])

    def test_unavailable_diff_is_full_plan(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertIsNone(changed_files("missing", directory=directory))
        self.assertIsNone(changed_files("0" * 40))

    def test_required_fails_on_missing_skipped_failed_or_cancelled_jobs(self):
        for plan in (ci_plan(None), ci_plan(["README.md"])):
            results = {
                "plan": "success",
                "lint": "success",
                "secrets": "success",
                "tests": "success" if plan["tests"] else "skipped",
                "image": "success" if plan["runtime"] else "skipped",
            }
            self.assertTrue(required(plan, results))
            for name in results:
                for state in ("failure", "cancelled", "timed_out"):
                    with self.subTest(plan=plan, name=name, state=state):
                        self.assertFalse(required(plan, dict(results, **{name: state})))
            self.assertFalse(required(plan, {k: v for k, v in results.items() if k != "lint"}))
        self.assertFalse(
            required(
                ci_plan(None),
                {
                    "plan": "success",
                    "lint": "success",
                    "secrets": "success",
                    "tests": "skipped",
                    "image": "success",
                },
            )
        )
