"""Typed retained test-data and ordinary-work allocation access.

This compatibility facade keeps the established public imports stable while retained test-row
storage and shared deterministic validation live in cohesive internal modules.
"""

from __future__ import annotations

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


def _allocation_content(values: tuple[Any, ...]) -> bytes:
    return json.dumps(values, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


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
    expected = PurePosixPath("AI", "work", run_id, subject).as_posix()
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
    row = (digest, *values, digest)
    conn.execute(
        'INSERT INTO "temp" (' + ",".join(f'"{name}"' for name in _TEMP_COLUMNS) + ") "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        row,
    )
    return dict(zip(_TEMP_COLUMNS, row))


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
        'SELECT "run_id","allocation_kind","subject","relative_path","created_at" '
        'FROM "temp" WHERE allocation_id = ?',
        (allocation_id,),
    ).fetchone()
    if row is None:
        raise TestDataError("allocation_id does not identify a retained allocation")
    cleaned = None if cleanup_time is None else normalize_created_at(cleanup_time)
    values = (*tuple(row), ownership_state, cleanup_state, cleaned)
    digest = hashlib.sha256(_allocation_content(values)).hexdigest()
    cursor = conn.execute(
        'UPDATE "temp" SET ownership_state = ?, cleanup_state = ?, cleanup_time = ?, '
        "integrity_sha256 = ? WHERE allocation_id = ?",
        (ownership_state, cleanup_state, cleaned, digest, allocation_id),
    )
    if getattr(cursor, "rowcount", 1) != 1:
        raise TestDataError("allocation update did not affect exactly one row")
    updated = conn.execute(
        'SELECT '
        + ",".join(f'"{name}"' for name in _TEMP_COLUMNS)
        + ' FROM "temp" WHERE allocation_id = ?',
        (allocation_id,),
    ).fetchone()
    return dict(zip(_TEMP_COLUMNS, tuple(updated)))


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


def _validate_work_root(work_root: str | os.PathLike[str]) -> Path:
    from .paths import WORK_ROOT

    root = Path(os.path.abspath(os.fspath(work_root)))
    if not Path(work_root).is_absolute():
        raise TestDataError("work_root must be absolute")
    if root.name != "work" or root.parent.name != "AI":
        raise TestDataError("work_root must identify the repository AI/work directory")
    if _allocation_path_state(root) != "materialized":
        raise TestDataError("work_root must be an existing physical directory")
    active = Path(os.path.abspath(os.fspath(WORK_ROOT)))
    if _allocation_path_state(active) != "materialized":
        raise TestDataError("the active repository AI/work directory must already exist")
    if os.path.normcase(os.path.realpath(root)) != os.path.normcase(os.path.realpath(active)):
        raise TestDataError("work_root must equal the active repository AI/work directory")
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
    path = root / run_id / subject
    expected_relative = PurePosixPath("AI", "work", run_id, subject).as_posix()
    rows = conn.execute(
        'SELECT '
        + ",".join(f'"{name}"' for name in _TEMP_COLUMNS)
        + ' FROM "temp" WHERE run_id = ? AND subject = ?',
        (run_id, subject),
    ).fetchall()
    if len(rows) > 1:
        raise TestDataError("multiple retained allocations identify the same run and subject")
    record = None if not rows else dict(zip(_TEMP_COLUMNS, tuple(rows[0])))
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
    # transaction proves the existing DB/table is writable without broadening K1's create authority.
    write_tx(lambda conn, _attempt: conn.execute('SELECT allocation_id FROM "temp" LIMIT 0').fetchall())
    allocation = allocate_work_directory(work_root, subject, now=now)
    relative = PurePosixPath("AI", "work", allocation.run_id, allocation.subject).as_posix()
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
        raise AllocationReconciliationRequired(observed_state, observed) from error
    inspected = inspect_work_allocation(
        work_root=work_root,
        run_id=allocation.run_id,
        subject=allocation.subject,
    )
    if inspected["state"] != "consistent":
        raise AllocationReconciliationRequired(str(inspected["state"]), inspected)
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
