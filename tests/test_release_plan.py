"""Reject stale/untrusted CI and keep immutable image reuse appropriately scoped."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from release_plan import (
    build_paths,
    plan_images,
    registry_source,
    require_ci,
    wait_for_ci,
    release_selection,
)


class ReleasePlanTests(unittest.TestCase):
    def setUp(self):
        self.sha = "a" * 40
        self.run = {
            "head_sha": self.sha,
            "event": "push",
            "head_branch": "main",
            "run_number": 5,
            "run_attempt": 1,
            "status": "completed",
            "conclusion": "success",
        }
        self.release = {"ref": "v2.0.0", "aliases": ["2.0.0", "2.0", "2", "latest"]}

    def test_exact_main_ci_is_required(self):
        require_ci([self.run], self.sha)
        for runs in (
            [],
            [dict(self.run, head_sha="b" * 40)],
            [dict(self.run, event="pull_request")],
            [dict(self.run, head_branch="untrusted")],
            [dict(self.run, conclusion="failure")],
            [dict(self.run, status="in_progress")],
        ):
            with self.subTest(runs=runs), self.assertRaises(ValueError):
                require_ci(runs, self.sha)

    def test_newer_running_or_failed_attempt_overrides_old_success(self):
        for changed in (
            {"run_number": 6, "status": "queued"},
            {"run_attempt": 2, "conclusion": "failure"},
        ):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                require_ci([self.run, dict(self.run, **changed)], self.sha)

    def wait(self, responses, timeout=100, branch="main"):
        now = [0]
        sleeps = []
        fetch = Mock(side_effect=responses)

        def sleep(seconds):
            sleeps.append(seconds)
            now[0] += seconds

        wait_for_ci(
            fetch,
            self.sha,
            branch=branch,
            timeout=timeout,
            interval=30,
            sleep=sleep,
            clock=lambda: now[0],
        )
        return sleeps

    def test_wait_for_missing_queued_and_running_ci_until_success(self):
        queued = dict(self.run, status="queued", conclusion=None)
        running = dict(self.run, status="in_progress", conclusion=None)
        self.assertEqual(self.wait([[], [queued], [running], [self.run]]), [30, 30, 30])

    def test_completed_ci_decides_immediately(self):
        self.assertEqual(self.wait([[self.run]], timeout=0), [])
        for conclusion in ("failure", "cancelled", "timed_out", "skipped", "neutral", None):
            with (
                self.subTest(conclusion=conclusion),
                self.assertRaisesRegex(ValueError, "did not succeed"),
            ):
                self.wait([[dict(self.run, conclusion=conclusion)]])

    def test_pending_or_untrusted_ci_times_out(self):
        for runs in (
            [],
            [dict(self.run, head_sha="b" * 40)],
            [dict(self.run, event="pull_request")],
            [dict(self.run, head_branch="untrusted")],
            [dict(self.run, status="queued", conclusion=None)],
        ):
            with self.subTest(runs=runs), self.assertRaisesRegex(ValueError, "Timed out"):
                self.wait([runs] * 4, timeout=60)

    def test_new_attempt_is_waited_for_instead_of_accepting_old_success(self):
        pending = dict(self.run, run_attempt=2, status="in_progress", conclusion=None)
        success = dict(pending, status="completed", conclusion="success")
        self.assertEqual(self.wait([[self.run, pending], [self.run, success]]), [30])
        with self.assertRaisesRegex(ValueError, "did not succeed"):
            self.wait([[self.run, dict(success, conclusion="failure")]])

    def test_wait_honors_default_branch_and_remaining_budget(self):
        pending = dict(self.run, head_branch="trunk", status="in_progress", conclusion=None)
        success = dict(self.run, head_branch="trunk")
        self.assertEqual(self.wait([[pending], [success]], branch="trunk", timeout=7), [7])

    def test_ci_wait_api_errors_propagate_without_retry(self):
        with self.assertRaises(OSError):
            self.wait([OSError("offline")])

    def plan(self, files, inspect=None, refresh=False, previous="v1.9.0"):
        return plan_images(
            self.release,
            self.sha,
            previous,
            files,
            "Owner",
            inspect or (lambda ref: ref.split(":")[0] + "@sha256:" + "b" * 64),
            refresh,
        )

    def test_changed_image_builds_and_docs_reuse_digest(self):
        self.assertEqual(self.plan(["resources/fail2ban/Dockerfile"])[0]["mode"], "build")
        reused = self.plan(["README.md"])[0]
        self.assertEqual(reused["mode"], "reuse")
        self.assertIn("@sha256:", reused["source"])
        self.assertEqual(self.plan(["README.md"], lambda ref: None)[0]["mode"], "build")

    def test_refresh_first_release_and_unknown_diff_build_all(self):
        for args in ({"refresh": True}, {"previous": None}, {}):
            self.assertTrue(all(e["mode"] == "build" for e in self.plan(None, **args)))

    def test_registry_auth_failure_is_not_a_missing_image(self):
        with patch(
            "release_plan.subprocess.run", return_value=Mock(returncode=1, stderr="unauthorized")
        ):
            with self.assertRaisesRegex(ValueError, "authentication/network"):
                registry_source("ghcr.io/owner/image:1.0.0")
        with patch(
            "release_plan.subprocess.run",
            return_value=Mock(returncode=1, stderr="manifest unknown"),
        ):
            self.assertIsNone(registry_source("ghcr.io/owner/image:1.0.0"))

    def test_generic_not_found_needs_structured_confirmation(self):
        with patch(
            "release_plan.subprocess.run",
            return_value=Mock(returncode=1, stderr="image: not found"),
        ):
            with patch("release_plan.confirm_missing_manifest", return_value=True) as confirm:
                self.assertIsNone(registry_source("ghcr.io/owner/image:1.0.0"))
                confirm.assert_called_once()
            with patch(
                "release_plan.confirm_missing_manifest", side_effect=ValueError("access/API error")
            ):
                with self.assertRaises(ValueError):
                    registry_source("ghcr.io/owner/image:1.0.0")
        with patch(
            "release_plan.subprocess.run",
            return_value=Mock(returncode=1, stderr="unauthorized: not found"),
        ):
            with patch("release_plan.confirm_missing_manifest") as confirm:
                with self.assertRaises(ValueError):
                    registry_source("ghcr.io/owner/image:1.0.0")
                confirm.assert_not_called()

    def test_current_and_historical_layouts(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            legacy = root / "Dockerfile-fail2ban"
            legacy.touch()
            self.assertEqual(build_paths(root, "fail2ban-dockerized"), (str(root), str(legacy)))
            current = root / "resources/fail2ban/Dockerfile"
            current.parent.mkdir(parents=True)
            current.touch()
            self.assertEqual(
                build_paths(root, "fail2ban-dockerized"), (str(current.parent), str(current))
            )
            current.unlink()
            legacy.unlink()
            with self.assertRaises(ValueError):
                build_paths(root, "fail2ban-dockerized")

    def test_scheduled_selection_ignores_manual_scope(self):
        tags = ["v1.9.0", "v1.10.0", "v2.0.0-rc.1", "v3.0.0", "v01.0.0"]
        self.assertEqual(
            [x["ref"] for x in release_selection(tags, "schedule", "v1.9.0", 20)], ["v3.0.0"]
        )
        self.assertEqual(release_selection([], "schedule"), [])

    def test_ci_api_errors_propagate(self):
        # An unavailable API never yields an implicit successful result.
        from release_plan import fetch_ci

        with patch.dict("os.environ", GH_TOKEN="test-token"):
            with patch("release_plan.urllib.request.urlopen", side_effect=OSError("offline")):
                with self.assertRaises(OSError):
                    fetch_ci("owner/repo", self.sha)


if __name__ == "__main__":
    unittest.main()
