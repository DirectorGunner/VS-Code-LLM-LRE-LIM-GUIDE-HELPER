"""A joined controller's one run stops on its claim limit, a supervisor pause or refusal, a failed run or a stop
request, and nothing starts it again; its row ends with the same stop reason as its end record."""

import time
import unittest

from tests.reprose import test_controller_readiness as readiness
from kaizen_components.reprose_engine import campaign_layout
from kaizen_components.reprose_engine.controllers import cooperative_loop as loop
from kaizen_components.reprose_engine.database import controllers
from kaizen_components.reprose_engine.monitor.controller_supervision import ControllerSupervisionError


class CampaignBoundsTests(unittest.TestCase):
    def setUp(self):
        self.fixture = readiness.fixture()
        self.addCleanup(self.fixture.doCleanups)
        self.starts, self.closes, self.records = [], [], []
        self.made: dict = {}

    def join(self, script, *, max_files=None):
        """Join the fixture campaign as one controller whose run ``script`` plays: given the controller and the join's
        stop check, it returns the run's result and the supervisor's standing, or raises as a refused start does."""

        test = self

        class StandInController:
            def __init__(self, _root, **kwargs):
                self.state = {"last_result": None, "ai_controller": {}}
                test.made = kwargs

            def start_one(self, *, should_stop=None, max_files=None):
                test.starts.append(max_files)
                result, ai_state = script(self, should_stop)
                self.state = {"last_result": result, "ai_controller": ai_state}
                return self.snapshot()

            def snapshot(self):
                return dict(self.state)

            def wait(self, timeout):
                return self.snapshot()

            def drain(self):
                pass

            def close(self):
                test.closes.append(True)

        self.fixture.patch(loop, "ReproseController", StandInController)
        self.fixture.patch(loop, "runner_command", return_value=["fixture"])
        outcome = loop.join_campaign(campaign_layout.config_for(self.fixture.root), harness="codex",
                                     max_files=max_files, emit=self.records.append, database=self.fixture.database)
        self.assertEqual(self.starts, [max_files])
        self.assertEqual(self.closes, [True])
        row = controllers.get(outcome["controller_id"], path=self.fixture.database)
        assert row is not None
        self.assertEqual((row["state"], row["stop_reason"]), ("ended", outcome["stop_reason"]))
        self.assertEqual(outcome["controller_end"], {"ended": True})
        self.assertEqual((self.made["controller_id"], self.made["joined"]), (outcome["controller_id"], True))
        return outcome

    def test_the_claim_limit_ends_the_controller_with_its_claims(self):
        run = {"schema_version": 1, "kind": "reprose-scheduler-run", "claimed": 3, "completed": 1,
               "stop_reason": "limit", "results": [{"rel": "fixture/alpha.md", "outcome": "rejected"}]}
        outcome = self.join(lambda controller, should_stop: (run, {}), max_files=3)
        self.assertEqual(outcome["stop_reason"], "file-limit")
        self.assertEqual((outcome["files_claimed"], outcome["files_completed"], outcome["files_failed"]), (3, 1, 2))
        self.assertNotIn("results", outcome["last_result"])
        self.assertEqual([record["event"] for record in self.records],
                         ["controller-start", "controller-ready", "controller-end"])

    def test_a_supervisor_admission_failure_is_not_retried(self):
        def refuse(controller, should_stop):
            raise ControllerSupervisionError("provider is unavailable", stop_reason="controller-unavailable")

        outcome = self.join(refuse)
        self.assertEqual(outcome["stop_reason"], "controller-unavailable")
        self.assertIn("provider is unavailable", outcome["error"])
        self.assertNotIn("files_claimed", outcome)

    def test_a_failed_run_never_claims_again(self):
        failed = {"outcome": "error", "error": "cleanup failed after a claim",
                  "results": [{"rel": "fixture/alpha.md", "outcome": "rejected"}]}
        outcome = self.join(lambda controller, should_stop: (failed, {}), max_files=1)
        self.assertEqual(outcome["stop_reason"], "run-failed")
        self.assertEqual(outcome["error"], "RuntimeError: cleanup failed after a claim")
        self.assertEqual(outcome["last_result"], {"outcome": "error", "error": "cleanup failed after a claim"})

    def test_a_stop_request_during_admission_keeps_its_cause(self):
        self.fixture.values["heartbeat_seconds"] = .05
        ai_state = {"status": "closed", "stop_reason": "controller-stopped"}

        def stopped(controller, should_stop):
            asked = controllers.request_stop(campaign_id=self.fixture.campaign_id, reason="owner stop",
                                             path=self.fixture.database)
            self.assertEqual(len(asked), 1)
            deadline = time.monotonic() + 10
            while not should_stop() and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertTrue(should_stop())
            controller.state = {"last_result": None, "ai_controller": ai_state}
            raise ControllerSupervisionError("controller stopped", stop_reason="controller-stopped")

        outcome = self.join(stopped)
        self.assertEqual(outcome["stop_reason"], "stop-requested")
        self.assertEqual(outcome["ai_controller"], ai_state)

    def test_a_supervisor_pause_during_the_run_ends_the_controller_paused(self):
        ai_state = {"stop_reason": "controller-paused", "reason": "inspect retained finding"}
        run = {"claimed": 1, "completed": 0, "stop_reason": "stopped"}
        outcome = self.join(lambda controller, should_stop: (run, ai_state))
        self.assertEqual(outcome["stop_reason"], "controller-paused")
        self.assertEqual(outcome["ai_controller"], ai_state)
        self.assertEqual(outcome["last_result"], run)
        self.assertEqual((outcome["files_claimed"], outcome["files_failed"]), (1, 1))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.controllers.cooperative_loop",
        "kaizen_components.reprose_engine.controllers.cooperative_loop_steps",
        "kaizen_components.reprose_engine.database.controllers",
        "kaizen_components.reprose_engine.monitor.controller_supervision",
    ],
}


if __name__ == "__main__":
    unittest.main()
