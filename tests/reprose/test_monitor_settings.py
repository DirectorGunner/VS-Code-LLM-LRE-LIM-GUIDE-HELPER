"""Monitor options and history follow configuration, the settings display tells configured defaults from the settings
controllers recorded on their rows, the controller view reads liveness and claims from the campaign database under the
configured bounds, and the window's refresh, picker and label rules hold."""

from __future__ import annotations

from dataclasses import replace
import io
import os
from pathlib import Path
import sys
import tempfile
import threading
from types import SimpleNamespace
from typing import Any
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[2]
CAMPAIGN = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"])
sys.path.insert(0, str(ROOT))

from tests.reprose import test_controller_readiness as readiness
from tests.reprose import test_settings
from kaizen_components.reprose_engine import settings
from kaizen_components.reprose_engine.database import campaigns as campaign_rows, controllers, status, tasks
from kaizen_components.reprose_engine.monitor import group_progress
from kaizen_components.reprose_engine.monitor import monitor_actions
from kaizen_components.reprose_engine.monitor import monitor_observer
from kaizen_components.reprose_engine.monitor import monitor_painting
from kaizen_components.reprose_engine.monitor import monitor_commands
from kaizen_components.reprose_engine.monitor import monitor_projection as projection
from kaizen_components.reprose_engine.monitor import monitor_projection_rows as projection_rows
from kaizen_components.reprose_engine.monitor import monitor_view
from kaizen_components.reprose_engine.monitor import monitor_window
from kaizen_components.reprose_engine.monitor import monitor_widgets
from kaizen_components.reprose_engine.monitor import progress_reader, progress_summaries
from kaizen_components.reprose_engine.monitor.controller_bounds import ControllerError, MAX_AGGREGATE_CLAIMS
from kaizen_components.reprose_engine.monitor.progress_models import Snapshot


ENGINE = settings.EngineSettings(
    max_total_workers=19, call_timeout_seconds=123, task_timeout_seconds=456,
    max_repairs=2, provider_failure_limit=2, automatic_relaunch_limit=1, refresh_ms=2345, history_limit=41,
    heartbeat_seconds=5, stale_seconds=60,
    codex=settings.ProviderSettings(True, "test-codex", "high", "controller-codex", "high", 11),
    claude=settings.ProviderSettings(True, "test-claude", "medium", "controller-claude", "high", 7),
)
FIXTURE_CAMPAIGN = "202610140000_monitor_fixture_run"


def snapshot(**changes) -> Snapshot:
    value = Snapshot(
        campaign_id="campaign", total=1, completed=0, remaining=1, stage=None, shard=None,
        current_file=None, phase=None, spans_processed=0, spans_total=0, last_activity=None,
        counts={}, recent_completions=[], recent_events=[], controller={}, errors=[],
    )
    return replace(value, **changes)


def claim(index: int) -> dict:
    return {"worker_id": f"worker-{index}", "rel": f"test/file-{index}.md", "phase": "authoring",
            "spans_processed": 0, "spans_total": 2, "attempt_count": 1}


class MonitorSettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        active = patch.object(settings, "load_settings", return_value=ENGINE)
        active.start()
        self.addCleanup(active.stop)

    def options(self, *arguments):
        args = monitor_commands._build_parser().parse_args(arguments)
        monitor_commands._resolve_options(args)
        return args

    def test_default_options_follow_configuration(self) -> None:
        args = self.options()
        self.assertEqual(args.refresh_ms, 2345)
        self.assertEqual(args.recent_limit, 41)
        self.assertEqual(args.task_timeout, 456)
        self.assertEqual(args.workers, 11)

    def test_explicit_options_override_only_their_fields(self) -> None:
        args = self.options("--refresh-ms", "3456", "--recent-limit", "9", "--task-timeout", "678", "--workers", "4")
        self.assertEqual((args.refresh_ms, args.recent_limit, args.task_timeout, args.workers), (3456, 9, 678, 4))

    def test_known_runner_capacity_is_not_a_hardcoded_six(self) -> None:
        codex = ROOT / "kaizen_components/reprose_engine/runners/codex_runner.py"
        claude = ROOT / "kaizen_components/reprose_engine/runners/claude_runner.py"
        self.assertEqual(self.options("--runner", str(codex)).workers, 11)
        self.assertEqual(self.options("--runner", str(claude)).workers, 7)
        with self.assertRaises(settings.SettingsError):
            self.options("--runner", str(claude), "--workers", "8")

    def test_run_one_explicit_semantics_are_one_worker(self) -> None:
        self.assertEqual(self.options("--run-one").workers, 1)
        with patch.object(sys, "stderr", new_callable=io.StringIO) as output:
            self.assertEqual(monitor_commands.main(["--run-one", "--workers", "2"]), 2)
        self.assertIn("requires --workers 1", output.getvalue())

    def test_invalid_configuration_refuses_before_gui_or_provider(self) -> None:
        with patch.object(settings, "load_settings", side_effect=settings.SettingsError("reprose_engine", "declared")):
            with patch.object(monitor_commands, "_run_gui") as gui, \
                    patch.object(sys, "stderr", new_callable=io.StringIO):
                self.assertEqual(monitor_commands.main([]), 2)
                gui.assert_not_called()

    def test_monitor_only_entrypoint_passes_configured_refresh(self) -> None:
        with patch.object(monitor_commands.campaign_root, "declared_root", return_value=None):
            with patch.object(monitor_commands, "_run_gui", return_value=0) as gui:
                self.assertEqual(monitor_commands.main([]), 0)
        self.assertEqual(gui.call_args.args[2], ENGINE.refresh_ms)
        self.assertEqual(gui.call_args.kwargs["recent_limit"], ENGINE.history_limit)

    def test_gui_builders_forward_explicit_history_without_open_campaign(self) -> None:
        # The window builder is replaced, so the build never runs.
        factory: Any = lambda root: None
        with patch.object(monitor_window, "build_gui", return_value=(None, None)) as build:
            monitor_view._build_gui(None, None, 1000, factory, recent_limit=13)
        self.assertEqual(build.call_args.kwargs["recent_limit"], 13)
        queued = []
        # A stand-in for the monitor window, holding what opening a group reads.
        window: Any = SimpleNamespace(
            controller=None, _history_limit=13,
            _begin_command=lambda *args: queued.append(args),
            _prepare_candidate=lambda reader, controller, previous: reader,
        )
        monitor_actions.MonitorActions._open_group(window, (CAMPAIGN, CAMPAIGN / "second"))
        group = queued[0][2]()
        self.assertEqual((group.recent_limit, group.roots), (13, (CAMPAIGN.resolve(), (CAMPAIGN / "second").resolve())))

    def test_readers_take_configured_history_and_allow_explicit_override(self) -> None:
        self.assertEqual(progress_reader.ProgressReader(CAMPAIGN).recent_limit, ENGINE.history_limit)
        self.assertEqual(progress_reader.ProgressReader(CAMPAIGN, recent_limit=8).recent_limit, 8)
        self.assertEqual(group_progress.GroupReader((CAMPAIGN, CAMPAIGN / "second")).recent_limit,
                         ENGINE.history_limit)
        self.assertEqual(group_progress.GroupReader((CAMPAIGN,), recent_limit=8).recent_limit, 8)

    def test_settings_display_distinguishes_recorded_controller_settings_from_defaults(self) -> None:
        text = projection.settings_text(
            ENGINE, {"controllers": [{"controller_id": "codex-test", "shard": 0, "effective_settings": {
                "provider": "codex", "runner_model": "captured-model", "runner_effort": "low", "workers": 9,
                "controller_model": "external-controller", "controller_effort": "high",
            }}]}, {"refresh_ms": 1500},
        )
        self.assertIn("Configuration defaults captured at monitor startup", text)
        self.assertIn("Observed controller settings, as each controller's row records them", text)
        for value in ("codex-test", "captured-model", "external-controller", "test-codex", "1500"):
            self.assertIn(value, text)
        for field in ("runner_model", "runner_effort", "controller_model", "controller_effort"):
            self.assertIn(field, text)
        self.assertNotIn("failure_action", text)
        unobserved = projection.settings_text(ENGINE, {"controllers": []}, {"refresh_ms": 1500})
        self.assertIn(projection_rows.MONITOR_TEXT["unobserved"], unobserved)


