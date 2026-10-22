"""Claude discovery handles stale shells without changing process or saved PATH."""

from argparse import Namespace
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from kaizen_components.reprose_engine import provider_executable as selection
from kaizen_components.reprose_engine.controllers import controller_transports
from kaizen_components.reprose_engine.runners import claude_runner


class ClaudeExecutableTests(unittest.TestCase):
    def setUp(self):
        base = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"])
        base.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(prefix="claude-discovery-", dir=base)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.environment = patch.dict(os.environ, {"USERPROFILE": str(self.root), "PATH": ""}, clear=True)
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.windows = patch.object(selection, "_IS_WINDOWS", True)
        self.windows.start()
        self.addCleanup(self.windows.stop)
        self.registry = patch.object(selection, "_registry_paths", return_value=[]).start()
        self.addCleanup(patch.stopall)
        selection._version_for_identity.cache_clear()
        self.addCleanup(selection._version_for_identity.cache_clear)
        self.versions = {}
        self.probe = patch.object(selection, "_version_output", side_effect=self.version).start()

    def executable(self, directory, version):
        path = self.root / directory / "claude.exe"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fixture executable")
        self.versions[str(path.resolve())] = version
        return path

    def version(self, path):
        return 0, f"{self.versions[path]} (Claude Code)\n".encode(), b""

    def test_new_native_install_beats_stale_session_without_changing_environment(self):
        old = self.executable("winget", "2.1.268")
        native = self.executable(".local/bin", "2.1.281")
        os.environ["PATH"] = str(old.parent)
        before = dict(os.environ)
        result = selection.resolve_claude()
        self.assertEqual((result.path, result.version, result.source),
                         (str(native.resolve()), "2.1.281", "native-install"))
        self.assertEqual(os.environ, before)
        self.assertEqual(result.as_dict()["path"], str(native.resolve()))

    def test_current_registry_install_beats_inherited_path(self):
        old = self.executable("winget", "2.1.268")
        updated = self.executable("custom install", "2.1.282")
        os.environ["PATH"] = str(old.parent)
        self.registry.return_value = [(str(updated.parent), "user-path")]
        result = selection.resolve_claude()
        self.assertEqual((result.path, result.source), (str(updated.resolve()), "user-path"))

    def test_newer_path_binary_wins_over_older_native_binary(self):
        self.executable(".local/bin", "2.1.281")
        latest = self.executable("winget", "2.1.290")
        os.environ["PATH"] = str(latest.parent)
        self.assertEqual(selection.resolve_claude().path, str(latest.resolve()))

    def test_same_version_prefers_native_and_duplicate_paths_probe_once(self):
        native = self.executable(".local/bin", "2.1.281")
        os.environ["PATH"] = str(native.parent)
        self.registry.return_value = [(str(native.parent), "user-path")]
        result = selection.resolve_claude()
        self.assertEqual(result.source, "native-install")
        self.probe.assert_called_once_with(str(native.resolve()))

    def test_explicit_pin_is_authoritative_even_when_another_install_is_newer(self):
        pinned = self.executable("explicit", "2.1.280")
        self.executable(".local/bin", "2.1.281")
        os.environ[selection.CLAUDE_EXECUTABLE_ENV] = str(pinned)
        result = selection.resolve_claude()
        self.assertEqual((result.path, result.source), (str(pinned.resolve()), "launch-pin"))
        self.probe.assert_called_once_with(str(pinned.resolve()))
        self.registry.assert_not_called()

    def test_missing_or_relative_pin_does_not_silently_fall_back(self):
        self.executable(".local/bin", "2.1.281")
        for pin in ("", "claude.exe", str(self.root / "missing.exe")):
            with self.subTest(pin=pin):
                os.environ[selection.CLAUDE_EXECUTABLE_ENV] = pin
                with self.assertRaises(selection.ProviderExecutableError):
                    selection.resolve_claude()
        self.probe.assert_not_called()

    def test_broken_candidate_is_reported_with_working_fallback(self):
        native = self.executable(".local/bin", "2.1.281")
        fallback = self.executable("winget", "2.1.268")
        os.environ["PATH"] = str(fallback.parent)
        def probe(path):
            if path == str(native.resolve()):
                raise subprocess.TimeoutExpired(path, 5)
            return self.version(path)
        self.probe.side_effect = probe
        result = selection.resolve_claude()
        self.assertEqual(result.path, str(fallback.resolve()))
        self.assertIn("TimeoutExpired", result.warnings[0])

    def test_non_claude_output_nonzero_and_oversized_response_are_refused(self):
        self.executable(".local/bin", "2.1.281")
        for reply in ((0, b"other tool 2.1.281", b""), (1, b"", b"error"),
                      (0, b"x" * 4097, b"")):
            with self.subTest(reply=reply[0:1]):
                self.probe.side_effect = None
                self.probe.return_value = reply
                with self.assertRaisesRegex(selection.ProviderExecutableError, "Install or repair"):
                    selection.resolve_claude()

    def test_binary_replacement_invalidates_cached_version(self):
        native = self.executable(".local/bin", "2.1.281")
        self.assertEqual(selection.resolve_claude().version, "2.1.281")
        self.assertEqual(selection.resolve_claude().version, "2.1.281")
        self.probe.assert_called_once()
        native.write_bytes(b"updated fixture executable")
        self.versions[str(native.resolve())] = "2.1.282"
        self.assertEqual(selection.resolve_claude().version, "2.1.282")
        self.assertEqual(self.probe.call_count, 2)

    def test_relative_path_entries_and_current_directory_are_ignored(self):
        self.assertIsNone(selection._path_candidate(".;relative;;"))
        self.probe.assert_not_called()

    def test_missing_install_reports_action(self):
        with self.assertRaisesRegex(selection.ProviderExecutableError, selection.CLAUDE_EXECUTABLE_ENV):
            selection.resolve_claude()

    def test_posix_uses_path_without_windows_discovery(self):
        executable = self.executable("bin", "2.1.281")
        os.environ["PATH"] = str(executable.parent)
        with patch.object(selection, "_IS_WINDOWS", False), \
                patch.object(selection.shutil, "which", return_value=str(executable)):
            self.assertEqual(selection.resolve_claude().source, "inherited-path")
        self.registry.assert_not_called()

    def test_controller_and_runner_choose_the_same_pinned_executable(self):
        chosen = self.executable("chosen", "2.1.281")
        os.environ[selection.CLAUDE_EXECUTABLE_ENV] = str(chosen)
        args = Namespace(scratch=str(self.root / "scratch"), usage_log=None,
                         campaign_root=str(self.root), stock_system_prompt=True)
        with patch.object(claude_runner, "resolve_runner", return_value=args):
            runner = claude_runner.ClaudeRunner(args)
        self.assertEqual(runner.executable, controller_transports.executable_for("claude"))
        self.assertEqual(runner.executable, str(chosen.resolve()))
        self.probe.assert_called_once()

    def test_codex_base_initialization_never_resolves_claude(self):
        class CodexBase(claude_runner.ClaudeRunner):
            provider_name = "codex"
        args = Namespace(scratch=str(self.root / "scratch"), usage_log=None,
                         campaign_root=str(self.root), stock_system_prompt=True)
        with patch.object(claude_runner, "resolve_runner", return_value=args), \
                patch.object(claude_runner, "resolve_claude") as resolve:
            CodexBase(args)
        resolve.assert_not_called()

    def test_missing_executable_fails_before_scratch_is_created(self):
        args = Namespace(scratch=str(self.root / "scratch"), campaign_root=str(self.root))
        with patch.object(claude_runner, "resolve_runner", return_value=args):
            with self.assertRaises(selection.ProviderExecutableError):
                claude_runner.ClaudeRunner(args)
        self.assertFalse(Path(args.scratch).exists())


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.reprose_engine.provider_executable",
                 "kaizen_components.reprose_engine.controllers.controller_transports",
                 "kaizen_components.reprose_engine.runners.claude_runner"],
}


if __name__ == "__main__":
    unittest.main()
