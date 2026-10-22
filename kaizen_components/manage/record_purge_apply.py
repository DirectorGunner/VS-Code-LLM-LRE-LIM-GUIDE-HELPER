"""Validate a saved purge plan against the current one and delete the selected rows."""

from __future__ import annotations

from kaizen_components.json_text import json_text
from kaizen_components.language_text import command, word

from datetime import datetime
from typing import Any

from kaizen_components.db import connect_readonly, now
from kaizen_components.denials import KaizenDenied
from kaizen_components.paths import shown_error

from .record_purge_planning import _assemble_plan, _plan_sha256, _saved_plan_identity
from .record_purge_tables import PLAN_VERSION, PURGE_ACTIONS, TableMeta, _SHA256_RE, _deny, _quote_identifier, _sort_key


def _parse_time(value: Any, *, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise _deny("DENIED_PURGE_PLAN_INVALID", field=field, reason=word('runtime.manage.purge.timestamp_missing'))
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise _deny("DENIED_PURGE_PLAN_INVALID", field=field, reason=shown_error(error)) from error
    if parsed.tzinfo is None:
        raise _deny("DENIED_PURGE_PLAN_INVALID", field=field, reason=word('runtime.manage.purge.timestamp_timezone'))
    return parsed


def _validate_saved_plan(payload: dict[str, Any], confirmation: Any) -> dict[str, Any]:
    if not confirmation:
        raise _deny(
            "DENIED_PURGE_CONFIRM_REQUIRED",
            required_action=word('runtime.manage.purge.confirmation_required'),
        )
    confirm = str(confirmation).strip().lower()
    recorded = payload.get("plan_sha256")
    recomputed = _plan_sha256(_saved_plan_identity(payload))
    if (
        not _SHA256_RE.fullmatch(confirm)
        or not isinstance(recorded, str)
        or recorded != confirm
        or recomputed != confirm
    ):
        raise _deny(
            "DENIED_PURGE_PLAN_STALE",
            confirm_plan=confirm,
            recorded_plan_sha256=recorded,
            recomputed_plan_sha256=recomputed,
            required_action=word('runtime.manage.purge.plan_stale', command_manage_database_purge=command('manage', 'database', 'purge')),
        )
    if (
        payload.get("operation") != "record-purge"
        or payload.get("action") not in PURGE_ACTIONS
        or payload.get("plan_version") != PLAN_VERSION
    ):
        raise _deny(
            "DENIED_PURGE_PLAN_INVALID",
            required_action=word('runtime.manage.purge.plan_version', command_manage_database_purge=command('manage', 'database', 'purge')),
        )
    _parse_time(payload.get("planned_at"), field="planned_at")
    return payload


def _stale_from(error: KaizenDenied, expected: str) -> KaizenDenied:
    return _deny(
        "DENIED_PURGE_PLAN_STALE",
        expected_plan_sha256=expected,
        reason=f"{error.code}: {error.fields}",
        required_action=word('runtime.manage.purge.plan_invalidated', command_manage_database_purge=command('manage', 'database', 'purge')),
    )


def _current_plan(payload: dict[str, Any], expected: str) -> dict[str, Any]:
    conn = connect_readonly()
    try:
        plan, _selected, _meta = _assemble_plan(
            conn, payload, planned_at=payload["planned_at"]
        )
    except KaizenDenied as error:
        raise _stale_from(error, expected) from error
    finally:
        conn.close()
    if plan["plan_sha256"] != expected:
        raise _deny(
            "DENIED_PURGE_PLAN_STALE",
            expected_plan_sha256=expected,
            current_plan_sha256=plan["plan_sha256"],
            required_action=word('runtime.manage.purge.current_plan_changed', command_manage_database_purge=command('manage', 'database', 'purge')),
        )
    return plan


def _delete_selected(
    conn: Any,
    plan: dict[str, Any],
    selected: dict[str, dict[tuple[Any, ...], dict[str, Any]]],
    meta_cache: dict[str, TableMeta],
) -> dict[str, Any]:
    counts: dict[str, int] = {}
    # Append-only delete guards (trg_<table>_no_delete) exist to stop ordinary
    # writers; the owner-confirmed purge is the sanctioned wholesale route, so the
    # guards on exactly the planned tables are suspended inside this transaction
    # and recreated from their canonical stored DDL after the deletes.
    suspended_guards: list[tuple[str, str]] = []
    for table in plan["delete_order"]:
        guard = conn.execute(
            "SELECT name, sql FROM sqlite_master WHERE type='trigger' AND tbl_name=? AND name=?",
            (table, f"trg_{table}_no_delete"),
        ).fetchone()
        if guard is not None:
            conn.execute(f"DROP TRIGGER {_quote_identifier(guard[0])}")
            suspended_guards.append((str(guard[0]), str(guard[1])))
    for table in plan["delete_order"]:
        meta = meta_cache[table]
        deleted = 0
        for key in sorted(selected[table], key=_sort_key):
            predicates = [
                f"{_quote_identifier(column)} = ?" for column in meta.primary_key
            ]
            parameters: list[Any] = list(key)
            cursor = conn.execute(
                f"DELETE FROM {_quote_identifier(table)} WHERE " + " AND ".join(predicates),
                tuple(parameters),
            )
            deleted += int(cursor.rowcount)
        expected = len(selected[table])
        if deleted != expected:
            raise _deny(
                "DENIED_PURGE_PLAN_STALE",
                table=table,
                expected_count=expected,
                deleted_count=deleted,
                required_action=word('runtime.manage.purge.transaction_rolled_back', command_manage_database_purge=command('manage', 'database', 'purge')),
            )
        counts[table] = deleted

    for _name, guard_sql in suspended_guards:
        conn.execute(guard_sql)

    # The purge is a task-free operation; its durable record is one unified
    # operation receipt carrying the reconciliation facts, never a ledger row.
    receipt_id = f"record-purge/{plan['plan_sha256']}"
    created = now()
    reconciliation_facts = json_text({
            "counts": counts,
            "suspended_delete_guards": [name for name, _sql in suspended_guards],
            "targets": plan["targets"],
        }, sort_keys=True, separators=(",", ":"))
    conn.execute(
        "INSERT INTO operation_receipt "
        "(request_id, operation, action, payload_hash, state, result_id, "
        "reconciliation_facts, created_at, updated_at) "
        "VALUES (?, 'record_purge', 'apply', ?, 'completed', ?, ?, ?, ?)",
        (receipt_id, plan["plan_sha256"], plan["plan_sha256"], reconciliation_facts,
         created, created),
    )
    return {"counts": counts, "operation_receipt_id": receipt_id}