class ControllerRowViewTests(unittest.TestCase):
    """The controller view reads each row's liveness against the configured staleness bound, and the claims live
    controllers hold within the aggregate claim bound."""

    def setUp(self) -> None:
        active = patch.object(settings, "load_settings", return_value=ENGINE)
        active.start()
        self.addCleanup(active.stop)
        work_root = test_settings.WORK_ROOT
        existed = work_root.exists()
        work_root.mkdir(parents=True, exist_ok=True)
        if not existed:
            self.addCleanup(work_root.rmdir)
        temporary = tempfile.TemporaryDirectory(prefix="monitor-", dir=work_root)
        self.addCleanup(temporary.cleanup)
        self.database = Path(temporary.name) / "db" / "reprose.db"

    def register(self, files: int) -> None:
        campaign_rows.register(FIXTURE_CAMPAIGN, "monitor_fixture", "fixture", None,
                               [(0, f"fixture/{index:03d}.md", None) for index in range(files)], path=self.database)

    def join(self, controller_id: str, workers: int) -> float:
        controllers.join(controller_id, FIXTURE_CAMPAIGN, harness="codex", pid=os.getpid(), workers=workers,
                         path=self.database)
        row = controllers.get(controller_id, path=self.database)
        assert row is not None
        return row["heartbeat_at"]

    def view(self):
        found = status.campaign_status(FIXTURE_CAMPAIGN, path=self.database)
        assert found is not None
        return progress_summaries.controller_view(found, campaign="fixture")

    def test_the_configured_staleness_bound_decides_a_live_controller(self) -> None:
        self.register(1)
        heartbeat = self.join("codex-1", 2)
        with patch.object(status, "now", return_value=heartbeat + 30):
            live, warnings = self.view()
            self.assertEqual((live["status"], live["controller_ids"], live["workers"], warnings),
                             ("running", ["codex-1"], 2, ()))
            with patch.object(settings, "load_settings", return_value=replace(ENGINE, stale_seconds=20)):
                stale, warnings = self.view()
        self.assertEqual((stale["status"], stale["controller_ids"], stale["workers"]), ("stale", [], 0))
        [warning] = warnings
        self.assertIn("controller codex-1 is stale", warning)

    def test_claims_past_the_aggregate_bound_show_with_their_exact_count(self) -> None:
        extra = 5
        self.register(MAX_AGGREGATE_CLAIMS + extra)
        self.join("codex-1", 4)
        for index in range(MAX_AGGREGATE_CLAIMS + extra):
            tasks.claim(FIXTURE_CAMPAIGN, tasks.holder_for("codex-1", index % 4), lease_seconds=600,
                        path=self.database)
        view, _warnings = self.view()
        self.assertEqual((len(view["active_claims"]), view["active_claims_omitted"]), (MAX_AGGREGATE_CLAIMS, extra))
        presented = projection.build_presentation(snapshot(controller=view), {}, root_text=str(CAMPAIGN))
        self.assertEqual((len(presented.claims), presented.active_claim_count, presented.claims_truncated),
                         (MAX_AGGREGATE_CLAIMS, MAX_AGGREGATE_CLAIMS + extra, extra))

    def test_ended_controllers_clear_from_active_metrics(self) -> None:
        self.register(1)
        self.join("codex-1", 3)
        controllers.end("codex-1", "stopped", path=self.database)
        view, _warnings = self.view()
        presented = projection.build_presentation(snapshot(controller=view), {}, root_text=str(CAMPAIGN))
        self.assertEqual((presented.status, presented.metrics[4]), ("ended", "0 / 0 (0 allocated)"))
        self.assertEqual(monitor_window.METRIC_TITLES[4], "Schedulers / workers")
        self.assertIn("ended schedulers remain in history",
                      projection_rows.MONITOR_TEXT["schedulers_workers_description"])


