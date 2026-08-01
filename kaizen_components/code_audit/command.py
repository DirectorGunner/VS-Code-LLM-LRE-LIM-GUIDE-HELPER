"""Q11 code-audit command surface."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..code_line_audit_scan import (
    ALWAYS_EXCLUDED_NAMES,
    ALWAYS_EXCLUDED_ROOTS,
    METRICS_VERSION,
    AuditError,
    audit_file,
    discover_code_files,
    parse_limits,
)
from ..code_line_audit_store import MAINTENANCE_EFFECTS, reconcile_inventory
from ..denials import KaizenDenied, usage_denial
from ..paths import REPO_ROOT
from .checks import evaluate_records
from .classification import NonCodeTargetError
from .reviewer import review_names
from .store import (
    AuditRun,
    begin_run,
    complete_run,
    findings_read,
    heartbeat,
    mark_incomplete,
    status_read,
)
from .tokens import AuditTokenizer, TokenizerUnavailable


_ACTIONS = frozenset({"audit", "findings", "help", "status"})


def _workspace(args: Any) -> Path:
    raw = str(getattr(args, "workspace_root", "") or "").strip()
    workspace = Path(raw).expanduser() if raw else REPO_ROOT
    try:
        resolved = workspace.resolve(strict=True)
    except OSError as error:
        raise AuditError(f"workspace root is unavailable: {workspace}") from error
    if not resolved.is_dir():
        raise AuditError(f"workspace root is not a directory: {resolved}")
    return resolved


def _devroot(workspace: Path, args: Any) -> Path:
    raw = str(getattr(args, "dev_root", "") or os.environ.get("DEVROOT", "")).strip()
    candidate = Path(raw).expanduser() if raw else workspace.parent
    try:
        resolved = candidate.resolve(strict=True)
        workspace.relative_to(resolved)
    except (OSError, ValueError) as error:
        raise AuditError(f"workspace {workspace} must be contained by DEVROOT {candidate}") from error
    return resolved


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
        Path(str(value)) if Path(str(value)).is_absolute() else workspace / str(value)
        for value in values
    )


def _portable_path(raw: str, workspace: Path, devroot: Path) -> str:
    value = raw.replace("\\", "/").strip("/")
    if not value or any(part in {"", ".", ".."} for part in value.split("/")):
        raise AuditError(f"invalid relocation path: {raw!r}")
    workspace_prefix = workspace.relative_to(devroot).as_posix()
    if value == workspace_prefix or value.startswith(workspace_prefix + "/"):
        return value
    return f"{workspace_prefix}/{value}"


def _relocations(args: Any, workspace: Path, devroot: Path) -> dict[str, str]:
    mappings: dict[str, str] = {}
    destinations: set[str] = set()
    for raw in getattr(args, "relocate", None) or ():
        old, separator, new = str(raw).partition("=")
        if not separator:
            raise AuditError(f"invalid relocation {raw!r}; expected OLD=NEW")
        old_path = _portable_path(old.strip(), workspace, devroot)
        new_path = _portable_path(new.strip(), workspace, devroot)
        if old_path in mappings and mappings[old_path] != new_path:
            raise AuditError(f"conflicting relocation for {old_path}")
        if new_path in destinations:
            raise AuditError(f"multiple relocations target {new_path}")
        mappings[old_path] = new_path
        destinations.add(new_path)
    return mappings


def _help() -> dict[str, object]:
    return {
        "status": "OK",
        "operation": "Q11",
        "alias": "code-audit",
        "purpose": "Deterministically audit authored-code architecture compliance.",
        "actions": {
            "audit": "Audit the workspace or explicit --path/--audit-target scope.",
            "status": "Read active progress and last-complete finding counts without starting work.",
            "findings": "Page through the last-complete snapshot only.",
            "help": "Return this bounded Q11 contract.",
        },
        "audit_flags": {
            "--workspace-root": "Selected workspace beneath DEVROOT.",
            "--dev-root": "Portable DEVROOT anchor and fixed-tokenizer root.",
            "--path": "One file or directory target.",
            "--audit-target": "Additional file or directory target; repeatable.",
            "--exclude": "Additional workspace-relative directory exclusion; repeatable.",
            "--relocate": "Explicit OLD=NEW stable-identity mapping; repeatable.",
        },
        "finding_flags": {
            "--finding-type": "Exact stable finding type.",
            "--severity": "MUST or SHOULD.",
            "--path": "Exact path or directory subtree.",
            "--limit": "Page size from 1 through 500; default 100.",
            "--offset": "Nonnegative result offset.",
        },
        "classification": (
            "Authored source, configuration, schema, style, and non-documentation markup are code. "
            "AI, user, _workspace, dependencies, build/cache/VCS, generated artifacts, governance "
            "documents, documentation HTML, links, and junctions are excluded."
        ),
        "tokenizer": {
            "policy": "fixed hash-verified whole-file tokenizer; no truncation or chunking",
            "limit": 32_768,
        },
        "filename_review": (
            "Optional llama.cpp advisory only; Q11 never starts a runtime, uses Ollama, renames, "
            "or lets model output alter deterministic findings."
        ),
        "exit_contract": (
            "0 complete with no MUST findings; 1 complete with one or more MUST findings; "
            "2 invalid, refused, interrupted, or incomplete without snapshot replacement."
        ),
        "metrics_version": METRICS_VERSION,
        "always_excluded": sorted((*ALWAYS_EXCLUDED_ROOTS, *ALWAYS_EXCLUDED_NAMES)),
    }


def _apply_shard_maintenance(effects: dict[str, Any]) -> dict[str, object]:
    """Opportunistic Q12 fast path: prune the derived vectors this reconcile just invalidated.

    Deliberately lossy, and deliberately not durable. The authority is the shard-side sweep; this only
    shortens the window in which the shard answers with vectors for lines that no longer exist, so a
    crash between the control commit and here costs one later sweep and nothing else. Scheduling it
    durably would need a leased outbox, which is a second write plane to keep correct for a saving the
    sweep already makes.

    Wrapped in ``funnel_lifecycle`` because this audit is the only thing that knows a funnel appeared:
    any typed vector op spawns one on demand (``vector_store._spawn_funnel``) and no caller below ever
    stops it, so the daemon would hold the shard for its whole idle timeout after the audit exits.
    ARC-063 bars automatic startup, status reads, and interface polling from starting a funnel -- an
    operator-run audit is none of the three -- but it attaches a duty to the explicit scan that MAY
    start one, and this carries the same duty rather than claiming the gap between them: authenticate
    the shutdown, verify exit and cleanup, report the lifecycle. A funnel the operator already had
    running is never ours to stop, and ``_retire_owned_funnel`` only retires what this block started.

    Never raises. ARC-066: a derived-state fault MUST NOT block an unrelated healthy record read, and
    the inventory transaction has already committed by the time this runs -- failing the audit here
    would discard a complete record-plane audit over a vector-plane fault. ``apply_shard_maintenance``
    contains ``KaizenDenied`` itself; this contains everything else, which would otherwise reach the
    ``except Exception`` below and surface as DENIED_Q11_AUDIT_INCOMPLETE.
    """
    from .. import vector_store
    from ..code_vectors.maintenance import apply_shard_maintenance, reconcile_derived

    lifecycle: dict[str, Any] = {}
    reconcile: dict[str, Any] = {}
    try:
        with vector_store.funnel_lifecycle("code-vectors") as lifecycle:
            degraded = apply_shard_maintenance(effects)
            # The authority, run at audit end inside the SAME lifecycle block as the fast path: a
            # second block would retire the funnel the sweep is about to reopen. It is bounded by the
            # shard watermark, so once the corpus has converged this costs one revision comparison
            # and issues no statement at all -- which is what makes it affordable on every audit.
            reconcile = reconcile_derived(checked_at=effects["checked_at"])
    except Exception as error:  # noqa: BLE001 -- ARC-066, see above
        degraded = f"{type(error).__name__}: {error}"[:300]
    return {"degraded": degraded, "reconcile": reconcile, "funnel_lifecycle": lifecycle}


def _run_audit(args: Any) -> dict[str, object]:
    run: AuditRun | None = None
    try:
        workspace = _workspace(args)
        devroot = _devroot(workspace, args)
        targets = _target_paths(workspace, args)
        excludes = tuple(dict.fromkeys(
            str(value) for value in (getattr(args, "exclude", None) or ())
        ))
        scope = {
            "workspace": workspace.relative_to(devroot).as_posix(),
            "targets": [
                str(path.relative_to(workspace)).replace("\\", "/")
                if path.is_relative_to(workspace) else str(path)
                for path in targets
            ],
            "excludes": list(excludes),
            "full_scan": not targets,
        }
        run = begin_run(scope)
        architecture_raw = str(getattr(args, "architecture", "") or "").strip()
        architecture = (
            Path(architecture_raw).expanduser()
            if architecture_raw
            else workspace / "docs" / "ARCHITECTURE_main.html"
        ).resolve(strict=False)
        limits = parse_limits(architecture)
        classifications: dict[str, int] = {}
        paths = discover_code_files(
            workspace,
            targets=targets,
            additional_excludes=excludes,
            classification_summary=classifications,
        )
        checked_at = datetime.now(timezone.utc).isoformat()
        records = tuple(audit_file(path, devroot=devroot, checked_at=checked_at) for path in paths)
        heartbeat(run, files_total=len(records), files_checked=0)
        tokenizer = AuditTokenizer(devroot)
        deterministic, token_metrics = evaluate_records(
            records,
            workspace=workspace,
            limits=limits,
            token_counter=tokenizer.count_file,
        )
        heartbeat(run, files_total=len(records), files_checked=len(records))
        inventory = reconcile_inventory(
            records,
            workspace_prefix=workspace.relative_to(devroot).as_posix(),
            full_scan=not targets,
            checked_at=checked_at,
            relocations=_relocations(args, workspace, devroot),
        )
        # Popped, never serialized: the effects carry sets and a whole-corpus id list that the payload
        # must not grow. Applied here, immediately after the reconcile's own commit, so the shard stops
        # answering with retired vectors as early as the control facts allow. complete_run below may
        # still deny on a concurrent revision bump, and running first stays correct in that case:
        # deleting vectors for lines that genuinely no longer exist is idempotent, and the interrupt
        # marker records a revision change that really happened.
        maintenance = _apply_shard_maintenance(inventory.pop(MAINTENANCE_EFFECTS))
        reviewer = review_names(records, workspace=workspace, devroot=devroot)
        findings = tuple((*deterministic, *reviewer.findings))
        token_rows = (
            (
                record.absolute_path.relative_to(workspace).as_posix(),
                record.content_sha256,
                token_metrics[record.absolute_path.relative_to(workspace).as_posix()],
            )
            for record in records
        )
        counts = complete_run(
            run,
            inventory_revision=int(inventory["inventory_revision"]),
            findings=findings,
            token_rows=token_rows,
            review_rows=reviewer.cache_rows,
        )
        return {
            "status": "OK",
            "operation": "Q11",
            "action": "audit",
            "run_id": run.run_id,
            "complete": True,
            "exit_code": 1 if counts["must"] else 0,
            "code_files": len(records),
            "inventory": inventory,
            "shard_maintenance": maintenance,
            "findings": counts,
            "classification_exclusions": classifications,
            "reviewer": {"state": reviewer.state, "model_id": reviewer.model_id},
        }
    except NonCodeTargetError as error:
        if run is not None:
            mark_incomplete(run, "DENIED_CODE_AUDIT_NON_CODE_TARGET", str(error))
        raise KaizenDenied(
            "DENIED_CODE_AUDIT_NON_CODE_TARGET",
            {
                "path": str(error.path),
                "classification": error.classification.role,
                "reason": error.classification.reason,
                "required_action": "target an authored code file or a directory containing authored code",
            },
            exit_code=2,
        ) from error
    except TokenizerUnavailable as error:
        if run is not None:
            mark_incomplete(run, "DENIED_Q11_TOKENIZER", str(error))
        raise KaizenDenied(
            "DENIED_Q11_TOKENIZER",
            {
                "message": str(error),
                "required_action": "restore the exact fixed tokenizer bytes and rerun Q11",
            },
            exit_code=2,
        ) from error
    except KaizenDenied:
        if run is not None:
            mark_incomplete(run, "DENIED_Q11_AUDIT_INCOMPLETE", "audit was denied before completion")
        raise
    except KeyboardInterrupt as error:
        if run is not None:
            mark_incomplete(run, "DENIED_Q11_AUDIT_INTERRUPTED", "audit interrupted by user")
        raise KaizenDenied(
            "DENIED_Q11_AUDIT_INTERRUPTED",
            {"required_action": "rerun Q11 when ready"},
            exit_code=2,
        ) from error
    except Exception as error:
        if run is not None:
            mark_incomplete(run, "DENIED_Q11_AUDIT_INCOMPLETE", str(error))
        raise KaizenDenied(
            "DENIED_Q11_AUDIT_INCOMPLETE",
            {
                "message": str(error),
                "required_action": "correct the reported audit boundary or runtime failure and rerun Q11",
            },
            exit_code=2,
        ) from error


def code_audit(args: Any) -> dict[str, object]:
    """Dispatch the bounded Q11 operation."""

    action = str(getattr(args, "action", None) or "audit").strip().lower().replace("_", "-")
    if action not in _ACTIONS:
        raise usage_denial(
            f"Q11 action {action!r} is not implemented",
            required_action="run Q11 --action help; vector lifecycle actions belong to Q12",
        )
    if action == "help":
        return _help()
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
