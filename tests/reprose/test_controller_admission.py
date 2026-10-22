"""Controller admission, the worker budget, controller rows, effective settings and cleanup without external runners.

Each test owns a registered campaign whose folders and campaign database lie in its own fixture folder. A stand-in
scheduler takes the place of the runners: its run waits for a release or a drain and then returns its stop reason, so
a direct controller's row is joined, renewed and ended by the real controller code.
"""

from __future__ import annotations

import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from tests.reprose import campaign_fixture, test_settings
from tests.reprose.test_runtime_settings import RuntimeFixture
from kaizen_components.reprose_engine.conformance.provider import ModelCaller
from kaizen_components.reprose_engine.coordination import scheduler as scheduler_module
from kaizen_components.reprose_engine.database import connection, controllers as controller_rows
from kaizen_components.reprose_engine.monitor import campaign_controller as controllers
from kaizen_components.reprose_engine.monitor.controller_bounds import ControllerError, PYTHON


RUNNERS = test_settings.ROOT / "kaizen_components" / "reprose_engine" / "runners"


class StandInScheduler:
    """The scheduler a run makes, without runners: its run waits for a release or a drain and returns a terminal
    result naming its stop reason. It keeps the factory of model callers the run hands it."""

    def __init__(self, root, runner_command, *, controller_id, settings, on_event, on_result, runner_model,
                 runner_effort, database, caller_factory) -> None:
        self.controller_id = controller_id
        self.caller_factory = caller_factory
        self.workers = settings.workers
        self.released = threading.Event()
        self.drained = threading.Event()
        self.runs = 0
        self.cleanup_proven = True
        self.stop_reason = "complete"

    def run(self, *, should_stop=None, max_files=None) -> dict:
        self.runs += 1
        while not (self.released.wait(.01) or self.drained.is_set()):
            pass
        return {"schema_version": 1, "kind": "reprose-scheduler-run", "workers": self.workers, "claimed": 0,
                "completed": 0, "stop_reason": "stopped" if self.drained.is_set() else self.stop_reason,
                "results": [], "backoffs": 0, "restarts": 0, "stranded": []}

    def drain(self) -> None:
        self.drained.set()

    def stop(self) -> None:
        self.drained.set()

    def abort(self, grace: float = 5.0) -> None:
        self.drained.set()

    def active_claims(self) -> list:
        return []

    def call_activity(self) -> dict:
        return {"active_calls": 0, "active_workers": 0}

    def recent_results(self) -> list:
        return []


