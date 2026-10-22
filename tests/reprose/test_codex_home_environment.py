"""Codex launch resolves existing authentication state without changing the parent's environment."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "filesystem", "subjects": [
    "kaizen_components.reprose_engine.runners.codex_runner"]}

from pathlib import Path
import unittest
from unittest import mock

from kaizen_components.reprose_engine.runners import codex_runner
from tests.reprose import conformance_fixture as fx


class CodexHome(unittest.TestCase):
    def setUp(self):
        self.root = fx.scratch(self, "codex-home-")
        self.runtime = mock.Mock(runtime_root=self.root / "runtime", runtime_home=self.root / "runtime/home",
                                 runtime_temp=self.root / "runtime/temp", refusal=None)

    def environment(self, parent):
        with mock.patch.object(codex_runner, "os", mock.Mock(environ=parent)):
            return codex_runner.CodexRunner._child_environment(self.runtime)

    def test_explicit_home_is_preserved_and_private_state_stays_isolated(self):
        parent = {"CODEX_HOME": str(self.root / "owner-configured"), "PATH": "unchanged"}
        child = self.environment(parent)
        self.assertEqual(child["CODEX_HOME"], parent["CODEX_HOME"])
        self.assertEqual(child["CODEX_SQLITE_HOME"], str(self.runtime.runtime_home))
        self.assertEqual(child["TEMP"], str(self.runtime.runtime_temp))
        self.assertEqual(child["PATH"], "unchanged")
        self.assertEqual(set(parent), {"CODEX_HOME", "PATH"})

    def test_missing_override_resolves_existing_current_user_state_only_in_child(self):
        home = self.root / ".codex"
        home.mkdir()
        parent = {"PATH": "unchanged"}
        with mock.patch.object(Path, "home", return_value=self.root):
            child = self.environment(parent)
        self.assertEqual(Path(child["CODEX_HOME"]), home)
        self.assertEqual(parent, {"PATH": "unchanged"})
        self.assertEqual(child["PATH"], "unchanged")

    def test_missing_default_home_refuses_without_creating_account_state(self):
        with mock.patch.object(Path, "home", return_value=self.root):
            with self.assertRaisesRegex(codex_runner.CodexRunnerRefusal, "CODEX_HOME"):
                self.environment({})
        self.assertFalse((self.root / ".codex").exists())


if __name__ == "__main__":
    unittest.main()
