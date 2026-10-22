"""Focused configuration and runner-override tests with no provider execution."""

from __future__ import annotations

import argparse
import copy
import os
import sys
import tempfile
import tomllib
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from kaizen_components import configuration_settings
from kaizen_components.reprose_engine import settings


WORK_ROOT = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"]) / "reprose_settings_fixtures"
CONFIGURATION = """[reprose_engine]
max_total_workers = 36
call_timeout_seconds = 900
task_timeout_seconds = 3000
max_repairs = 2
provider_failure_limit = 5
automatic_relaunch_limit = 1
refresh_ms = 1000
history_limit = 20
heartbeat_seconds = 60
stale_seconds = 1800
[reprose_engine.codex]
enabled = true
runner_model = "gpt-5.6-terra"
runner_effort = "high"
controller_model = "gpt-6-astra"
controller_effort = "high"
max_workers_per_controller = 6
[reprose_engine.claude]
enabled = true
runner_model = "claude-opus-5"
runner_effort = "high"
controller_model = "claude-opus-5-5"
controller_effort = "high"
max_workers_per_controller = 6
"""


def fixture_document(tree: dict) -> configuration_settings.ConfigurationDocument:
    return configuration_settings.ConfigurationDocument(
        ROOT / "configuration.toml", b"", tree, {}
    )


class SettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tree = tomllib.loads(CONFIGURATION)
        self.values = self.tree["reprose_engine"]
        self.reader = patch.object(
            configuration_settings, "document", side_effect=lambda: fixture_document(self.tree)
        )
        self.reader.start()
        self.addCleanup(self.reader.stop)

    def test_declared_values_and_provider_selection(self) -> None:
        actual = settings.load_settings()
        for field in (
            "max_total_workers", "call_timeout_seconds", "task_timeout_seconds", "max_repairs",
            "provider_failure_limit", "automatic_relaunch_limit", "refresh_ms", "history_limit",
            "heartbeat_seconds", "stale_seconds",
        ):
            self.assertEqual(getattr(actual, field), self.values[field])
        self.assertEqual(actual.provider("codex").runner_model, "gpt-5.6-terra")
        self.assertEqual(actual.provider("claude").runner_model, "claude-opus-5")
        self.assertEqual(actual.require_provider("codex").runner_effort, "high")

    def test_settings_and_provider_are_immutable(self) -> None:
        actual = settings.load_settings()
        # Each assignment goes through setattr, the attribute assignment a frozen dataclass refuses.
        with self.assertRaises(FrozenInstanceError):
            setattr(actual, "max_repairs", 8)
        with self.assertRaises(FrozenInstanceError):
            setattr(actual.codex, "enabled", False)

    def test_provider_roles_are_required_independent_and_strict(self) -> None:
        fields = ("runner_model", "runner_effort", "controller_model", "controller_effort")
        for provider in ("codex", "claude"):
            table = self.values[provider]
            for field in fields:
                with self.subTest(provider=provider, field=field):
                    retained = table.pop(field)
                    try:
                        with self.assertRaisesRegex(settings.SettingsError, provider + "." + field):
                            settings.load_settings()
                    finally:
                        table[field] = retained
            for unsupported in ("model", "effort"):
                table[unsupported] = "unsupported"
                try:
                    with self.assertRaisesRegex(settings.SettingsError, "unsupported"):
                        settings.load_settings()
                finally:
                    del table[unsupported]
            table["controller_model"] = "external-orchestrator"
            table["controller_effort"] = "max"
            resolved = settings.resolve_runner(provider, argparse.Namespace())
            self.assertEqual(resolved.runner_model, table["runner_model"])
            self.assertEqual(resolved.runner_effort, table["runner_effort"])
            selected = settings.load_settings().provider(provider)
            self.assertEqual((selected.controller_model, selected.controller_effort),
                             ("external-orchestrator", "max"))
            for field in ("controller_model", "controller_effort"):
                for invalid in (None, "", " ", "x\nflag", True):
                    retained = table[field]
                    table[field] = invalid
                    try:
                        with self.assertRaisesRegex(settings.SettingsError, field):
                            settings.load_settings()
                    finally:
                        table[field] = retained

    def test_missing_top_level_and_provider_fields_refuse(self) -> None:
        for field in tuple(self.values):
            with self.subTest(field=field):
                retained = self.values.pop(field)
                try:
                    with self.assertRaisesRegex(settings.SettingsError, f"reprose_engine.{field}"):
                        settings.load_settings()
                finally:
                    self.values[field] = retained
        for field in tuple(self.values["codex"]):
            with self.subTest(provider_field=field):
                retained = self.values["codex"].pop(field)
                try:
                    with self.assertRaisesRegex(settings.SettingsError, f"reprose_engine.codex.{field}"):
                        settings.load_settings()
                finally:
                    self.values["codex"][field] = retained

    def test_unknown_top_level_and_provider_fields_refuse(self) -> None:
        for location in (self.values, self.values["claude"]):
            location["speling"] = 5
            with self.assertRaisesRegex(settings.SettingsError, "speling"):
                settings.load_settings()
            del location["speling"]

    def test_missing_or_wrong_shaped_tables_refuse(self) -> None:
        for invalid in (None, [], "bad", 1):
            with self.subTest(invalid=invalid):
                self.tree["reprose_engine"] = invalid
                with self.assertRaises(settings.SettingsError):
                    settings.load_settings()
        self.tree["reprose_engine"] = self.values
        for name in ("codex", "claude"):
            retained = self.values[name]
            self.values[name] = []
            with self.assertRaisesRegex(settings.SettingsError, name):
                settings.load_settings()
            self.values[name] = retained

    def test_positive_integer_fields_reject_bool_zero_float_and_strings(self) -> None:
        for field in ("max_total_workers", "provider_failure_limit", "history_limit", "refresh_ms"):
            retained = self.values[field]
            for invalid in (True, False, 0, -1, 1.5, "5", None):
                with self.subTest(field=field, invalid=invalid):
                    self.values[field] = invalid
                    with self.assertRaisesRegex(settings.SettingsError, field):
                        settings.load_settings()
            self.values[field] = retained

    def test_nonnegative_limits_accept_zero_but_not_bool_or_negative(self) -> None:
        for field in ("max_repairs", "automatic_relaunch_limit"):
            for invalid in (True, -1, 0.5):
                self.values[field] = invalid
                with self.assertRaisesRegex(settings.SettingsError, field):
                    settings.load_settings()
            self.values[field] = 0
            self.assertEqual(getattr(settings.load_settings(), field), 0)

    def test_timeout_fields_reject_nonfinite_nonpositive_and_bool(self) -> None:
        for field in ("call_timeout_seconds", "task_timeout_seconds", "heartbeat_seconds", "stale_seconds"):
            retained = self.values[field]
            for invalid in (True, 0, -1, float("nan"), float("inf"), -float("inf"), "60", 10 ** 400):
                with self.subTest(field=field, invalid=str(invalid)):
                    self.values[field] = invalid
                    with self.assertRaisesRegex(settings.SettingsError, field):
                        settings.load_settings()
            self.values[field] = retained

    def test_timer_history_and_stale_relationship_bounds(self) -> None:
        for field, invalid in (
            ("refresh_ms", 99), ("refresh_ms", 2_147_483_648),
            ("history_limit", 1001), ("stale_seconds", 60), ("stale_seconds", 59),
        ):
            retained = self.values[field]
            self.values[field] = invalid
            with self.assertRaisesRegex(settings.SettingsError, field):
                settings.load_settings()
            self.values[field] = retained

    def test_failure_action_is_no_longer_a_setting(self) -> None:
        self.assertFalse(hasattr(settings.load_settings(), "failure_action"))
        for retired in ("pause_campaign", "defer"):
            self.values["failure_action"] = retired
            with self.assertRaisesRegex(settings.SettingsError, "failure_action"):
                settings.load_settings()

    def test_provider_fields_are_typed_without_model_catalog(self) -> None:
        provider = self.values["codex"]
        for field, invalid in (
            ("enabled", 1), ("enabled", "true"), ("max_workers_per_controller", True),
            ("max_workers_per_controller", 0), ("runner_model", ""), ("runner_model", " \t"),
            ("runner_model", "m\nflag"), ("runner_effort", None), ("runner_effort", ""),
        ):
            retained = provider[field]
            provider[field] = invalid
            with self.assertRaisesRegex(settings.SettingsError, field):
                settings.load_settings()
            provider[field] = retained
        provider["runner_model"] = "owner-selected-future-model"
        provider["runner_effort"] = "owner-selected-effort"
        self.assertEqual(settings.load_settings().codex.runner_model, "owner-selected-future-model")

    def test_unknown_or_disabled_provider_refuses_before_resolution(self) -> None:
        with self.assertRaisesRegex(settings.SettingsError, "provider"):
            settings.require_provider("unsupported")
        self.values["codex"]["enabled"] = False
        actual = settings.load_settings()
        self.assertFalse(actual.provider("codex").enabled)
        with self.assertRaisesRegex(settings.SettingsError, "codex.enabled"):
            actual.require_provider("codex")
        args = argparse.Namespace(runner_model="explicit", unrelated="untouched")
        before = copy.deepcopy(vars(args))
        with self.assertRaisesRegex(settings.SettingsError, "codex.enabled"):
            settings.resolve_runner("codex", args)
        self.assertEqual(vars(args), before)

    def test_unset_runner_values_resolve_and_unrelated_values_survive(self) -> None:
        args = argparse.Namespace(runner_model=None, runner_effort=None, scratch="not-touched")
        self.assertIs(settings.resolve_runner("codex", args), args)
        self.assertEqual(vars(args), {
            "runner_model": "gpt-5.6-terra", "runner_effort": "high", "scratch": "not-touched",
            "call_timeout": 900, "max_repairs": 2, "failure_limit": 5,
        })

    def test_explicit_runner_values_win_including_zero_repairs(self) -> None:
        args = argparse.Namespace(
            runner_model="custom", runner_effort="custom", call_timeout=123.5, max_repairs=0, failure_limit=2,
        )
        before = vars(args).copy()
        settings.resolve_runner("claude", args)
        self.assertEqual(vars(args), before)

    def test_invalid_overrides_do_not_partially_mutate_namespace(self) -> None:
        for name, invalid in (
            ("runner_model", ""), ("runner_effort", " "), ("call_timeout", float("nan")),
            ("max_repairs", True), ("max_repairs", -1), ("failure_limit", 0),
        ):
            args = argparse.Namespace(runner_model=None, runner_effort=None, scratch="held")
            setattr(args, name, invalid)
            before = vars(args).copy()
            with self.assertRaises(settings.SettingsError) as caught:
                settings.resolve_runner("codex", args)
            self.assertIn("configuration.toml", caught.exception.required_action)
            self.assertIn("--" + name.replace("_", "-"), caught.exception.required_action)
            self.assertEqual(vars(args), before)

    def test_next_resolution_uses_updated_snapshot(self) -> None:
        first = settings.load_settings()
        self.values["codex"]["runner_model"] = "new-model"
        self.values["max_repairs"] = 0
        second = settings.load_settings()
        self.assertEqual(first.codex.runner_model, "gpt-5.6-terra")
        self.assertEqual(second.codex.runner_model, "new-model")
        self.assertEqual(second.max_repairs, 0)


