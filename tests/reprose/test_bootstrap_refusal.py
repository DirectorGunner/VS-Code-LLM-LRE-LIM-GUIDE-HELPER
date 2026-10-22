"""No-work evidence is explicit before the controller construction boundary."""

from dataclasses import replace
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from kaizen_components.reprose_engine.controllers import cooperative_loop as loop, cooperative_loop_steps as steps
from kaizen_components.reprose_engine.controllers import launcher_binding as binding, launcher_recovery as recovery
from kaizen_components.reprose_engine.database import controllers, tasks
from tests.reprose import campaign_fixture
from tests.reprose.test_launcher_binding import identity, IDENTIFIER, TOKEN

CONTROLLER = "codex-202"
PEER = "claude-101"


@unittest.skipUnless(os.name == "nt", "Windows startup evidence identity")
class BootstrapRefusalTests(unittest.TestCase):
    def setUp(self):
        parent = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"])
        parent.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(prefix="bootstrap refusal ", dir=parent)
        self.addCleanup(temporary.cleanup)
        source = Path(temporary.name) / "source"
        source.mkdir()
        (source / "guide.md").write_text("# Guide\n\nThe widget retains its value.\n", encoding="utf-8")
        pair, _ = campaign_fixture.initialize(self, temporary.name, source)
        self.campaign_id, self.root = pair.campaign_id, pair.work_folder
        self.campaign = pair.campaign_folder / "campaign.json"
        self.patch(binding, "_CAPTURED", new=None)
        self.patch(binding.os, "getpid", return_value=202)
        self.patch(loop.process_identity, "capture_identity", return_value=identity(202))
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        directory = self.root / "process/controllers"
        journal = recovery.LaunchJournal.create(directory, IDENTIFIER, windows=True, creator_identity=identity(303))
        journal.prepare_controller(1, directory / "console.log", activated=True)
        journal.record_process(1, {"pid": 202, "birth_identity": identity(202), "launch_token": TOKEN})
        os.environ[binding.ENVIRONMENT_KEY] = f"{IDENTIFIER}:1:{TOKEN}"
        self.evidence = binding.capture(self.root, identity(202))
        # A budget of one worker, so a live peer holding it refuses this controller's join.
        self.patch(loop, "load_settings", return_value=replace(loop.load_settings(), max_total_workers=1))
        self.runner = self.patch(loop, "runner_command", return_value=["fixture"])
        self.constructor = self.patch(loop, "ReproseController")
        self.events = []

    def patch(self, target, name, **kwargs):
        replacement = patch.object(target, name, **kwargs)
        self.addCleanup(replacement.stop)
        return replacement.start()

    def run_campaign(self):
        return loop.join_campaign(self.campaign, harness="codex", workers=1, emit=self.events.append)

    def hold_budget(self):
        controllers.join(PEER, self.campaign_id, harness="claude", pid=101, workers=1, max_total_workers=1,
                         stale_seconds=60.0)

    def assert_refused_without_a_row(self, result):
        self.assertEqual(result["stop_reason"], "lane-budget")
        self.assertEqual(result["holders"], [{"owner": PEER, "workers": 1, "campaign_id": self.campaign_id}])
        self.assertNotIn("files_claimed", result)
        self.assertEqual(self.events, [result])
        self.assertIsNone(controllers.get(CONTROLLER))
        self.assertEqual([(task.state, task.claimed_at) for task in tasks.listing(self.campaign_id)],
                         [("ready", None)])
        self.constructor.assert_not_called()

    def assert_joined_and_ended(self, reason):
        """The controller's row records the launch binding it joined with, and its end."""

        row = controllers.get(CONTROLLER)
        assert row is not None
        self.assertEqual(row["launcher_binding"], self.evidence)
        self.assertEqual((row["state"], row["stop_reason"]), ("ended", reason))

    def test_lane_budget_refusal_carries_bound_no_controller_evidence(self):
        self.hold_budget()
        result = self.run_campaign()
        self.assert_refused_without_a_row(result)
        self.assertTrue(result["before_controller_creation"])
        self.assertEqual(result["launcher_binding"], self.evidence)

    def test_constructor_refusal_never_claims_no_controller_creation(self):
        self.constructor.side_effect = steps.ControllerStop("constructor-refused")
        result = self.run_campaign()
        self.assertEqual(result["stop_reason"], "constructor-refused")
        self.assertNotIn("files_claimed", result)
        self.assertNotIn("before_controller_creation", result)
        self.assertNotIn("launcher_binding", result)
        self.constructor.assert_called_once()
        self.assert_joined_and_ended("constructor-refused")

    def test_constructor_argument_refusal_is_already_past_the_boundary(self):
        self.runner.side_effect = steps.ControllerStop("runner-missing")
        result = self.run_campaign()
        self.assertEqual(result["stop_reason"], "runner-missing")
        self.assertNotIn("before_controller_creation", result)
        self.assertNotIn("launcher_binding", result)
        self.constructor.assert_not_called()
        self.assert_joined_and_ended("runner-missing")

    def test_generic_error_does_not_create_a_successful_no_work_proof(self):
        self.constructor.side_effect = RuntimeError("fixture unexpected construction error")
        with self.assertRaisesRegex(RuntimeError, "unexpected construction error"):
            self.run_campaign()
        self.assertEqual([event["event"] for event in self.events], ["controller-start"])
        self.assert_joined_and_ended("run-failed")

    def test_unbound_foreground_refusal_does_not_claim_launch_identity(self):
        self.patch(binding, "_CAPTURED", new=None)
        self.hold_budget()
        result = self.run_campaign()
        self.assert_refused_without_a_row(result)
        self.assertNotIn("before_controller_creation", result)
        self.assertNotIn("launcher_binding", result)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.controllers.cooperative_loop",
        "kaizen_components.reprose_engine.controllers.cooperative_loop_steps",
        "kaizen_components.reprose_engine.controllers.launcher_binding",
        "kaizen_components.reprose_engine.controllers.launcher_recovery",
        "kaizen_components.reprose_engine.database.controllers",
    ],
}
