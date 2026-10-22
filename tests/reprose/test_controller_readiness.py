"""Prove the supervisor admits a controller before any worker starts, reviews file results in batches on its own
thread without holding workers back, and shows as current on a controller row only while its process is proven."""

import os
import threading
import time
from typing import Any
import unittest
from unittest.mock import Mock, patch

from tests.reprose import test_controller_admission as admission
from kaizen_components import process_identity
from kaizen_components.reprose_engine.database import controllers as controller_rows, status, tasks
from kaizen_components.reprose_engine.monitor import campaign_controller as controllers
from kaizen_components.reprose_engine.monitor.controller_bounds import ControllerError, PYTHON
from kaizen_components.reprose_engine.monitor.controller_supervision import ControllerSupervisionError
from kaizen_components.reprose_engine.monitor.progress_summaries import controller_view


def fixture():
    """A registered campaign with its own database, a stand-in scheduler and a stand-in supervisor provider."""

    case = admission.ControllerAdmissionTests("test_a_closed_controller_starts_nothing")
    case.setUp()
    return case


class ControllerReadinessTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixture()
        self.addCleanup(self.fixture.doCleanups)
        self.calls = []
        self.decision = {"action": "continue", "reason": "deterministic facts permit work"}
        self.before_decision = None
        self.fixture.ai_provider.decide.side_effect = self.decide

    def controller(self, provider="codex", **kwargs):
        controller = controllers.ReproseController(
            self.fixture.root,
            runner_command=[str(PYTHON), "-B", str(admission.RUNNERS / f"{provider}_runner.py")],
            workers=1, **kwargs,
        )
        self.fixture.addCleanup(controller.close)
        return controller

    def decide(self, stage, facts):
        self.calls.append((stage, facts))
        service = self.fixture.ai_provider
        callback = self.fixture.ai_factory.call_args.kwargs["on_lifecycle"]
        service.last_call_id = f"controller-call-{len(self.calls)}"
        service.active_calls = 1
        callback("working")
        if self.before_decision is not None:
            self.before_decision(stage, facts)
        service.active_calls = 0
        callback("standby")
        return dict(self.decision)

    def reviews(self):
        return [facts for stage, facts in self.calls if stage == "review"]

    def until(self, check, timeout=10.0):
        deadline = time.monotonic() + timeout
        while not check():
            if time.monotonic() > deadline:
                self.fail("the supervisor did not reach the expected state")
            time.sleep(.01)

    def assert_nothing_started(self):
        self.assertEqual((self.fixture.schedulers, self.fixture.rows()), ([], []))

    def test_admission_comes_before_the_scheduler_and_uses_the_controller_settings(self):
        for provider in ("codex", "claude"):
            with self.subTest(provider=provider):
                controller = self.controller(provider, campaign_facts={"completed": 3, "total": 7})
                self.assertFalse(controller.snapshot()["effective_settings"]["controller_settings_applied"])
                during, at_start = [], []

                lock: Any = controller._lock

                def observe(stage, facts):
                    state = controller.snapshot()
                    during.append((lock._is_owned(), state["status"], state["ai_controller"]["status"],
                                   state["ai_controller"]["active_calls"],
                                   state["effective_settings"]["controller_settings_applied"]))

                def scheduler(*args):
                    state = controller.snapshot()
                    at_start.append((state["status"], state["ai_controller"]["status"],
                                     state["effective_settings"]["controller_settings_applied"]))
                    return state

                self.before_decision = observe
                with patch.object(controller, "_start_scheduler_run", side_effect=scheduler) as start:
                    controller.start_one()
                start.assert_called_once()
                self.assertEqual(during, [(False, "starting", "working", 1, False)])
                self.assertEqual(at_start, [("idle", "standby", True)])
                options = self.fixture.ai_factory.call_args.kwargs
                self.assertEqual((options["campaign_id"], options["controller_id"], options["database"]),
                                 (self.fixture.campaign_id, controller.controller_id, None))
                selected = options["settings"].provider(provider)
                self.assertEqual(controller.snapshot()["ai_controller"]["model"], selected.controller_model)
                self.assertNotEqual(selected.controller_model, selected.runner_model)
                stage, facts = self.calls[-1]
                self.assertEqual(stage, "admission")
                self.assertTrue(facts["deterministic_admission_valid"])
                self.assertEqual((facts["campaign_id"], facts["controller_id"]),
                                 (self.fixture.campaign_id, controller.controller_id))
                self.assertEqual(facts["authoring_mode"], "file")
                self.assertNotIn("results", facts)
                snapshot = facts["admission_progress_snapshot"]
                self.assertEqual((snapshot["completed"], snapshot["total"], snapshot["scope"]), (3, 7, "admission"))
                self.assertTrue(snapshot["captured_at"])
                controller.close()

    def test_repeated_validation_does_not_repeat_admission(self):
        controller = self.controller()
        controller.validate_runner()
        controller.validate_runner()
        self.assertEqual([stage for stage, _ in self.calls], ["admission"])
        self.assertEqual(controller.snapshot()["ai_controller"]["decision_count"], 1)
        self.assert_nothing_started()

    def test_a_failed_admission_starts_no_scheduler_and_joins_no_row(self):
        controller = self.controller()
        self.fixture.ai_provider.decide.side_effect = RuntimeError("provider unavailable")
        with self.assertRaises(ControllerSupervisionError) as caught:
            controller.start_one()
        self.assertEqual(caught.exception.stop_reason, "controller-unavailable")
        self.assert_nothing_started()
        state = controller.snapshot()
        self.assertFalse(state["launch_allowed"])
        supervisor = state["ai_controller"]
        self.assertFalse(supervisor["settings_applied"])
        self.assertEqual((supervisor["status"], supervisor["stop_reason"]), ("error", "controller-unavailable"))
        self.assertTrue(supervisor["closed"])
        with self.assertRaisesRegex(ControllerError, "future launches are paused"):
            controller.start_one()

    def test_an_admission_pause_is_an_applied_decision_and_starts_no_worker(self):
        controller = self.controller()
        self.decision = {"action": "pause", "reason": "unresolved evidence"}
        with self.assertRaises(ControllerSupervisionError) as caught:
            controller.start_one()
        self.assertEqual(caught.exception.stop_reason, "controller-paused")
        self.assert_nothing_started()
        supervisor = controller.snapshot()["ai_controller"]
        self.assertTrue(supervisor["settings_applied"])
        self.assertEqual((supervisor["status"], supervisor["last_action"], supervisor["decision_count"]),
                         ("paused", "pause", 1))

    def test_a_stop_during_admission_wins_over_its_continue(self):
        controller = self.controller()
        self.before_decision = lambda stage, facts: controller.stop_current()
        with self.assertRaises(ControllerSupervisionError) as caught:
            controller.start_one()
        self.assertEqual(caught.exception.stop_reason, "controller-stopped")
        self.assert_nothing_started()
        self.assertFalse(controller.snapshot()["launch_allowed"])

    def test_a_stop_while_admission_is_blocked_prevents_every_worker_start(self):
        controller = self.controller()
        entered, release = threading.Event(), threading.Event()
        errors = []

        def during(stage, facts):
            entered.set()
            release.wait(5)

        def start():
            try:
                controller.start_one()
            except BaseException as error:
                errors.append(error)

        self.before_decision = during
        worker = threading.Thread(target=start)
        worker.start()
        try:
            self.assertTrue(entered.wait(5))
            controller.stop_current()
        finally:
            release.set()
            worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(len(errors), 1)
        self.assertIsInstance(errors[0], ControllerSupervisionError)
        self.assertEqual(errors[0].stop_reason, "controller-stopped")
        self.assert_nothing_started()
        self.assertTrue(controller.snapshot()["ai_controller"]["closed"])

    def test_results_reach_the_caller_at_once_and_are_reviewed_in_batches(self):
        sink = Mock()
        controller = self.controller(on_result=sink)
        controller.validate_runner()
        entered, release = threading.Event(), threading.Event()

        def during(stage, facts):
            if stage == "review" and not entered.is_set():
                entered.set()
                release.wait(10)

        self.before_decision = during
        values = [{"rel": f"fixture/{name}.md", "outcome": outcome, "findings": []}
                  for name, outcome in (("alpha", "rejected"), ("beta", "failed"), ("gamma", "completed"),
                                        ("delta", "set-aside"))]
        controller._controller_result(values[0])
        try:
            self.assertTrue(entered.wait(10))
            for value in values[1:]:
                controller._controller_result(value)
            self.assertEqual([call.args[0] for call in sink.call_args_list], values)
            self.assertFalse(controller._stop_before_claim(None))
        finally:
            release.set()
        self.until(lambda: controller.snapshot()["ai_controller"]["decision_count"] == 3)
        reviews = self.reviews()
        self.assertEqual([[result["rel"] for result in facts["results"]] for facts in reviews],
                         [["fixture/alpha.md"], ["fixture/beta.md", "fixture/gamma.md", "fixture/delta.md"]])
        self.assertEqual([facts["results_not_shown"] for facts in reviews], [0, 0])
        self.assertEqual([result["outcome"] for result in reviews[1]["results"]], ["failed", "completed", "set-aside"])
        self.assertEqual(controller.snapshot()["ai_controller"]["status"], "standby")
        self.assertFalse(controller._stop_before_claim(None))
        # A batch of completed results alone is quiet: counted and recorded, with no supervisor call.
        controller._controller_result({"rel": "fixture/alpha.md", "outcome": "completed"})
        self.until(lambda: controller.snapshot()["ai_controller"]["quiet_reviews"] == 1)
        self.assertEqual((len(self.reviews()), controller.snapshot()["ai_controller"]["decision_count"]), (2, 3))

    def test_a_review_pause_drains_the_run_and_ends_the_row_controller_paused(self):
        controller = self.controller()
        controller.start_one()
        [scheduler] = self.fixture.schedulers
        self.decision = {"action": "pause", "reason": "review deterministic rejection"}
        controller._controller_result({"rel": "fixture/alpha.md", "outcome": "failed"})
        self.assertTrue(scheduler.drained.wait(10))
        state = controller.wait(10)
        self.assertTrue(controller._stop_before_claim(None))
        self.assertFalse(state["launch_allowed"])
        supervisor = state["ai_controller"]
        self.assertEqual((supervisor["status"], supervisor["stop_reason"], supervisor["last_action"]),
                         ("paused", "controller-paused", "pause"))
        [row] = self.fixture.rows()
        self.assertEqual((row["state"], row["stop_reason"]), ("ended", "controller-paused"))

    def test_an_unproven_supervisor_cleanup_keeps_it_open_until_a_close_proves_it(self):
        controller = self.controller()
        controller.validate_runner()
        self.fixture.ai_provider.cleanup_proven = False
        with self.assertRaisesRegex(ControllerError, "AI controller cleanup remains unproven"):
            controller.close()
        self.assertFalse(controller.snapshot()["ai_controller"]["closed"])
        self.fixture.ai_provider.cleanup_proven = True
        controller.close()
        supervisor = controller.snapshot()["ai_controller"]
        self.assertEqual((supervisor["closed"], supervisor["status"]), (True, "closed"))
        self.assertEqual(self.fixture.ai_provider.close.call_count, 2)

    def test_a_custom_runner_has_no_implicit_supervisor(self):
        controller = self.fixture.controller()
        controller.validate_runner()
        self.fixture.ai_factory.assert_not_called()
        self.assertEqual(controller.snapshot()["ai_controller"]["status"], "not-configured")