class GroupViewTests(unittest.TestCase):
    def test_a_group_reads_the_campaign_database_and_refuses_every_action(self) -> None:
        fixture = readiness.fixture()
        self.addCleanup(fixture.doCleanups)
        controllers.join("codex-1", fixture.campaign_id, harness="codex", pid=os.getpid(), workers=2,
                         path=fixture.database)
        claimed = tasks.claim(fixture.campaign_id, tasks.holder_for("codex-1", 0), lease_seconds=600,
                              path=fixture.database)
        assert claimed is not None
        group = group_progress.GroupController((fixture.root,), database=fixture.database)
        observed = group.snapshot()
        self.assertEqual([item["rel"] for item in observed["active_claims"]], [claimed.subject])
        self.assertEqual((observed["controller_ids"], observed["launch_allowed"], observed["runner_validated"],
                          observed["campaigns"], observed["controller_warnings"]),
                         (["codex-1"], False, False, 1, []))
        for action in (group.validate_runner, group.start_one, group.stop_current):
            with self.assertRaisesRegex(ControllerError, "watched, not driven"):
                action()
        read = group_progress.GroupReader((fixture.root,), database=fixture.database).read()
        self.assertEqual((read.errors, read.total, read.remaining, read.current_file), ([], 2, 2, claimed.subject))


