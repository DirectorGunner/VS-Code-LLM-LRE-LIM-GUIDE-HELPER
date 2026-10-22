"""Validate provider-specific supervisor defaults and bounded relaunch without a provider."""

from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.reprose.test_runtime_settings import FIXTURES, RuntimeFixture
from kaizen_components.reprose_engine import campaign_layout
from kaizen_components.reprose_engine.controllers import succession


class SupervisorSettingsTests(RuntimeFixture):
    def supervise(self, reasons):
        calls = []
        source = succession.SkillSource("fixture", FIXTURES / "source")
        def join(*args, **kwargs):
            calls.append(kwargs)
            reason = reasons[min(len(calls) - 1, len(reasons) - 1)]
            return {"stop_reason": reason}
        def complete(*args, **kwargs):
            done = bool(calls) and reasons[min(len(calls) - 1, len(reasons) - 1)] == "complete"
            return succession.CompletionState(int(done), 1, done)
        # The fixture campaigns folder stands in for the campaigns folder of the project data root. Path.is_file
        # answers True below, so reading the campaign database opens and creates it; it lies in this case's folder.
        temporary = tempfile.TemporaryDirectory(dir=FIXTURES, prefix="supervisor-")
        self.addCleanup(temporary.cleanup)
        with patch.object(succession, "staged_skill_sources", return_value=(source,)), \
                patch.object(succession, "first_campaign_skill", return_value=source.skill), \
                patch.object(campaign_layout, "CAMPAIGNS_ROOT", FIXTURES / "campaigns"):
            with patch.object(Path, "is_file", return_value=True):
                result = succession.supervise_campaigns(
                    staged_root=FIXTURES / "source", campaigns_root=FIXTURES / "campaigns",
                    first_campaign=FIXTURES / "campaigns" / "first", supervisor_lock=FIXTURES / "unused",
                    harness="codex", join=join, completion_probe=complete,
                    database=Path(temporary.name) / "db" / "reprose.db",
                )
        return result, calls

    def test_default_provider_specific_settings_reach_join(self):
        self.values["codex"].update(runner_model="configured-codex", runner_effort="configured-effort",
                                     max_workers_per_controller=3)
        self.values.update(call_timeout_seconds=70, task_timeout_seconds=90,
                           max_repairs=0, provider_failure_limit=2)
        result, calls = self.supervise(["complete"])
        self.assertEqual(result["stop_reason"], "complete")
        first = calls[0]
        self.assertEqual((first["workers"], first["runner_model"], first["runner_effort"]),
                         (3, "configured-codex", "configured-effort"))
        self.assertEqual((first["call_timeout"], first["task_timeout"],
                          first["max_repairs"], first["failure_limit"]), (70, 90, 0, 2))

    def test_relaunch_limit_zero_refuses_any_relaunch(self):
        self.values["automatic_relaunch_limit"] = 0
        result, calls = self.supervise(["blocked"])
        self.assertEqual(len(calls), 1)
        self.assertEqual(result["stop_reason"], "blocked")
        self.assertEqual(result["relaunches"], 0)

    def test_configured_relaunch_limit_is_exact(self):
        self.values["automatic_relaunch_limit"] = 3
        result, calls = self.supervise(["blocked"])
        self.assertEqual(len(calls), 4)
        self.assertEqual(result["relaunches"], 3)
        self.assertTrue(result["owner_ruling_required"])

    def test_paused_campaign_never_auto_relaunches(self):
        self.values["automatic_relaunch_limit"] = 3
        result, calls = self.supervise(["campaign-paused"])
        self.assertEqual(len(calls), 1)
        self.assertEqual(result["stop_reason"], "campaign-paused")

    def test_tool_drift_and_cleanup_refusals_never_relaunch(self):
        for reason in ("tool-hash-drift", "cleanup-unproven", "runner-missing", "stop-file"):
            with self.subTest(reason=reason):
                result, calls = self.supervise([reason])
                self.assertEqual(len(calls), 1)
                self.assertEqual(result["stop_reason"], reason)

    def test_explicit_join_values_are_preserved(self):
        actual = succession.JoinSettings(workers=1, runner_model="explicit", runner_effort="medium",
                                          call_timeout=10, task_timeout=20,
                                          max_repairs=1, failure_limit=1).resolved("codex")
        self.assertEqual((actual.workers, actual.runner_model, actual.runner_effort), (1, "explicit", "medium"))
        self.assertEqual((actual.call_timeout, actual.task_timeout), (10, 20))

    def test_disabled_provider_returns_actionable_refusal_without_join(self):
        self.values["codex"]["enabled"] = False
        result, calls = self.supervise(["complete"])
        self.assertEqual(calls, [])
        self.assertEqual(result["stop_reason"], "settings-invalid")
        self.assertIn("reprose_engine.codex.enabled", result["required_action"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.campaign_layout",
        "kaizen_components.reprose_engine.controllers.succession",
    ],
}


if __name__ == "__main__":
    unittest.main()
