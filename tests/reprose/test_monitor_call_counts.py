"""The monitor's runner call total is the campaign's recorded runner calls, whatever its controllers and claims show,
and a controller reads its calls in flight from its scheduler without holding its own lock."""

from pathlib import Path
import os
import tempfile
import threading
from typing import Any
import unittest
from unittest.mock import Mock, patch

from tests.reprose import test_controller_readiness as readiness
from tests.reprose import test_settings
from tests.reprose.test_monitor_settings import CAMPAIGN, ENGINE, snapshot
from kaizen_components.reprose_engine import settings
from kaizen_components.reprose_engine.database import campaigns as campaign_rows, controllers, records, status, tasks
from kaizen_components.reprose_engine.monitor import group_progress, progress_summaries
from kaizen_components.reprose_engine.monitor.campaign_controller import ReproseController
from kaizen_components.reprose_engine.monitor.monitor_projection import build_presentation

FIXTURE_CAMPAIGN = "202610140000_call_count_fixture_run"


class CallTotalTests(unittest.TestCase):
    def setUp(self):
        active = patch.object(settings, "load_settings", return_value=ENGINE)
        active.start()
        self.addCleanup(active.stop)
        work_root = test_settings.WORK_ROOT
        existed = work_root.exists()
        work_root.mkdir(parents=True, exist_ok=True)
        if not existed:
            self.addCleanup(work_root.rmdir)
        temporary = tempfile.TemporaryDirectory(prefix="calls-", dir=work_root)
        self.addCleanup(temporary.cleanup)
        self.database = Path(temporary.name) / "db" / "reprose.db"
        campaign_rows.register(FIXTURE_CAMPAIGN, "call_count_fixture", "fixture", None,
                               [(0, f"fixture/{name}.md", None) for name in ("a", "b")], path=self.database)

    def call(self, role, **options):
        records.add_call(None, FIXTURE_CAMPAIGN, role, outcome="completed", seconds=1.0, path=self.database,
                         **options)

    def status(self) -> dict:
        found = status.campaign_status(FIXTURE_CAMPAIGN, path=self.database)
        assert found is not None
        return found

    def present(self, current=None):
        current = current or self.status()
        view, _warnings = progress_summaries.controller_view(current, campaign="fixture")
        return view, build_presentation(snapshot(controller=view, usage=current["usage"]), {},
                                        root_text=str(CAMPAIGN))

    def test_the_runner_call_count_is_the_campaigns_recorded_runner_calls(self):
        for _ in range(3):
            self.call("runner")
        for _ in range(2):
            self.call("supervisor")
        view, presented = self.present()
        self.assertEqual((view["runner_calls"], presented.metrics[3]), (3, "3"))
        self.assertIn("Calls by role", presented.diagnostics)
        self.assertIn('"supervisor"', presented.diagnostics)

    def test_recorded_calls_count_whatever_controllers_and_claims_show(self):
        self.call("runner", controller_id="codex-1")
        self.call("runner", controller_id="codex-2")
        self.assertEqual(self.present()[0]["runner_calls"], 2)
        controllers.join("codex-1", FIXTURE_CAMPAIGN, harness="codex", pid=os.getpid(), workers=2,
                         path=self.database)
        tasks.claim(FIXTURE_CAMPAIGN, tasks.holder_for("codex-1", 0), lease_seconds=600, path=self.database)
        view, presented = self.present()
        self.assertEqual((view["runner_calls"], len(view["active_claims"]), presented.metrics[3]), (2, 1, "2"))
        controllers.end("codex-1", "stopped", path=self.database)
        view, presented = self.present()
        self.assertEqual((view["status"], view["runner_calls"], presented.metrics[3]), ("ended", 2, "2"))

    def test_no_runner_calls_show_zero_and_missing_totals_show_unavailable(self):
        self.call("supervisor")
        view, presented = self.present()
        self.assertEqual((view["runner_calls"], presented.metrics[3]), (0, "0"))
        for usage in (None, {}, {"runner": {"calls": True}}, {"runner": None}):
            with self.subTest(usage=usage):
                view, presented = self.present({**self.status(), "usage": usage})
                self.assertIsNone(view["runner_calls"])
                self.assertEqual(presented.metrics[3], "Unavailable")

    def test_a_group_counts_the_campaigns_recorded_runner_calls(self):
        fixture = readiness.fixture()
        self.addCleanup(fixture.doCleanups)
        for _ in range(4):
            records.add_call(None, fixture.campaign_id, "runner", outcome="completed", seconds=1.0,
                             path=fixture.database)
        observed = group_progress.GroupController((fixture.root,), database=fixture.database).snapshot()
        self.assertEqual(observed["runner_calls"], 4)


class ControllerCallActivityTests(unittest.TestCase):
    def controller(self, status_name="running") -> Any:
        controller = object.__new__(ReproseController)
        controller._lock = threading.RLock()
        controller._state = {"status": status_name, "current_rel": None}
        controller._update = Mock()
        controller._event = Mock()
        controller._scheduler = Mock()
        return controller

    def test_the_controller_reads_calls_in_flight_from_its_scheduler(self):
        controller = self.controller()
        controller._scheduler.call_activity.return_value = {"active_calls": 2, "active_workers": 3}
        controller.heartbeat()
        controller._update.assert_called_once_with(active_calls=2, active_workers=3)
        controller._scheduler.call_activity.side_effect = OSError("unavailable")
        self.assertEqual(controller._call_activity(), {"active_calls": None, "active_workers": None})
        controller._scheduler = None
        self.assertEqual(controller._call_activity(), {"active_calls": 0, "active_workers": 0})

    def test_a_heartbeat_refreshes_only_a_live_controller(self):
        controller = self.controller("completed")
        controller._scheduler.call_activity.return_value = {"active_calls": 1, "active_workers": 1}
        controller.heartbeat()
        controller._update.assert_not_called()

    def test_scheduler_reads_happen_outside_the_controller_lock(self):
        controller = self.controller()
        observed = []

        def claims():
            observed.append(("claims", controller._lock._is_owned()))
            return []

        def calls():
            observed.append(("calls", controller._lock._is_owned()))
            return {"active_calls": 1, "active_workers": 1}

        controller._scheduler.active_claims.side_effect = claims
        controller._scheduler.call_activity.side_effect = calls
        controller._on_scheduler_event({"type": "scheduler/progress"})
        controller.heartbeat()
        self.assertEqual(observed, [("claims", False), ("calls", False), ("calls", False)])
        self.assertEqual(controller._update.call_count, 2)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.database.records",
        "kaizen_components.reprose_engine.monitor.campaign_controller",
        "kaizen_components.reprose_engine.monitor.campaign_controller_events",
        "kaizen_components.reprose_engine.monitor.group_progress",
        "kaizen_components.reprose_engine.monitor.monitor_projection",
        "kaizen_components.reprose_engine.monitor.progress_summaries",
    ],
}
