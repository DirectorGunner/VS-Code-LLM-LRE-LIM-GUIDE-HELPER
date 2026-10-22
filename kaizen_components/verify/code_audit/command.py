"""Code audit command surface."""

from __future__ import annotations

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

from kaizen_components.language_text import command, flag, word
from kaizen_components.paths import shown_error
import os
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from kaizen_components.verify.code_line_audit_scan import AuditedFile
from kaizen_components.verify.code_line_audit_scan import AuditError
from kaizen_components.verify.code_line_audit_scan import audit_file
from kaizen_components.verify.code_line_audit_scan import discover_code_files
from kaizen_components.verify.code_line_audit_store import MAINTENANCE_EFFECTS
from kaizen_components.verify.code_line_audit_store import reconcile_inventory
from kaizen_components.denials import KaizenDenied, usage_denial
from kaizen_components.paths import SOURCE_ROOT, path_in_root, resolve_declared_path, shown_path, stored_path
from kaizen_components.verify.code_audit.checks import evaluate_records
from kaizen_components.code_classification import NonCodeTargetError
from kaizen_components.verify.code_audit.reviewer import review_names
from kaizen_components.verify.code_audit.settings import load_audit_limits
from kaizen_components.verify.code_audit.store import AuditRun
from kaizen_components.verify.code_audit.store import begin_run
from kaizen_components.verify.code_audit.store import complete_run
from kaizen_components.verify.code_audit.store import findings_read
from kaizen_components.verify.code_audit.store import heartbeat
from kaizen_components.verify.code_audit.store import mark_incomplete
from kaizen_components.verify.code_audit.store import status_read
from kaizen_components.verify.code_audit.tokens import AuditTokenizer
from kaizen_components.verify.code_audit.tokens import TokenizerUnavailable


_ACTIONS = frozenset({"audit", "findings", "status"})


def _workspace() -> Path:
    """The source root. The audit walks the tree under development, so no argument selects another."""

    try:
        resolved = SOURCE_ROOT.resolve(strict=True)
    except OSError as error:
        raise display.exception(AuditError, 'core.verify.audit_errors.workspace.missing', path=display.capture(SOURCE_ROOT)) from error
    if not resolved.is_dir():
        raise display.exception(AuditError, 'core.verify.audit_errors.workspace.directory', path=display.capture(resolved))
    return resolved


def _devroot(args: Any) -> Path:
    """The folder holding the model servers the name review reaches: dev_root, which must lie inside DEVROOT, else
    DEVROOT. With DEVROOT undeclared no folder stands in for it, and a dev_root alone authorizes nothing."""

    declared = str(os.environ.get("DEVROOT", "")).strip()
    if not declared:
        message = display.text('core.verify.audit_errors.devroot.undeclared')
        raise display.attach(AuditError(
            message.canonical,
            required_action=word('operation.verify.audit.devroot_required'),
        ), message)
    devroot = Path(declared).expanduser()
    raw = str(getattr(args, "dev_root", "") or "").strip()
    candidate = Path(raw).expanduser() if raw else devroot
    if raw and not path_in_root(devroot, candidate):
        raise AuditError(
            "dev_root lies outside DEVROOT",
            required_action=word('operation.verify.audit.devroot_boundary'),
        )
    try:
        return candidate.resolve(strict=True)
    except OSError as error:
        message = display.text('core.verify.audit_errors.devroot.missing', path=display.capture(shown_path(candidate)))
        raise display.attach(AuditError(
            message.canonical,
            required_action=word('operation.verify.audit.devroot_location'),
        ), message) from error


def _target_paths(workspace: Path, args: Any) -> tuple[Path, ...]:
    values = [
        value
        for value in (
            getattr(args, "path", None),
            *(getattr(args, "audit_target", None) or ()),
        )
        if value
    ]
    return tuple(
        resolve_declared_path(
            str(Path(str(value)) if Path(str(value)).is_absolute() else workspace / str(value)),
            field="path",
        )
        for value in values
    )


