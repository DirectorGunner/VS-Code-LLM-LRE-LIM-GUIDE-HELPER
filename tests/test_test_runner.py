"""Self-tests that the canonical runner confines scratch to AI/work and rejects an external KAIZEN_TEST_TEMP_ROOT."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lane_manifest import EXTENSION_MODULES, LIVE_MODULES, PLATFORM_MODULES, SLOW_MODULES, lane_modules, root_test_modules, validate_manifest  # noqa: E402
from run_tests import _child_environment, _resolve_test_selection  # noqa: E402
from tests._fixture_isolation import violations  # noqa: E402


REPO_ROOT = Path(__file__).resolve().parents[1]
RUNNER = REPO_ROOT / "tests" / "run_tests.py"
CASE_ROOT = REPO_ROOT / "AI" / "work" / "test-temp" / f"runner-selftest-{os.getpid()}"


class CanonicalTestRunnerTest(unittest.TestCase):
    def test_default_is_only_the_fast_core_lane(self) -> None:
        selected, name = _resolve_test_selection([]) or ([], "")
        self.assertEqual(name, "core")
        self.assertEqual(selected, list(lane_modules("core")))
        self.assertIn("test_schema", selected)
        self.assertIn("test_workflow_static", selected)
        self.assertTrue(set(selected).isdisjoint(PLATFORM_MODULES | SLOW_MODULES | LIVE_MODULES | EXTENSION_MODULES))

    def test_expensive_and_unreleased_lanes_are_explicit(self) -> None:
        for lane in ("slow", "live", "extension"):
            selected, name = _resolve_test_selection(["--lane", lane]) or ([], "")
            self.assertEqual(name, lane)
            self.assertEqual(selected, list(lane_modules(lane)))
        self.assertEqual(lane_modules("extension"), ("extension.test_build_vsix",))
        self.assertIn("test_session_drive", lane_modules("slow"))

    def test_the_core_lane_carries_the_named_slow_module_proofs(self) -> None:
        """R8-3: 2.1's and 2.6's proofs all lived in SLOW_MODULES, so "core lane green" proved neither.

        Promotion is by selector, not by module, and every one was measured through the runner first:
        the two parity classes 0.001s, the coverage matrix 0.444s, the schema-advancement proof 2.919s
        -- +3.4s on a 231s lane. Their host modules stay slow because wholesale they cost 90.7s, 53.5s
        and 41.8s, which is +81% for proofs a fraction of them carry.
        """
        core = set(lane_modules("core"))
        for selector in (
            "test_cli_wiring.ParityTest",
            "test_cli_wiring.RegistryParityTest",
            "test_op_coverage.OpCoverageTest.test_every_alias_op_is_exercised_by_the_suite",
            "test_db_backup.BackupWithoutSchemaAdvancementTest",
        ):
            with self.subTest(selector=selector):
                self.assertIn(selector, core)
        self.assertTrue(SLOW_MODULES.issuperset({"test_cli_wiring", "test_op_coverage", "test_db_backup"}))

    def test_unclassified_module_fails_closed(self) -> None:
        with mock.patch("lane_manifest.root_test_modules", return_value=root_test_modules() | {"test_unclassified"}):
            with self.assertRaisesRegex(RuntimeError, "unclassified"):
                validate_manifest()

    def test_ambient_live_gate_is_honored_only_by_explicit_live_lane(self) -> None:
        with mock.patch.dict(os.environ, {"KAIZEN_RUN_LIVE": "1"}):
            self.assertNotIn("KAIZEN_RUN_LIVE", _child_environment("core"))
            self.assertNotIn("KAIZEN_RUN_LIVE", _child_environment("slow"))
            self.assertNotIn("KAIZEN_RUN_LIVE", _child_environment("explicit unittest selection"))
            self.assertEqual(_child_environment("core+live")["KAIZEN_RUN_LIVE"], "1")

    def test_targeted_unittest_selection_remains_supported(self) -> None:
        selected, name = _resolve_test_selection(["test_skill_context.SkillContextTest"]) or ([], "")
        self.assertEqual(name, "explicit unittest selection")
        self.assertEqual(selected, ["test_skill_context.SkillContextTest"])

    def test_list_lanes_does_not_prepare_test_scratch(self) -> None:
        before = set((REPO_ROOT / "AI" / "work" / "test-temp").glob("python-suite-*"))
        proc = subprocess.run(
            [sys.executable, str(RUNNER), "--list-lanes"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("core", proc.stdout)
        self.assertIn("slow", proc.stdout)
        after = set((REPO_ROOT / "AI" / "work" / "test-temp").glob("python-suite-*"))
        self.assertEqual(after, before)

    def test_imported_child_receives_pinned_workspace_temp_and_cleanup(self) -> None:
        if os.path.lexists(CASE_ROOT):
            self.assertFalse(CASE_ROOT.is_symlink())
            shutil.rmtree(CASE_ROOT)
        CASE_ROOT.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, CASE_ROOT, True)
        env = dict(os.environ)
        env["KAIZEN_TEST_TEMP_ROOT"] = str(CASE_ROOT)
        proc = subprocess.run(
            [sys.executable, str(RUNNER), "_temp_guard_probe.TempGuardProbe"],
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(list(CASE_ROOT.glob("python-suite-*")), [], "the child runner must clean its per-run temp root")

    def test_a_live_path_refusal_in_the_child_aborts_the_run(self) -> None:
        """CODEX G-04's stop condition: a test that reaches a live path aborts the whole program.

        The probe swallows its refusal and reports OK, so unittest's own exit status is 0 and the only
        thing that can fail the run is the hook. The hook has to live in the CHILD: run_tests.py runs
        the suite in a subprocess (``run_tests.py:239-243``), so the guard's ledger never exists in
        this process at all -- which is why the parent-side assertion below is a no-op and a
        parent-side check would have passed while proving nothing.
        """
        proc = subprocess.run(
            [sys.executable, str(RUNNER), "_live_path_probe.LivePathProbe"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        combined = proc.stdout + proc.stderr
        self.assertIn("Ran 1 test", combined, combined)
        self.assertIn("OK", combined, "the probe's own test must pass, or this proves nothing")
        self.assertNotEqual(proc.returncode, 0, combined)
        self.assertIn("reached a live artifact path", combined, combined)
        self.assertIn("AI\\db\\kaizen.db" if os.name == "nt" else "AI/db/kaizen.db", combined, combined)
        self.assertEqual(violations(), (), "the parent recorded nothing; only the child could have failed the run")

    def test_a_child_that_reaches_no_live_path_is_not_aborted(self) -> None:
        """Negative control for the hook: it is inert unless a refusal went unacknowledged."""
        proc = subprocess.run(
            [sys.executable, str(RUNNER), "test_test_runner.CanonicalTestRunnerTest.test_default_is_only_the_fast_core_lane"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        combined = proc.stdout + proc.stderr
        self.assertEqual(proc.returncode, 0, combined)
        self.assertNotIn("reached a live artifact path", combined)

    def test_explicit_root_outside_ai_work_is_rejected_before_child_import(self) -> None:
        env = dict(os.environ)
        env["KAIZEN_TEST_TEMP_ROOT"] = str(REPO_ROOT / "extension" / "test")
        proc = subprocess.run(
            [sys.executable, str(RUNNER), "_temp_guard_probe.TempGuardProbe"],
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("test temp base escaped AI/work", proc.stdout + proc.stderr)
