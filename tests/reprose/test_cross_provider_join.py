"""A campaign's supervisor and its runners may run on different providers: a controller whose runner is Codex and
whose supervisor is Claude Code at an overridden effort builds the supervisor from the Claude settings with the
overrides and shows them in its standing and effective settings; join_campaign with a runner harness names the row by
the controller's harness and resolves the runner for the runner harness; the cost facts show no USD when the runner
reported tokens alone, as a Codex call does."""

import json
import time
import unittest
from unittest.mock import patch

from kaizen_components.reprose_engine import campaign_layout, settings
from kaizen_components.reprose_engine.controllers import controller_transports
from kaizen_components.reprose_engine.controllers import cooperative_loop as loop
from kaizen_components.reprose_engine.controllers.provider_controller import ProviderController
from kaizen_components.reprose_engine.database import controllers as controller_rows, records
from kaizen_components.reprose_engine.monitor import campaign_controller as controllers, supervision_policy
from kaizen_components.reprose_engine.monitor.controller_bounds import ControllerError, PYTHON
from tests.reprose import test_controller_admission as admission
from tests.reprose import test_controller_readiness as readiness

CODEX_RUNNER = [str(PYTHON), "-B", str(admission.RUNNERS / "codex_runner.py")]
RUN_COMPLETE = {"schema_version": 1, "kind": "reprose-scheduler-run", "claimed": 0, "completed": 0,
                "stop_reason": "complete", "results": []}


