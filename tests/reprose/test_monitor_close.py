"""User close must dismiss Qt immediately and bound the standalone process lifetime."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components import process_identity
from kaizen_components.reprose_engine.monitor import monitor_exit, monitor_view
from kaizen_components.reprose_engine.monitor.monitor_actions import MonitorActions
from kaizen_components.reprose_engine.monitor.monitor_shutdown import MonitorShutdown
from kaizen_components.reprose_engine.monitor.controller_bounds import PYTHON

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = Path(__file__).with_name("monitor_close_fixture.py")


class CloseEventTests(unittest.TestCase):
    def test_close_accepts_without_waiting_for_busy_workers_or_commands(self):
        window = SimpleNamespace(_close_errors=[], hide=Mock(), _exit_guard=Mock(),
                                 refresh_timer=Mock(), _command_sequence=19,
                                 _observer=Mock(), _action_worker=Mock(), _command_worker=Mock(),
                                 _deferred_command_cleanups=[Mock()])
        for _ in range(2):
            event = Mock()
            MonitorShutdown.closeEvent(window, event)
            event.accept.assert_called_once()
            event.ignore.assert_not_called()
        self.assertTrue(window._closing)
        for worker in (window._observer, window._action_worker, window._command_worker):
            worker.stop.assert_not_called()
            worker.resume.assert_not_called()
        window.refresh_timer.start.assert_not_called()

    def test_presentation_exception_cannot_veto_close(self):
        window = SimpleNamespace(_close_errors=[], hide=Mock(side_effect=RuntimeError("hide")),
                                 _exit_guard=Mock(), refresh_timer=Mock())
        window.refresh_timer.stop.side_effect = RuntimeError("timer")
        event = Mock()
        MonitorShutdown.closeEvent(window, event)
        event.accept.assert_called_once()
        event.ignore.assert_not_called()
        self.assertEqual(len(window._close_errors), 2)
        window._exit_guard.arm.assert_called_once()

    def test_late_refresh_and_discovery_cannot_restart_workers(self):
        window = SimpleNamespace(_closing=True)
        MonitorActions.refresh(window)
        MonitorActions._load_found_campaigns(window)

    def test_late_command_transfers_cleanup_without_resuming_admission(self):
        window = SimpleNamespace(_closing=True, _reconcile_completed_command=Mock())
        result = object()
        MonitorActions._command_finished(window, result)
        window._reconcile_completed_command.assert_called_once_with(result)

    def test_exit_guard_disarms_after_proven_cleanup(self):
        guard = monitor_exit.MonitorExitGuard()
        with patch.object(monitor_exit.os, "_exit") as terminate:
            guard.arm()
            first = guard._worker
            guard.arm()
            self.assertIs(guard._worker, first)
            guard.complete()
            self.assertFalse(first.is_alive())
            terminate.assert_not_called()

    def test_event_loop_exception_still_arms_and_finishes_cleanup(self):
        guard = Mock()
        window = SimpleNamespace(show=Mock())
        application = SimpleNamespace(exec=Mock(side_effect=RuntimeError("Qt failed")))
        with patch.object(monitor_view, "_build_gui", return_value=(application, window)), \
                patch.object(monitor_view, "MonitorExitGuard", return_value=guard), \
                patch.object(monitor_view, "_shutdown_window") as cleanup:
            with self.assertRaisesRegex(RuntimeError, "Qt failed"):
                monitor_view._run_gui(None, None, 1000, Mock())
        guard.arm.assert_called_once()
        guard.complete.assert_called_once()
        cleanup.assert_called_once_with(window)


class NativeCloseTests(unittest.TestCase):
    def run_fixture(self, mode, expected):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            environment = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONDONTWRITEBYTECODE="1")
            result = subprocess.run(
                [str(PYTHON), "-B", str(FIXTURE), mode, str(work)], cwd=ROOT,
                env=environment, capture_output=True, text=True, timeout=12,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            self.assertEqual(result.returncode, expected, result.stderr)
            if mode != "application-quit":
                closed = json.loads((work / "close.json").read_text(encoding="utf-8"))
                self.assertTrue(closed["accepted"])
                self.assertFalse(closed["visible"])
                self.assertTrue(closed["closing"])
                self.assertLess(closed["close_seconds"], 0.5)
            for name in ("child", "grandchild"):
                path = work / (name + ".json")
                if not path.exists():
                    continue
                identity = json.loads(path.read_text(encoding="utf-8"))
                deadline = time.monotonic() + 3
                while True:
                    observed = process_identity.capture_identity(identity["pid"], query_only=True)
                    if observed.get("reason") == process_identity.REASON_EXITED:
                        break
                    if time.monotonic() >= deadline:
                        self.fail(f"managed {name} remained after GUI exit: {observed}")
                    time.sleep(0.02)

    def test_normal_close(self):
        self.run_fixture("idle", 0)

    def test_slow_observer_and_discovery_do_not_refuse_close(self):
        self.run_fixture("slow", 0)

    def test_blocked_observation_cannot_keep_process_alive(self):
        self.run_fixture("blocked-reader", 3)

    def test_blocked_discovery_cannot_keep_process_alive(self):
        self.run_fixture("blocked-discovery", 3)

    def test_blocked_command_cannot_keep_process_alive(self):
        self.run_fixture("blocked-command", 3)

    def test_blocked_cleanup_cannot_keep_process_alive(self):
        self.run_fixture("blocked-cleanup", 3)

    def test_cleanup_error_does_not_reopen_window(self):
        self.run_fixture("cleanup-error", 3)

    def test_retained_cleanup_does_not_veto_close(self):
        self.run_fixture("deferred-cleanup", 0)

    def test_application_quit_still_cleans_workers(self):
        self.run_fixture("application-quit", 0)

    @unittest.skipUnless(os.name == "nt", "Windows managed job containment")
    def test_forced_gui_exit_closes_managed_child_and_grandchild(self):
        self.run_fixture("owned-child", 3)

KAIZEN_TEST_DECLARATIONS = {'lane': 'core', 'effect': 'subprocess', 'subjects': ['kaizen_components.reprose_engine.monitor.monitor_shutdown', 'kaizen_components.reprose_engine.monitor.monitor_view', 'kaizen_components.reprose_engine.monitor.monitor_window']}
