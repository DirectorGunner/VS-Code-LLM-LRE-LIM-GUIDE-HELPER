"""Supervisor and runner calls land in the campaign's call rows through their own recording paths, and the controller
report keeps them apart."""

from __future__ import annotations

import json
import unittest
from unittest.mock import Mock, patch

from tests.reprose import test_controller_readiness as readiness
from kaizen_components.reprose_engine import settings
from kaizen_components.reprose_engine.analysis import controller_report
from kaizen_components.reprose_engine.controllers import controller_transports as transports
from kaizen_components.reprose_engine.controllers.provider_controller import ProviderController, ControllerDecisionError
from kaizen_components.reprose_engine.coordination.scheduler import ReproseScheduler
from kaizen_components.reprose_engine.coordination.scheduler_settings import ClaimedTask, SchedulerSettings
from kaizen_components.reprose_engine.database import records, tasks
from kaizen_components.reprose_engine.monitor.controller_bounds import PYTHON

CONTROLLER = "fixture-controller"
RUNNER_USAGE = {"input_tokens": 100, "output_tokens": 40, "cost_usd": 1.0, "calls": 2, "repair_rounds": 1}


class CallAccountingTests(unittest.TestCase):
    def setUp(self):
        self.fixture = readiness.fixture()
        self.addCleanup(self.fixture.doCleanups)
        self.answer = {"action": "continue", "reason": "No unresolved deterministic findings."}
        self.return_code = 0
        for name, replacement in (("executable_for", lambda provider: provider + ".exe"),
                                  ("run_provider", self.provider)):
            started = patch.object(transports, name, side_effect=replacement)
            started.start()
            self.addCleanup(started.stop)
        self.supervisor = ProviderController(self.fixture.root, provider="claude", controller_id=CONTROLLER,
                                             settings=settings.load_settings(), campaign_id=self.fixture.campaign_id,
                                             database=self.fixture.database)
        self.scheduler = ReproseScheduler(self.fixture.root, [str(PYTHON)], controller_id=CONTROLLER,
                                          settings=SchedulerSettings(workers=1, task_timeout=25),
                                          database=self.fixture.database)

    def provider(self, command, **kwargs):
        kwargs["stdin"].read()
        kwargs["on_lifecycle"]("active")
        stdout = json.dumps({"type": "result", "structured_output": self.answer, "usage": {"input_tokens": 12},
                             "total_cost_usd": 0.25, "duration_api_ms": 1500}).encode()
        kwargs["on_lifecycle"]("idle")
        return self.return_code, stdout, b"provider diagnostic" if self.return_code else b""

    def exchange(self, *, terminal=None, error=None):
        """One runner exchange of the next claimed file, recorded by the scheduler as a runner call row."""

        claimed = self.scheduler._claim_next("worker-1", tasks.holder_for(CONTROLLER, 0))
        assert isinstance(claimed, ClaimedTask), claimed
        client = Mock()
        if error is not None:
            client.wait_task.side_effect = error
            with self.assertRaises(type(error)):
                self.scheduler._exchange(client, claimed)
        else:
            client.wait_task.return_value = terminal
            self.assertEqual(self.scheduler._exchange(client, claimed), terminal)
        return claimed

    def rows(self, **options):
        return records.calls(self.fixture.campaign_id, path=self.fixture.database, **options)

    def test_supervisor_and_runner_calls_land_in_the_campaign_call_rows(self):
        self.supervisor.decide("admission", {"remaining": 2})
        claimed = self.exchange(terminal={"type": "task/completed", "patches": [], "usage": RUNNER_USAGE})
        supervisor, runner = self.rows()
        self.assertEqual((supervisor["role"], supervisor["controller_id"], supervisor["task_id"], supervisor["outcome"],
                          supervisor["input_tokens"], supervisor["cost"]),
                         ("supervisor", CONTROLLER, None, "answered", 12, 0.25))
        detail = supervisor["detail"]
        self.assertEqual((detail["stage"], detail["call_id"], detail["api_ms"]),
                         ("admission", self.supervisor.last_call_id, 1500))
        self.assertEqual((runner["role"], runner["controller_id"], runner["task_id"], runner["outcome"],
                          runner["input_tokens"], runner["output_tokens"], runner["cost"]),
                         ("runner", CONTROLLER, claimed.record.task_id, "completed", 100, 40, 1.0))
        self.assertEqual(runner["detail"], {"action": "author", "attempt": 1, "calls": 2, "repair_rounds": 1})
        self.assertEqual([row["role"] for row in self.rows(roles=("runner",))], ["runner"])
        self.assertEqual([row["role"] for row in self.rows(roles=("supervisor",))], ["supervisor"])

    def test_failed_calls_land_with_their_errors(self):
        self.return_code = 1
        with self.assertRaises(ControllerDecisionError):
            self.supervisor.decide("admission", {"remaining": 2})
        self.exchange(error=RuntimeError("runner transport failed"))
        supervisor, runner = self.rows()
        self.assertEqual((supervisor["outcome"], supervisor["detail"]["action"], supervisor["cost"]),
                         ("failed", None, None))
        self.assertIn("Claude controller exited 1", supervisor["detail"]["error"])
        self.assertEqual((runner["outcome"], runner["detail"]["error"], runner["cost"]),
                         ("error", "runner transport failed", None))

    def test_the_report_keeps_supervisor_calls_apart_from_runner_calls(self):
        self.supervisor.decide("admission", {"remaining": 2})
        self.answer = {"action": "pause", "reason": "Most results fail across different files."}
        self.supervisor.decide("review", {"results": [{"rel": "fixture/alpha.md", "outcome": "rejected"}]})
        self.return_code = 1
        with self.assertRaises(ControllerDecisionError):
            self.supervisor.decide("review", {"results": []})
        self.exchange(terminal={"type": "task/completed", "patches": [], "usage": RUNNER_USAGE})
        self.exchange(error=RuntimeError("runner transport failed"))
        value = controller_report.report(self.fixture.root, database=self.fixture.database)
        runner, supervisor = value["usage"], value["controller_usage"]
        self.assertEqual((runner["calls"], runner["by_outcome"], runner["repair_rounds"],
                          runner["tokens"]["input_tokens"], runner["cost_usd_at_api_pricing"], runner["errors"]),
                         (2, {"completed": 1, "error": 1}, {"1": 1, "None": 1}, 100, 1.0,
                          {"runner transport failed": 1}))
        self.assertEqual((supervisor["calls"], supervisor["by_stage"], supervisor["by_action"],
                          supervisor["tokens"]["input_tokens"], supervisor["cost_usd_at_api_pricing"]),
                         (3, {"admission": 1, "review": 2}, {"None": 1, "continue": 1, "pause": 1}, 24, 0.5))
        [error] = supervisor["errors"]
        self.assertIn("Claude controller exited 1", error)
        text = controller_report.render_text(value)
        self.assertIn("runner calls 2", text)
        self.assertIn("AI controller calls 3", text)
        self.assertIn("total cost $1.5", text)
        later = controller_report.report(self.fixture.root, since="2999-01-01T00:00:00Z",
                                         database=self.fixture.database)
        self.assertEqual((later["usage"]["calls"], later["controller_usage"]["calls"]), (0, 0))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.analysis.controller_report",
        "kaizen_components.reprose_engine.controllers.provider_controller",
        "kaizen_components.reprose_engine.coordination.task_execution",
        "kaizen_components.reprose_engine.database.records",
    ],
}


if __name__ == "__main__":
    unittest.main()