def _relative(record: AuditedFile, workspace: Path) -> str:
    """The workspace-relative key both the token metrics and the findings are filed under."""

    return record.absolute_path.relative_to(workspace).as_posix()


def _portable_path(raw: str) -> str:
    value = raw.replace("\\", "/").strip("/")
    if not value or any(part in {"", ".", ".."} for part in value.split("/")):
        raise display.exception(AuditError, 'core.verify.audit_errors.relocation.path', path=display.capture(raw, conversion='r'))
    return value


def _relocations(args: Any) -> dict[str, str] | None:
    """The declared moves as old to new paths, or None when the caller declared none.

    A declared list, even empty, records every other unmatched file as a deletion or an addition."""

    declared = getattr(args, "relocate", None)
    if declared is None:
        return None
    mappings: dict[str, str] = {}
    destinations: set[str] = set()
    for raw in declared:
        old, separator, new = str(raw).partition("=")
        if not separator:
            raise display.exception(AuditError, 'core.verify.audit_errors.relocation.pair', value=display.capture(raw, conversion='r'))
        old_path = _portable_path(old.strip())
        new_path = _portable_path(new.strip())
        if old_path in mappings and mappings[old_path] != new_path:
            raise display.exception(AuditError, 'core.verify.audit_errors.relocation.conflict', path=display.capture(old_path))
        if new_path in destinations:
            raise display.exception(AuditError, 'core.verify.audit_errors.relocation.destination', path=display.capture(new_path))
        mappings[old_path] = new_path
        destinations.add(new_path)
    return mappings


def _apply_shard_maintenance(effects: dict[str, Any]) -> dict[str, object]:
    """Opportunistic code-vector fast path: prune the derived vectors this reconcile just invalidated.

    Deliberately lossy, and deliberately not durable. The authority is the shard-side sweep; this only
    shortens the window in which the shard answers with vectors for lines that no longer exist, so a
    crash between the control commit and here costs one later sweep and nothing else. Scheduling it
    durably would need a leased outbox, which is a second write plane to keep correct for a saving the
    sweep already makes.

    Wrapped in ``funnel_lifecycle`` because this audit is the only thing that knows a funnel appeared:
    any typed vector op spawns one on demand (``vector_store._spawn_funnel``) and no caller below ever
    stops it, so the daemon would hold the shard for its whole idle timeout after the audit exits.
    Automatic startup, status reads, and interface polling never start a funnel (an
    operator-run audit is none of the three) but the explicit scan that MAY start one carries a
    duty, and this carries the same duty rather than claiming the gap between them: authenticate
    the shutdown, verify exit and cleanup, report the lifecycle. A funnel the operator already had
    running is never ours to stop, and ``_retire_owned_funnel`` only retires what this block started.

    Never raises. KAI-327: a derived-state fault MUST NOT block an unrelated healthy record read, and
    the inventory transaction has already committed by the time this runs, failing the audit here
    would discard a complete record-plane audit over a vector-plane fault. ``apply_shard_maintenance``
    contains ``KaizenDenied`` itself; this contains everything else, which would otherwise reach the
    ``except Exception`` below and surface as DENIED_CODE_AUDIT_INCOMPLETE.
    """
    from kaizen_components import vector_store
    from kaizen_components.code_vectors.maintenance import apply_shard_maintenance, reconcile_derived

    lifecycle: dict[str, Any] = {}
    reconcile: dict[str, Any] = {}
    try:
        with vector_store.funnel_lifecycle("code-vectors") as lifecycle:
            degraded = apply_shard_maintenance(effects)
            # The authority, run at audit end inside the SAME lifecycle block as the fast path: a
            # second block would retire the funnel the sweep is about to reopen. It is bounded by the
            # shard's applied revision, the position this incremental reconcile resumes from, so once
            # the corpus has converged this costs one revision comparison
            # and issues no statement at all, which is what makes it affordable on every audit.
            reconcile = reconcile_derived(checked_at=effects["checked_at"])
    except Exception as error:  # noqa: BLE001 (KAI-327, see above)
        degraded = f"{type(error).__name__}: {shown_error(error)}"[:300]
    return {"degraded": degraded, "reconcile": reconcile, "funnel_lifecycle": lifecycle}


