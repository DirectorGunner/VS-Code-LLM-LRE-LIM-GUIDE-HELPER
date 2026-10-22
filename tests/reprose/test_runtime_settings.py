"""Runner and worker budget configuration checks without provider execution."""

from __future__ import annotations

import argparse
import io
import os
import tempfile
import tomllib
from typing import Any
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.reprose import test_settings
from kaizen_components import configuration_settings
from kaizen_components.reprose_engine import settings
from kaizen_components.reprose_engine.coordination.scheduler_settings import SchedulerSettings
from kaizen_components.reprose_engine.runners import claude_runner, codex_runner
from kaizen_components.reprose_engine.database import campaigns as campaign_rows, controllers


FIXTURES = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"])


class RuntimeFixture(unittest.TestCase):
    def setUp(self) -> None:
        self.tree = tomllib.loads(test_settings.CONFIGURATION)
        self.values = self.tree["reprose_engine"]
        selected = patch.object(
            configuration_settings, "document",
            side_effect=lambda: test_settings.fixture_document(self.tree),
        )
        selected.start()
        self.addCleanup(selected.stop)


class WorkerResolutionTests(RuntimeFixture):
    def test_provider_defaults_and_explicit_values_fit_both_caps(self) -> None:
        self.values["codex"]["max_workers_per_controller"] = 3
        self.assertEqual(settings.resolve_workers("codex", None), 3)
        self.assertEqual(settings.resolve_workers("codex", 2), 2)
        with self.assertRaises(settings.SettingsError):
            settings.resolve_workers("codex", 4)
        self.values["max_total_workers"] = 2
        self.assertEqual(settings.resolve_workers("codex", None), 2)
        with self.assertRaises(settings.SettingsError):
            settings.resolve_workers("codex", 3)

    def test_neutral_workers_use_total_cap_without_provider_enable_requirement(self) -> None:
        self.values["codex"]["enabled"] = False
        self.values["claude"]["enabled"] = False
        self.assertEqual(settings.resolve_workers(None, None), 6)
        self.assertEqual(settings.resolve_workers(None, 36), 36)
        with self.assertRaises(settings.SettingsError):
            settings.resolve_workers(None, 37)
        with self.assertRaisesRegex(settings.SettingsError, "enabled"):
            settings.resolve_workers("codex", 1)

    def test_scheduler_defaults_track_file_and_overrides_are_validated(self) -> None:
        self.assertEqual(SchedulerSettings().workers, 6)
        self.assertEqual(SchedulerSettings().task_timeout, 3000)
        self.values["task_timeout_seconds"] = 18.5
        self.values["max_total_workers"] = 2
        actual = SchedulerSettings()
        self.assertEqual((actual.workers, actual.task_timeout), (2, 18.5))
        explicit = SchedulerSettings(workers=1, task_timeout=7.5)
        self.assertEqual((explicit.workers, explicit.task_timeout), (1, 7.5))
        # Values of any type, which the settings refuse.
        workers: Any
        timeout: Any
        for workers in (True, 0, -1, 3, 1.5):
            with self.assertRaises(settings.SettingsError):
                SchedulerSettings(workers=workers)
        for timeout in (False, 0, -1, float("nan"), float("inf"), "10"):
            with self.assertRaises(settings.SettingsError):
                SchedulerSettings(task_timeout=timeout)


class RunnerEntryTests(RuntimeFixture):
    def test_direct_entry_defaults_and_explicit_overrides_reach_constructor(self) -> None:
        for module, runner_name, provider in (
            (claude_runner, "ClaudeRunner", "claude"),
            (codex_runner, "CodexRunner", "codex"),
        ):
            with self.subTest(provider=provider), patch.object(module, runner_name) as constructor:
                constructor.return_value.serve.return_value = 0
                self.assertEqual(module.main(["--scratch", str(FIXTURES / "uncreated")]), 0)
                args = constructor.call_args.args[0]
                self.assertEqual(args.runner_model, self.values[provider]["runner_model"])
                self.assertEqual(args.runner_effort, self.values[provider]["runner_effort"])
                self.assertEqual((args.call_timeout, args.max_repairs, args.failure_limit), (900, 2, 5))
                self.assertEqual(module.main([
                    "--scratch", str(FIXTURES / "uncreated"), "--runner-model", "explicit", "--runner-effort", "custom",
                    "--call-timeout", "9", "--max-repairs", "0", "--failure-limit", "3",
                ]), 0)
                args = constructor.call_args.args[0]
                self.assertEqual((args.runner_model, args.runner_effort), ("explicit", "custom"))
                self.assertEqual((args.call_timeout, args.max_repairs, args.failure_limit), (9, 0, 3))

    def test_disabled_and_invalid_entries_do_not_construct_or_create_scratch(self) -> None:
        for module, runner_name, provider in (
            (claude_runner, "ClaudeRunner", "claude"),
            (codex_runner, "CodexRunner", "codex"),
        ):
            with self.subTest(provider=provider), patch.object(module, runner_name) as constructor:
                with patch.object(module.sys, "stderr", new_callable=io.StringIO) as errors:
                    self.values[provider]["enabled"] = False
                    self.assertEqual(module.main(["--scratch", str(FIXTURES / "uncreated"), "--runner-model", "override"]), 2)
                    self.assertIn(provider + ".enabled", errors.getvalue())
                    self.values[provider]["enabled"] = True
                    self.assertEqual(module.main(["--scratch", str(FIXTURES / "uncreated"), "--call-timeout", "nan"]), 2)
                    self.assertIn("--call-timeout", errors.getvalue())
                constructor.assert_not_called()

    def test_direct_constructor_checks_provider_before_scratch_write(self) -> None:
        root = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"])
        args = argparse.Namespace(scratch=str(root / "runtime-settings-scratch"),
                                  campaign_root=str(root / "runtime-settings-campaign"))
        self.values["claude"]["enabled"] = False
        self.values["codex"]["enabled"] = False
        with patch.object(Path, "mkdir") as mkdir:
            with self.assertRaises(settings.SettingsError):
                claude_runner.ClaudeRunner(args)
            with patch.object(codex_runner.CodexRunner, "_preflight_scratch"):
                with self.assertRaises(settings.SettingsError):
                    codex_runner.CodexRunner(args)
            mkdir.assert_not_called()