class CrossProviderJoinTests(unittest.TestCase):
    def setUp(self):
        self.fixture = readiness.fixture()
        self.addCleanup(self.fixture.doCleanups)

    def test_a_claude_supervisor_drives_codex_runners_with_its_own_model_and_effort(self):
        fixture = self.fixture
        controller = controllers.ReproseController(fixture.root, runner_command=list(CODEX_RUNNER), workers=1,
                                                   controller_provider="claude", controller_effort="xhigh")
        fixture.addCleanup(controller.close)
        with patch.object(controller, "_start_scheduler_run", side_effect=lambda *args: controller.snapshot()):
            controller.start_one()
        options = fixture.ai_factory.call_args.kwargs
        self.assertEqual((options["provider"], options["model"], options["effort"]), ("claude", None, "xhigh"))
        state = controller.snapshot()
        effective, supervisor = state["effective_settings"], state["ai_controller"]
        claude, codex = fixture.values["claude"], fixture.values["codex"]
        self.assertEqual((effective["provider"], effective["controller_provider"]), ("codex", "claude"))
        self.assertEqual((effective["controller_model"], effective["controller_effort"]),
                         (claude["controller_model"], "xhigh"))
        self.assertEqual((effective["runner_model"], effective["runner_effort"]),
                         (codex["runner_model"], codex["runner_effort"]))
        self.assertEqual((supervisor["provider"], supervisor["model"], supervisor["effort"]),
                         ("claude", claude["controller_model"], "xhigh"))
        assert controller.runner_command is not None
        self.assertTrue(controller.runner_command[2].endswith("codex_runner.py"))

    def test_without_a_supervisor_provider_the_runner_command_decides_as_before(self):
        controller = controllers.ReproseController(self.fixture.root, runner_command=list(CODEX_RUNNER), workers=1)
        self.fixture.addCleanup(controller.close)
        effective = controller.snapshot()["effective_settings"]
        codex = self.fixture.values["codex"]
        self.assertEqual((effective["provider"], effective["controller_provider"]), ("codex", "codex"))
        self.assertEqual((effective["controller_model"], effective["controller_effort"]),
                         (codex["controller_model"], codex["controller_effort"]))

    def test_the_supervisor_provider_needs_a_built_in_runner_an_enabled_provider_and_text_overrides(self):
        fixture = self.fixture
        with self.assertRaisesRegex(ControllerError, "built-in runner"):
            controllers.ReproseController(fixture.root, runner_command=[str(PYTHON)], controller_provider="claude")
        fixture.values["claude"]["enabled"] = False
        try:
            with self.assertRaisesRegex(ValueError, "enabled"):
                controllers.ReproseController(fixture.root, runner_command=list(CODEX_RUNNER),
                                              controller_provider="claude")
        finally:
            fixture.values["claude"]["enabled"] = True
        with self.assertRaisesRegex(ControllerError, "controller_effort"):
            controllers.ReproseController(fixture.root, runner_command=list(CODEX_RUNNER), controller_effort="  ")
        self.assertEqual(fixture.rows(), [])

    def test_the_provider_controller_takes_the_model_and_effort_it_is_given(self):
        fixture = self.fixture
        with patch.object(controller_transports, "executable_for", side_effect=lambda provider: provider + ".exe"):
            given = ProviderController(fixture.root, provider="claude", controller_id="claude-1",
                                       settings=settings.load_settings(), campaign_id=fixture.campaign_id,
                                       database=fixture.database, model="claude-opus-5-5", effort="xhigh")
            default = ProviderController(fixture.root, provider="claude", controller_id="claude-1",
                                         settings=settings.load_settings(), campaign_id=fixture.campaign_id,
                                         database=fixture.database)
        claude = fixture.values["claude"]
        self.assertEqual((given.model, given.effort), ("claude-opus-5-5", "xhigh"))
        self.assertEqual((default.model, default.effort), (claude["controller_model"], claude["controller_effort"]))

    def test_join_campaign_names_the_row_by_the_supervisor_harness_and_runs_the_runner_harness(self):
        fixture = self.fixture
        made, seen = {}, []

        class StandIn:
            def __init__(self, _root, **kwargs):
                made.update(kwargs)
                self.state = {"last_result": None, "ai_controller": {}}

            def start_one(self, *, should_stop=None, max_files=None):
                self.state = {"last_result": dict(RUN_COMPLETE), "ai_controller": {}}
                return dict(self.state)

            def snapshot(self):
                return dict(self.state)

            def wait(self, timeout):
                return dict(self.state)

            def drain(self):
                pass

            def close(self):
                pass

        fixture.patch(loop, "ReproseController", StandIn)
        command = fixture.patch(loop, "runner_command", return_value=["fixture"])
        outcome = loop.join_campaign(campaign_layout.config_for(fixture.root), harness="claude",
                                     runner_harness="codex", controller_effort="xhigh", emit=seen.append,
                                     database=fixture.database)
        claude, codex = fixture.values["claude"], fixture.values["codex"]
        self.assertEqual((outcome["harness"], outcome["stop_reason"]), ("claude", "complete"))
        self.assertTrue(outcome["controller_id"].startswith("claude-"))
        self.assertEqual(command.call_args.args[0], "codex")
        self.assertEqual((command.call_args.kwargs["runner_model"], command.call_args.kwargs["runner_effort"]),
                         (codex["runner_model"], codex["runner_effort"]))
        self.assertEqual((made["controller_provider"], made["controller_model"], made["controller_effort"]),
                         ("claude", claude["controller_model"], "xhigh"))
        row = controller_rows.get(outcome["controller_id"], path=fixture.database)
        assert row is not None
        stored = row["settings"] if isinstance(row["settings"], dict) else json.loads(row["settings"])
        self.assertEqual((row["harness"], stored["runner_harness"], stored["controller_model"],
                          stored["controller_effort"]), ("claude", "codex", claude["controller_model"], "xhigh"))
        start = next(record for record in seen if record.get("event") == "controller-start")
        self.assertEqual((start["harness"], start["settings"]["runner_harness"]), ("claude", "codex"))
        with self.assertRaisesRegex(ValueError, "runner_harness"):
            loop.join_campaign(campaign_layout.config_for(fixture.root), harness="claude", runner_harness="other",
                               database=fixture.database)
        with self.assertRaisesRegex(ValueError, "controller_model"):
            loop.join_campaign(campaign_layout.config_for(fixture.root), harness="claude", controller_model="",
                               database=fixture.database)

    def test_cost_facts_show_no_usd_when_the_runner_reports_tokens_alone(self):
        fixture = self.fixture
        records.add_call(None, fixture.campaign_id, "runner", outcome="completed", model="gpt-5.6-luna",
                         effort="medium", started_at=time.time(), seconds=12.0,
                         usage={"input_tokens": 1200, "output_tokens": 300}, path=fixture.database)
        facts = supervision_policy.cost_facts(fixture.campaign_id, fixture.database)
        self.assertEqual((facts["available"], facts["runner_calls"], facts["runner_calls_with_cost"]), (True, 1, 0))
        self.assertIsNone(facts["runner_cost_usd"])
        self.assertIsNone(facts["cost_per_completed_file_usd"])
        records.add_call(None, fixture.campaign_id, "runner", outcome="completed", model="claude-opus-5-5",
                         effort="low", started_at=time.time(), seconds=9.0, usage={"input_tokens": 2}, cost=0.25,
                         path=fixture.database)
        facts = supervision_policy.cost_facts(fixture.campaign_id, fixture.database)
        self.assertEqual((facts["runner_calls"], facts["runner_calls_with_cost"], facts["runner_cost_usd"]),
                         (2, 1, 0.25))
        totals = records.usage_totals(fixture.campaign_id, path=fixture.database)["runner"]
        self.assertEqual((totals["calls"], totals["cost_calls"], totals["input_tokens"], totals["cost"]),
                         (2, 1, 1202, 0.25))


if __name__ == "__main__":
    unittest.main()

KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.controllers.cooperative_loop",
        "kaizen_components.reprose_engine.controllers.provider_controller",
        "kaizen_components.reprose_engine.monitor.campaign_controller",
        "kaizen_components.reprose_engine.monitor.controller_supervision",
        "kaizen_components.reprose_engine.monitor.supervision_policy",
        "kaizen_components.reprose_engine.database.records",
    ],
}