def _run_audit(args: Any) -> dict[str, object]:
    run: AuditRun | None = None
    try:
        workspace = _workspace()
        devroot = _devroot(args)
        targets = _target_paths(workspace, args)
        excludes = tuple(dict.fromkeys(
            str(value) for value in (getattr(args, "exclude", None) or ())
        ))
        scope = {
            "targets": [
                str(path.relative_to(workspace)).replace("\\", "/")
                if path.is_relative_to(workspace) else stored_path(path)
                for path in targets
            ],
            "excludes": list(excludes),
            "full_scan": not targets,
        }
        run = begin_run(scope)
        limits = load_audit_limits()
        classifications: dict[str, int] = {}
        paths = discover_code_files(
            workspace,
            targets=targets,
            additional_excludes=excludes,
            classification_summary=classifications,
        )
        checked_at = datetime.now(timezone.utc).isoformat()
        records = tuple(audit_file(path, workspace=workspace, checked_at=checked_at) for path in paths)
        heartbeat(run, files_total=len(records), files_checked=0)
        tokenizer = AuditTokenizer()
        deterministic, token_metrics = evaluate_records(
            records,
            workspace=workspace,
            limits=limits,
            token_counter=tokenizer.count_file,
        )
        # The token pass is the only per-file metric the projection cannot measure itself, so it is
        # carried back onto the records the inventory write stores.
        records = tuple(
            replace(record, token_count=token_metrics[_relative(record, workspace)])
            for record in records
        )
        heartbeat(run, files_total=len(records), files_checked=len(records))
        inventory = reconcile_inventory(
            records,
            full_scan=not targets,
            checked_at=checked_at,
            relocations=_relocations(args),
        )
        # Popped, never serialized: the effects carry sets and a whole-corpus id list that the payload
        # must not grow. Applied here, immediately after the reconcile's own commit, so the shard stops
        # answering with retired vectors as early as the control facts allow. complete_run below may
        # still deny on a concurrent revision bump, and running first stays correct in that case:
        # deleting vectors for lines that genuinely no longer exist is idempotent, and the interrupt
        # marker records a revision change that really happened.
        maintenance = _apply_shard_maintenance(inventory.pop(MAINTENANCE_EFFECTS))
        reviewer = review_names(
            records,
            workspace=workspace,
            devroot=devroot,
            limits=limits,
        )
        findings = tuple((*deterministic, *reviewer.findings))
        token_rows: list[tuple[str, str, int]] = []
        for record in records:
            assert record.token_count is not None  # reconcile_inventory refused every unmeasured file
            token_rows.append((_relative(record, workspace), record.content_sha256, record.token_count))
        counts = complete_run(
            run,
            inventory_revision=int(inventory["inventory_revision"]),
            findings=findings,
            token_rows=token_rows,
            review_rows=reviewer.cache_rows,
        )
        return {
            "status": "OK",
            "action": "audit",
            "run_id": run.run_id,
            "complete": True,
            "exit_code": 1 if counts["must"] else 0,
            "code_files": len(records),
            "inventory": inventory,
            "shard_maintenance": maintenance,
            "counts": counts,
            "classification_exclusions": classifications,
            "reviewer": {"state": reviewer.state, "runtime": reviewer.runtime, "model_id": reviewer.model_id},
        }
    except NonCodeTargetError as error:
        if run is not None:
            mark_incomplete(run, "DENIED_CODE_AUDIT_NON_CODE_TARGET", shown_error(error))
        raise attach_denial(KaizenDenied(
            "DENIED_CODE_AUDIT_NON_CODE_TARGET",
            {
                "path": shown_path(error.path),
                "classification": error.classification.role,
                "reason": error.classification.reason,
                "required_action": word('operation.verify.audit.authored_target'),
            },
            exit_code=2,
        ), reason=getattr(error.classification, '_kaizen_reason_message', None)) from error
    except TokenizerUnavailable as error:
        if run is not None:
            mark_incomplete(run, "DENIED_CODE_AUDIT_TOKENIZER", shown_error(error))
        raise attach_denial(KaizenDenied(
            "DENIED_CODE_AUDIT_TOKENIZER",
            {
                "message": shown_error(error),
                "required_action": word('operation.verify.audit.tokenizer_restore', command_verify_audit_lint=command('verify', 'audit', 'lint')),
            },
            exit_code=2,
        ), message=getattr(error, '_kaizen_message', None)) from error
    except KaizenDenied:
        if run is not None:
            mark_incomplete(run, "DENIED_CODE_AUDIT_INCOMPLETE", "audit was denied before completion")
        raise
    except KeyboardInterrupt as error:
        if run is not None:
            mark_incomplete(run, "DENIED_CODE_AUDIT_INTERRUPTED", "audit interrupted by user")
        raise KaizenDenied(
            "DENIED_CODE_AUDIT_INTERRUPTED",
            {"required_action": word('operation.verify.audit.interrupted', command_verify_audit_lint=command('verify', 'audit', 'lint'))},
            exit_code=2,
        ) from error
    except Exception as error:
        if run is not None:
            mark_incomplete(run, "DENIED_CODE_AUDIT_INCOMPLETE", shown_error(error))
        raise attach_denial(KaizenDenied(
            "DENIED_CODE_AUDIT_INCOMPLETE",
            {
                "message": shown_error(error),
                "required_action": _incomplete_action(error),
            },
            exit_code=2,
        ), message=getattr(error, '_kaizen_message', None)) from error


