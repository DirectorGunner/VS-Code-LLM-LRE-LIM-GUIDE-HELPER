"""Exercise claims beside supervisor reviews and stops, and the result sink's lock boundary, without providers.

The claims are the real scheduler's, over the fixture campaign's database, asking the controller before each claim
as a run's workers do; no runner starts.
"""

import threading
from typing import Any
import unittest
from unittest.mock import patch

from tests.reprose import test_controller_readiness as readiness
from kaizen_components.reprose_engine.coordination.scheduler import ReproseScheduler
from kaizen_components.reprose_engine.coordination.scheduler_settings import (
    ClaimedTask, SchedulerError, SchedulerSettings,
)
from kaizen_components.reprose_engine.database import records, tasks
from kaizen_components.reprose_engine.monitor import controller_supervision
from kaizen_components.reprose_engine.monitor.controller_bounds import PYTHON
from kaizen_components.reprose_engine.monitor.controller_supervision import ControllerSupervisionError


def real_scheduler(fixture, controller_id, should_stop=None):
    """The scheduler a run would make for ``controller_id``, which the patched factory of the fixture never makes."""

    scheduler = ReproseScheduler(fixture.root, [str(PYTHON)], controller_id=controller_id,
                                 settings=SchedulerSettings(workers=1, task_timeout=25), database=fixture.database)
    scheduler._should_stop = should_stop
    return scheduler