class SupervisorPresenceTests(unittest.TestCase):
    """A controller row shows a current AI supervisor only while the row is live and its process is proven present,
    and a stale row's held work never shows."""

    def setUp(self):
        self.fixture = fixture()
        self.addCleanup(self.fixture.doCleanups)
        identity = process_identity.capture_identity(os.getpid())
        controller_rows.join("codex-42", self.fixture.campaign_id, harness="codex", pid=os.getpid(), workers=2,
                             process_identity=identity,
                             supervisor={"status": "standby", "settings_applied": True, "last_action": "continue"},
                             path=self.fixture.database)
        task = tasks.claim(self.fixture.campaign_id, tasks.holder_for("codex-42", 0), lease_seconds=600,
                           path=self.fixture.database)
        assert task is not None
        self.task = task

    def view(self):
        current = status.campaign_status(self.fixture.campaign_id, path=self.fixture.database)
        assert current is not None
        return controller_view(current, campaign="fixture")

    def test_a_live_row_whose_process_is_present_shows_a_current_supervisor_and_its_work(self):
        view, warnings = self.view()
        [entry] = view["controllers"]
        self.assertEqual((view["status"], entry["status"], entry["ai_controller_current"]),
                         ("running", "running", True))
        self.assertEqual(entry["ai_controller"]["status"], "standby")
        self.assertEqual(view["controller_ids"], ["codex-42"])
        self.assertEqual([claim["rel"] for claim in view["active_claims"]], [self.task.subject])
        self.assertEqual(view["current_rel"], self.task.subject)
        self.assertEqual(warnings, ())

    def test_a_stale_row_shows_no_current_supervisor_and_none_of_its_held_work(self):
        row = controller_rows.get("codex-42", path=self.fixture.database)
        assert row is not None
        heartbeat = row["heartbeat_at"]
        with patch.object(status, "now", return_value=heartbeat + 86400):
            view, warnings = self.view()
        [entry] = view["controllers"]
        self.assertEqual((view["status"], entry["status"], entry["ai_controller_current"]), ("stale", "stale", False))
        self.assertEqual(view["controller_ids"], [])
        self.assertEqual((view["active_claims"], view["spans_processed"], view["spans_total"], view["current_rel"]),
                         ([], 0, 0, None))
        self.assertEqual(len(warnings), 1)
        self.assertIn("controller codex-42 is stale", warnings[0])

    def test_an_unverified_process_never_shows_a_current_supervisor(self):
        unknown = {"state": "unavailable", "reason": process_identity.REASON_ACCESS_DENIED}
        with patch.object(process_identity, "capture_identity", return_value=unknown):
            view, warnings = self.view()
        [entry] = view["controllers"]
        self.assertEqual((entry["status"], entry["ai_controller_current"]), ("running", False))
        self.assertEqual(warnings, (
            f"controller codex-42: active controller process check is unavailable: {unknown['reason']}",
        ))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.process_identity",
        "kaizen_components.reprose_engine.database.controllers",
        "kaizen_components.reprose_engine.database.status",
        "kaizen_components.reprose_engine.monitor.campaign_controller",
        "kaizen_components.reprose_engine.monitor.controller_bounds",
        "kaizen_components.reprose_engine.monitor.controller_files",
        "kaizen_components.reprose_engine.monitor.controller_supervision",
        "kaizen_components.reprose_engine.monitor.progress_summaries",
    ],
}


if __name__ == "__main__":
    unittest.main()
