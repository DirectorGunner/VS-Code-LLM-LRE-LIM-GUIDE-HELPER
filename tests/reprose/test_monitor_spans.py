"""Span progress comes only from the progress claimed tasks record, read through the controller view, and never shows
a page as accepted."""

import os
from typing import Any
import unittest
from unittest.mock import patch

# The real window runs on Qt's offscreen platform, so no window appears on the screen.
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from tests.reprose import test_controller_readiness as readiness
from tests.reprose.test_monitor_settings import CAMPAIGN, snapshot
from kaizen_components.reprose_engine.database import controllers, status, tasks
from kaizen_components.reprose_engine.monitor import group_progress, progress_reader
from kaizen_components.reprose_engine.monitor.monitor_projection import build_presentation
from kaizen_components.reprose_engine.monitor.monitor_spans import span_progress


def view(done: object = 37, **changes):
    """A live controller view holding one claim with recorded progress, as the monitor builds one from rows."""

    total = changes.pop("spans_total", 37)
    return {
        "status": "running", "controller_ids": ["codex-1"], "workers": 1, "active_workers": 1, "runner_calls": 0,
        "spans_processed": done, "spans_total": total, "current_rel": "fixture/page.md",
        "active_claims": [{"worker_id": "codex-1/0", "rel": "fixture/page.md", "phase": "task/progress",
                           "spans_processed": done, "spans_total": total}],
        **changes,
    }


def present(observed):
    return build_presentation(snapshot(controller=observed), {}, root_text=str(CAMPAIGN))


class SpanRowTests(unittest.TestCase):
    def setUp(self):
        self.fixture = readiness.fixture()
        self.addCleanup(self.fixture.doCleanups)
        self.database, self.campaign_id = self.fixture.database, self.fixture.campaign_id
        self.join("codex-1")
        self.task = self.claim("codex-1")

    def join(self, controller_id):
        controllers.join(controller_id, self.campaign_id, harness="codex", pid=os.getpid(), workers=2,
                         path=self.database)

    def claim(self, controller_id, worker=0) -> Any:
        claimed = tasks.claim(self.campaign_id, tasks.holder_for(controller_id, worker), lease_seconds=600,
                              path=self.database)
        assert claimed is not None
        return claimed

    def record(self, task, done, total=37):
        tasks.progress(task.task_id, task.holder, {"phase": "task/progress", "spans_processed": done,
                                                   "spans_total": total, "attempt_count": 1}, path=self.database)

    def present(self):
        read = progress_reader.ProgressReader(self.fixture.root, database=self.database).read()
        self.assertEqual(read.errors, [])
        return build_presentation(read, {}, root_text=str(self.fixture.root))

    def assert_unavailable(self, presented):
        self.assertFalse(presented.spans.known)
        self.assertIn("unavailable", presented.spans.text)

    def test_a_claimed_tasks_recorded_progress_is_the_current_work(self):
        self.assert_unavailable(self.present())
        for count in (0, 36, 37):
            self.record(self.task, count)
            presented = self.present()
            self.assertEqual((presented.spans.value, presented.spans.maximum), (count, 37))
            self.assertTrue(presented.spans.known)
            self.assertIn(f"Current work: {count} / 37 spans processed", presented.spans.text)
            self.assertIn("page acceptance pending", presented.spans.text)
            self.assertNotIn("page accepted", presented.spans.text)
            self.assertEqual(presented.metrics[4], "1 / 1 (2 allocated)")

    def test_finished_work_leaves_no_span_progress(self):
        self.record(self.task, 30)
        tasks.finish(self.task.task_id, self.task.holder, {}, path=self.database)
        self.assert_unavailable(self.present())

    def test_work_returned_to_ready_brings_no_progress_into_its_next_claim(self):
        self.record(self.task, 30)
        tasks.release(self.task.task_id, self.task.holder, environment=False, reason="stopped", path=self.database)
        released = self.claim("codex-1", 1)
        self.assertEqual(released.task_id, self.task.task_id)
        self.assert_unavailable(self.present())
        self.record(released, 31)
        with patch.object(tasks, "now", return_value=released.claimed_at + 601):
            lapsed = self.claim("codex-1", 0)
        self.assertEqual(lapsed.task_id, self.task.task_id)
        self.assert_unavailable(self.present())
        self.record(lapsed, 32)
        controllers.end("codex-1", "stopped", path=self.database)
        self.join("codex-2")
        after_end = self.claim("codex-2")
        self.assertEqual(after_end.task_id, self.task.task_id)
        self.assert_unavailable(self.present())

    def test_two_live_controllers_sum_their_recorded_spans(self):
        self.join("codex-2")
        other = self.claim("codex-2")
        self.record(self.task, 2, 5)
        self.record(other, 3, 7)
        presented = self.present()
        self.assertEqual((presented.spans.value, presented.spans.maximum), (5, 12))
        self.assertEqual(presented.metrics[4], "2 / 2 (4 allocated)")

    def test_a_stale_controllers_claims_show_no_span_progress(self):
        self.record(self.task, 30)
        row = controllers.get("codex-1", path=self.database)
        assert row is not None
        heartbeat = row["heartbeat_at"]
        with patch.object(status, "now", return_value=heartbeat + 86400):
            presented = self.present()
        self.assertEqual(presented.status, "stale")
        self.assert_unavailable(presented)
        self.assertEqual(presented.metrics[4], "0 / 0 (0 allocated)")

    def test_a_group_shows_its_live_span_progress(self):
        self.record(self.task, 30)
        observed = group_progress.GroupController((self.fixture.root,), database=self.database).snapshot()
        presented = build_presentation(snapshot(controller=observed), {}, root_text=str(self.fixture.root))
        self.assertEqual((presented.spans.value, presented.spans.maximum, presented.spans.known), (30, 37, True))


