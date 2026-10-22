"""Owner-gated ordinary-record purge: plan, confirm, apply."""

from __future__ import annotations

from kaizen_components.language_text import command, word

import json
from typing import Any

from kaizen_components.db import connect_readonly, now, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.paths import read_text_file, shown_error

from .record_purge_apply import _current_plan, _delete_selected, _stale_from, _validate_saved_plan
from .record_purge_planning import _assemble_plan
from .record_purge_tables import PURGE_ACTIONS, _deny


def _read_payload(args: Any) -> dict[str, Any]:
    path = getattr(args, "payload_json_file", None)
    if not path:
        raise _deny(
            "DENIED_PURGE_PAYLOAD_FILE_REQUIRED",
            required_action=word('runtime.manage.purge.payload_file'),
        )
    try:
        payload = json.loads(read_text_file(path))
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise _deny(
            "DENIED_PURGE_PAYLOAD_INVALID",
            reason=shown_error(error)[:200],
            required_action=word('runtime.manage.purge.payload_invalid'),
        ) from error
    if not isinstance(payload, dict):
        raise _deny(
            "DENIED_PURGE_PAYLOAD_INVALID",
            reason=word('runtime.manage.purge.payload_root'),
            required_action=word('runtime.manage.purge.payload_object'),
        )
    return payload


def plan_purge(payload: dict[str, Any]) -> dict[str, Any]:
    """Build one target-state-bound plan without changing the database or filesystem."""
    planned_at = now()
    conn = connect_readonly()
    try:
        plan, _selected, _meta = _assemble_plan(conn, payload, planned_at=planned_at)
    finally:
        conn.close()
    return plan


def apply_purge(args: Any, payload: dict[str, Any]) -> dict[str, Any]:
    """Apply only the exact saved plan the owner confirmed, while the database still yields that plan."""
    plan = _validate_saved_plan(payload, getattr(args, "confirm_plan", None))
    _current_plan(plan, plan["plan_sha256"])

    def op(conn: Any, _attempt: int) -> dict[str, Any]:
        try:
            current, selected, meta_cache = _assemble_plan(
                conn, plan, planned_at=plan["planned_at"]
            )
        except KaizenDenied as error:
            raise _stale_from(error, plan["plan_sha256"]) from error
        if current["plan_sha256"] != plan["plan_sha256"]:
            raise _deny(
                "DENIED_PURGE_PLAN_STALE",
                expected_plan_sha256=plan["plan_sha256"],
                current_plan_sha256=current["plan_sha256"],
                required_action=word('runtime.manage.purge.transaction_unchanged', command_manage_database_purge=command('manage', 'database', 'purge')),
            )
        return _delete_selected(conn, current, selected, meta_cache)

    applied = write_tx(op)
    report_tables = [
        {"table": table, "count": applied["counts"][table]}
        for table in plan["delete_order"]
    ]
    return {
        "status": "OK",
        "operation": "record-purge",
        "action": "apply",
        "plan_sha256": plan["plan_sha256"],
        "tables": report_tables,
        "counts": applied["counts"],
        "total_count": sum(applied["counts"].values()),
        "operation_receipt_id": applied["operation_receipt_id"],
        "ids_reused": False,
    }


def record_purge(args: Any, *, prepared_payload: dict | None = None) -> dict[str, Any]:
    """Dispatch the purge's exact plan/apply action vocabulary using file-only JSON input."""
    raw_action = getattr(args, "action", None)
    if not isinstance(raw_action, str) or not raw_action.strip():
        raise _deny(
            "DENIED_PURGE_ACTION_REQUIRED",
            allowed=sorted(PURGE_ACTIONS),
            required_action=word('runtime.manage.purge.action_required'),
        )
    action = raw_action.strip().lower()
    if action not in PURGE_ACTIONS:
        raise _deny(
            "DENIED_PURGE_ACTION_INVALID",
            action=action,
            allowed=sorted(PURGE_ACTIONS),
            required_action=word('runtime.manage.purge.action_invalid'),
        )
    payload = _read_payload(args) if prepared_payload is None else prepared_payload
    if action == "plan":
        return plan_purge(payload)
    return apply_purge(args, payload)
