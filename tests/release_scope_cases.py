"""Release scope, INAPPLICABLE status, and explicit-selection contract cases."""

from __future__ import annotations

import io
import os
import sys
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from kaizen_components.workspace_allocation import resolve_test_context, test_child_environment
from tests import release_matrix_checks, release_validation
from tests._fixture_isolation import inherited_test_root
from tests.release_cleanup import FilesystemSnapshot
from tests.release_process_snapshot import ProcessSnapshot


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


class ReleaseScopeContractMixin:
    """Assertions mixed into the canonical release-validation test module."""

    @staticmethod
    def _scope_report_with(overrides: dict[str, release_matrix_checks.Check]) -> dict:
        checks = [overrides.get(
            check_id,
            release_matrix_checks.Check(check_id, "PASS", (), 0, None, None, ""),
        ) for check_id in release_matrix_checks.EXPECTED_CHECK_IDS]
        indexed = {check.check_id: check for check in checks}
        gates = release_validation._gates(indexed)
        return {
            "checks": [check.as_json() for check in checks],
            "gates": gates,
            "status": (
                "PASS"
                if all(gate["status"] in {"PASS", "INAPPLICABLE"} for gate in gates)
                else "FAIL"
            ),
        }

    def test_in_development_scope_flags_are_explicit_options(self) -> None:
        parsed = release_validation._parser().parse_args(
            ("--all-local", "--include-extension", "--include-linux")
        )
        self.assertTrue(parsed.include_extension)
        self.assertTrue(parsed.include_linux)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            release_validation.main(("--list", "--include-extension"))
        with mock.patch.object(
            release_validation,
            "preflight",
            return_value={"requirements": {}, "status": "PASS"},
        ), mock.patch("builtins.print"):
            self.assertEqual(
                release_validation.main(("--preflight", "--include-linux")),
                0,
            )

    def test_selected_locked_package_scope_without_network_is_not_run(self) -> None:
        checks = release_matrix_checks.locked_node_checks(False, include_extension=True)
        extension = [check for check in checks if check.check_id != "dependency_audit"]
        dependency = next(check for check in checks if check.check_id == "dependency_audit")
        self.assertTrue(all(check.status == "NOT_RUN" for check in extension))
        self.assertTrue(all(check.disposition for check in extension))
        self.assertEqual(dependency.status, "INAPPLICABLE")
        self.assertTrue(dependency.disposition)

    def test_combine_treats_inapplicable_as_scope_identity(self) -> None:
        make = lambda status: release_matrix_checks.Check(
            status.lower(), status, (), None, None, None, ""
        )
        self.assertEqual(release_matrix_checks.combine((make("INAPPLICABLE"),)), "INAPPLICABLE")
        self.assertEqual(
            release_matrix_checks.combine((make("INAPPLICABLE"), make("INAPPLICABLE"))), "INAPPLICABLE"
        )
        self.assertEqual(release_matrix_checks.combine((make("PASS"), make("INAPPLICABLE"))), "PASS")

    def test_default_local_scope_excludes_linux_extension_and_claude_worker(self) -> None:
        captured_environments = []

        def passed(check_id, command, **kwargs):
            captured_environments.append(kwargs.get("environment"))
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
            checks = release_matrix_checks.local_checks(False)
        indexed = {check.check_id: check for check in checks}
        self.assertTrue(set(release_matrix_checks.PYTHON_CHECK_IDS).issubset(indexed))
        host = "windows" if os.name == "nt" else "linux" if sys.platform.startswith("linux") else None
        for platform in release_matrix_checks.PYTHON_PLATFORMS:
            for lane in release_matrix_checks.PYTHON_LANES:
                check = indexed[f"python_{platform}_{lane}"]
                if platform == "linux":
                    self.assertEqual(check.status, "INAPPLICABLE")
                    self.assertTrue(check.disposition)
                    self.assertIsNone(check.exit_code)
                elif platform == host:
                    self.assertEqual(check.status, "PASS")
                else:
                    self.assertEqual(check.status, "NOT_RUN")
                    self.assertTrue(check.disposition)
        for check_id in (
            "extension_vsix",
            "extension_dynamic",
            "claude_worker_compiled",
            "extension_locked_install",
            "extension_locked_test",
            "claude_worker_locked_install",
            "claude_worker_locked_test",
        ):
            self.assertEqual(indexed[check_id].status, "INAPPLICABLE", check_id)
            self.assertTrue(indexed[check_id].disposition, check_id)
        self.assertTrue(captured_environments)
        self.assertTrue(all(environment is not None for environment in captured_environments))
        self.assertEqual(
            {environment["KAIZEN_TEST_TEMP_ROOT"] for environment in captured_environments},
            {str(inherited_test_root())},
        )

    def test_selected_linux_scope_without_a_genuine_linux_host_is_not_run(self) -> None:
        with mock.patch.object(
            release_matrix_checks,
            "run_check",
            side_effect=lambda check_id, command, **_kwargs: release_matrix_checks.Check(
                check_id, "PASS", tuple(map(str, command)), 0, None, None, ""
            ),
        ):
            checks = release_matrix_checks.local_checks(False, include_linux=True)
        indexed = {check.check_id: check for check in checks}
        for lane in release_matrix_checks.PYTHON_LANES:
            check = indexed[f"python_linux_{lane}"]
            if sys.platform.startswith("linux"):
                self.assertEqual(check.status, "PASS")
            else:
                self.assertEqual(check.status, "NOT_RUN")
                self.assertTrue(check.disposition)

    def test_default_machine_scope_excludes_genuine_linux(self) -> None:
        context = resolve_test_context(REPOSITORY_ROOT)
        checks = release_matrix_checks.installer_machine_checks(
            approve_machine_changes=False,
            approve_network=False,
            include_linux=False,
            target_subject=None,
            context=context,
            environment=test_child_environment(context),
        )
        indexed = {check.check_id: check for check in checks}
        linux = indexed["installer_linux_machine_acceptance"]
        self.assertEqual(linux.status, "INAPPLICABLE")
        self.assertTrue(linux.disposition)
        self.assertIsNone(linux.exit_code)

    def test_unselected_live_providers_are_inapplicable(self) -> None:
        checks = release_matrix_checks.live_checks(())
        self.assertEqual(
            [check.check_id for check in checks],
            [f"live_{provider}" for provider in release_matrix_checks.LIVE_PROVIDERS],
        )
        self.assertTrue(all(check.status == "INAPPLICABLE" for check in checks))
        self.assertTrue(all(check.disposition for check in checks))
        self.assertTrue(all(check.exit_code is None for check in checks))

    def test_execute_forwards_scopes_and_fixes_remote_ci_as_owner_only(self) -> None:
        context = mock.Mock(root=inherited_test_root(), outer=False)
        report_path = inherited_test_root() / "workspace_test_isolation" / "release_validation.json"
        arguments = SimpleNamespace(
            report_path=None,
            approve_network_installs=False,
            approve_installer_machine_changes=False,
            installer_target_subject=None,
            live_provider=[],
            comfy_workflow=None,
            comfy_mcp=False,
            include_extension=True,
            include_linux=True,
        )
        with mock.patch.object(
            release_validation,
            "_allocate_report_path",
            return_value=("20250101T000000000000Z", report_path),
        ), mock.patch.object(
            release_validation,
            "_snapshot_entries",
            return_value=frozenset(),
        ), mock.patch.object(
            release_validation,
            "_snapshot_filesystem",
            return_value=FilesystemSnapshot(),
        ), mock.patch.object(
            release_validation,
            "process_snapshot",
            return_value=ProcessSnapshot({}),
        ), mock.patch.object(
            release_validation,
            "resolve_test_context",
            return_value=context,
        ), mock.patch.object(
            release_validation,
            "test_child_environment",
            return_value={"KAIZEN_TEST_TEMP_ROOT": os.fspath(context.root)},
        ), mock.patch.object(
            release_validation,
            "local_checks",
            return_value=[],
        ) as local, mock.patch.object(
            release_validation,
            "live_checks",
            return_value=[],
        ), mock.patch.object(
            release_validation,
            "installer_machine_checks",
            return_value=[],
        ) as installers, mock.patch.object(
            release_validation,
            "launched_process_identities",
            return_value=frozenset(),
        ), mock.patch.object(
            release_validation,
            "launch_tracking_uncertainties",
            return_value=(),
        ), mock.patch.object(
            release_validation,
            "_write_report",
            return_value={"status": "PASS"},
        ) as write:
            report, observed_path = release_validation._execute(arguments)

        self.assertEqual(report["status"], "PASS")
        self.assertEqual(observed_path, report_path)
        self.assertTrue(local.call_args.kwargs["include_extension"])
        self.assertTrue(local.call_args.kwargs["include_linux"])
        self.assertTrue(installers.call_args.kwargs["include_linux"])
        checks = write.call_args.args[2]
        remote = next(check for check in checks if check.check_id == "remote_ci")
        self.assertEqual(remote.status, "INAPPLICABLE")
        self.assertIn("owner-only", remote.disposition or "")
        self.assertIsNone(remote.exit_code)

    def test_report_cleanup_does_not_treat_genuine_linux_as_wsl(self) -> None:
        checks = [
            release_matrix_checks.Check(check_id, "PASS", (), 0, None, None, "")
            for check_id in release_matrix_checks.EXPECTED_CHECK_IDS[:-2]
        ]
        cleanup_result = release_matrix_checks.Check(
            "strict_cleanup", "PASS", (), 0, None, None, ""
        )
        with mock.patch.object(
            release_validation,
            "_audit_check",
            return_value=release_matrix_checks.Check(
                "aggregate_code_audit", "PASS", (), 0, None, None, ""
            ),
        ), mock.patch.object(
            release_validation,
            "_cleanup_check",
            return_value=cleanup_result,
        ) as cleanup, mock.patch.object(
            release_validation,
            "_inventory",
            return_value=("0" * 64, 1),
        ), mock.patch.object(
            release_validation,
            "_validate_report_contract",
        ), mock.patch.object(
            release_validation,
            "_atomic_report",
        ):
            release_validation._write_report(
                inherited_test_root() / "release_validation.json",
                "20250101T000000000000Z",
                checks,
                frozenset(),
                FilesystemSnapshot(),
                ProcessSnapshot({}),
                frozenset(),
                (),
                inherited_test_root(),
                False,
                None,
            )
        self.assertFalse(cleanup.call_args.kwargs["wsl_required"])

    def test_report_accepts_disposed_inapplicable_without_exit_code(self) -> None:
        remote = release_matrix_checks.inapplicable(
            "remote_ci",
            "owner-only post-push boundary",
        )
        valid = self._scope_report_with({"remote_ci": remote})
        release_validation._validate_report_contract(valid)
        public_surface = next(
            gate for gate in valid["gates"] if gate["gate_id"] == "public_surface"
        )
        self.assertEqual(public_surface["status"], "PASS")
        self.assertEqual(valid["status"], "PASS")

        undisposed = self._scope_report_with({
            "remote_ci": release_matrix_checks.Check(
                "remote_ci", "INAPPLICABLE", (), None, None, None, "", None
            ),
        })
        with self.assertRaisesRegex(release_validation.ReleaseValidationError, "INAPPLICABLE.*disposition"):
            release_validation._validate_report_contract(undisposed)

        exited = self._scope_report_with({
            "remote_ci": release_matrix_checks.Check(
                "remote_ci", "INAPPLICABLE", (), 0, None, None, "", "owner-only boundary"
            ),
        })
        with self.assertRaisesRegex(release_validation.ReleaseValidationError, "INAPPLICABLE.*exit"):
            release_validation._validate_report_contract(exited)

    def test_not_run_report_exit_code_distinguishes_prerequisite_from_executed_skip(self) -> None:
        for exit_code in (None, 0):
            with self.subTest(exit_code=exit_code):
                report = self._scope_report_with({
                    "dependency_audit": release_matrix_checks.Check(
                        "dependency_audit",
                        "NOT_RUN",
                        ("selected-check",) if exit_code == 0 else (),
                        exit_code,
                        None,
                        None,
                        "",
                        "selected suite skipped" if exit_code == 0 else "prerequisite unavailable",
                    ),
                })
                release_validation._validate_report_contract(report)
        for exit_code in (-1, 1):
            with self.subTest(rejected_exit_code=exit_code):
                report = self._scope_report_with({
                    "dependency_audit": release_matrix_checks.Check(
                        "dependency_audit",
                        "NOT_RUN",
                        ("selected-check",),
                        exit_code,
                        None,
                        None,
                        "",
                        "selected suite skipped",
                    ),
                })
                with self.assertRaisesRegex(
                    release_validation.ReleaseValidationError,
                    "NOT_RUN.*exit",
                ):
                    release_validation._validate_report_contract(report)

    def test_all_inapplicable_gate_has_disposition_and_does_not_fail_report(self) -> None:
        overrides = {
            f"live_{provider}": release_matrix_checks.inapplicable(
                f"live_{provider}",
                "live provider was not explicitly selected",
            )
            for provider in release_matrix_checks.LIVE_PROVIDERS
        }
        report = self._scope_report_with(overrides)
        release_validation._validate_report_contract(report)
        live_gate = next(gate for gate in report["gates"] if gate["gate_id"] == "live_systems")
        self.assertEqual(live_gate["status"], "INAPPLICABLE")
        self.assertTrue(live_gate["disposition"])
        self.assertEqual(report["status"], "PASS")

    def test_required_but_unevaluated_wsl_cleanup_is_not_run(self) -> None:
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
                wsl_required=True,
                wsl_evaluated=False,
            )
        self.assertEqual(check.status, "NOT_RUN")
        self.assertIn("wsl_cleanup=NOT_RUN", check.output_tail)
        self.assertTrue(check.disposition)


__all__ = ["ReleaseScopeContractMixin"]