class MonitorInteractionTests(unittest.TestCase):
    def test_slow_reader_survives_repeated_refresh_ticks(self):
        entered, release, completed = threading.Event(), threading.Event(), threading.Event()
        results = []

        class Reader:
            def read(self):
                entered.set()
                if not release.wait(3):
                    raise RuntimeError("test reader was not released")
                return snapshot()

        class Signal:
            def connect(self, *args):
                pass

            def emit(self, result):
                results.append(result)
                completed.set()

        # The observer's signals are replaced, so it needs no parent object.
        parent: Any = None
        with patch.object(monitor_observer, "_ObservationSignals", return_value=SimpleNamespace(completed=Signal())):
            observer = monitor_observer.MonitorObserver(lambda result: None, parent)
        # A stand-in for the monitor window, holding what a refresh reads and paints.
        window: Any = SimpleNamespace(
            _closing=False, reader=Reader(), controller=SimpleNamespace(snapshot=lambda: {}),
            _observer=observer, _paint_sample=Mock(), _paint_refresh_pending=Mock(),
        )
        try:
            monitor_painting.MonitorPainting.refresh(window)
            self.assertTrue(entered.wait(1))
            for _ in range(20):
                monitor_painting.MonitorPainting.refresh(window)
            self.assertEqual(observer.sequence, 1)
            release.set()
            self.assertTrue(completed.wait(1))
            monitor_painting.MonitorPainting._observation_finished(window, results[0])
            window._paint_sample.assert_called_once()
            window._paint_refresh_pending.assert_not_called()
        finally:
            release.set()
            self.assertTrue(observer.stop(2), "Owned slow-reader fixture thread survived")

    def test_observation_still_rejects_old_generation_reader_controller_and_sequence(self):
        reader, controller = object(), object()
        current = monitor_observer.ObservationResult(3, reader, controller, {}, snapshot(), sequence=5)
        # A stand-in for the monitor window, holding what a finished observation reads and paints.
        window: Any = SimpleNamespace(
            _closing=False, reader=reader, controller=controller,
            _observer=SimpleNamespace(generation=3, sequence=5),
            _paint_sample=Mock(), _paint_refresh_pending=Mock(),
        )
        for result in (replace(current, generation=2), replace(current, reader=object()),
                       replace(current, controller=object())):
            monitor_painting.MonitorPainting._observation_finished(window, result)
        window._paint_sample.assert_not_called()
        window._paint_refresh_pending.assert_not_called()
        monitor_painting.MonitorPainting._observation_finished(window, replace(current, sequence=4))
        window._paint_sample.assert_not_called()
        window._paint_refresh_pending.assert_called_once()
        window._closing = True
        monitor_painting.MonitorPainting._observation_finished(window, current)
        window._paint_sample.assert_not_called()

    def window(self, **changes) -> Any:
        """A monitor window whose controls are mocks the tests read."""

        class Painting:
            def refresh(self):
                self.observations += 1

        class Window(monitor_actions.MonitorActions, Painting):
            def _resume_deferred_command_cleanups(self):
                pass

        window = Window()
        window.__dict__.update(
            controller=SimpleNamespace(runner_command=None), _closing=False,
            _command_sequence=None, _deferred_command_cleanups=[],
            _command_worker=SimpleNamespace(busy=False), observations=0,
            found_campaigns=Mock(), open_button=Mock(),
        )
        window.__dict__.update(changes)
        return window

    def test_monitor_only_picker_restores_without_waiting_for_observation(self):
        window = self.window()
        window.refresh()
        window.found_campaigns.setEnabled.assert_called_once_with(True)
        window.open_button.setEnabled.assert_called_once_with(True)
        self.assertEqual(window.observations, 1)

    def test_picker_restoration_never_bypasses_command_cleanup_close_or_local_run(self):
        for state in (
            {"_command_sequence": 3}, {"_deferred_command_cleanups": [object()]},
            {"_closing": True}, {"_command_worker": SimpleNamespace(busy=True)},
            {"controller": SimpleNamespace(runner_command=("runner",))},
        ):
            with self.subTest(state=state):
                window = self.window(**state)
                window.refresh()
                window.found_campaigns.setEnabled.assert_not_called()
                window.open_button.setEnabled.assert_not_called()
        active = {"status": "running", "active_claims": [claim(0)]}
        self.assertFalse(projection_rows.control_availability(active, controllable=True, read_ok=True).switch_campaign)

    def test_a_controller_without_claims_does_not_show_a_historical_file_as_current(self):
        current = {"status": "running", "controller_ids": ["codex-1"], "workers": 1, "active_workers": 0,
                   "runner_calls": 0, "active_claims": [], "current_rel": None}
        view = projection.build_presentation(
            snapshot(controller=current, current_file="old/file.md"), {}, root_text=str(CAMPAIGN),
        )
        self.assertEqual(view.current_file, "-")
        self.assertEqual(monitor_window.METRIC_TITLES[3], "Runner calls")

    def test_badge_tooltip_retains_complete_stop_text(self):
        widget = Mock()
        text = "Last controller (owner-with-long-name): frontier-exhausted"
        monitor_widgets.set_label(widget, text)
        widget.setText.assert_called_once_with(text)
        widget.setToolTip.assert_called_once_with(text)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.database.status",
        "kaizen_components.reprose_engine.monitor.group_progress",
        "kaizen_components.reprose_engine.monitor.monitor_actions",
        "kaizen_components.reprose_engine.monitor.monitor_commands",
        "kaizen_components.reprose_engine.monitor.monitor_observer",
        "kaizen_components.reprose_engine.monitor.monitor_painting",
        "kaizen_components.reprose_engine.monitor.monitor_projection",
        "kaizen_components.reprose_engine.monitor.monitor_projection_rows",
        "kaizen_components.reprose_engine.monitor.monitor_view",
        "kaizen_components.reprose_engine.monitor.monitor_widgets",
        "kaizen_components.reprose_engine.monitor.monitor_window",
        "kaizen_components.reprose_engine.monitor.progress_models",
        "kaizen_components.reprose_engine.monitor.progress_reader",
        "kaizen_components.reprose_engine.monitor.progress_summaries",
        "kaizen_components.reprose_engine.settings",
    ],
}


if __name__ == "__main__":
    unittest.main(verbosity=2)