class SettingsFileTests(unittest.TestCase):
    def test_real_file_changes_apply_on_next_read_and_invalid_toml_refuses(self) -> None:
        work_root = WORK_ROOT.resolve()
        work_root.relative_to((ROOT / "work").resolve())
        existed = work_root.exists()
        work_root.mkdir(parents=True, exist_ok=True)
        try:
            with tempfile.TemporaryDirectory(prefix="file-read-", dir=work_root) as temporary:
                source = Path(temporary) / "configuration.toml"
                source.write_text(CONFIGURATION, encoding="utf-8", newline="\n")
                with patch.object(configuration_settings, "source", return_value=source):
                    configuration_settings.forget()
                    self.assertEqual(settings.load_settings().codex.runner_model, "gpt-5.6-terra")
                    source.write_text(CONFIGURATION.replace("gpt-5.6-terra", "custom-choice"), encoding="utf-8", newline="\n")
                    self.assertEqual(settings.load_settings().codex.runner_model, "custom-choice")
                    source.write_text("[reprose_engine", encoding="utf-8", newline="\n")
                    with self.assertRaises(settings.SettingsError) as caught:
                        settings.load_settings()
                    self.assertIn("repair", caught.exception.required_action)
                    source.unlink()
                    with self.assertRaises(settings.SettingsError):
                        settings.load_settings()
        finally:
            configuration_settings.forget()
            if not existed:
                work_root.rmdir()


if __name__ == "__main__":
    unittest.main()


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'filesystem',
    'subjects': ['kaizen_components.reprose_engine.settings', 'kaizen_components.configuration_settings'],
}