class ControllerClaimGuardTests(unittest.TestCase):
    def setUp(self):
        self.case = readiness.ControllerReadinessTests("test_repeated_validation_does_not_repeat_admission")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.fixture = self.case.fixture
        self.entered, self.release = threading.Event(), threading.Event()
        self.addCleanup(self.release.set)

    def hold_reviews(self):
        """Hold every supervisor review in its provider call until the test releases it."""

        def during(stage, facts):
            if stage == "review":
                self.entered.set()
                self.release.wait(10)

        self.case.before_decision = during

    def admitted(self):
        """An admitted direct controller and the real scheduler its run would claim with."""

        controller = self.case.controller()
        controller.validate_runner()
        assert controller.controller_id is not None
        scheduler = real_scheduler(self.fixture, controller.controller_id,
                                   lambda: controller._stop_before_claim(None))
        return controller, scheduler, tasks.holder_for(controller.controller_id, 0)

    def test_a_stop_while_the_provider_is_made_prevents_any_provider_call(self):
        controller = self.case.controller()
        service = self.fixture.ai_provider

        def construct(*args, **kwargs):
            controller.stop_current()
            return service

        self.fixture.ai_factory.side_effect = construct
        with self.assertRaises(ControllerSupervisionError) as caught:
            controller.validate_runner()
        self.assertEqual(caught.exception.stop_reason, "controller-stopped")
        service.decide.assert_not_called()
        service.cancel.assert_called()

    def test_a_cancelled_provider_call_keeps_the_stop_reason(self):
        controller = self.case.controller()

        def cancel(stage, facts):
            controller.stop_current()
            raise RuntimeError("provider call cancelled")

        self.fixture.ai_provider.decide.side_effect = cancel
        with self.assertRaises(ControllerSupervisionError) as caught:
            controller.validate_runner()
        self.assertEqual(caught.exception.stop_reason, "controller-stopped")
        self.assertEqual(controller.snapshot()["ai_controller"]["stop_reason"], "controller-stopped")

    def claim_during_review(self, action):
        controller, scheduler, holder = self.admitted()
        self.hold_reviews()
        self.case.decision = {"action": action, "reason": "reviewed result"}
        controller._controller_result({"rel": "fixture/alpha.md", "outcome": "rejected"})
        try:
            self.assertTrue(self.entered.wait(10))
            claimed = scheduler._claim_next("worker-1", holder)
            in_flight = controller._ai_decision_lock.locked()
        finally:
            self.release.set()
        assert isinstance(claimed, ClaimedTask), claimed
        self.assertTrue(in_flight)
        row = tasks.get(claimed.record.task_id, path=self.fixture.database)
        assert row is not None
        self.assertEqual(row.state, "claimed")
        return controller, scheduler, holder

    def test_workers_claim_while_a_review_is_in_flight(self):
        controller, scheduler, holder = self.claim_during_review("continue")
        self.case.until(lambda: controller.snapshot()["ai_controller"]["decision_count"] == 2)
        self.assertIsInstance(scheduler._claim_next("worker-1", holder), ClaimedTask)
        self.assertFalse(controller._stop_before_claim(None))

    def test_a_review_pause_stops_the_next_claim(self):
        controller, scheduler, holder = self.claim_during_review("pause")
        self.case.until(lambda: controller.snapshot()["ai_controller"]["stop_reason"] == "controller-paused")
        self.assertIsNone(scheduler._claim_next("worker-1", holder))
        self.assertTrue(controller._stop_before_claim(None))
        self.assertEqual(tasks.counts(self.fixture.campaign_id, path=self.fixture.database)["by_state"]["claimed"], 1)

    def test_a_failed_review_stops_no_worker_and_the_next_review_sees_its_batch(self):
        controller, scheduler, holder = self.admitted()

        def fail_once(stage, facts):
            if stage == "review" and len(self.case.reviews()) == 1:
                raise RuntimeError("provider transport failed")

        self.case.before_decision = fail_once
        with patch.object(controller_supervision, "REVIEW_RETRY_SECONDS", .2):
            controller._controller_result({"rel": "fixture/alpha.md", "outcome": "failed"})
            self.case.until(lambda: controller.snapshot()["ai_controller"]["failed_reviews"] == 1)
            state = controller.snapshot()
            self.assertEqual(state["ai_controller"]["status"], "error")
            self.assertIn("provider transport failed", state["ai_controller"]["last_error"])
            self.assertTrue(state["launch_allowed"])
            self.assertFalse(controller._stop_before_claim(None))
            self.assertIsInstance(scheduler._claim_next("worker-1", holder), ClaimedTask)
            controller._controller_result({"rel": "fixture/beta.md", "outcome": "completed"})
            self.case.until(lambda: controller.snapshot()["ai_controller"]["decision_count"] == 2)
        retried = self.case.reviews()[1]
        self.assertEqual([result["rel"] for result in retried["results"]], ["fixture/alpha.md", "fixture/beta.md"])
        self.assertEqual(retried["results_not_shown"], 0)
        supervisor = controller.snapshot()["ai_controller"]
        self.assertEqual((supervisor["status"], supervisor["failed_reviews"], supervisor["stop_reason"]),
                         ("standby", 1, None))
        [event] = records.recent_events(self.fixture.campaign_id, kinds=("supervisor-failed",),
                                        path=self.fixture.database)
        self.assertEqual(event["controller_id"], controller.controller_id)
        self.assertEqual((event["detail"]["results"], event["detail"]["call_id"]), (1, "controller-call-2"))
        self.assertIn("provider transport failed", event["detail"]["message"])

    def test_a_stop_while_a_review_is_in_flight_wins_over_its_pause(self):
        controller = self.case.controller()
        controller.start_one()
        [scheduler] = self.fixture.schedulers
        self.hold_reviews()
        self.case.decision = {"action": "pause", "reason": "late pause"}
        controller._controller_result({"rel": "fixture/alpha.md", "outcome": "failed"})
        try:
            self.assertTrue(self.entered.wait(10))
            controller.stop_current()
            self.assertTrue(controller._stop_before_claim(None))
            self.assertTrue(scheduler.drained.is_set())
            self.fixture.ai_provider.cancel.assert_called()
        finally:
            self.release.set()
        controller.wait(10)
        reviewer = controller._ai_reviewer
        assert reviewer is not None
        reviewer.join(10)
        self.assertFalse(reviewer.is_alive())
        self.assertIsNone(controller.snapshot()["ai_controller"]["stop_reason"])
        self.assertFalse(controller._ai_halted.is_set())
        [row] = self.fixture.rows()
        self.assertEqual((row["state"], row["stop_reason"]), ("ended", "stopped"))

    def test_a_batch_of_completed_results_is_quiet_and_makes_no_supervisor_call(self):
        controller = self.case.controller()
        controller.validate_runner()
        controller._controller_result({"rel": "fixture/alpha.md", "outcome": "completed"})
        controller._controller_result({"rel": "fixture/beta.md", "outcome": "completed"})

        def quiet_events():
            return records.recent_events(self.fixture.campaign_id, kinds=("supervisor-quiet",),
                                         path=self.fixture.database)

        self.case.until(lambda: sum(event["detail"]["results"] for event in quiet_events()) == 2)
        controller.close()
        standing = controller.snapshot()["ai_controller"]
        self.assertEqual((self.case.reviews(), standing["decision_count"]), ([], 1))
        self.assertEqual(len(quiet_events()), standing["quiet_reviews"])

    def test_close_stops_the_run_before_it_waits_for_a_review_to_end(self):
        controller = self.case.controller()
        controller.start_one()
        [scheduler] = self.fixture.schedulers
        self.hold_reviews()
        controller._controller_result({"rel": "fixture/alpha.md", "outcome": "rejected"})
        errors = []

        def close():
            try:
                controller.close()
            except BaseException as error:
                errors.append(error)

        closing = threading.Thread(target=close)
        try:
            self.assertTrue(self.entered.wait(10))
            closing.start()
            self.assertTrue(scheduler.drained.wait(5))
            self.fixture.ai_provider.cancel.assert_called()
            self.assertTrue(closing.is_alive())
        finally:
            self.release.set()
            if closing.ident is not None:
                closing.join(15)
        self.assertFalse(closing.is_alive())
        self.assertEqual(errors, [])
        supervisor = controller.snapshot()["ai_controller"]
        self.assertEqual((supervisor["closed"], supervisor["status"]), (True, "closed"))
        [row] = self.fixture.rows()
        self.assertEqual((row["state"], row["stop_reason"]), ("ended", "stopped"))


