"""Typed retained test-data and ordinary-work allocation access.

This compatibility facade keeps the established public imports stable while retained test-row
storage and shared deterministic validation live in cohesive internal modules.
"""

from __future__ import annotations

from kaizen_components.json_text import json_text
from kaizen_components import message_display as display

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any

from .retained_test_rows import (
    _build_test_row,
    append_control_test_row,
    append_vector_test_row,
    preserve_test_rows,
    read_test_run,
    snapshot_test_rows,
    test_rows_fingerprint,
)
from .test_data_contract import (
    AllocationReconciliationRequired,
    TestDataError,
    bounded_text,
    normalize_created_at,
    validate_run_id,
    validate_subject,
)


_TEMP_COLUMNS = (
    "allocation_id",
    "run_id",
    "allocation_kind",
    "subject",
    "relative_path",
    "created_at",
    "ownership_state",
    "cleanup_state",
    "cleanup_time",
    "integrity_sha256",
)

# A work allocation is an operation, and its durable record is one unified operation_receipt
# row carrying the exact allocation facts under an integrity digest.
_ALLOCATION_OPERATION = "work_allocation"


def _allocation_request_id(run_id: str) -> str:
    return f"work-allocation/{run_id}"


def _allocation_content(values: tuple[Any, ...]) -> bytes:
    return json_text(values, separators=(",", ":")).encode("utf-8")


def _allocation_record_from_receipt(row: tuple[Any, ...]) -> dict[str, Any]:
    """Rebuild the caller-visible allocation record from one receipt row."""

    result_id, result_hash, created_at, facts_text = row
    facts = json.loads(facts_text)
    return {
        "allocation_id": result_id,
        "run_id": facts["run_id"],
        "allocation_kind": facts["allocation_kind"],
        "subject": facts["subject"],
        "relative_path": facts["relative_path"],
        "created_at": created_at,
        "ownership_state": facts["ownership_state"],
        "cleanup_state": facts["cleanup_state"],
        "cleanup_time": facts["cleanup_time"],
        "integrity_sha256": result_hash,
    }


def record_temp_allocation(
    conn: Any,
    *,
    run_id: str,
    allocation_kind: str,
    subject: str,
    relative_path: str,
    ownership_state: str,
    cleanup_state: str,
    created_at: str | None = None,
) -> dict[str, Any]:
    """Append one retained ordinary-work allocation record after deterministic validation."""

    validate_run_id(run_id)
    validate_subject(subject)
    allocation_kind = bounded_text("allocation_kind", allocation_kind, 64)
    ownership_state = bounded_text("ownership_state", ownership_state, 64)
    cleanup_state = bounded_text("cleanup_state", cleanup_state, 64)
    from .workspace_allocation import parse_any_run_id

    if parse_any_run_id(run_id) == "named":
        expected = _work_relative(run_id)
    else:
        expected = _work_relative(run_id, subject)
    if relative_path != expected:
        raise TestDataError(f"relative_path must equal {expected}")
    stamped = normalize_created_at(created_at)
    values = (
        run_id,
        allocation_kind,
        subject,
        relative_path,
        stamped,
        ownership_state,
        cleanup_state,
        None,
    )
    digest = hashlib.sha256(_allocation_content(values)).hexdigest()
    facts = json_text({"run_id": run_id, "allocation_kind": allocation_kind, "subject": subject,
         "relative_path": relative_path, "ownership_state": ownership_state,
         "cleanup_state": cleanup_state, "cleanup_time": None}, sort_keys=True)
    conn.execute(
        "INSERT INTO operation_receipt (request_id, operation, action, state, result_id, "
        "result_hash, object_key, reconciliation_facts, created_at, updated_at) "
        "VALUES (?,?,?,'claimed',?,?,?,?,?,?)",
        (_allocation_request_id(run_id), _ALLOCATION_OPERATION, allocation_kind,
         digest, digest, relative_path, facts, stamped, stamped),
    )
    return dict(zip(_TEMP_COLUMNS, (digest, *values, digest)))


