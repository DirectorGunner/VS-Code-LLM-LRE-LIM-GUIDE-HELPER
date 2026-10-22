"""Truthful model readiness, keyed by controller ID, stays separate from scheduler occupancy and ended controllers."""

import os
from pathlib import Path
import tempfile
from typing import Any
import unittest
from unittest.mock import patch

# The real window runs on Qt's offscreen platform, so no window appears on the screen.
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from kaizen_components.reprose_engine import settings
from kaizen_components.reprose_engine.database import campaigns as campaign_rows, controllers, status
from kaizen_components.reprose_engine.monitor import monitor_projection as projection, progress_summaries
from tests.reprose import test_settings
from tests.reprose.test_monitor_settings import ENGINE


def controller(controller_id="codex-pilot", provider="codex", status_name="standby", *, current: bool | None = True,
               **changes):
    value = {
        "controller_id": controller_id, "status": "running", "ai_controller_current": current,
        "ai_controller": {
            "provider": provider, "model": "controller-" + provider, "effort": "high",
            "status": status_name, "settings_applied": True, "active_calls": int(status_name == "working"),
            "last_action": "continue", "reason": "Controller is ready", "decision_count": 1,
        },
    }
    value.update(changes)
    return value


def observed(*rows):
    return {"controller_ids": [row["controller_id"] for row in rows], "controllers": list(rows)}


class AIControllerViewTests(unittest.TestCase):
    def view(self, value, **options):
        return projection.ai_controller_view(value, ENGINE, **options)

    def test_monitor_only_view_reports_configuration_without_inventing_readiness(self):
        view = self.view({"status": "monitor-only", "controller_ids": [], "controllers": []})
        self.assertIn("AI controllers: unavailable", view.text)
        self.assertIn("Configured: codex controller-codex (high)", view.text)
        self.assertIn("claude controller-claude (high)", view.text)
        self.assertNotIn("standby", view.text)
        self.assertNotIn("working", view.text)

    def test_codex_and_claude_have_independent_current_readiness(self):
        first = controller()
        peer = controller("claude-pilot", "claude", "working")
        view = self.view(observed(first, peer))
        self.assertIn("codex controller-codex (high) [codex-pilot]: standby", view.text)
        self.assertIn("claude controller-claude (high) [claude-pilot]: working", view.text)
        self.assertEqual(view.kind, "accent")

    def test_a_supervisor_without_a_decision_shows_starting_until_its_first_one(self):
        for status_name in ("uninitialized", "working"):
            with self.subTest(status=status_name):
                row = controller(status_name=status_name)
                row["ai_controller"].update(decision_count=0, settings_applied=False)
                view = self.view(observed(row))
                self.assertIn("[codex-pilot]: starting", view.text)
                self.assertNotIn(": standby", view.text)
                self.assertEqual(view.kind, "accent")
        failed = controller(status_name="error")
        failed["ai_controller"].update(decision_count=0, settings_applied=False)
        self.assertIn("[codex-pilot]: unavailable", self.view(observed(failed)).text)

    def test_process_freshness_marker_is_required_for_working_or_standby(self):
        for status_name in ("working", "standby"):
            for marker in (False, None):
                with self.subTest(status=status_name, marker=marker):
                    row = controller(status_name=status_name, current=marker)
                    view = self.view(observed(row))
                    self.assertIn("[codex-pilot]: unavailable", view.text)
                    self.assertIn("heartbeat", view.detail)

    def test_read_failure_does_not_trust_even_previously_verified_rows(self):
        view = self.view(observed(controller()), current=False)
        self.assertIn("[codex-pilot]: unavailable", view.text)
        self.assertNotIn(": standby", view.text)

    def test_configuration_only_or_pause_decision_is_not_standby(self):
        for changes in ({"settings_applied": False}, {"last_action": "pause"}, {"status": "error"}, {"closed": True}):
            with self.subTest(changes=changes):
                row = controller()
                row["ai_controller"].update(changes)
                self.assertIn("[codex-pilot]: unavailable", self.view(observed(row)).text)

    def test_a_row_whose_controller_is_not_live_is_ignored(self):
        old = controller("old-controller", "claude", "working")
        state = observed(controller())
        state["controllers"].append(old)
        view = self.view(state)
        self.assertNotIn("old-controller", view.text)
        self.assertNotIn("claude", view.text)

    def test_missing_bounded_entry_is_explicitly_unavailable(self):
        state = observed(controller())
        state["controller_ids"].append("omitted-peer")
        self.assertIn("[omitted-peer]: unavailable", self.view(state).text)

    def test_many_controller_entries_and_untrusted_strings_are_bounded(self):
        rows = [controller("controller-" + str(index)) for index in range(40)]
        view = self.view(observed(*rows))
        self.assertIn("+36 more", view.text)
        self.assertIn("+8 more", view.detail)
        rows[0]["ai_controller"]["model"] = "\u202e" + "x" * 10000
        rows[0]["ai_controller"]["reason"] = "reason" * 10000
        bounded = self.view(observed(*rows))
        self.assertLessEqual(len(bounded.text), 2048)
        self.assertLessEqual(len(bounded.detail), 16384)
        self.assertNotIn("\u202e", bounded.text)

    def test_invalid_nested_schema_cannot_claim_readiness_or_break_rendering(self):
        for ai in ([], {"provider": [], "status": []}, {"provider": "codex", "status": "working"}):
            with self.subTest(ai=ai):
                row = controller(ai_controller=ai)
                self.assertIn("[codex-pilot]: unavailable", self.view(observed(row)).text)