class SpanProgressTests(unittest.TestCase):
    def test_only_work_in_flight_has_span_progress_and_none_is_accepted(self):
        for status_name in ("running", "draining", "stopping"):
            with self.subTest(status=status_name):
                shown = span_progress(view(36, status=status_name))
                self.assertEqual((shown.value, shown.maximum, shown.known), (36, 37, True))
                self.assertNotIn("page accepted", shown.text)
        for status_name in ("stale", "ended", "stopped", "completed", None):
            with self.subTest(status=status_name):
                shown = span_progress(view(37, status=status_name))
                self.assertFalse(shown.known)
                self.assertIn("unavailable", shown.text)

    def test_empty_and_invalid_counts_never_draw_fictitious_progress(self):
        cases = ({}, {"status": "running", "spans_total": 0}, view(-1), view(38), view(True),
                 view("37"), view(spans_total=True), view(spans_total=-1),
                 view(spans_total=2**31), view(spans_total="37"))
        for observed in cases:
            with self.subTest(observed=observed):
                shown = span_progress(observed)
                self.assertFalse(shown.known)
                self.assertEqual(shown.value, 0)
                self.assertIn("unavailable", shown.text)


class SpanWidgetTests(unittest.TestCase):
    def test_real_qt_widgets_update_and_clear_on_campaign_switch(self):
        from PySide6.QtWidgets import QApplication
        from kaizen_components.reprose_engine.monitor.monitor_window import ProgressWindow
        from kaizen_components.reprose_engine.monitor.monitor_view import _shutdown_window

        app = QApplication.instance() or QApplication([])
        # The window opens no campaign here, so it never calls its build.
        build: Any = lambda root: None
        with patch.object(ProgressWindow, "_load_found_campaigns"), \
                patch.object(ProgressWindow, "_validate_runner"):
            window = ProgressWindow(None, None, 1000, build)
        try:
            window.refresh_timer.stop()
            window.show()
            for count in (0, 36, 37):
                window._paint_campaign(present(view(count)))
                app.processEvents()
                self.assertEqual(window.span_progress.value(), count)
                self.assertEqual(window.span_progress.maximum(), 37)
                self.assertFalse(window.span_progress.isHidden())
            for calls in (6, 2, 0):
                window._paint_campaign(present(view(workers=6, runner_calls=calls, active_workers=calls)))
                app.processEvents()
                self.assertEqual(window.metric_values[3].text(), str(calls))
                self.assertEqual(window.metric_values[4].text(), f"1 / {calls} (6 allocated)")
            window._paint_campaign(present({"status": "ended", "controller_ids": [], "workers": 0,
                                            "active_workers": 0, "active_claims": []}))
            app.processEvents()
            self.assertTrue(window.span_progress.isHidden())
            self.assertIn("unavailable", window.span_text.text())
            self.assertEqual(window.metric_values[4].text(), "0 / 0 (0 allocated)")
            window._paint_empty()
            app.processEvents()
            self.assertTrue(window.span_progress.isHidden())
            self.assertIn("unavailable", window.span_text.text())
        finally:
            self.assertTrue(window.close())
            _shutdown_window(window)
            app.processEvents()


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.database.tasks",
        "kaizen_components.reprose_engine.monitor.group_progress",
        "kaizen_components.reprose_engine.monitor.monitor_projection",
        "kaizen_components.reprose_engine.monitor.monitor_spans",
        "kaizen_components.reprose_engine.monitor.monitor_view",
        "kaizen_components.reprose_engine.monitor.monitor_window",
        "kaizen_components.reprose_engine.monitor.progress_reader",
        "kaizen_components.reprose_engine.monitor.progress_summaries",
    ],
}