def update_temp_allocation(
    conn: Any,
    *,
    allocation_id: str,
    ownership_state: str,
    cleanup_state: str,
    cleanup_time: str | None,
) -> dict[str, Any]:
    """Reconcile one exact allocation; broad cleanup or inferred filesystem state is impossible."""

    ownership_state = bounded_text("ownership_state", ownership_state, 64)
    cleanup_state = bounded_text("cleanup_state", cleanup_state, 64)
    row = conn.execute(
        "SELECT result_id, result_hash, created_at, reconciliation_facts "
        "FROM operation_receipt WHERE operation=? AND result_id=?",
        (_ALLOCATION_OPERATION, allocation_id),
    ).fetchone()
    if row is None:
        raise TestDataError("allocation_id does not identify a retained allocation")
    stored = _allocation_record_from_receipt(row)
    cleaned = None if cleanup_time is None else normalize_created_at(cleanup_time)
    values = (
        stored["run_id"], stored["allocation_kind"], stored["subject"],
        stored["relative_path"], stored["created_at"],
        ownership_state, cleanup_state, cleaned,
    )
    digest = hashlib.sha256(_allocation_content(values)).hexdigest()
    facts = json_text({"run_id": stored["run_id"], "allocation_kind": stored["allocation_kind"],
         "subject": stored["subject"], "relative_path": stored["relative_path"],
         "ownership_state": ownership_state, "cleanup_state": cleanup_state,
         "cleanup_time": cleaned}, sort_keys=True)
    state = "completed" if cleaned is not None else "claimed"
    cursor = conn.execute(
        "UPDATE operation_receipt SET reconciliation_facts=?, result_hash=?, state=?, "
        "updated_at=? WHERE operation=? AND result_id=? AND state='claimed'",
        (facts, digest, state, normalize_created_at(None), _ALLOCATION_OPERATION,
         allocation_id),
    )
    if getattr(cursor, "rowcount", 1) != 1:
        raise TestDataError("allocation update did not affect exactly one row")
    return dict(zip(_TEMP_COLUMNS, (allocation_id, *values, digest)))


def _allocation_path_state(path: Path) -> str:
    if not os.path.lexists(path):
        return "absent"
    is_junction = bool(getattr(path, "is_junction", lambda: False)())
    if path.is_symlink() or is_junction or not path.is_dir():
        return "invalid"
    absolute = Path(os.path.abspath(path))
    physical = Path(os.path.realpath(path))
    if os.path.normcase(os.fspath(absolute)) != os.path.normcase(os.fspath(physical)):
        return "invalid"
    return "materialized"


def _work_relative(*parts: str) -> str:
    """The portable location a work allocation records: the stored form of the active work root, then the parts.

    Derived from the anchor rather than spelled out, because a declared project's work root lies in its
    sibling data root, which the stored form names as $DATA_ROOT/work.
    """

    from .paths import WORK_ROOT, stored_path

    return PurePosixPath(stored_path(WORK_ROOT), *parts).as_posix()


def _validate_work_root(work_root: str | os.PathLike[str]) -> Path:
    from .paths import WORK_ROOT

    root = Path(os.path.abspath(os.fspath(work_root)))
    if not Path(work_root).is_absolute():
        raise TestDataError("work_root must be absolute")
    if _allocation_path_state(root) != "materialized":
        raise display.exception(TestDataError, 'core.savmi.allocation_errors.root.physical')
    active = Path(os.path.abspath(os.fspath(WORK_ROOT)))
    if _allocation_path_state(active) != "materialized":
        raise display.exception(TestDataError, 'core.savmi.allocation_errors.root.missing')
    if os.path.normcase(os.path.realpath(root)) != os.path.normcase(os.path.realpath(active)):
        raise TestDataError("work_root must equal the active work root")
    return root