class ResultSinkLockTests(unittest.TestCase):
    def setUp(self):
        self.fixture = readiness.fixture()
        self.addCleanup(self.fixture.doCleanups)
        self.scheduler = real_scheduler(self.fixture, "fixture-controller")
        self.holder = tasks.holder_for("fixture-controller", 0)

    def test_the_result_sink_runs_outside_the_scheduler_locks(self):
        observed = []
        lock: Any = self.scheduler._lock

        def sink(value):
            observed.append((lock._is_owned(), self.scheduler._claim_lock.locked(), dict(value)))

        self.scheduler.on_result = sink
        claimed = self.scheduler._claim_next("worker-1", self.holder)
        assert isinstance(claimed, ClaimedTask), claimed
        self.scheduler._record_result(claimed, "completed")
        [(owned, claim_locked, value)] = observed
        self.assertEqual((owned, claim_locked), (False, False))
        self.assertEqual((value["type"], value["rel"], value["outcome"], value["task"]),
                         ("scheduler/result", claimed.rel, "completed", claimed.record.task_id))
        self.assertEqual(self.scheduler.recent_results()[-1]["outcome"], "completed")

    def test_a_failing_result_sink_drains_the_run_and_surfaces_at_its_end(self):
        def sink(value):
            raise OSError("result sink refused")

        self.scheduler.on_result = sink
        claimed = self.scheduler._claim_next("worker-1", self.holder)
        assert isinstance(claimed, ClaimedTask), claimed
        self.scheduler._record_result(claimed, "completed")
        self.assertIsNone(self.scheduler._claim_next("worker-1", self.holder))
        with self.assertRaisesRegex(SchedulerError, "result sink failed for fixture/alpha.md"):
            self.scheduler._raise_terminal_failures()


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.coordination.scheduler",
        "kaizen_components.reprose_engine.monitor.controller_supervision",
    ],
}


if __name__ == "__main__":
    unittest.main()
