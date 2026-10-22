"""Read-only controller exit classification from rows, and live views that leave exited and ended controllers out."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from kaizen_components import process_identity
from kaizen_components.reprose_engine import campaign_layout, settings
from kaizen_components.reprose_engine.database import campaigns, controllers, status, tasks
from kaizen_components.reprose_engine.monitor import controller_files as files
from kaizen_components.reprose_engine.monitor.group_progress import GroupController
from kaizen_components.reprose_engine.monitor.progress_summaries import controller_view
from tests.reprose import test_settings
from tests.reprose.test_monitor_settings import ENGINE


CAMPAIGN = "202610140000_presence_fixture_run"
PID = 46212
IDENTITY = {"state": "ok", "pid": PID, "creation_time_100ns": 100, "image_path": "D:/Python/python.exe"}
EXITED = {"state": "unavailable", "reason": process_identity.REASON_EXITED}
UNKNOWN = {"state": "unavailable", "reason": process_identity.REASON_ACCESS_DENIED}
NOT_WINDOWS = {"state": "unavailable", "reason": process_identity.REASON_NOT_WINDOWS}


class ControllerPresenceTests(unittest.TestCase):
    def setUp(self):
        active = patch.object(settings, "load_settings", return_value=ENGINE)
        active.start()
        self.addCleanup(active.stop)
        work_root = test_settings.WORK_ROOT
        existed = work_root.exists()
        work_root.mkdir(parents=True, exist_ok=True)
        if not existed:
            self.addCleanup(work_root.rmdir)
        temporary = tempfile.TemporaryDirectory(prefix="presence-", dir=work_root)
        self.addCleanup(temporary.cleanup)
        self.database = Path(temporary.name) / "db" / "reprose.db"
        campaigns.register(CAMPAIGN, "presence_fixture", "fixture", None,
                           [(0, f"test/document-{index}.md", None) for index in range(8)], path=self.database)

    def join(self, controller_id, *, identity=None, workers=1):
        """Join one controller whose first worker holds a file four spans into 28."""

        controllers.join(controller_id, CAMPAIGN, harness="claude", pid=PID, workers=workers,
                         process_identity=identity, path=self.database)
        holder = tasks.holder_for(controller_id, 0)
        task = tasks.claim(CAMPAIGN, holder, lease_seconds=60.0, path=self.database)
        assert task is not None
        tasks.progress(task.task_id, holder, {"phase": "authoring", "spans_processed": 4, "spans_total": 28},
                       path=self.database)
        return task

    def read(self, observed=None, *, stale_seconds=60.0):
        """The campaign's controller view and warnings, with every process check answering ``observed``."""

        with patch.object(process_identity, "capture_identity", return_value=observed) as capture:
            found = status.campaign_status(CAMPAIGN, stale_seconds=stale_seconds, path=self.database)
            assert found is not None
            view, warnings = controller_view(found, campaign="campaign")
        return view, warnings, capture

    @staticmethod
    def entry(view, controller_id):
        return next(entry for entry in view["controllers"] if entry["controller_id"] == controller_id)

    def assert_no_live_work(self, view):
        self.assertEqual(view["controller_ids"], [])
        self.assertEqual(view["workers"], 0)
        self.assertEqual(view["active_workers"], 0)
        self.assertEqual(view["spans_processed"], 0)
        self.assertEqual(view["spans_total"], 0)
        self.assertIsNone(view["phase"])
        self.assertIsNone(view["current_rel"])
        self.assertEqual(view["active_claims"], [])

    def test_an_exited_process_without_birth_identity_is_stale_and_its_rows_are_untouched(self):
        task = self.join("claude-46212")
        before = controllers.get("claude-46212", path=self.database)
        view, warnings, capture = self.read(EXITED)
        capture.assert_called_once_with(PID, query_only=True)
        self.assertEqual(view["status"], "stale")
        self.assertEqual(self.entry(view, "claude-46212")["status"], "stale")
        self.assertIn("controller claude-46212: active controller process has exited", warnings)
        self.assert_no_live_work(view)
        self.assertEqual(controllers.get("claude-46212", path=self.database), before)
        held = tasks.get(task.task_id, path=self.database)
        assert held is not None
        self.assertEqual((held.state, held.holder), ("claimed", "claude-46212/0"))

    def test_an_exited_or_reused_birth_identity_is_stale(self):
        cases = (("claude-1", EXITED, "active controller process has exited"),
                 ("claude-2", {**IDENTITY, "creation_time_100ns": 200},
                  "active controller pid now names a different process"))
        for identifier, observed, problem in cases:
            with self.subTest(observed=observed):
                self.join(identifier, identity=IDENTITY)
                view, warnings, _capture = self.read(observed)
                entry = self.entry(view, identifier)
                self.assertEqual(entry["status"], "stale")
                self.assertFalse(entry["ai_controller_current"])
                self.assertNotIn(identifier, view["controller_ids"])
                self.assertIn(f"controller {identifier}: {problem}", warnings)

    def test_a_lapsed_heartbeat_is_stale_even_while_its_process_runs(self):
        self.join("claude-46212", identity=IDENTITY)
        view, warnings, capture = self.read(IDENTITY, stale_seconds=0.0)
        self.assertEqual(self.entry(view, "claude-46212")["status"], "stale")
        self.assertTrue(any(warning.startswith("controller claude-46212 is stale: its last heartbeat was ")
                            for warning in warnings))
        self.assert_no_live_work(view)
        capture.assert_not_called()

    def test_unavailable_process_evidence_never_proves_exit(self):
        for identifier, identity in (("claude-1", None), ("claude-2", IDENTITY)):
            with self.subTest(identity=identity):
                self.join(identifier, identity=identity)
                view, warnings, _capture = self.read(UNKNOWN)
                entry = self.entry(view, identifier)
                self.assertEqual(entry["status"], "running")
                self.assertFalse(entry["ai_controller_current"])
                self.assertIn(identifier, view["controller_ids"])
                self.assertTrue(any(warning.startswith(
                    f"controller {identifier}: active controller process check is unavailable: ")
                    for warning in warnings))

    def test_a_malformed_identity_is_never_probed_and_never_clears(self):
        identities = (
            "bad", {"state": "ok", "pid": -1}, {"state": "unavailable"},
            {"state": "ok", "pid": PID}, {**IDENTITY, "creation_time_100ns": "bad"}, {**IDENTITY, "image_path": None},
        )
        for index, identity in enumerate(identities):
            with self.subTest(identity=identity):
                identifier = f"claude-{index}"
                self.join(identifier, identity=identity)
                view, warnings, capture = self.read(IDENTITY)
                capture.assert_not_called()
                self.assertEqual(self.entry(view, identifier)["status"], "running")
                self.assertTrue(any(warning.startswith(f"controller {identifier}: active controller ")
                                    for warning in warnings))

    def test_only_a_rows_recorded_pid_is_queried(self):
        self.join("codex-1")
        _view, _warnings, capture = self.read(EXITED)
        capture.assert_called_once_with(PID, query_only=True)
        for pid in (None, 0, -1, "46212", True):
            with self.subTest(pid=pid), patch.object(process_identity, "capture_identity") as unused:
                self.assertEqual(files._controller_process_health({"pid": pid, "process_identity": None}), (True, None))
                unused.assert_not_called()

    def test_a_present_pid_without_birth_identity_is_not_treated_as_reused(self):
        self.join("claude-46212")
        view, warnings, _capture = self.read(IDENTITY)
        entry = self.entry(view, "claude-46212")
        self.assertEqual(entry["status"], "running")
        self.assertTrue(entry["ai_controller_current"])
        self.assertEqual(warnings, ())
        _view, lapsed, _capture = self.read(IDENTITY, stale_seconds=0.0)
        self.assertTrue(any("claude-46212 is stale" in warning for warning in lapsed))

    def test_ended_and_exited_controllers_clear_live_work_in_both_views(self):
        self.join("claude-exited")
        self.join("claude-done")
        controllers.end("claude-done", "complete", path=self.database)
        self.join("claude-failed")
        controllers.end("claude-failed", "run-failed", environment=True, path=self.database)
        view, _warnings, _capture = self.read(EXITED)
        group = GroupController((campaign_layout.WORK_ROOT / CAMPAIGN,), database=self.database)
        with patch.object(process_identity, "capture_identity", return_value=EXITED):
            grouped = group.snapshot()
        for shown in (view, grouped):
            with self.subTest(view="group" if shown is grouped else "campaign"):
                self.assert_no_live_work(shown)
                self.assertEqual(
                    {entry["controller_id"]: (entry["status"], entry["stop_reason"]) for entry in shown["controllers"]},
                    {"claude-exited": ("stale", None), "claude-done": ("ended", "complete"),
                     "claude-failed": ("ended", "run-failed")},
                )

    def test_a_live_controller_stays_visible_beside_ended_history(self):
        self.join("claude-stopped")
        controllers.end("claude-stopped", "stopped", path=self.database)
        self.join("fixture", workers=3)
        view, _warnings, _capture = self.read(IDENTITY)
        self.assertEqual(view["status"], "running")
        self.assertEqual(view["controller_ids"], ["fixture"])
        self.assertEqual(view["workers"], 3)
        self.assertEqual((view["spans_processed"], view["spans_total"]), (4, 28))
        self.assertEqual(self.entry(view, "claude-stopped")["status"], "ended")

    def test_non_windows_capture_keeps_freshness_evidence(self):
        self.join("claude-1")
        self.join("claude-2", identity=NOT_WINDOWS)
        view, warnings, capture = self.read(NOT_WINDOWS)
        capture.assert_called_once_with(PID, query_only=True)
        self.assertEqual(view["controller_ids"], ["claude-1", "claude-2"])
        self.assertEqual(warnings, ())
        _view, lapsed, _capture = self.read(NOT_WINDOWS, stale_seconds=0.0)
        self.assertEqual(len([warning for warning in lapsed if "is stale" in warning]), 2)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.process_identity",
        "kaizen_components.reprose_engine.database.status",
        "kaizen_components.reprose_engine.monitor.controller_files",
        "kaizen_components.reprose_engine.monitor.group_progress",
        "kaizen_components.reprose_engine.monitor.progress_summaries",
    ],
}