class ControllerAdmissionTests(RuntimeFixture):
    def setUp(self) -> None:
        super().setUp()
        work_root = test_settings.WORK_ROOT.resolve()
        work_root.relative_to((test_settings.ROOT / "work").resolve())
        existed = work_root.exists()
        work_root.mkdir(parents=True, exist_ok=True)
        if not existed:
            self.addCleanup(work_root.rmdir)
        temporary = tempfile.TemporaryDirectory(prefix="controller-", dir=work_root)
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name).resolve()
        source = base / "source"
        source.mkdir()
        for name in ("alpha", "beta"):
            (source / f"{name}.md").write_text(f"# {name}\n\nThe worker reads each item from the queue.\n",
                                               encoding="utf-8", newline="\n")
        pair, _ = campaign_fixture.initialize(self, base, source)
        self.root = pair.work_folder
        self.campaign_id = pair.campaign_id
        self.database = connection.database_path()
        self.database.relative_to(base)
        self.schedulers: list[StandInScheduler] = []

        def make_scheduler(*args, **kwargs):
            scheduler = StandInScheduler(*args, **kwargs)
            self.schedulers.append(scheduler)
            return scheduler

        self.patch(scheduler_module, "ReproseScheduler", side_effect=make_scheduler)
        self.patch(controllers.process_identity, "capture_identity", return_value={
            "state": "ok", "pid": os.getpid(), "creation_time_100ns": 1000, "image_path": str(PYTHON),
        })
        self.ai_provider = Mock(last_call_id="synthetic-controller-call", cleanup_proven=True,
                                active_calls=0, closed=False, unrecorded_call=None)
        self.ai_provider.decide.return_value = {"action": "continue", "reason": "synthetic admission"}
        self.ai_factory = self.patch(controllers.supervision, "make_provider_controller", return_value=self.ai_provider)

    def patch(self, target, name, *args, **kwargs):
        replacement = patch.object(target, name, *args, **kwargs)
        started = replacement.start()
        self.addCleanup(replacement.stop)
        return started

    def controller(self, **kwargs):
        kwargs.setdefault("runner_command", [str(PYTHON)])
        controller = controllers.ReproseController(self.root, **kwargs)
        self.addCleanup(controller.close)
        return controller

    def rows(self) -> list[dict]:
        return controller_rows.listing(path=self.database)

    def test_a_viewer_and_an_unvalidated_controller_write_no_row(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            viewer = controllers.ReproseController(self.root)
        self.addCleanup(viewer.close)
        self.assertEqual((viewer.controller_id, viewer.snapshot()["status"]), (None, "monitor-only"))
        controller = self.controller()
        assert controller.controller_id is not None
        self.assertRegex(controller.controller_id, rf"^direct-[0-9a-f]{{8}}-{os.getpid()}$")
        self.assertEqual(controller.snapshot()["status"], "unvalidated")
        self.assertEqual((self.rows(), self.schedulers), ([], []))

    def test_validation_admits_without_a_row_or_a_scheduler(self) -> None:
        controller = self.controller()
        controller.validate_runner()
        controller.validate_runner()
        self.assertEqual(controller.snapshot()["status"], "idle")
        self.assertEqual((self.rows(), self.schedulers), ([], []))

    def test_a_run_joins_its_row_under_the_budget_and_ends_it_with_the_run_end(self) -> None:
        controller = self.controller(workers=2)
        self.assertEqual(controller.start_one()["status"], "running")
        [scheduler] = self.schedulers
        self.assertEqual((scheduler.controller_id, scheduler.workers), (controller.controller_id, 2))
        [row] = self.rows()
        self.assertEqual((row["controller_id"], row["campaign_id"], row["workers"], row["state"], row["pid"]),
                         (controller.controller_id, self.campaign_id, 2, "running", os.getpid()))
        self.assertEqual((row["settings"]["workers"], row["settings"]["max_total_workers"]), (2, 36))
        self.assertEqual(row["process_identity"]["state"], "ok")
        scheduler.released.set()
        self.assertEqual(controller.wait(10)["status"], "completed")
        [row] = self.rows()
        self.assertEqual((row["state"], row["stop_reason"]), ("ended", "complete"))
        self.assertEqual(scheduler.runs, 1)

    def test_a_provider_run_hands_its_scheduler_a_model_caller_per_worker(self) -> None:
        custom = self.controller()
        custom.start_one()
        self.assertIsNone(self.schedulers[-1].caller_factory)
        self.schedulers[-1].released.set()
        self.assertEqual(custom.wait(10)["status"], "completed")
        controller = self.controller(runner_command=[str(PYTHON), "-B", str(RUNNERS / "codex_runner.py")],
                                     database=self.database)
        controller.start_one()
        scheduler = self.schedulers[-1]
        first, second = scheduler.caller_factory(), scheduler.caller_factory()
        self.assertIsInstance(first, ModelCaller)
        self.assertIsNot(first, second)
        self.assertEqual((first.provider, first.campaign_id, first.controller_id, first.campaign_root, first.database),
                         ("codex", self.campaign_id, controller.controller_id, self.root, self.database))
        scheduler.released.set()
        self.assertEqual(controller.wait(10)["status"], "completed")

    def test_each_scheduler_stop_reason_names_the_status_and_the_row_end(self) -> None:
        ends = {
            "complete": ("completed", "complete"), "set-aside": ("set-aside", "set-aside"),
            "limit": ("file-limit", "file-limit"), "stopped": ("stopped", "stopped"),
            "blocked": ("blocked", "blocked"), "unknown": ("recovery-required", "run-failed"),
        }
        for stop_reason, (status, row_end) in ends.items():
            with self.subTest(stop_reason=stop_reason):
                controller = self.controller()
                controller.start_one()
                scheduler = self.schedulers[-1]
                scheduler.stop_reason = stop_reason
                scheduler.released.set()
                self.assertEqual(controller.wait(10)["status"], status)
                [row] = [row for row in self.rows() if row["controller_id"] == controller.controller_id]
                self.assertEqual((row["state"], row["stop_reason"]), ("ended", row_end))

    def test_a_budget_refusal_joins_no_row_and_runs_nothing(self) -> None:
        controller_rows.join("codex-900", self.campaign_id, harness="codex", pid=900, workers=36,
                             max_total_workers=36, stale_seconds=600, path=self.database)
        controller = self.controller()
        with self.assertRaisesRegex(ControllerError, "0 of 36 free; holders: codex-900 x36"):
            controller.start_one()
        self.assertEqual([row["controller_id"] for row in self.rows()], ["codex-900"])
        self.assertEqual([scheduler.runs for scheduler in self.schedulers], [0])
        self.assertFalse(controller.snapshot()["launch_allowed"])

    def test_a_stop_request_on_the_row_drains_the_run_and_ends_it_stop_requested(self) -> None:
        controller = self.controller()
        controller._heartbeat_seconds = .05
        controller.start_one()
        [scheduler] = self.schedulers
        asked = controller_rows.request_stop(campaign_id=self.campaign_id, reason="shutdown", path=self.database)
        self.assertEqual(asked, [controller.controller_id])
        self.assertTrue(scheduler.drained.wait(10))
        controller.wait(10)
        [row] = self.rows()
        self.assertEqual((row["state"], row["stop_reason"]), ("ended", "stop-requested"))
        self.assertTrue(controller._stop_before_claim(None))

    def test_an_unproven_cleanup_keeps_the_row_until_a_close_proves_it(self) -> None:
        controller = self.controller()
        controller.start_one()
        [scheduler] = self.schedulers
        scheduler.cleanup_proven = False
        scheduler.released.set()
        self.assertEqual(controller.wait(10)["status"], "recovery-required")
        self.assertEqual([row["state"] for row in self.rows()], ["running"])
        with self.assertRaisesRegex(ControllerError, "scheduler cleanup remains unproven"):
            controller.close()
        self.assertEqual([row["state"] for row in self.rows()], ["running"])
        scheduler.cleanup_proven = True
        controller.close()
        [row] = self.rows()
        self.assertEqual((row["state"], row["stop_reason"]), ("ended", "complete"))

    def test_a_closed_controller_starts_nothing(self) -> None:
        controller = self.controller()
        controller.close()
        with self.assertRaisesRegex(ControllerError, "future launches are paused"):
            controller.start_one()
        self.assertEqual((self.rows(), self.schedulers), ([], []))

    def test_provider_cap_and_disabled_check_precede_any_row(self) -> None:
        command = [str(PYTHON), "-B", str(RUNNERS / "codex_runner.py")]
        controller = self.controller(runner_command=command, workers=2)
        self.values["codex"]["enabled"] = False
        with self.assertRaisesRegex(ValueError, "enabled"):
            controller.validate_runner()
        self.ai_provider.decide.assert_not_called()
        self.values["codex"]["enabled"] = True
        self.values["codex"]["max_workers_per_controller"] = 1
        with self.assertRaises(ValueError):
            controllers.ReproseController(self.root, runner_command=command, workers=2)
        self.assertEqual((self.rows(), self.schedulers), ([], []))

    def test_effective_settings_match_pinned_command_without_duplicate_growth(self) -> None:
        command = [str(PYTHON), "-B", str(RUNNERS / "codex_runner.py"), "--runner-model", "custom",
                   "--runner-effort=medium"]
        controller = self.controller(runner_command=command, workers=2)
        controller.validate_runner()
        assert controller.runner_command is not None
        first = list(controller.runner_command)
        controller.validate_runner()
        self.assertEqual(controller.runner_command, first)
        effective = controller.snapshot()["effective_settings"]
        self.assertEqual((effective["provider"], effective["runner_model"], effective["runner_effort"]),
                         ("codex", "custom", "medium"))
        self.assertEqual(effective["workers"], 2)
        self.assertEqual(effective["controller_model"], self.values["codex"]["controller_model"])
        self.assertEqual(effective["controller_effort"], self.values["codex"]["controller_effort"])
        self.assertEqual(effective["call_timeout_seconds"], 900)
        self.assertEqual(first.count("--runner-model"), 1)
        neutral = self.controller()
        neutral.validate_runner()
        self.assertIsNone(neutral.snapshot()["effective_settings"]["runner_model"])
        self.assertIsNone(neutral.snapshot()["effective_settings"]["controller_model"])

    def test_built_in_paths_receive_interpreter_and_storage_during_admission(self) -> None:
        for provider in ("codex", "claude"):
            with self.subTest(provider=provider):
                path = RUNNERS / f"{provider}_runner.py"
                controller = self.controller(runner_command=[str(path)], workers=1)
                controller.validate_runner()
                command = controller.runner_command
                assert command is not None
                assert controller.controller_id is not None
                self.assertEqual(command[:3], [str(PYTHON), "-B", str(path.resolve())])
                self.assertEqual(command[command.index("--campaign-root") + 1], str(self.root))
                self.assertEqual(
                    command[command.index("--scratch") + 1],
                    str(self.root / "process" / "scratch" / controller.controller_id),
                )
                controller.validate_runner()
                self.assertEqual(controller.runner_command, command)
                self.assertEqual(controller.snapshot()["effective_settings"]["provider"], provider)
                controller.close()

    def test_claim_display_bound_keeps_exact_omitted_and_total_spans(self) -> None:
        controller = self.controller()
        active = [{"rel": str(i), "spans_processed": 1, "spans_total": 2} for i in range(205)]
        controller._scheduler = Mock(cleanup_proven=True)
        controller._scheduler.active_claims.return_value = active
        controller._on_scheduler_event({"type": "scheduler/progress"})
        state = controller.snapshot()
        self.assertEqual(len(state["active_claims"]), 200)
        self.assertEqual(state["active_claims_omitted"], 5)
        self.assertEqual((state["spans_processed"], state["spans_total"]), (205, 410))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.database.controllers",
        "kaizen_components.reprose_engine.monitor.campaign_controller",
        "kaizen_components.reprose_engine.monitor.campaign_controller_actions",
        "kaizen_components.reprose_engine.monitor.campaign_controller_events",
        "kaizen_components.reprose_engine.monitor.controller_bounds",
        "kaizen_components.reprose_engine.monitor.controller_results",
        "kaizen_components.reprose_engine.monitor.controller_runs",
    ],
}


if __name__ == "__main__":
    unittest.main()
