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
from run_tests import _child_environment, _resolve_test_selection, main as _run_main  # noqa: E402
from tests._fixture_isolation import violations  # noqa: E402
from tests import run_backend_tests  # noqa: E402
from kaizen_components.workspace_allocation import (  # noqa: E402
    cleanup_test_context,
    resolve_test_context,
    test_child_environment,
)


REPO_ROOT = Path(__file__).resolve().parents[1]
RUNNER = REPO_ROOT / "tests" / "run_tests.py"
class CanonicalTestRunnerTest(unittest.TestCase):
    @staticmethod
    def _outer_environment() -> dict[str, str]:
        env = dict(os.environ)
        env.pop("KAIZEN_TEST_RUN_ID", None)
        env.pop("KAIZEN_TEST_TEMP_ROOT", None)
        return env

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
        work_root = REPO_ROOT / "AI" / "work"
        before = {path for path in work_root.iterdir() if path.is_dir()}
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
        after = {path for path in work_root.iterdir() if path.is_dir()}
        self.assertEqual(after, before)

    def test_python_overlay_failure_removes_the_just_allocated_outer_run(self) -> None:
        allocated = []
        real_resolve = resolve_test_context

        def record_context(*args, **kwargs):
            context = real_resolve(*args, **kwargs)
            allocated.append(context)
            return context

        with mock.patch.dict(os.environ, self._outer_environment(), clear=True), \
                mock.patch("run_tests.resolve_test_context", side_effect=record_context), \
                mock.patch("run_tests.test_child_environment", side_effect=RuntimeError("injected overlay failure")):
            with self.assertRaisesRegex(RuntimeError, "injected overlay failure"):
                _run_main(["test_test_runner.CanonicalTestRunnerTest.test_default_is_only_the_fast_core_lane"])
        self.assertEqual(len(allocated), 1)
        self.assertTrue(allocated[0].outer)
        self.assertFalse(allocated[0].root.exists(), "overlay failure leaked the outer test run")

    def test_node_runner_override_failures_remove_their_outer_runs(self) -> None:
        node = shutil.which("node")
        if node is None:
            self.skipTest("Node executable is unavailable")
        work_root = REPO_ROOT / "AI" / "work"
        runners = (
            (REPO_ROOT / "tests" / "extension" / "run-tests.mjs", "KAIZEN_EXTENSION_NODE_MODULES"),
            (REPO_ROOT / "tests" / "run-claude-worker-tests.mjs", "KAIZEN_CLAUDE_WORKER_NODE_MODULES"),
        )
        for runner, variable in runners:
            with self.subTest(runner=runner.name):
                before = {path for path in work_root.iterdir() if path.is_dir()}
                env = self._outer_environment()
                env[variable] = "relative/node_modules"
                proc = subprocess.run(
                    [node, str(runner)],
                    cwd=REPO_ROOT,
                    env=env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=30,
                )
                self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                self.assertIn("must be an absolute path", proc.stdout + proc.stderr)
                after = {path for path in work_root.iterdir() if path.is_dir()}
                self.assertEqual(after, before, f"{runner.name} leaked its outer run root")

    def test_backend_held_probe_is_isolated_and_propagates_subject_failures(self) -> None:
        calls = []

        def failed_initialize(command, **kwargs):
            calls.append((tuple(map(str, command)), kwargs))
            return mock.Mock(returncode=7)

        with mock.patch.object(run_backend_tests.subprocess, "run", side_effect=failed_initialize):
            self.assertEqual(run_backend_tests.held_probe(1), 7)
        self.assertEqual(len(calls), 1)
        command, kwargs = calls[0]
        self.assertEqual(command[-1], "K1")
        repository = Path(kwargs["env"]["KAIZEN_REPO_ROOT"])
        self.assertTrue(repository.is_relative_to(Path(os.environ["KAIZEN_TEST_TEMP_ROOT"])))
        self.assertFalse(repository.exists(), "failed held-probe initialization leaked its repository")

        calls.clear()
        outcomes = iter((mock.Mock(returncode=0), mock.Mock(returncode=9)))

        def failed_probe(command, **kwargs):
            calls.append((tuple(map(str, command)), kwargs))
            return next(outcomes)

        with mock.patch.object(run_backend_tests.subprocess, "run", side_effect=failed_probe):
            self.assertEqual(run_backend_tests.held_probe(1), 9)
        self.assertEqual([command[-1] for command, _kwargs in calls[:1]], ["K1"])
        self.assertIn("B6", calls[1][0])
        repository = Path(calls[1][1]["env"]["KAIZEN_REPO_ROOT"])
        self.assertFalse(repository.exists(), "failed held probe leaked its repository")

    def test_nested_runner_inherits_the_exact_context_without_removing_it(self) -> None:
        context = resolve_test_context(REPO_ROOT, environment={})
        try:
            env = test_child_environment(context)
            proc = subprocess.run(
                [sys.executable, str(RUNNER), "_temp_guard_probe.TempGuardProbe"],
                cwd=REPO_ROOT,
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertTrue(context.root.is_dir(), "a nested runner must leave outer-owned cleanup to its owner")
            self.assertTrue((context.root / "cleanup-fixture").is_dir())
        finally:
            cleanup_test_context(context)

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
        run_id = "20250101T000000000000Z"
        env["KAIZEN_TEST_RUN_ID"] = run_id
        env["KAIZEN_TEST_TEMP_ROOT"] = str(REPO_ROOT / "extension" / run_id)
        proc = subprocess.run(
            [sys.executable, str(RUNNER), "_temp_guard_probe.TempGuardProbe"],
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("inherited test root escaped AI/work", proc.stdout + proc.stderr)
