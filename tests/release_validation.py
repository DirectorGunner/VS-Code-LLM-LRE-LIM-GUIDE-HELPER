"""Deterministic local release-matrix driver with explicit external boundaries."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterable, Mapping


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from kaizen_components.code_line_audit_scan import discover_code_files
from kaizen_components.workspace_allocation import (
    allocate_work_directory,
    cleanup_test_context,
    resolve_test_context,
    test_child_environment,
    validate_subject,
)
from tests import workspace_code_audit
from tests.release_cleanup import (
    FilesystemSnapshot,
    retire_new_empty_directories as _retire_new_empty_directories,
    snapshot_changes as _snapshot_changes,
    snapshot_entries as _snapshot_entries,
    snapshot_filesystem as _snapshot_filesystem,
)
from tests.release_report_contract import validate_report_contract
from tests.release_matrix_checks import (
    Check,
    EXPECTED_CHECK_IDS,
    LIVE_PROVIDERS,
    STATUSES,
    combine,
    inapplicable,
    installer_machine_checks,
    launch_tracking_uncertainties,
    live_checks,
    local_checks,
    launched_process_identities,
    not_run,
    preflight,
    process_snapshot,
    reset_process_tracking,
)
from tests.release_process_snapshot import (
    ProcessIdentity,
    ProcessSnapshot,
    same_process_generation,
)


SCHEMA_VERSION = 1
REPORT_NAME = "release_validation.json"
SUBJECT = "workspace_test_isolation"
GATE_DESCRIPTIONS = {
    "import_read_purity": "imports, parser/read routes, and cold polling are side-effect-free",
    "allocation": "cross-language deterministic allocation, inheritance, denial, and cleanup",
    "database": "initialization, additive upgrade, admission, recovery, backup, and concurrency",
    "test_tables": "retained typed test rows, legacy exclusion, and swap preservation",
    "vectors": "typed vector operations, native storage, promotion, maintenance, and recovery",
    "python": "current Windows Python lanes plus explicitly selected genuine Linux development lanes",
    "extension": "explicit in-development extension install, tests, packaging, and VSIX checks",
    "claude_worker": "explicit in-development Claude-worker install, build, and relaunch checks",
    "installers": "static/self-tests plus clean and warm machine acceptance",
    "public_surface": "projections, links, manifests, scans, allowlists, and dependency audit",
    "live_systems": "explicit real-provider, GPU, reranking, and ComfyUI checks",
    "cleanup": "no task-induced run roots or runtime state remain",
    "final_report": "every required gate has one exact status and explicit skipped disposition",
}


class ReleaseValidationError(RuntimeError):
    """The release driver cannot safely execute or validate its report."""


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"), sort_keys=True)


def _inventory() -> tuple[str, int]:
    pairs = tuple(
        (
            path.relative_to(REPOSITORY_ROOT).as_posix(),
            hashlib.sha256(path.read_bytes()).hexdigest(),
        )
        for path in discover_code_files(REPOSITORY_ROOT)
    )
    payload = "\n".join(f"{path}\t{digest}" for path, digest in pairs).encode("utf-8")
    return hashlib.sha256(payload).hexdigest(), len(pairs)


def _validate_report_path(path: Path, *, must_exist: bool) -> Path:
    candidate = path.resolve(strict=must_exist)
    work_root = (REPOSITORY_ROOT / "AI" / "work").resolve(strict=True)
    try:
        relative = candidate.relative_to(work_root)
    except ValueError as error:
        raise ReleaseValidationError("report path must be beneath AI/work") from error
    if len(relative.parts) != 3 or relative.parts[1] != SUBJECT or relative.parts[2] != REPORT_NAME:
        raise ReleaseValidationError(
            f"report path must be AI/work/<run-id>/{SUBJECT}/{REPORT_NAME}"
        )
    workspace_code_audit._validate_output_directory(candidate.parent)
    return candidate


def _allocate_report_path() -> tuple[str, Path]:
    allocation = allocate_work_directory(
        work_root=REPOSITORY_ROOT / "AI" / "work",
        subject=SUBJECT,
    )
    return allocation.run_id, allocation.path / REPORT_NAME


def _gate(
    gate_id: str,
    checks: Mapping[str, Check],
    dependencies: Iterable[str],
    *,
    disposition: str | None = None,
) -> dict[str, Any]:
    evidence = [checks[name] for name in dependencies]
    status = combine(evidence)
    if status in {"NOT_RUN", "INAPPLICABLE"} and not disposition:
        reasons = sorted({
            item.disposition
            for item in evidence
            if item.status == status and item.disposition
        })
        fallback = (
            "required evidence was not run"
            if status == "NOT_RUN"
            else "gate is outside the selected release scope"
        )
        disposition = "; ".join(reasons) or fallback
    return {
        "description": GATE_DESCRIPTIONS[gate_id],
        "disposition": disposition,
        "evidence": [item.check_id for item in evidence],
        "gate_id": gate_id,
        "status": status,
    }


def _audit_check(report_path: Path) -> Check:
    try:
        audit_directory = report_path.parent
        artifacts = (
            audit_directory / workspace_code_audit.LEDGER_NAME,
            audit_directory / workspace_code_audit.SUMMARY_NAME,
        )
        summary = (
            workspace_code_audit._check(audit_directory)
            if any(path.exists() for path in artifacts)
            else workspace_code_audit._generate(audit_directory)
        )
    except Exception as error:  # noqa: BLE001 -- report the gate error and still emit final status
        return Check(
            "aggregate_code_audit",
            "ERROR",
            (),
            None,
            None,
            None,
            str(error)[-2000:],
        )
    return Check(
        "aggregate_code_audit",
        str(summary["status"]),
        (),
        0 if summary["status"] == "PASS" else 1,
        None,
        None,
        "",
    )


def _process_cleanup_evidence(
    before: ProcessSnapshot,
    after: ProcessSnapshot,
    launched: frozenset[ProcessIdentity],
    launch_uncertainties: tuple[str, ...],
) -> tuple[list[str], list[str], list[str]]:
    errors = []
    if not before.complete:
        errors.extend(before.errors or ("initial process snapshot was incomplete",))
    if not after.complete:
        errors.extend(after.errors or ("final process snapshot was incomplete",))
    uncertainties = set(launch_uncertainties)
    launched_by_pid: dict[int, list[ProcessIdentity]] = {}
    for identity in launched:
        launched_by_pid.setdefault(identity.pid, []).append(identity)
    for pid in launched_by_pid:
        omission = after.omission_for(pid)
        if pid not in after and omission:
            uncertainties.add(f"launched pid={pid} final metadata omitted: {omission}")
    leaked = []
    for pid, identity in sorted(after.items()):
        prior = before.get(pid)
        if prior is not None and same_process_generation(identity, prior):
            continue
        generation_uncertain = bool(
            (prior is not None and (
                identity.start_token is None or prior.start_token is None
            ))
            or (prior is None and before.omission_for(pid))
        )
        current = pid
        child: ProcessIdentity | None = None
        seen = set()
        while current and current not in seen:
            seen.add(current)
            observed = after.get(current)
            launched_generations = launched_by_pid.get(current, ())
            if observed is None:
                reason = after.omission_for(current)
                if launched_generations:
                    label = "launched ancestor is no longer observable"
                elif generation_uncertain:
                    break
                else:
                    label = "numeric parent generation is no longer observable"
                uncertainties.add(
                    f"pid={pid} {label} at pid={current}"
                    + (f": {reason}" if reason else "")
                )
                break
            if child is not None:
                if child.start_token is None or observed.start_token is None:
                    generation_uncertain = True
                elif observed.start_token > child.start_token:
                    break
            if launched_generations:
                if observed.start_token is None or any(
                    item.start_token is None for item in launched_generations
                ):
                    uncertainties.add(
                        f"pid={pid} launched candidate pid={current} lacks a start token"
                    )
                elif any(
                    same_process_generation(observed, item)
                    for item in launched_generations
                ):
                    if generation_uncertain and current != pid:
                        uncertainties.add(
                            f"pid={pid} ancestry reaching launched pid={current} "
                            "has unresolved generation metadata"
                        )
                    else:
                        leaked.append(f"pid={pid} name={identity.name}")
                break
            baseline = before.get(current)
            if current != pid and baseline is not None:
                if same_process_generation(observed, baseline):
                    break
                if observed.start_token is None or baseline.start_token is None:
                    generation_uncertain = True
            if current != pid and baseline is None and before.omission_for(current):
                generation_uncertain = True
            child = observed
            current = observed.parent_pid
    return errors, leaked, sorted(uncertainties)


def _cleanup_check(
    *,
    run_id: str,
    before_work: frozenset[str],
    before_runtime: FilesystemSnapshot,
    before_processes: ProcessSnapshot,
    launched_processes: frozenset[ProcessIdentity],
    launch_uncertainties: tuple[str, ...] = (),
    wsl_required: bool = False,
    wsl_evaluated: bool = False,
    test_run_root: Path | None = None,
    test_run_outer: bool = False,
    test_cleanup_error: str | None = None,
) -> Check:
    after_work = _snapshot_entries(REPOSITORY_ROOT / "AI" / "work")
    runtime_cleanup_errors = _retire_new_empty_directories(
        REPOSITORY_ROOT / "AI" / "runtime",
        before_runtime,
    )
    after_runtime = _snapshot_filesystem(REPOSITORY_ROOT / "AI" / "runtime")
    allowed_work = {
        item
        for item in after_work
        if item == run_id or item.startswith(run_id + "/")
    }
    leaked_filesystem = sorted(after_work - before_work - allowed_work)
    runtime_changes = _snapshot_changes(before_runtime, after_runtime)
    runtime_evidence_errors = tuple(sorted(
        {f"before: {item}" for item in before_runtime.errors}
        | {f"after: {item}" for item in after_runtime.errors}
    ))
    after_processes = process_snapshot()
    process_errors, leaked_processes, process_uncertainties = _process_cleanup_evidence(
        before_processes,
        after_processes,
        launched_processes,
        launch_uncertainties,
    )
    retained = f"AI/work/{run_id}/{SUBJECT}/ (release report and aggregate audit)"
    detail = [f"intentionally_retained={retained}"]
    if test_cleanup_error:
        detail.append(f"shared_test_root_cleanup=FAIL error={test_cleanup_error}")
    elif test_run_root is not None and test_run_outer:
        cleanup_status = "FAIL" if os.path.lexists(test_run_root) else "PASS"
        detail.append(f"shared_test_root_cleanup={cleanup_status} root={test_run_root.name}")
    elif test_run_root is not None:
        detail.append(f"shared_test_root_cleanup=INHERITED root={test_run_root.name}")
    detail.extend(f"filesystem_leak={item}" for item in leaked_filesystem[-40:])
    detail.extend(f"runtime_change={item}" for item in runtime_changes)
    detail.extend(f"runtime_evidence_error={item}" for item in runtime_evidence_errors)
    detail.extend(f"process_leak={item}" for item in leaked_processes[-40:])
    detail.extend(f"process_evidence_error={item}" for item in process_errors[-40:])
    detail.extend(f"process_indeterminate={item}" for item in process_uncertainties[-40:])
    detail.extend(f"runtime_cleanup_error={item}" for item in runtime_cleanup_errors[-40:])
    if wsl_required and not wsl_evaluated:
        detail.append("wsl_cleanup=NOT_RUN (selected WSL-owned operation was not evaluated)")
    elif wsl_required:
        detail.append("wsl_cleanup=PASS")
    else:
        detail.append("wsl_cleanup=INAPPLICABLE (no WSL-owned operation was selected)")
    failed = bool(
        leaked_filesystem
        or runtime_changes
        or leaked_processes
        or runtime_cleanup_errors
        or test_cleanup_error
        or (test_run_outer and test_run_root is not None and os.path.lexists(test_run_root))
    )
    if process_errors or runtime_evidence_errors:
        status = "ERROR"
        exit_code = None
        disposition = "process or runtime cleanup evidence could not be enumerated completely"
    elif failed:
        status = "FAIL"
        exit_code = 1
        disposition = "task-attributable process or filesystem state remains"
    elif process_uncertainties or (wsl_required and not wsl_evaluated):
        status = "NOT_RUN"
        exit_code = None
        reasons = []
        if process_uncertainties:
            reasons.append("process attribution is indeterminate")
        if wsl_required and not wsl_evaluated:
            reasons.append("WSL cleanup was not evaluated")
        disposition = "; ".join(reasons)
    else:
        status = "PASS"
        exit_code = 0
        disposition = None
    return Check(
        "strict_cleanup",
        status,
        (),
        exit_code,
        None,
        None,
        "\n".join(detail),
        disposition,
    )


def _gates(checks: Mapping[str, Check]) -> list[dict[str, Any]]:
    windows = tuple(f"python_windows_{lane}" for lane in ("core", "platform", "slow"))
    linux = tuple(f"python_linux_{lane}" for lane in ("core", "platform", "slow"))
    both = windows + linux
    gates = [
        _gate("import_read_purity", checks, both),
        _gate("allocation", checks, both),
        _gate("database", checks, both),
        _gate("test_tables", checks, both),
        _gate("vectors", checks, both),
        _gate("python", checks, both),
        _gate(
            "extension",
            checks,
            (
                "extension_dynamic",
                "extension_vsix",
                "extension_locked_install",
                "extension_locked_test",
            ),
        ),
        _gate(
            "claude_worker",
            checks,
            (
                "claude_worker_compiled",
                "claude_worker_locked_install",
                "claude_worker_locked_test",
            ),
        ),
        _gate(
            "installers",
            checks,
            (
                "installer_static",
                "installer_windows_machine_acceptance",
                "installer_linux_machine_acceptance",
            ),
        ),
        _gate(
            "public_surface",
            checks,
            ("public_contract", "dependency_audit", "aggregate_code_audit", "remote_ci"),
        ),
        _gate("live_systems", checks, tuple(f"live_{name}" for name in LIVE_PROVIDERS)),
        _gate("cleanup", checks, ("strict_cleanup",)),
    ]
    gates.append({
        "description": GATE_DESCRIPTIONS["final_report"],
        "disposition": None,
        "evidence": list(EXPECTED_CHECK_IDS),
        "gate_id": "final_report",
        "status": "PASS",
    })
    return gates


def _validate_report_contract(report: Mapping[str, Any]) -> None:
    validate_report_contract(report)


def _atomic_report(path: Path, report: dict[str, Any]) -> None:
    temporary = path.with_name(path.name + ".pending")
    try:
        with temporary.open("x", encoding="utf-8", newline="\n") as handle:
            json.dump(report, handle, ensure_ascii=True, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        if temporary.exists():
            temporary.unlink()
        raise


def _write_report(
    report_path: Path,
    run_id: str,
    checks: list[Check],
    before_work: frozenset[str],
    before_runtime: FilesystemSnapshot,
    before_processes: ProcessSnapshot,
    launched_processes: frozenset[ProcessIdentity],
    launch_uncertainties: tuple[str, ...],
    test_run_root: Path,
    test_run_outer: bool,
    test_cleanup_error: str | None,
) -> dict[str, Any]:
    checks.append(_audit_check(report_path))
    checks.append(_cleanup_check(
        run_id=run_id,
        before_work=before_work,
        before_runtime=before_runtime,
        before_processes=before_processes,
        launched_processes=launched_processes,
        launch_uncertainties=launch_uncertainties,
        wsl_required=False,
        test_run_root=test_run_root,
        test_run_outer=test_run_outer,
        test_cleanup_error=test_cleanup_error,
    ))
    check_ids = tuple(check.check_id for check in checks)
    if check_ids != EXPECTED_CHECK_IDS or len(set(check_ids)) != len(check_ids):
        raise ReleaseValidationError("release execution produced an inexact or duplicate check inventory")
    indexed = {check.check_id: check for check in checks}
    gates = _gates(indexed)
    inventory_sha256, file_count = _inventory()
    report = {
        "checks": [check.as_json() for check in checks],
        "created_at": datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z"),
        "gates": gates,
        "inventory_file_count": file_count,
        "inventory_sha256": inventory_sha256,
        "run_id": run_id,
        "schema_version": SCHEMA_VERSION,
        "status": "PASS"
        if all(gate["status"] in {"PASS", "INAPPLICABLE"} for gate in gates)
        else "FAIL",
    }
    _validate_report_contract(report)
    _atomic_report(report_path, report)
    return report


def _execute(arguments: argparse.Namespace) -> tuple[dict[str, Any], Path]:
    if arguments.report_path:
        report_path = _validate_report_path(arguments.report_path, must_exist=False)
        run_id = report_path.parents[1].name
    else:
        run_id, report_path = _allocate_report_path()
    before_work = _snapshot_entries(REPOSITORY_ROOT / "AI" / "work")
    before_runtime = _snapshot_filesystem(REPOSITORY_ROOT / "AI" / "runtime")
    reset_process_tracking()
    before_processes = process_snapshot()
    context = resolve_test_context(REPOSITORY_ROOT)
    environment = test_child_environment(context)
    test_cleanup_error = None
    try:
        checks = local_checks(
            arguments.approve_network_installs,
            include_extension=arguments.include_extension,
            include_linux=arguments.include_linux,
            context=context,
            environment=environment,
        )
        checks.extend(live_checks(
            arguments.live_provider,
            comfy_workflow=arguments.comfy_workflow,
            comfy_mcp=arguments.comfy_mcp,
            context=context,
            environment=environment,
        ))
        checks.extend(installer_machine_checks(
            approve_machine_changes=arguments.approve_installer_machine_changes,
            approve_network=arguments.approve_network_installs,
            include_linux=arguments.include_linux,
            target_subject=arguments.installer_target_subject,
            context=context,
            environment=environment,
        ))
        checks.append(inapplicable(
            "remote_ci",
            "remote CI is an owner-only post-push boundary outside this local report",
        ))
    finally:
        if context.outer:
            try:
                cleanup_test_context(context)
            except Exception as error:  # noqa: BLE001 -- cleanup failure is release evidence
                test_cleanup_error = f"{type(error).__name__}: {error}"
    report = _write_report(
        report_path,
        run_id,
        checks,
        before_work,
        before_runtime,
        before_processes,
        launched_process_identities(),
        launch_tracking_uncertainties(),
        context.root,
        context.outer,
        test_cleanup_error,
    )
    return report, report_path


def _check_report(path: Path) -> dict[str, Any]:
    report_path = _validate_report_path(path, must_exist=True)
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ReleaseValidationError(f"report cannot be read: {error}") from error
    if not isinstance(report, dict) or report.get("schema_version") != SCHEMA_VERSION:
        raise ReleaseValidationError("release report schema is invalid")
    if report.get("run_id") != report_path.parents[1].name:
        raise ReleaseValidationError("release report run ID does not match its allocated path")
    _validate_report_contract(report)
    inventory_sha256, file_count = _inventory()
    if (
        report.get("inventory_sha256") != inventory_sha256
        or report.get("inventory_file_count") != file_count
    ):
        raise ReleaseValidationError("authored-code inventory changed after the report")
    workspace_code_audit._check(report_path.parent)
    return {"gate_count": len(report["gates"]), "status": report.get("status")}


def _installer_subject(value: str) -> str:
    try:
        return validate_subject(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--list", action="store_true", help="list gates without creating anything")
    action.add_argument(
        "--preflight",
        action="store_true",
        help="check prerequisites without creating anything",
    )
    action.add_argument(
        "--all-local",
        action="store_true",
        help="run the current Windows local scope and any explicit development selections",
    )
    action.add_argument("--check", type=Path, metavar="REPORT", help="validate a report")
    parser.add_argument("--live-provider", action="append", choices=LIVE_PROVIDERS, default=[])
    parser.add_argument(
        "--include-extension",
        action="store_true",
        help="include in-development extension and Claude-worker validation",
    )
    parser.add_argument(
        "--include-linux",
        action="store_true",
        help="include in-development genuine Linux validation; WSL is not a substitute",
    )
    parser.add_argument(
        "--comfy-workflow",
        type=Path,
        help="explicit API-format workflow for selected ComfyUI/MCP live acceptance",
    )
    parser.add_argument(
        "--comfy-mcp",
        action="store_true",
        help="explicitly include the ComfyUI MCP route and API-vs-MCP parity",
    )
    parser.add_argument(
        "--approve-network-installs",
        action="store_true",
        help="owner confirms separate approval for package installs, downloads, and advisory lookup",
    )
    parser.add_argument(
        "--approve-installer-machine-changes",
        action="store_true",
        help="owner separately approves clean and warm installer machine acceptance",
    )
    parser.add_argument(
        "--installer-target-subject",
        type=_installer_subject,
        help="exact valid subject for the run-owned non-system-drive installer target",
    )
    parser.add_argument("--report-path", type=Path, help="existing allocated report destination")
    return parser


def main(argv: list[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    if (
        arguments.live_provider
        or arguments.comfy_workflow
        or arguments.comfy_mcp
        or arguments.approve_network_installs
        or arguments.approve_installer_machine_changes
        or arguments.installer_target_subject
        or arguments.report_path
    ) and not arguments.all_local:
        raise SystemExit("live/network/installer/report options require --all-local")
    if (
        arguments.include_extension or arguments.include_linux
    ) and not (arguments.all_local or arguments.preflight):
        raise SystemExit("development-scope options require --preflight or --all-local")
    if arguments.installer_target_subject and not arguments.approve_installer_machine_changes:
        raise SystemExit(
            "--installer-target-subject requires --approve-installer-machine-changes"
        )
    if (arguments.comfy_workflow or arguments.comfy_mcp) and "comfyui" not in arguments.live_provider:
        raise SystemExit("ComfyUI workflow/MCP options require --live-provider comfyui")
    try:
        if arguments.list:
            result = {
                "gates": [
                    {"description": description, "gate_id": gate_id}
                    for gate_id, description in GATE_DESCRIPTIONS.items()
                ],
                "live_providers": list(LIVE_PROVIDERS),
                "status": "PASS",
            }
        elif arguments.preflight:
            result = preflight(
                include_extension=arguments.include_extension,
                include_linux=arguments.include_linux,
            )
        elif arguments.check:
            result = _check_report(arguments.check)
        else:
            report, path = _execute(arguments)
            result = {"report_path": os.fspath(path), "status": report["status"]}
    except (OSError, ReleaseValidationError, RuntimeError, sqlite3.Error, ValueError) as error:
        result = {"error": str(error), "status": "ERROR"}
    print(_canonical(result))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
