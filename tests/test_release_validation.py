"""Focused purity and status contracts for the deterministic release driver."""

from __future__ import annotations

import copy
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

from tests import release_matrix_checks, release_validation
from tests._fixture_isolation import inherited_test_root
from tests.release_cleanup import (
    FilesystemSnapshot,
    retire_new_empty_directories,
    snapshot_filesystem,
)
from tests.release_process_snapshot import ProcessIdentity, ProcessSnapshot
from tests.release_scope_cases import ReleaseScopeContractMixin
from kaizen_components.workspace_allocation import resolve_test_context, test_child_environment


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


def _tree(root: Path) -> tuple[str, ...]:
    if not root.exists():
        return ()
    return tuple(sorted(path.relative_to(root).as_posix() for path in root.rglob("*")))


class ReleaseValidationTest(ReleaseScopeContractMixin, unittest.TestCase):
    def setUp(self) -> None:
        runtime_snapshot = mock.patch.object(
            release_validation,
            "_snapshot_filesystem",
            return_value=FilesystemSnapshot(),
        )
        runtime_snapshot.start()
        self.addCleanup(runtime_snapshot.stop)
        runtime_retirement = mock.patch.object(
            release_validation,
            "_retire_new_empty_directories",
            return_value=(),
        )
        runtime_retirement.start()
        self.addCleanup(runtime_retirement.stop)

    @staticmethod
    def _valid_report() -> dict:
        checks = [
            release_matrix_checks.Check(check_id, "PASS", (), 0, None, None, "")
            for check_id in release_matrix_checks.EXPECTED_CHECK_IDS
        ]
        indexed = {check.check_id: check for check in checks}
        return {
            "checks": [check.as_json() for check in checks],
            "gates": release_validation._gates(indexed),
            "status": "PASS",
        }

    def test_list_is_filesystem_and_environment_pure(self) -> None:
        roots = (REPOSITORY_ROOT / "AI" / "work", REPOSITORY_ROOT / "AI" / "runtime")
        before_tree = tuple(_tree(root) for root in roots)
        before_env = dict(os.environ)
        result = subprocess.run(
            (sys.executable, "-B", "tests/release_validation.py", "--list"),
            cwd=REPOSITORY_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            shell=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["status"], "PASS")
        self.assertEqual(
            {item["gate_id"] for item in payload["gates"]},
            set(release_validation.GATE_DESCRIPTIONS),
        )
        self.assertEqual(tuple(_tree(root) for root in roots), before_tree)
        self.assertEqual(dict(os.environ), before_env)

    def test_preflight_is_read_only_and_has_exact_status(self) -> None:
        roots = (REPOSITORY_ROOT / "AI" / "work", REPOSITORY_ROOT / "AI" / "runtime")
        before = tuple(_tree(root) for root in roots)
        payload = release_matrix_checks.preflight()
        self.assertIn(payload["status"], {"PASS", "FAIL"})
        self.assertIsInstance(payload["requirements"], dict)
        self.assertEqual(tuple(_tree(root) for root in roots), before)

    def test_report_allocation_is_filesystem_only(self) -> None:
        run_id = "20250101T000000000000Z"
        path = REPOSITORY_ROOT / "AI" / "work" / run_id / release_validation.SUBJECT
        allocation = mock.Mock(run_id=run_id, path=path)
        with mock.patch.object(
            release_validation,
            "allocate_work_directory",
            return_value=allocation,
        ) as allocate:
            observed_id, report = release_validation._allocate_report_path()
        allocate.assert_called_once_with(
            work_root=REPOSITORY_ROOT / "AI" / "work",
            subject=release_validation.SUBJECT,
        )
        self.assertEqual(observed_id, run_id)
        self.assertEqual(report, path / release_validation.REPORT_NAME)
        self.assertFalse(hasattr(release_validation, "allocate_tracked_work_directory"))

    def test_audit_check_verifies_supplied_artifacts_without_overwriting_dispositions(self) -> None:
        with tempfile.TemporaryDirectory(dir=inherited_test_root()) as raw:
            audit_directory = Path(raw)
            for name in (
                release_validation.workspace_code_audit.LEDGER_NAME,
                release_validation.workspace_code_audit.SUMMARY_NAME,
            ):
                (audit_directory / name).write_text("{}\n", encoding="utf-8")
            with mock.patch.object(
                release_validation.workspace_code_audit,
                "_check",
                return_value={"status": "PASS"},
            ) as check, mock.patch.object(
                release_validation.workspace_code_audit,
                "_generate",
            ) as generate:
                result = release_validation._audit_check(
                    audit_directory / release_validation.REPORT_NAME,
                )
        self.assertEqual(result.status, "PASS")
        check.assert_called_once_with(audit_directory)
        generate.assert_not_called()

    def test_process_snapshot_contains_the_release_driver_process(self) -> None:
        snapshot = release_matrix_checks.process_snapshot()
        self.assertTrue(snapshot.complete, snapshot.errors)
        self.assertIn(os.getpid(), snapshot)
        identity = snapshot[os.getpid()]
        self.assertIsInstance(identity.parent_pid, int)
        self.assertTrue(identity.name)
        self.assertIsInstance(identity.start_token, int)

    def test_run_check_captures_a_fast_process_from_its_unreaped_identity(self) -> None:
        release_matrix_checks.reset_process_tracking()
        self.addCleanup(release_matrix_checks.reset_process_tracking)
        check = release_matrix_checks.run_check(
            "identity_capture",
            (sys.executable, "-c", "pass"),
            timeout=30,
        )
        self.assertEqual(check.status, "PASS", check.output_tail)
        launched = release_matrix_checks.launched_process_identities()
        self.assertEqual(len(launched), 1)
        self.assertIsInstance(next(iter(launched)).start_token, int)
        self.assertEqual(release_matrix_checks.launch_tracking_uncertainties(), ())

    def test_path_authority_snapshot_is_read_only(self) -> None:
        before = dict(os.environ)
        snapshot = release_matrix_checks._persistent_path_snapshot()
        self.assertIn("process", snapshot)
        self.assertEqual(dict(os.environ), before)

    def test_invalid_installer_subject_is_rejected_before_execution(self) -> None:
        roots = (REPOSITORY_ROOT / "AI" / "work", REPOSITORY_ROOT / "AI" / "runtime")
        before = tuple(_tree(root) for root in roots)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            release_validation._parser().parse_args((
                "--all-local",
                "--approve-installer-machine-changes",
                "--installer-target-subject",
                "Bad Target",
            ))
        self.assertEqual(tuple(_tree(root) for root in roots), before)

    def test_default_locked_package_scope_is_inapplicable_without_side_effects(self) -> None:
        checks = release_matrix_checks.locked_node_checks(False)
        self.assertEqual(
            {check.check_id for check in checks},
            {
                "extension_locked_install",
                "extension_locked_test",
                "claude_worker_locked_install",
                "claude_worker_locked_test",
                "dependency_audit",
            },
        )
        self.assertTrue(all(check.status == "INAPPLICABLE" for check in checks))
        self.assertTrue(all(check.disposition for check in checks))
        self.assertTrue(all(check.exit_code is None for check in checks))

    def test_missing_locked_claude_typescript_is_not_run_without_install(self) -> None:
        context = resolve_test_context(REPOSITORY_ROOT)
        environment = test_child_environment(context)
        environment["KAIZEN_CLAUDE_WORKER_NODE_MODULES"] = os.fspath(
            inherited_test_root() / "missing-claude-node-modules"
        )

        def passed(check_id, command, **_kwargs):
            return release_matrix_checks.Check(
                check_id, "PASS", tuple(map(str, command)), 0, None, None, ""
            )

        with mock.patch.object(release_matrix_checks, "run_check", side_effect=passed):
            checks = release_matrix_checks.local_checks(
                False,
                include_extension=True,
                context=context,
                environment=environment,
            )
        compiled = next(check for check in checks if check.check_id == "claude_worker_compiled")
        self.assertEqual(compiled.status, "NOT_RUN")
        self.assertIn("TypeScript prerequisite", compiled.disposition or "")
        self.assertIn("no install was attempted", compiled.disposition or "")

    def test_gate_combination_preserves_error_fail_and_not_run_precedence(self) -> None:
        make = lambda status: release_matrix_checks.Check(
            status.lower(), status, (), None, None, None, ""
        )
        self.assertEqual(release_matrix_checks.combine((make("PASS"),)), "PASS")
        self.assertEqual(
            release_matrix_checks.combine((make("PASS"), make("NOT_RUN"))),
            "NOT_RUN",
        )
        self.assertEqual(
            release_matrix_checks.combine((make("NOT_RUN"), make("FAIL"))),
            "FAIL",
        )
        self.assertEqual(
            release_matrix_checks.combine((make("FAIL"), make("ERROR"))),
            "ERROR",
        )

    def test_machine_installer_gate_is_approval_and_target_gated(self) -> None:
        context = resolve_test_context(REPOSITORY_ROOT)
        environment = test_child_environment(context)
        unapproved = release_matrix_checks.installer_machine_checks(
            approve_machine_changes=False,
            approve_network=False,
            target_subject=None,
            context=context,
            environment=environment,
        )
        host = "windows" if os.name == "nt" else "linux" if sys.platform.startswith("linux") else None
        if host:
            selected = next(check for check in unapproved if check.check_id.startswith(f"installer_{host}_"))
            self.assertEqual(selected.status, "INAPPLICABLE")
            self.assertIn("not explicitly selected", selected.disposition or "")
            self.assertIsNone(selected.exit_code)
        with mock.patch.object(release_matrix_checks, "run_check") as run:
            missing_network = release_matrix_checks.installer_machine_checks(
                approve_machine_changes=True,
                approve_network=False,
                include_linux=host == "linux",
                target_subject="release_install",
                context=context,
                environment=environment,
            )
        run.assert_not_called()
        if host:
            selected = next(
                check for check in missing_network if check.check_id.startswith(f"installer_{host}_")
            )
            self.assertEqual(selected.status, "NOT_RUN")
            self.assertIn("download approval", selected.disposition or "")

    def test_machine_installer_gate_runs_cold_and_warm_against_one_run_owned_target(self) -> None:
        host = "windows" if os.name == "nt" else "linux" if sys.platform.startswith("linux") else None
        if host is None:
            self.skipTest("machine acceptance supports Windows and Linux hosts")
        context = resolve_test_context(REPOSITORY_ROOT)
        environment = test_child_environment(context)

        def passed(check_id, command, **_kwargs):
            return release_matrix_checks.Check(
                check_id,
                "PASS",
                tuple(map(str, command)),
                0,
                "0" * 64,
                "1" * 64,
                "",
            )

        reservation = inherited_test_root() / "installer-reservation"
        with mock.patch.object(
            release_matrix_checks,
            "allocate_test_component",
            return_value=reservation,
        ), mock.patch.object(
            release_matrix_checks,
            "run_check",
            side_effect=passed,
        ) as run, mock.patch.object(
            release_matrix_checks,
            "_persistent_path_snapshot",
            return_value={"process": "unchanged"},
        ), mock.patch.object(
            release_matrix_checks,
            "_stable_install_state",
            side_effect=(("stable", {"kaizen.py": "hash"}), ("stable", {"kaizen.py": "hash"})),
        ), mock.patch.object(
            release_matrix_checks,
            "_code_inventory",
            return_value={"kaizen.py": "hash"},
        ):
            checks = release_matrix_checks.installer_machine_checks(
                approve_machine_changes=True,
                approve_network=True,
                include_linux=host == "linux",
                target_subject="release_install",
                context=context,
                environment=environment,
            )
        self.assertEqual(run.call_count, 2)
        self.assertTrue(all(call.kwargs["environment"] == environment for call in run.call_args_list))
        selected = next(check for check in checks if check.check_id.startswith(f"installer_{host}_"))
        self.assertEqual(selected.status, "PASS")
        self.assertIn(str(reservation / "devroot"), selected.command)

    def test_live_selection_uses_direct_unittest_with_inherited_live_environment(self) -> None:
        captured = []

        def passed(check_id, command, **kwargs):
            captured.append((tuple(map(str, command)), kwargs["environment"]))
            return release_matrix_checks.Check(
                check_id,
                "PASS",
                tuple(map(str, command)),
                0,
                None,
                None,
                "",
            )

        with mock.patch.object(release_matrix_checks, "run_check", side_effect=passed):
            checks = release_matrix_checks.live_checks(("ollama",))
        self.assertEqual(checks[0].status, "PASS")
        self.assertEqual(len(captured), 1)
        command, environment = captured[0]
        self.assertIn("-m", command)
        self.assertIn("unittest", command)
        self.assertNotIn("tests/run_tests.py", command)
        self.assertEqual(environment["KAIZEN_RUN_LIVE"], "1")
        self.assertEqual(environment["KAIZEN_TEST_TEMP_ROOT"], str(inherited_test_root()))

    def test_comfyui_requires_explicit_workflow_and_mcp_selection(self) -> None:
        missing = release_matrix_checks.live_checks(("comfyui",))
        self.assertEqual(missing[3].status, "NOT_RUN")
        self.assertIn("workflow", missing[3].disposition or "")
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".json",
            dir=inherited_test_root(),
            delete=False,
            encoding="utf-8",
        ) as handle:
            workflow = Path(handle.name)
            handle.write("{}")
        self.addCleanup(workflow.unlink)
        without_mcp = release_matrix_checks.live_checks(
            ("comfyui",),
            comfy_workflow=workflow,
        )
        self.assertEqual(without_mcp[3].status, "NOT_RUN")
        self.assertIn("--comfy-mcp", without_mcp[3].disposition or "")
        with mock.patch.object(release_matrix_checks, "run_check") as run:
            run.return_value = release_matrix_checks.Check(
                "live_comfyui", "PASS", (), 0, None, None, "",
            )
            release_matrix_checks.live_checks(
                ("comfyui",),
                comfy_workflow=workflow,
                comfy_mcp=True,
            )
        command = tuple(map(str, run.call_args.args[1]))
        self.assertIn("tests/comfy_live_verify.py", command)
        self.assertIn("--mcp", command)

    def test_report_contract_rejects_duplicates_status_drift_and_missing_dispositions(self) -> None:
        valid = self._valid_report()
        release_validation._validate_report_contract(valid)
        duplicate = copy.deepcopy(valid)
        duplicate["checks"][1]["check_id"] = duplicate["checks"][0]["check_id"]
        with self.assertRaisesRegex(release_validation.ReleaseValidationError, "duplicate"):
            release_validation._validate_report_contract(duplicate)
        drift = copy.deepcopy(valid)
        drift["gates"][0]["status"] = "FAIL"
        drift["status"] = "FAIL"
        with self.assertRaisesRegex(release_validation.ReleaseValidationError, "inconsistent"):
            release_validation._validate_report_contract(drift)
        undisposed = copy.deepcopy(valid)
        undisposed["checks"][0]["status"] = "NOT_RUN"
        undisposed["checks"][0]["disposition"] = None
        with self.assertRaisesRegex(release_validation.ReleaseValidationError, "lacks a disposition"):
            release_validation._validate_report_contract(undisposed)

    def test_default_cleanup_does_not_require_wsl(self) -> None:
        snapshots = (frozenset(), frozenset())
        with mock.patch.object(
            release_validation,
            "_snapshot_entries",
            side_effect=snapshots,
        ), mock.patch.object(
            release_validation,
            "process_snapshot",
            return_value=ProcessSnapshot({}),
        ):
            check = release_validation._cleanup_check(
                run_id="20250101T000000000000Z",
                before_work=frozenset(),
                before_runtime=FilesystemSnapshot(),
                before_processes=ProcessSnapshot({}),
                launched_processes=frozenset(),
                wsl_required=False,
                wsl_evaluated=False,
            )
        self.assertEqual(check.status, "PASS")
        self.assertIn("intentionally_retained=AI/work/20250101T000000000000Z", check.output_tail)
        self.assertIn("wsl_cleanup=INAPPLICABLE", check.output_tail)
        self.assertIsNone(check.disposition)

    def test_cleanup_evidence_is_indeterminate_for_a_dead_launched_parent(self) -> None:
        launched = ProcessIdentity(900, os.getpid(), "python.exe", 100)
        orphan = ProcessIdentity(901, 900, "orphan.exe", 101)
        with mock.patch.object(
            release_validation,
            "_snapshot_entries",
            side_effect=(frozenset(), frozenset()),
        ), mock.patch.object(
            release_validation,
            "process_snapshot",
            return_value=ProcessSnapshot({901: orphan}),
        ):
            check = release_validation._cleanup_check(
                run_id="20250101T000000000000Z",
                before_work=frozenset(),
                before_runtime=FilesystemSnapshot(),
                before_processes=ProcessSnapshot({}),
                launched_processes=frozenset({launched}),
                wsl_evaluated=True,
            )
        self.assertEqual(check.status, "NOT_RUN")
        self.assertIn("launched ancestor is no longer observable", check.output_tail)

    def test_cleanup_evidence_fails_for_a_live_launched_process_generation(self) -> None:
        launched = ProcessIdentity(900, os.getpid(), "python.exe", 100)
        with mock.patch.object(
            release_validation,
            "_snapshot_entries",
            side_effect=(frozenset(), frozenset()),
        ), mock.patch.object(
            release_validation,
            "process_snapshot",
            return_value=ProcessSnapshot({900: launched}),
        ):
            check = release_validation._cleanup_check(
                run_id="20250101T000000000000Z",
                before_work=frozenset(),
                before_runtime=FilesystemSnapshot(),
                before_processes=ProcessSnapshot({}),
                launched_processes=frozenset({launched}),
                wsl_evaluated=True,
            )
        self.assertEqual(check.status, "FAIL")
        self.assertIn("pid=900 name=python.exe", check.output_tail)

    def test_cleanup_evidence_ignores_a_reused_launched_pid(self) -> None:
        launched = ProcessIdentity(900, os.getpid(), "python.exe", 100)
        replacement = ProcessIdentity(900, os.getpid(), "python.exe", 200)
        with mock.patch.object(
            release_validation,
            "_snapshot_entries",
            side_effect=(frozenset(), frozenset()),
        ), mock.patch.object(
            release_validation,
            "process_snapshot",
            return_value=ProcessSnapshot({900: replacement}),
        ):
            check = release_validation._cleanup_check(
                run_id="20250101T000000000000Z",
                before_work=frozenset(),
                before_runtime=FilesystemSnapshot(),
                before_processes=ProcessSnapshot({}),
                launched_processes=frozenset({launched}),
                wsl_evaluated=True,
            )
        self.assertEqual(check.status, "PASS")
        self.assertNotIn("process_leak", check.output_tail)

    def test_cleanup_evidence_is_indeterminate_after_a_dead_replacement_parent(self) -> None:
        launched = ProcessIdentity(900, os.getpid(), "python.exe", 100)
        replacement_child = ProcessIdentity(901, 900, "replacement-child.exe", 250)
        with mock.patch.object(
            release_validation,
            "_snapshot_entries",
            side_effect=(frozenset(), frozenset()),
        ), mock.patch.object(
            release_validation,
            "process_snapshot",
            return_value=ProcessSnapshot({901: replacement_child}),
        ):
            check = release_validation._cleanup_check(
                run_id="20250101T000000000000Z",
                before_work=frozenset(),
                before_runtime=FilesystemSnapshot(),
                before_processes=ProcessSnapshot({}),
                launched_processes=frozenset({launched}),
                wsl_evaluated=True,
            )
        self.assertEqual(check.status, "NOT_RUN")
        self.assertIn("launched ancestor is no longer observable", check.output_tail)

    def test_cleanup_evidence_is_indeterminate_for_a_missing_candidate_token(self) -> None:
        launched = ProcessIdentity(900, os.getpid(), "python.exe", 100)
        observed = ProcessIdentity(900, os.getpid(), "python.exe", None)
        with mock.patch.object(
            release_validation,
            "_snapshot_entries",
            side_effect=(frozenset(), frozenset()),
        ), mock.patch.object(
            release_validation,
            "process_snapshot",
            return_value=ProcessSnapshot(
                {900: observed},
                omissions={900: "process start token unavailable"},
            ),
        ):
            check = release_validation._cleanup_check(
                run_id="20250101T000000000000Z",
                before_work=frozenset(),
                before_runtime=FilesystemSnapshot(),
                before_processes=ProcessSnapshot({}),
                launched_processes=frozenset({launched}),
                wsl_evaluated=True,
            )
        self.assertEqual(check.status, "NOT_RUN")
        self.assertIn("lacks a start token", check.output_tail)

    def test_cleanup_evidence_is_indeterminate_for_omitted_launched_metadata(self) -> None:
        launched = ProcessIdentity(900, os.getpid(), "python.exe", 100)
        with mock.patch.object(
            release_validation,
            "_snapshot_entries",
            side_effect=(frozenset(), frozenset()),
        ), mock.patch.object(
            release_validation,
            "process_snapshot",
            return_value=ProcessSnapshot(
                {},
                omissions={900: "process metadata unavailable"},
            ),
        ):
            check = release_validation._cleanup_check(
                run_id="20250101T000000000000Z",
                before_work=frozenset(),
                before_runtime=FilesystemSnapshot(),
                before_processes=ProcessSnapshot({}),
                launched_processes=frozenset({launched}),
                wsl_evaluated=True,
            )
        self.assertEqual(check.status, "NOT_RUN")
        self.assertIn("final metadata omitted", check.output_tail)

    def test_cleanup_evidence_errors_for_an_incomplete_process_snapshot(self) -> None:
        with mock.patch.object(
            release_validation,
            "_snapshot_entries",
            side_effect=(frozenset(), frozenset()),
        ), mock.patch.object(
            release_validation,
            "process_snapshot",
            return_value=ProcessSnapshot(
                {},
                complete=False,
                errors=("enumeration failed",),
            ),
        ):
            check = release_validation._cleanup_check(
                run_id="20250101T000000000000Z",
                before_work=frozenset(),
                before_runtime=FilesystemSnapshot(),
                before_processes=ProcessSnapshot({}),
                launched_processes=frozenset(),
                wsl_evaluated=True,
            )
        self.assertEqual(check.status, "ERROR")
        self.assertIn("enumeration failed", check.output_tail)

    def test_cleanup_evidence_stops_at_a_temporally_inverted_parent_edge(self) -> None:
        launched = ProcessIdentity(900, os.getpid(), "python.exe", 200)
        child = ProcessIdentity(901, 900, "child.exe", 150)
        with mock.patch.object(
            release_validation,
            "_snapshot_entries",
            side_effect=(frozenset(), frozenset()),
        ), mock.patch.object(
            release_validation,
            "process_snapshot",
            return_value=ProcessSnapshot({900: launched, 901: child}),
        ):
            check = release_validation._cleanup_check(
                run_id="20250101T000000000000Z",
                before_work=frozenset(),
                before_runtime=FilesystemSnapshot(),
                before_processes=ProcessSnapshot({900: launched}),
                launched_processes=frozenset({launched}),
                wsl_evaluated=True,
            )
        self.assertEqual(check.status, "PASS")

    def test_cleanup_evidence_ignores_unrelated_inaccessible_process_tokens(self) -> None:
        ambient = ProcessIdentity(700, 1, "protected.exe", None)
        snapshot = ProcessSnapshot(
            {700: ambient},
            omissions={700: "process start token unavailable"},
        )
        with mock.patch.object(
            release_validation,
            "_snapshot_entries",
            side_effect=(frozenset(), frozenset()),
        ), mock.patch.object(
            release_validation,
            "process_snapshot",
            return_value=snapshot,
        ):
            check = release_validation._cleanup_check(
                run_id="20250101T000000000000Z",
                before_work=frozenset(),
                before_runtime=FilesystemSnapshot(),
                before_processes=snapshot,
                launched_processes=frozenset(),
                wsl_evaluated=True,
            )
        self.assertEqual(check.status, "PASS")

    def test_cleanup_evidence_ignores_an_unknown_baseline_generation_off_candidate(self) -> None:
        baseline_parent = ProcessIdentity(700, 1, "baseline.exe", 50)
        unknown_before = ProcessIdentity(701, 700, "ambient.exe", None)
        current = ProcessIdentity(701, 700, "ambient.exe", 75)
        with mock.patch.object(
            release_validation,
            "_snapshot_entries",
            side_effect=(frozenset(), frozenset()),
        ), mock.patch.object(
            release_validation,
            "process_snapshot",
            return_value=ProcessSnapshot({700: baseline_parent, 701: current}),
        ):
            check = release_validation._cleanup_check(
                run_id="20250101T000000000000Z",
                before_work=frozenset(),
                before_runtime=FilesystemSnapshot(),
                before_processes=ProcessSnapshot(
                    {700: baseline_parent, 701: unknown_before},
                    omissions={701: "process start token unavailable"},
                ),
                launched_processes=frozenset(),
                wsl_evaluated=True,
            )
        self.assertEqual(check.status, "PASS")

    def test_cleanup_evidence_preserves_unknown_baseline_on_launched_ancestry(self) -> None:
        launched = ProcessIdentity(800, os.getpid(), "python.exe", 100)
        unknown_before = ProcessIdentity(801, 800, "candidate.exe", None)
        current = ProcessIdentity(801, 800, "candidate.exe", 150)
        with mock.patch.object(
            release_validation,
            "_snapshot_entries",
            side_effect=(frozenset(), frozenset()),
        ), mock.patch.object(
            release_validation,
            "process_snapshot",
            return_value=ProcessSnapshot({800: launched, 801: current}),
        ):
            check = release_validation._cleanup_check(
                run_id="20250101T000000000000Z",
                before_work=frozenset(),
                before_runtime=FilesystemSnapshot(),
                before_processes=ProcessSnapshot(
                    {800: launched, 801: unknown_before},
                    omissions={801: "process start token unavailable"},
                ),
                launched_processes=frozenset({launched}),
                wsl_evaluated=True,
            )
        self.assertEqual(check.status, "NOT_RUN")
        self.assertIn("unresolved generation metadata", check.output_tail)

    def test_cleanup_evidence_is_indeterminate_after_launch_capture_failure(self) -> None:
        with mock.patch.object(
            release_validation,
            "_snapshot_entries",
            side_effect=(frozenset(), frozenset()),
        ), mock.patch.object(
            release_validation,
            "process_snapshot",
            return_value=ProcessSnapshot({}),
        ):
            check = release_validation._cleanup_check(
                run_id="20250101T000000000000Z",
                before_work=frozenset(),
                before_runtime=FilesystemSnapshot(),
                before_processes=ProcessSnapshot({}),
                launched_processes=frozenset(),
                launch_uncertainties=("pid=900 launch identity capture failed",),
                wsl_evaluated=True,
            )
        self.assertEqual(check.status, "NOT_RUN")
        self.assertIn("launch identity capture failed", check.output_tail)

    def test_cleanup_evidence_fails_when_shared_root_cleanup_failed(self) -> None:
        with mock.patch.object(
            release_validation,
            "_snapshot_entries",
            side_effect=(frozenset(), frozenset()),
        ), mock.patch.object(
            release_validation,
            "process_snapshot",
            return_value=ProcessSnapshot({}),
        ):
            check = release_validation._cleanup_check(
                run_id="20250101T000000000000Z",
                before_work=frozenset(),
                before_runtime=FilesystemSnapshot(),
                before_processes=ProcessSnapshot({}),
                launched_processes=frozenset(),
                wsl_evaluated=True,
                test_run_root=inherited_test_root(),
                test_run_outer=True,
                test_cleanup_error="PermissionError: locked",
            )
        self.assertEqual(check.status, "FAIL")
        self.assertIn("shared_test_root_cleanup=FAIL", check.output_tail)
        self.assertIn("PermissionError: locked", check.output_tail)

    def test_runtime_cleanup_retires_only_new_empty_non_reparse_directories(self) -> None:
        with tempfile.TemporaryDirectory(dir=inherited_test_root()) as temp:
            runtime = Path(temp)
            retained = runtime / "retained"
            retained.mkdir()
            before = snapshot_filesystem(runtime)
            new_empty = runtime / "created" / "nested"
            new_empty.mkdir(parents=True)
            nonempty = runtime / "created-data"
            nonempty.mkdir()
            payload = nonempty / "state.json"
            payload.write_text("{}", encoding="utf-8")

            errors = retire_new_empty_directories(runtime, before)

            self.assertEqual(errors, ())
            self.assertTrue(retained.is_dir())
            self.assertFalse(new_empty.exists())
            self.assertFalse((runtime / "created").exists())
            self.assertTrue(payload.is_file())


if __name__ == "__main__":
    unittest.main()