def _incomplete_action(error: Exception) -> str:
    """The required_action an incomplete audit answers with: that of the typed denial beneath the failure, a
    KaizenDenied it was raised from or an AuditError's own declared action such as declaring DEVROOT, else the
    generic one. A KaizenDenied itself passes through the audit unchanged."""

    cause = error.__cause__
    if isinstance(cause, KaizenDenied) and cause.fields.get("required_action"):
        return cause.fields["required_action"]
    if isinstance(error, AuditError) and not error.uses_default_action:
        return error.required_action
    return word('operation.verify.audit.incomplete', command_verify_audit_lint=command('verify', 'audit', 'lint'))


def limit_findings(args: Any) -> dict[str, object]:
    """Check one path against the deterministic limits without recording a run.

    The recorded audit is a whole-store measurement, so its counts answer how the codebase stands
    rather than whether one edited file is now over a bound. This reads the same limits and applies
    the same rules to one path, writes nothing, and returns each finding rather than a tally,
    because a count nobody can attribute to a file is a check nobody can act on.
    """

    count_tokens = bool(getattr(args, "tokens", False))
    try:
        workspace = _workspace()
        targets = _target_paths(workspace, args)
        if not targets:
            raise AuditError("a limits check needs a path to check")
        limits = load_audit_limits()
        classifications: dict[str, int] = {}
        paths = discover_code_files(
            workspace, targets=targets, classification_summary=classifications
        )
        checked_at = datetime.now(timezone.utc).isoformat()
        records = tuple(audit_file(path, workspace=workspace, checked_at=checked_at) for path in paths)
        # The token bound is the one check needing the fixed tokenizer, a large model
        # file a checkout need not carry. Demanding it here would refuse the bounds
        # that need only the file itself, so the count is asked for rather than assumed.
        # Read once: the flag decides both whether to count and what the result reports,
        # and two reads of it can disagree.
        counter = AuditTokenizer().count_file if count_tokens else None
        findings, tokens = evaluate_records(
            records,
            workspace=workspace,
            limits=limits,
            token_counter=counter,
        )
    except NonCodeTargetError as error:
        raise attach_denial(KaizenDenied(
            "DENIED_CODE_AUDIT_NON_CODE_TARGET",
            {
                "path": shown_path(error.path),
                "classification": error.classification.role,
                "reason": error.classification.reason,
                "required_action": word('operation.verify.audit.authored_target'),
            },
            exit_code=2,
        ), reason=getattr(error.classification, '_kaizen_reason_message', None)) from error
    except TokenizerUnavailable as error:
        raise attach_denial(KaizenDenied(
            "DENIED_CODE_AUDIT_TOKENIZER",
            {
                "message": shown_error(error),
                "required_action": word('operation.verify.audit.tokenizer_optional', flag_tokens=flag('--tokens')),
            },
            exit_code=2,
        ), message=getattr(error, '_kaizen_message', None)) from error
    except AuditError as error:
        if error.code == AuditError.DEFAULT_CODE:
            raise attach_denial(usage_denial(shown_error(error), required_action=error.required_action), message=getattr(error, '_kaizen_message', None)) from error
        raise attach_denial(KaizenDenied(
            error.code,
            {"message": shown_error(error), "required_action": error.required_action},
            exit_code=2,
        ), message=getattr(error, '_kaizen_message', None)) from error

    rows = [
        {
            "finding_type": finding.finding_type,
            "severity": finding.severity,
            "path": finding.path,
            "line": finding.line,
            "observed": finding.observed,
            "limit": finding.limit,
            "message": finding.message,
        }
        for finding in findings
    ]
    counts = {
        "must": sum(row["severity"] == "MUST" for row in rows),
        "should": sum(row["severity"] == "SHOULD" for row in rows),
    }
    return {
        "status": "OK",
        "action": "limits",
        "code_files": len(records),
        "checked": sorted(
            record.absolute_path.relative_to(workspace).as_posix() for record in records
        ),
        "token_check": "counted" if count_tokens else "not requested",
        "tokens": dict(sorted(tokens.items())),
        "bounds": {
            "code_lines": [limits.target_lines, limits.maximum_lines],
            "line_characters": [limits.target_characters, limits.maximum_characters],
            "comment_docstring_lines": [
                limits.target_comment_docstring_lines,
                limits.maximum_comment_docstring_lines,
            ],
            "name_code_points": [limits.target_name_code_points, limits.maximum_name_code_points],
            "path_code_points": [limits.target_path_code_points, limits.maximum_path_code_points],
            "path_depth": [limits.target_path_depth, limits.maximum_path_depth],
            "audit_tokens": limits.audit_token_limit,
            "source": limits.source,
        },
        "classification_exclusions": classifications,
        "findings": rows,
        "counts": counts,
        "exit_code": 1 if counts["must"] else 0,
    }


def code_audit(args: Any) -> dict[str, object]:
    """Dispatch one bounded code audit action."""

    action = str(getattr(args, "action", None) or "audit").strip().lower().replace("_", "-")
    if action not in _ACTIONS:
        raise usage_denial(
            word('operation.verify.audit.action_unknown', action=action),
            required_action=word('operation.verify.audit.action_help', command_verify_audit=command('verify', 'audit'), command_manage_vector=command('manage', 'vector'), flag_help=flag('--help')),
        )
    if action == "status":
        return status_read()
    if action == "findings":
        return findings_read(
            finding_type=getattr(args, "finding_type", None),
            severity=getattr(args, "severity", None),
            path=getattr(args, "path", None),
            limit=getattr(args, "limit", None) or 100,
            offset=getattr(args, "offset", None) or 0,
        )
    return _run_audit(args)


__all__ = ["code_audit"]
