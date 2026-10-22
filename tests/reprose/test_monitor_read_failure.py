"""Failed campaign reads keep current controller evidence, keyed by controller ID, without reviving old counts."""

from datetime import datetime
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
from typing import Any
import unittest
from unittest.mock import Mock, patch

from kaizen_components.reprose_engine import settings
from kaizen_components.reprose_engine.database import campaigns, controllers, records, status, tasks
from kaizen_components.reprose_engine.monitor import monitor_observer
from kaizen_components.reprose_engine.monitor import monitor_painting
from kaizen_components.reprose_engine.monitor import monitor_projection
from kaizen_components.reprose_engine.monitor.progress_summaries import controller_view
from tests.reprose import test_settings
from tests.reprose.test_monitor_settings import ENGINE, snapshot

CAMPAIGN = "202610140000_read_failure_fixture_run"
FILES = ("core/page.md", "core/other.md", "core/third.md")


class Label:
    def __init__(self, value=""):
        self.value = value

    def setText(self, value):
        self.value = value

    def setToolTip(self, value):
        self.tooltip = value

    def show(self):
        pass

    def hide(self):
        pass


class MonitorReadFailureTests(unittest.TestCase):
    def setUp(self):
        def sync(widget, rows):
            widget.rows = tuple(rows)

        for active in (patch.object(monitor_painting, "sync_rows", side_effect=sync),
                       patch.object(settings, "load_settings", return_value=ENGINE)):
            active.start()
            self.addCleanup(active.stop)
        work_root = test_settings.WORK_ROOT
        existed = work_root.exists()
        work_root.mkdir(parents=True, exist_ok=True)
        if not existed:
            self.addCleanup(work_root.rmdir)
        temporary = tempfile.TemporaryDirectory(prefix="read-failure-", dir=work_root)
        self.addCleanup(temporary.cleanup)
        self.database = Path(temporary.name) / "db" / "reprose.db"
        campaigns.register(CAMPAIGN, "read_failure_fixture", "fixture", None,
                           [(0, rel, None) for rel in FILES], path=self.database)

    def view(self, *, stale_seconds=60.0):
        found = status.campaign_status(CAMPAIGN, stale_seconds=stale_seconds, path=self.database)
        assert found is not None
        return controller_view(found, campaign="campaign")[0]

    def work(self, controller_id, spans_processed=4, spans_total=71):
        """Join one controller whose one worker holds the next file with span progress and one runner call."""

        controllers.join(controller_id, CAMPAIGN, harness="codex", pid=os.getpid(), workers=1, path=self.database)
        holder = tasks.holder_for(controller_id, 1)
        task = tasks.claim(CAMPAIGN, holder, lease_seconds=60.0, path=self.database)
        assert task is not None
        tasks.progress(task.task_id, holder, {"phase": "authoring", "spans_processed": spans_processed,
                                              "spans_total": spans_total, "attempt_count": 1}, path=self.database)
        records.add_call(None, CAMPAIGN, "runner", outcome="completed", controller_id=controller_id,
                         task_id=task.task_id, seconds=1.0, path=self.database)
        return task

    def running_state(self):
        self.work("codex-pilot")
        return self.view()

    def window(self, previous=None) -> Any:
        view = monitor_projection.build_presentation(
            snapshot(total=16459, completed=12226, remaining=4233, controller=previous or self.view()),
            {}, root_text="campaign",
        )
        window = monitor_painting.MonitorPainting()
        window.__dict__.update(
            _closing=False, reader=Mock(), controller=Mock(),
            _observer=SimpleNamespace(generation=3, sequence=5),
            _last_presentation=view, _last_action_state=previous or {},
            _last_good_at=datetime(2026, 9, 24), _action_notice=None,
            metric_values=[Label(value) for value in view.metrics],
            claims=SimpleNamespace(rows=view.claims), progress_text=Label(view.progress_text),
            current_text=Label(view.current_file), phase_text=Label(view.phase_text),
            activity_text=Label(view.activity_text), campaign_pause_status=Label(),
            status_badge=Label(), data_badge=Label(), controller_badge=Label(), freshness_badge=Label(),
            _paint_status=Mock(), _paint_buttons=Mock(), _set_footer=Mock(), _paint_spans=Mock(),
            _paint_ai_controller=Mock(),
        )
        return window

    def observe_failure(self, window, state=None, *, controller_error=False):
        window.reader.read.side_effect = OSError("campaign read unavailable")
        if controller_error:
            window.controller.snapshot.side_effect = OSError("controller read unavailable")
        else:
            window.controller.snapshot.return_value = state
        observer = object.__new__(monitor_observer.MonitorObserver)
        observer._request_is_current = lambda request: True
        request = monitor_observer._Request(epoch=3, sequence=5, reader=window.reader,
                                            controller=window.controller, validate_runner=False)
        result = observer._observe(request)
        window._observation_finished(result)
        return result

    def test_reader_failure_paints_current_controller_over_previous_zero(self):
        window = self.window()
        before, stamp = window._last_presentation, window._last_good_at
        state = self.running_state()
        result = self.observe_failure(window, state)
        self.assertEqual(result.failed_stage, "reader")
        self.assertEqual([item.value for item in window.metric_values[2:5]], ["1", "1", "1 / 1 (1 allocated)"])
        self.assertEqual(window.claims.rows[0].cells[1], "core/page.md")
        self.assertEqual(window.current_text.value, "Current work: core/page.md")
        self.assertEqual(window._paint_spans.call_args.args[0].value, 4)
        self.assertEqual(window._paint_spans.call_args.args[0].maximum, 71)
        self.assertEqual([item.value for item in window.metric_values[:2]], ["12226 / 16459", "4233"])
        self.assertEqual(window.progress_text.value, "Last known: Recorded completions 12226 of 16459")
        self.assertEqual(window.status_badge.value, "Scheduler: running (local)")
        self.assertIs(window._last_presentation, before)
        self.assertEqual(window._last_good_at, stamp)
        self.assertEqual(window._last_action_state, state)

    def test_reader_failure_counts_live_controllers_by_id_and_leaves_ended_ones_out(self):
        window = self.window()
        self.work("codex-pilot")
        self.work("claude-pilot", spans_processed=2, spans_total=9)
        ended = self.work("codex-ended")
        controllers.end("codex-ended", "stopped", path=self.database)
        state = self.view()
        self.assertEqual(state["controller_ids"], ["claude-pilot", "codex-pilot"])
        self.observe_failure(window, state)
        self.assertEqual([item.value for item in window.metric_values[2:5]], ["2", "3", "2 / 2 (2 allocated)"])
        self.assertEqual({row.cells[1] for row in window.claims.rows}, {"core/page.md", "core/other.md"})
        self.assertNotIn(ended.subject, {row.cells[1] for row in window.claims.rows})
        self.assertEqual(window.current_text.value, "Current work: 2 files active; see Work tab")
        self.assertEqual(window._paint_spans.call_args.args[0].value, 6)
        self.assertEqual(window._paint_spans.call_args.args[0].maximum, 80)

    def test_controller_failure_removes_stale_activity_and_marks_unavailable(self):
        window = self.window(self.running_state())
        result = self.observe_failure(window, controller_error=True)
        self.assertEqual(result.failed_stage, "controller")
        self.assertEqual([item.value for item in window.metric_values[2:5]], ["Unavailable"] * 3)
        self.assertEqual(window.claims.rows, ())
        self.assertEqual(window.current_text.value, "Current work: Unavailable")
        self.assertEqual(window.status_badge.value, "Scheduler: unavailable")
        self.assertFalse(window._paint_spans.call_args.args[0].known)
        self.assertEqual(window.metric_values[0].value, "12226 / 16459")

    def test_empty_controller_result_never_borrows_previous_live_state(self):
        window = self.window(self.running_state())
        self.observe_failure(window, {})
        self.assertEqual(window.metric_values[4].value, "Unavailable")
        self.assertEqual(window.claims.rows, ())

    def test_a_campaign_without_controllers_counts_no_scheduler(self):
        idle = self.view()
        self.assertNotIn("status", idle)
        window = self.window(self.running_state())
        self.observe_failure(window, idle)
        self.assertEqual([item.value for item in window.metric_values[2:5]], ["0", "0", "0 / 0 (0 allocated)"])
        self.assertEqual(window.claims.rows, ())

    def test_a_stale_controllers_held_file_is_not_rendered_as_running_work(self):
        window = self.window(self.running_state())
        stale = self.view(stale_seconds=0.0)
        self.assertEqual(stale["status"], "stale")
        self.observe_failure(window, stale)
        self.assertEqual([item.value for item in window.metric_values[2:5]], ["0", "1", "0 / 0 (0 allocated)"])
        self.assertEqual(window.claims.rows, ())
        self.assertEqual(window.current_text.value, "Current work: -")
        self.assertEqual(window.status_badge.value, "Scheduler: stale (local)")
        self.assertFalse(window._paint_spans.call_args.args[0].known)

    def test_stale_observer_delivery_does_not_replace_current_activity(self):
        window = self.window(self.running_state())
        before = tuple(item.value for item in window.metric_values)
        current = monitor_observer.ObservationResult(
            2, window.reader, window.controller, {}, error=OSError("old error"),
            failed_stage="controller", sequence=5,
        )
        window._observation_finished(current)
        self.assertEqual(tuple(item.value for item in window.metric_values), before)

    def test_normal_and_failed_campaign_reads_share_controller_formatting(self):
        state = self.running_state()
        state["active_claims_omitted"] = 3
        normal = monitor_projection.build_presentation(snapshot(controller=state), {}, root_text="campaign")
        window = self.window()
        self.observe_failure(window, state)
        self.assertEqual(tuple(item.value for item in window.metric_values[2:5]), normal.metrics[2:5])
        self.assertEqual(window.claims.rows, normal.claims)
        self.assertEqual(window.current_text.value, "Current work: " + normal.current_file)

    def test_repeated_failures_do_not_duplicate_last_known_prefix(self):
        window = self.window()
        state = self.running_state()
        self.observe_failure(window, state)
        self.observe_failure(window, state)
        self.assertEqual(window.progress_text.value.count("Last known:"), 1)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.monitor.monitor_observer",
        "kaizen_components.reprose_engine.monitor.monitor_painting",
        "kaizen_components.reprose_engine.monitor.monitor_projection",
        "kaizen_components.reprose_engine.monitor.progress_summaries",
    ],
}
