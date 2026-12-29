"""Reject receipts from unrelated, running or untrusted workflows."""

import unittest
from notes_retry import verify_run


class NotesRetryTests(unittest.TestCase):
    def test_only_completed_release_runs_are_accepted(self):
        run = {
            "path": ".github/workflows/release.yml",
            "event": "push",
            "status": "completed",
            "head_repository": {"full_name": "owner/repo"},
        }
        verify_run(run, "owner/repo")
        for changes in (
            {"path": ".github/workflows/ci.yml"},
            {"event": "pull_request"},
            {"status": "in_progress"},
            {"head_repository": {"full_name": "attacker/fork"}},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                verify_run(dict(run, **changes), "owner/repo")
