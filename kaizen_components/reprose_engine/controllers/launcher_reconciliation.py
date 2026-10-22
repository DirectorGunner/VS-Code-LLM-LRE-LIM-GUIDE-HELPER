"""Reconciliation of retained launcher journals: terminal records, receipts, retirement, and the admission check that
proves every retained launch absent, or adopted by the controller rows its processes joined, before a new one
starts."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any, Callable

from kaizen_components.paths import shown_path
from kaizen_components.message_display import capture as owned_capture, exception as display_exception, text as owned_text, attach as display_attach

from . import launcher_diagnostics as _diagnostics
from . import launcher_recovery as recovery
from .launcher_process import _controller_adoptions, _descendants, _identity_valid, _posix_group_absence, _same_identity


def _retained_record_problem(path: Path, payload: dict[str, Any], *, windows: bool, _display=None) -> str | None:
    controllers, problem = _diagnostics.relay(_display, recovery._validate_controllers, payload.get("controllers"), windows=windows)
    if problem is not None:
        return problem
    if payload.get("status") not in {"absence-proven", "adoption-proven"}:
        return _diagnostics.record(owned_text('recovery.record.retained_ownership'), _display)
    return _diagnostics.relay(_display, _terminal_problem, path, payload, controllers, windows=windows)


def _terminal_problem(
    path: Path,
    payload: dict[str, Any],
    controllers: list[dict[str, Any]],
    *,
    windows: bool,
    _display=None,
) -> str | None:
    proof = payload.get("proof")
    if not isinstance(proof, dict) or not recovery._valid_timestamp(proof.get("at")):
        return _diagnostics.record(owned_text('recovery.proof.timestamp'), _display)
    if (
        not recovery._valid_inventory(proof.get("pids"))
        or not recovery._valid_inventory(proof.get("process_groups"))
        or proof["pids"] != recovery._pids(payload)
        or proof["process_groups"] != recovery._groups(payload)
    ):
        return _diagnostics.record(owned_text('recovery.proof.inventory'), _display)
    status = payload.get("status")
    kind = proof.get("kind")
    if status == "absence-proven":
        if kind == "windows-contained-launch":
            from .launcher_transaction import proof_problem

            return _diagnostics.relay(_display, proof_problem, path.parent, payload, proof)
        if kind == "interrupted-startup-settled":
            from .launcher_interrupted import interrupted_proof_problem

            return _diagnostics.relay(_display, interrupted_proof_problem, path.parent.parent.parent, payload, proof)
        if kind == "startup-refusal":
            from .launcher_refusal import refusal_proof_problem

            return _diagnostics.relay(_display, refusal_proof_problem, path.parent, payload, proof.get("controllers"))
        if kind not in {"rollback", "admission-reconciliation", "creator-absence"}:
            return _diagnostics.record(owned_text('recovery.proof.absence_kind'), _display)
        if kind == "creator-absence" and (
            controllers
            or proof.get("creator_pid") != payload["creator"]["pid"]
        ):
            return _diagnostics.record(owned_text('recovery.proof.creator'), _display)
        if kind == "creator-absence":
            creator_state = proof.get("creator_state")
            successor = proof.get("successor_identity")
            if creator_state == recovery.REASON_EXITED:
                if successor is not None:
                    return _diagnostics.record(owned_text('recovery.proof.creator_successor'), _display)
            elif not (
                creator_state == "different-birth"
                and _identity_valid(
                    successor, payload["creator"]["pid"], windows=windows
                )
                and not _same_identity(payload["creator"], successor, windows=windows)
            ):
                return _diagnostics.record(owned_text('recovery.proof.creator_stale'), _display)
        if kind == "admission-reconciliation":
            if not controllers:
                return _diagnostics.record(owned_text('recovery.proof.admission_controllers'), _display)
            if windows and any(row["activated"] for row in controllers):
                return _diagnostics.record(owned_text('recovery.proof.windows_containment'), _display)
            if any(
                not _identity_valid(
                    row.get("birth_identity"), row.get("pid"), windows=windows
                ) for row in controllers
            ):
                return _diagnostics.record(owned_text('recovery.proof.admission_identity'), _display)
        return None
    if status != "adoption-proven" or kind not in {"controller-adoption", "controller-startup-settled"}:
        return _diagnostics.record(owned_text('recovery.proof.status_kind'), _display)
    if (
        not windows
        or not controllers
        or "launch_complete_at" not in payload
        or any(not row["activated"] for row in controllers)
    ):
        return _diagnostics.record(owned_text('recovery.proof.adoption_completion'), _display)
    adopted_controllers = proof.get("controllers")
    if not isinstance(adopted_controllers, list) or len(adopted_controllers) != len(controllers):
        return _diagnostics.record(owned_text('recovery.proof.adoption_incomplete'), _display)
    if kind == "controller-startup-settled":
        from .launcher_refusal import refusal_proof_problem

        for row, item in zip(controllers, adopted_controllers):
            if not isinstance(item, dict) or type(item.get("index")) is not int or item["index"] != row["index"]:
                return _diagnostics.record(owned_text('recovery.proof.mixed_malformed'), _display)
            if set(item) == {"index", "refusal"}:
                problem = _diagnostics.relay(_display, refusal_proof_problem, path.parent, payload, [item["refusal"]], controllers=[row])
            elif set(item) == {"index", "adoption"}:
                single = dict(payload, proof={**proof, "kind": "controller-adoption", "controllers": [item["adoption"]]})
                problem = _diagnostics.relay(_display, _terminal_problem, path, single, [row], windows=windows)
            else:
                return _diagnostics.record(owned_text('recovery.proof.mixed_outcome'), _display)
            if problem is not None:
                return problem
        return None
    from .launcher_binding import matches

    expected = {(row["index"], row["pid"]): row for row in controllers}
    seen: set[tuple[object, object]] = set()
    adopters: set[str] = set()
    for item in adopted_controllers:
        if not isinstance(item, dict):
            return _diagnostics.record(owned_text('recovery.proof.adoption_malformed'), _display)
        key = (item.get("index"), item.get("pid"))
        row = expected.get(key)
        controller_id = item.get("controller_id")
        joined = item.get("started_at")
        identity = item.get("birth_identity")
        binding = item.get("launcher_binding")
        controller_pid = identity.get("pid") if isinstance(identity, dict) else None
        bound = row is not None and binding is not None and matches(
            binding, payload["launch_id"], row, identity,
        )
        if (
            row is None
            or key in seen
            or not isinstance(controller_id, str)
            or controller_id in adopters
            or controller_id.rsplit("-", 1)[-1] != str(controller_pid)
            or isinstance(joined, bool)
            or not isinstance(joined, (int, float))
            or not math.isfinite(joined)
            or joined <= 0
            or not _identity_valid(identity, controller_pid, windows=windows)
            or (row.get("launch_token") is not None and not bound)
            or (binding is not None and not bound)
            or (not bound and not _same_identity(row["birth_identity"], identity, windows=windows))
        ):
            return _diagnostics.record(owned_text('recovery.proof.adoption_malformed'), _display)
        seen.add(key)
        adopters.add(controller_id)
    return None


def _receipt_terminal(path: Path, payload: dict[str, Any]) -> dict[str, Any] | None:
    """Resume an interrupted retirement only when its receipt binds this exact journal."""
    receipt = path.parent / "launcher-receipts" / path.name
    if not receipt.exists():
        return None
    retained = json.loads(receipt.read_text(encoding="utf-8"))
    if not isinstance(retained, dict) or retained.get("schema") != "reprose-launcher-receipt/v1":
        raise display_exception(recovery.RecoveryAdmissionError, 'launcher.receipt.malformed')
    terminal = retained.get("terminal")
    if not isinstance(terminal, dict) or recovery._record_problem(terminal, windows=terminal.get("platform") == "windows"):
        raise display_exception(recovery.RecoveryAdmissionError, 'launcher.receipt.terminal')
    if payload != terminal and (
        retained.get("source") != payload
        or retained.get("source_sha256") != hashlib.sha256(path.read_bytes()).hexdigest()
    ):
        raise display_exception(recovery.RecoveryAdmissionError, 'launcher.receipt.binding')
    for key in ("schema", "kind", "launch_id", "platform", "creator", "controllers", "created_at",
                "launch_complete_at", "launch_contract"):
        if terminal.get(key) != payload.get(key):
            raise display_exception(recovery.RecoveryAdmissionError, 'launcher.receipt.identity')
    rows = terminal.get("controllers")
    if not isinstance(rows, list):
        raise display_exception(recovery.RecoveryAdmissionError, 'launcher.receipt.controllers')
    problem_display = []
    controllers, problem = _diagnostics.relay(problem_display, recovery._validate_controllers, rows, windows=terminal["platform"] == "windows")
    if problem is None:
        problem = _diagnostics.relay(problem_display, _terminal_problem, path, terminal, controllers, windows=terminal["platform"] == "windows")
    if problem is not None:
        raise display_exception(recovery.RecoveryAdmissionError, 'launcher.receipt.proof', problem=_diagnostics.selected(problem, problem_display))
    return terminal


def _retire(path: Path, terminal: dict[str, Any]) -> None:
    """Keep the original record and terminal evidence before retiring its admission sentinel."""
    receipt = path.parent / "launcher-receipts" / path.name
    if receipt.exists():
        retained = _receipt_terminal(path, json.loads(path.read_bytes()))
        if retained != terminal:
            raise display_exception(recovery.RecoveryAdmissionError, 'launcher.receipt.conflict')
    else:
        raw = path.read_bytes()
        recovery._atomic_write(receipt, {
            "schema": "reprose-launcher-receipt/v1", "source_sha256": hashlib.sha256(raw).hexdigest(),
            "source": json.loads(raw), "terminal": terminal,
        })
    recovery._atomic_write(path, terminal)
    path.unlink(missing_ok=True)


def _terminalize(
    path: Path, payload: dict[str, Any], status: str, proof: dict[str, Any], *, apply: bool = True,
) -> None:
    terminal = dict(payload)
    terminal.update(status=status, proof=proof)
    problem_display = []
    base_problem = _diagnostics.relay(problem_display, recovery._record_problem,
        terminal, windows=terminal.get("platform") == "windows"
    )
    if base_problem is not None:
        raise display_exception(recovery.RecoveryAdmissionError, 'launcher.terminal.malformed', problem=_diagnostics.selected(base_problem, problem_display))
    raw_controllers = terminal.get("controllers")
    if not isinstance(raw_controllers, list):
        raise display_exception(recovery.RecoveryAdmissionError, 'launcher.terminal.controllers')
    controllers, problem = _diagnostics.relay(problem_display, recovery._validate_controllers,
        raw_controllers, windows=terminal.get("platform") == "windows"
    )
    if problem is None and controllers is not None:
        problem = _diagnostics.relay(problem_display, _terminal_problem,
            path, terminal, controllers, windows=terminal.get("platform") == "windows"
        )
    if problem is not None:
        raise display_exception(recovery.RecoveryAdmissionError, 'launcher.terminal.malformed', problem=_diagnostics.selected(problem, problem_display))
    if apply:
        _retire(path, terminal)


def _reconcile_record(
    path: Path,
    payload: dict[str, Any],
    *,
    windows: bool,
    read_table: Callable[[], dict[int, tuple[int, str]]],
    capture_identity: Callable[[int], dict[str, Any]],
    group_absence: Callable[[int], tuple[bool, str]],
    apply: bool = True,
    _display=None,
) -> str | None:
    controllers = payload.get("controllers")
    if not isinstance(controllers, list):
        return _diagnostics.record(owned_text('recovery.record.controllers'), _display)
    controllers, problem = _diagnostics.relay(_display, recovery._validate_controllers, controllers, windows=windows)
    if problem is not None:
        return problem
    assert controllers is not None
    terminal = _receipt_terminal(path, payload)
    if terminal is not None:
        if apply:
            _retire(path, terminal)
        return None
    if payload.get("status") in {"absence-proven", "adoption-proven"}:
        problem = _diagnostics.relay(_display, _terminal_problem, path, payload, controllers, windows=windows)
        if problem is not None:
            return problem
        if apply:
            _retire(path, payload)
        return None
    if payload.get("status") != "unresolved":
        return _diagnostics.record(owned_text('recovery.record.status'), _display)
    if not controllers:
        creator = payload["creator"]
        try:
            if windows and payload.get("launch_contract") is not None:
                from .launcher_job import observe_owner

                current = observe_owner(creator)
            else:
                current = capture_identity(creator["pid"])
        except BaseException as exc:  # noqa: BLE001 - unavailable proof fails closed
            return _diagnostics.record(owned_text('recovery.creator.unavailable', error_name=owned_capture(type(exc).__name__), error=owned_capture(exc)), _display)
        if not isinstance(current, dict):
            return _diagnostics.record(owned_text('recovery.creator.capture'), _display)
        creator_state = recovery.REASON_EXITED
        if current.get("state") == "ok":
            if not _identity_valid(current, creator["pid"], windows=windows):
                return _diagnostics.record(owned_text('recovery.creator.identity', pid=owned_capture(creator['pid'])), _display)
            if _same_identity(creator, current, windows=windows):
                return _diagnostics.record(owned_text('recovery.creator.active', pid=owned_capture(creator['pid'])), _display)
            creator_state = "different-birth"
        elif current.get("reason") != recovery.REASON_EXITED:
            return _diagnostics.record(owned_text('recovery.creator.reason', pid=owned_capture(creator['pid']), reason=owned_capture(current.get('reason'))), _display)
        proof = recovery._absence_proof(payload, "creator-absence")
        proof["creator_pid"] = creator["pid"]
        proof["creator_state"] = creator_state
        if creator_state == "different-birth":
            proof["successor_identity"] = current
        _terminalize(path, payload, "absence-proven", proof, apply=apply)
        return None
    if windows and payload.get("launch_contract") is not None:
        from .launcher_job import observe_owner
        from .launcher_transaction import reconcile

        settled, job_problem = _diagnostics.relay(_display, reconcile, path.parent, payload, capture_identity=capture_identity,
                                        apply=apply, observe_owner=observe_owner)
        if settled is not None:
            if settled.get("active_launch"):
                return None
            # Preview can prove safe cleanup without carrying it out or writing a terminal proof.
            if apply or all(item["observation"].get("state") == "empty" for item in settled["controllers"]):
                proof = {**recovery._absence_proof(payload, "windows-contained-launch"), **settled}
                _terminalize(path, payload, "absence-proven", proof, apply=apply)
            return None
        return job_problem
    elif windows and "launch_complete_at" not in payload:
        from .launcher_interrupted import interrupted_startup_proof

        settled, interrupted_problem = interrupted_startup_proof(
            path.parent.parent.parent, payload, capture_identity=capture_identity, process_table=read_table,
        )
        if settled is not None:
            proof = {**recovery._absence_proof(payload, "interrupted-startup-settled"), **settled}
            _terminalize(path, payload, "absence-proven", proof, apply=apply)
            return None
    adopted = None
    if windows and "launch_complete_at" in payload:
        from .launcher_refusal import startup_refusals

        refused = startup_refusals(path.parent, payload, capture_identity=capture_identity, read_table=read_table)
        if refused is not None:
            proof = recovery._absence_proof(payload, "startup-refusal")
            proof["controllers"] = refused
            _terminalize(path, payload, "absence-proven", proof, apply=apply)
            return None
    if "launch_complete_at" in payload:
        adopted = _controller_adoptions(
            path.parent,
            controllers,
            windows=windows,
            launch_id=payload["launch_id"],
        )
    if adopted is not None:
        proof = recovery._absence_proof(payload, "controller-adoption")
        proof["controllers"] = adopted
        _terminalize(path, payload, "adoption-proven", proof, apply=apply)
        return None
    if windows and "launch_complete_at" in payload and len(controllers) > 1:
        from .launcher_refusal import startup_refusals

        settled = []
        for row in controllers:
            adoption = _controller_adoptions(path.parent, [row], windows=True, launch_id=payload["launch_id"])
            if adoption is not None:
                settled.append({"index": row["index"], "adoption": adoption[0]})
                continue
            refusal = startup_refusals(path.parent, payload, capture_identity=capture_identity,
                                       read_table=read_table, controllers=[row])
            if refusal is None:
                break
            settled.append({"index": row["index"], "refusal": refusal[0]})
        if len(settled) == len(controllers):
            proof = recovery._absence_proof(payload, "controller-startup-settled")
            proof["controllers"] = settled
            _terminalize(path, payload, "adoption-proven", proof, apply=apply)
            return None
    try:
        table = read_table()
    except BaseException as exc:  # noqa: BLE001 - unavailable proof fails closed
        return _diagnostics.record(owned_text('recovery.table.exception', error_name=owned_capture(type(exc).__name__), error=owned_capture(exc)), _display)
    for row in controllers:
        pid = row.get("pid")
        if not isinstance(pid, int) or isinstance(pid, bool) or pid < 1:
            return _diagnostics.record(owned_text('recovery.identity.missing_pid'), _display)
        identity = row["birth_identity"]
        if not _identity_valid(identity, pid, windows=windows):
            return _diagnostics.record(owned_text('recovery.identity.birth', pid=owned_capture(pid)), _display)
        try:
            current = capture_identity(pid)
        except BaseException as exc:  # noqa: BLE001 - unavailable proof fails closed
            return _diagnostics.record(owned_text('recovery.identity.exception', pid=owned_capture(pid), error_name=owned_capture(type(exc).__name__), error=owned_capture(exc)), _display)
        if not isinstance(current, dict):
            return _diagnostics.record(owned_text('recovery.identity.capture', pid=owned_capture(pid)), _display)
        if current.get("state") == "ok":
            if _same_identity(identity, current, windows=windows):
                return _diagnostics.record(owned_text('recovery.identity.active', pid=owned_capture(pid)), _display)
            return _diagnostics.record(owned_text('recovery.identity.mismatch', pid=owned_capture(pid)), _display)
        if current.get("reason") != recovery.REASON_EXITED:
            return _diagnostics.record(owned_text('recovery.identity.reason', pid=owned_capture(pid), reason=owned_capture(current.get('reason'))), _display)
        if windows and row["activated"]:
            return _diagnostics.record(owned_text('recovery.identity.activated', pid=owned_capture(pid)), _display)
        if pid in table:
            return _diagnostics.record(owned_text('recovery.identity.table', pid=owned_capture(pid)), _display)
        descendants = _descendants(table, pid)
        if descendants:
            return _diagnostics.record(owned_text('recovery.identity.descendants', pid=owned_capture(pid), descendants=owned_capture(','.join(map(str, descendants)))), _display)
        if not windows:
            try:
                group_display = []
                if group_absence is _posix_group_absence:
                    absent, detail = _diagnostics.relay(group_display, group_absence, row["process_group"])
                else:
                    absent, detail = group_absence(row["process_group"])
            except BaseException as exc:  # noqa: BLE001 - unavailable proof fails closed
                return (
                    _diagnostics.record(owned_text('recovery.identity.group_exception', pid=owned_capture(pid), error_name=owned_capture(type(exc).__name__), error=owned_capture(exc)), _display)
                )
            if not absent:
                return _diagnostics.record(owned_text('recovery.identity.group_unproven', pid=owned_capture(pid), detail=_diagnostics.selected(detail, group_display)), _display)
    _terminalize(
        path,
        payload,
        "absence-proven",
        recovery._absence_proof(payload, "admission-reconciliation"),
        apply=apply,
    )
    return None


def reconcile_admission(
    directory: Path,
    *,
    windows: bool,
    read_table: Callable[[], dict[int, tuple[int, str]]],
    capture_identity: Callable[[int], dict[str, Any]],
    local_pids: list[int] | None = None,
    group_absence: Callable[[int], tuple[bool, str]] = _posix_group_absence,
    apply: bool = True,
) -> None:
    """Clear only proven-absent journals and refuse every unresolved remainder."""

    findings: list[str] = []
    finding_display = []
    details: list[dict[str, Any]] = []
    for path in sorted(directory.glob(recovery.RECOVERY_GLOB)):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            finding = owned_text('recovery.finding.unreadable', path=owned_capture(path), error_name=owned_capture(type(exc).__name__))
            findings.append(finding.canonical)
            finding_display.append(owned_capture(finding))
            details.append({"journal": shown_path(path), "pids": [], "problem": f"unreadable: {type(exc).__name__}"})
            continue
        payload, retained = recovery._normalize_record(payload)
        pids = recovery._pids(payload)
        if not pids and isinstance(payload, dict):
            creator = payload.get("creator")
            if isinstance(creator, dict) and type(creator.get("pid")) is int:
                pids = [creator["pid"]]
        rendered = ",".join(map(str, pids)) or "unknown"
        rendered_display = owned_capture(rendered) if pids else owned_capture(owned_text('recovery.unknown'))
        if recovery._record_problem(payload, windows=windows) is not None:
            finding = owned_text('recovery.finding.invalid', path=owned_capture(path), pids=rendered_display)
            findings.append(finding.canonical)
            finding_display.append(owned_capture(finding))
            details.append({"journal": shown_path(path), "pids": pids, "problem": "invalid recovery record"})
            continue
        problem_display = []
        try:
            if retained:
                problem = _diagnostics.relay(problem_display, _retained_record_problem, path, payload, windows=windows)
            else:
                problem = _diagnostics.relay(problem_display, _reconcile_record,
                    path,
                    payload,
                    windows=windows,
                    read_table=read_table,
                    capture_identity=capture_identity,
                    group_absence=group_absence,
                    apply=apply,
                )
        except BaseException as exc:  # noqa: BLE001 - mutation uncertainty blocks
            problem = _diagnostics.record(owned_text('recovery.finding.exception', error_name=owned_capture(type(exc).__name__), error=owned_capture(exc)), problem_display)
        if problem:
            finding = owned_text('recovery.finding.problem', path=owned_capture(path), pids=rendered_display, problem=_diagnostics.selected(problem, problem_display))
            findings.append(finding.canonical)
            finding_display.append(owned_capture(finding))
            details.append({"journal": shown_path(path), "pids": pids, "problem": problem})
    local = sorted(set(local_pids or ()))
    if local:
        finding = owned_text('recovery.finding.retained', pids=owned_capture(','.join(map(str, local))))
        findings.append(finding.canonical)
        finding_display.append(owned_capture(finding))
        details.append({"journal": None, "pids": local, "problem": "in-process retained ownership"})
    if findings:
        message = owned_text('recovery.finding.refused', findings=_diagnostics.joined(finding_display))
        raise display_attach(recovery.RecoveryAdmissionError(message.canonical, findings=details), message)


def check_admission(directory: Path, **options) -> None:
    """Preview the actual recovery gate without creating a lock, receipt, or launch journal."""
    for selected in recovery._admission_paths(directory):
        reconcile_admission(selected, **options, apply=False)