class AIControllerRowTests(unittest.TestCase):
    def test_controller_rows_show_their_supervisor_by_controller_id_and_ended_ones_leave(self):
        active = patch.object(settings, "load_settings", return_value=ENGINE)
        active.start()
        self.addCleanup(active.stop)
        work_root = test_settings.WORK_ROOT
        existed = work_root.exists()
        work_root.mkdir(parents=True, exist_ok=True)
        if not existed:
            self.addCleanup(work_root.rmdir)
        temporary = tempfile.TemporaryDirectory(prefix="ai-view-", dir=work_root)
        self.addCleanup(temporary.cleanup)
        database = Path(temporary.name) / "db" / "reprose.db"
        campaign = "202610140000_ai_view_fixture_run"
        campaign_rows.register(campaign, "ai_view_fixture", "fixture", None, [(0, "fixture/a.md", None)],
                               path=database)
        for controller_id, provider, status_name in (("codex-1", "codex", "standby"),
                                                    ("claude-2", "claude", "working"),
                                                    ("codex-3", "codex", "standby")):
            controllers.join(controller_id, campaign, harness=provider, pid=os.getpid(), workers=1,
                             supervisor=controller(controller_id, provider, status_name)["ai_controller"],
                             path=database)
        controllers.end("codex-3", "stopped", path=database)
        found = status.campaign_status(campaign, path=database)
        assert found is not None
        view, _warnings = progress_summaries.controller_view(found, campaign="fixture")
        shown = projection.ai_controller_view(view, ENGINE)
        self.assertIn("codex controller-codex (high) [codex-1]: standby", shown.text)
        self.assertIn("claude controller-claude (high) [claude-2]: working", shown.text)
        self.assertNotIn("codex-3", shown.text)


class AIControllerWidgetTests(unittest.TestCase):
    def test_real_badge_changes_between_ready_failed_and_empty_observations(self):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication
        from kaizen_components.reprose_engine.monitor.monitor_window import ProgressWindow
        from kaizen_components.reprose_engine.monitor.monitor_view import _shutdown_window

        app = QApplication.instance() or QApplication([])
        # The window opens no campaign here, so it never calls its build.
        build: Any = lambda root: None
        with patch.object(ProgressWindow, "_load_found_campaigns"), patch.object(ProgressWindow, "_validate_runner"):
            window = ProgressWindow(None, None, 1000, build)
        try:
            window.refresh_timer.stop()
            window._engine_settings = ENGINE
            window.show()
            state = observed(controller(), controller("claude-pilot", "claude", "working"))
            window._paint_ai_controller(state)
            app.processEvents()
            self.assertIn("standby", window.ai_controller_badge.text())
            self.assertIn("working", window.ai_controller_badge.text())
            self.assertEqual(window.ai_controller_badge.textFormat(), Qt.TextFormat.PlainText)
            self.assertIn("Scheduler:", window.status_badge.text())
            window._paint_refresh_pending()
            self.assertIn("AI controllers: unavailable", window.ai_controller_badge.text())
            self.assertNotIn(": standby", window.ai_controller_badge.text())
            window._paint_ai_controller(state, current=False)
            self.assertNotIn(": standby", window.ai_controller_badge.text())
            self.assertIn(": unavailable", window.ai_controller_badge.text())
            window._paint_empty()
            self.assertIn("Configured:", window.ai_controller_badge.text())
            self.assertNotIn("codex-pilot", window.ai_controller_badge.text())
        finally:
            self.assertTrue(window.close())
            _shutdown_window(window)
            app.processEvents()


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.monitor.monitor_projection",
        "kaizen_components.reprose_engine.monitor.monitor_projection_rows",
        "kaizen_components.reprose_engine.monitor.monitor_view",
        "kaizen_components.reprose_engine.monitor.monitor_window",
        "kaizen_components.reprose_engine.monitor.progress_summaries",
    ],
}