CAMPAIGN = "202610140000_budget_fixture_run"


class WorkerBudgetSettingsTests(RuntimeFixture):
    """The worker budget and the staleness bound come from configuration.toml each time a controller joins; the
    campaign database holds only the controller rows."""

    def setUp(self) -> None:
        super().setUp()
        work_root = test_settings.WORK_ROOT.resolve()
        work_root.relative_to((test_settings.ROOT / "work").resolve())
        existed = work_root.exists()
        work_root.mkdir(parents=True, exist_ok=True)
        if not existed:
            self.addCleanup(work_root.rmdir)
        self.temporary = tempfile.TemporaryDirectory(prefix="budget-", dir=work_root)
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / "db" / "reprose.db"
        campaign_rows.register(CAMPAIGN, "budget_fixture", "fixture", None, [(0, "fixture/a.md", None)],
                               path=self.path)

    def join(self, controller_id: str, workers: int) -> dict:
        harness, pid = controller_id.split("-")
        return controllers.join(controller_id, CAMPAIGN, harness=harness, pid=int(pid), workers=workers,
                                path=self.path)

    def rows(self) -> list[tuple]:
        return [(row["controller_id"], row["workers"], row["state"]) for row in controllers.listing(path=self.path)]

    def test_the_budget_comes_from_configuration_when_a_controller_joins(self) -> None:
        self.values["max_total_workers"] = 2
        first = self.join("codex-101", 2)
        self.assertEqual((first["budget"], first["held"]), (2, 2))
        with self.assertRaises(controllers.BudgetDenied) as denied:
            self.join("claude-102", 1)
        self.assertEqual((denied.exception.detail["budget"], denied.exception.detail["available"]), (2, 0))
        self.assertIn("configuration.toml", denied.exception.detail["required_action"])
        self.assertEqual(self.rows(), [("codex-101", 2, "running")])

    def test_lowering_the_budget_keeps_live_controllers_and_their_heartbeats(self) -> None:
        self.join("codex-101", 4)
        self.values["max_total_workers"] = 2
        with self.assertRaises(controllers.BudgetDenied):
            self.join("claude-102", 1)
        beat = controllers.heartbeat("codex-101", path=self.path)
        self.assertEqual((beat["state"], beat["stop_requested"]), ("running", False))
        self.assertEqual(self.rows(), [("codex-101", 4, "running")])
        self.values["max_total_workers"] = 5
        self.assertEqual(self.join("claude-102", 1)["held"], 5)

    def test_the_staleness_setting_decides_which_controllers_count_against_the_budget(self) -> None:
        self.values["max_total_workers"] = 1
        with patch.object(controllers, "now", return_value=100.0):
            self.join("codex-101", 1)
        self.values["heartbeat_seconds"] = 10
        self.values["stale_seconds"] = 80
        with patch.object(controllers, "now", return_value=150.0):
            with self.assertRaises(controllers.BudgetDenied):
                self.join("claude-102", 1)
            self.values["stale_seconds"] = 40
            self.assertEqual(self.join("claude-102", 1)["held"], 1)
        self.assertEqual(sorted(self.rows()), [("claude-102", 1, "running"), ("codex-101", 1, "running")])

    def test_an_invalid_budget_refuses_a_join_and_writes_nothing(self) -> None:
        self.join("codex-101", 1)
        before = self.rows()
        self.values["max_total_workers"] = False
        with self.assertRaises(settings.SettingsError):
            self.join("claude-102", 1)
        self.assertEqual(self.rows(), before)

    def test_ending_controllers_needs_no_valid_configuration(self) -> None:
        self.join("codex-101", 1)
        self.join("claude-102", 1)
        self.values["max_total_workers"] = False
        for controller_id in ("codex-101", "claude-102"):
            ended = controllers.end(controller_id, "stopped", path=self.path)
            assert ended is not None
            self.assertEqual((ended["state"], ended["stop_reason"]), ("ended", "stopped"))
        self.assertEqual(sorted(self.rows()), [("claude-102", 1, "ended"), ("codex-101", 1, "ended")])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.configuration_settings",
        "kaizen_components.reprose_engine.database.controllers",
        "kaizen_components.reprose_engine.coordination.scheduler_settings",
        "kaizen_components.reprose_engine.runners.claude_runner",
        "kaizen_components.reprose_engine.runners.codex_runner",
        "kaizen_components.reprose_engine.settings",
    ],
}


if __name__ == "__main__":
    unittest.main()