def _inspect_work_allocation(
    conn: Any,
    *,
    work_root: str | os.PathLike[str],
    run_id: str,
    subject: str,
) -> dict[str, Any]:
    """Classify one exact ordinary allocation on a caller-owned read connection."""

    validate_run_id(run_id)
    validate_subject(subject)
    root = _validate_work_root(work_root)
    from .workspace_allocation import parse_any_run_id

    if parse_any_run_id(run_id) == "named":
        # The run id IS the directory name, flat beneath work/.
        path = root / run_id
        expected_relative = _work_relative(run_id)
    else:
        # A stamp run id holds its subject as a child: work/<run-id>/<subject>.
        path = root / run_id / subject
        expected_relative = _work_relative(run_id, subject)
    rows = conn.execute(
        "SELECT result_id, result_hash, created_at, reconciliation_facts "
        "FROM operation_receipt WHERE operation=? AND request_id=?",
        (_ALLOCATION_OPERATION, _allocation_request_id(run_id)),
    ).fetchall()
    if len(rows) > 1:
        raise display.exception(TestDataError, 'core.savmi.allocation_errors.allocation.duplicate')
    record = None
    if rows:
        candidate = _allocation_record_from_receipt(rows[0])
        record = candidate if candidate["subject"] == subject else None
    path_state = _allocation_path_state(path)
    record_state = "absent"
    if record is not None:
        values = tuple(record[name] for name in _TEMP_COLUMNS[1:-1])
        expected_hash = hashlib.sha256(_allocation_content(values)).hexdigest()
        if record["relative_path"] != expected_relative or record["integrity_sha256"] != expected_hash:
            record_state = "divergent"
        else:
            record_state = "committed"
    if record_state == "committed" and path_state == "materialized":
        state = "consistent"
    elif record_state == "committed" and path_state == "absent":
        state = "committed_unmaterialized"
    elif record_state == "absent" and path_state == "materialized":
        state = "materialized_uncommitted"
    elif record_state == "absent" and path_state == "absent":
        state = "absent"
    else:
        state = "divergent"
    return {
        "status": "OK",
        "state": state,
        "run_id": run_id,
        "subject": subject,
        "path": os.fspath(path),
        "path_state": path_state,
        "record_state": record_state,
        "record": record,
    }


def inspect_work_allocation(
    *,
    work_root: str | os.PathLike[str],
    run_id: str,
    subject: str,
) -> dict[str, Any]:
    """Read-only reconciliation for one exact ordinary allocation using the existing control DB."""

    from .db import read_retry

    return read_retry(
        lambda conn: _inspect_work_allocation(
            conn,
            work_root=work_root,
            run_id=run_id,
            subject=subject,
        )
    )


def _shown_details(observed: dict[str, Any]) -> dict[str, Any]:
    """The reconciliation details an error carries, with the allocation folder in its shown form; the answer itself
    keeps the real folder because operation_task_dir and the fleet hub write into it."""

    from .paths import shown_path

    return {**observed, "path": shown_path(Path(observed["path"]))}


def allocate_tracked_work_directory(
    *,
    work_root: str | os.PathLike[str],
    subject: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Allocate ordinary work and retain its control-row ownership without claiming atomicity."""

    from .db import write_tx
    from .workspace_allocation import allocate_work_directory

    validate_subject(subject)
    _validate_work_root(work_root)
    # Write admission is intentionally exercised before materializing the directory. This no-op
    # transaction proves the existing DB/table is writable without broadening reconcile's create authority.
    write_tx(lambda conn, _attempt: conn.execute(
        "SELECT request_id FROM operation_receipt LIMIT 0").fetchall())
    allocation = allocate_work_directory(work_root, subject, now=now)
    relative = _work_relative(allocation.run_id)
    try:
        record = write_tx(
            lambda conn, _attempt: record_temp_allocation(
                conn,
                run_id=allocation.run_id,
                allocation_kind="ordinary_work",
                subject=allocation.subject,
                relative_path=relative,
                ownership_state="owned",
                cleanup_state="active",
            )
        )
    except Exception as error:
        try:
            observed = inspect_work_allocation(
                work_root=work_root,
                run_id=allocation.run_id,
                subject=allocation.subject,
            )
            observed_state = str(observed["state"])
        except Exception as reconciliation_error:
            observed_state = "database_state_unknown"
            observed = {
                "run_id": allocation.run_id,
                "subject": allocation.subject,
                "path": os.fspath(allocation.path),
                "path_state": _allocation_path_state(allocation.path),
                "record_state": "unavailable",
                "reconciliation_error": type(reconciliation_error).__name__,
            }
        raise AllocationReconciliationRequired(observed_state, _shown_details(observed)) from error
    inspected = inspect_work_allocation(
        work_root=work_root,
        run_id=allocation.run_id,
        subject=allocation.subject,
    )
    if inspected["state"] != "consistent":
        raise AllocationReconciliationRequired(str(inspected["state"]), _shown_details(inspected))
    return {**inspected, "allocation_id": record["allocation_id"]}


__all__ = (
    "AllocationReconciliationRequired",
    "TestDataError",
    "allocate_tracked_work_directory",
    "append_control_test_row",
    "append_vector_test_row",
    "inspect_work_allocation",
    "preserve_test_rows",
    "read_test_run",
    "record_temp_allocation",
    "snapshot_test_rows",
    "test_rows_fingerprint",
    "update_temp_allocation",
    "validate_run_id",
    "validate_subject",
)
