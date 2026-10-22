"""Adapt plan lifecycle."""
from __future__ import annotations

from kaizen_components.language_text import word

from typing import Any
from kaizen_components.db import new_id, now, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.planning_support import creator_provenance, reject_unknown, required_id, required_text
from kaizen_components.plan_task_support import _members, _plan_row
from kaizen_components.adapt.completion_authority import _require_owner_completion_authority


def transition_plan(plan_id: str, payload: dict[str, Any], action: str, plan_type: str | None = None) -> dict[str, Any]:
    """Complete or abandon a plan or research record; with plan_type, only a record of that type."""

    if action not in ("complete", "abandon"):
        raise KaizenDenied(
            "DENIED_ACTION_INVALID",
            {"action": action, "allowed": ["complete", "abandon"],
             "required_action": word('runtime.adapt.planning.action_invalid')},
            exit_code=2,
        )
    if action == "abandon":
        allowed = {"reason", "expected_revision_id"}
    else:
        allowed = {"expected_revision_id"}
    reject_unknown(payload, allowed)
    expected = required_id(payload, "expected_revision_id")
    reason = required_text(payload, "reason") if action == "abandon" else None
    revision_id, created_at = new_id("pr"), now()
    provenance = creator_provenance().as_dict()

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        current = _plan_row(conn, plan_id, plan_type)
        if current["current_revision_id"] != expected:
            raise KaizenDenied(
                "DENIED_STALE_REVISION",
                {"expected_revision_id": expected, "current_revision_id": current["current_revision_id"],
                 "current_hash": current["content_hash"]}, exit_code=2,
            )
        return _move_plan_state(conn, current, action, reason, created_at, provenance)

    return write_tx(operation)


def _move_plan_state(conn: Any, current: dict[str, Any], action: str, reason: str | None, created_at: str,
                     provenance: dict[str, Any]) -> dict[str, Any]:
    """Apply complete or abandon to the plans head row, and write the state of the plan's program in the same write.

    A state change moves what the plan is doing, not what it says, so the plan keeps its current revision and
    content hash. Complete follows only from implemented, which the tooling sets when every task is completed or
    abandoned, through the owner's recorded approval when the record type's switch is true; abandon takes every
    ready task down with it, each stamped with this record's id."""

    from kaizen_components.configuration_settings import boolean
    from kaizen_components.plan_state import write_plan_program_conn
    from kaizen_components.plan_cascade_records import abandon_ready_tasks_conn, update_head_conn

    plan_id, revision_id, state = current["id"], current["current_revision_id"], current["state"]
    noun = current["plan_type"]
    result: dict[str, Any] = {"status": "OK", "id": plan_id, "revision_id": revision_id,
                              "content_hash": current["content_hash"], "state": state,
                              "abandon_reason": current["abandon_reason"]}
    if state == "abandoned" and action != "abandon":
        raise KaizenDenied(
            "DENIED_RECORD_ABANDONED",
            {"id": plan_id, "abandon_reason": current["abandon_reason"], "abandoned_by": current["abandoned_by"],
             "required_action": word('runtime.adapt.planning.plan_abandoned', noun=word('area.' + f'{noun}'))},
            exit_code=2,
        )
    if state == "completed" and action != "complete":
        raise KaizenDenied(
            "DENIED_RECORD_COMPLETED",
            {"id": plan_id, "required_action": word('runtime.adapt.planning.plan_completed', noun=word('area.' + f'{noun}'))},
            exit_code=2,
        )
    if (action, state) in (("complete", "completed"), ("abandon", "abandoned")):
        return {**result, "unchanged": True}
    members = _members(conn, revision_id)
    if action == "complete":
        if state != "implemented":
            raise KaizenDenied(
                "DENIED_RECORD_NOT_IMPLEMENTED",
                {"id": plan_id, "state": state,
                 "required_action": word('runtime.adapt.planning.plan_not_implemented', noun=word('area.' + f'{noun}'))},
                exit_code=2,
            )
        if boolean(f"adapt.owner_completes_{noun}", leaf=f"adapt {noun} complete"):
            _require_owner_completion_authority(conn, plan_id, current["content_hash"])
        update_head_conn(conn, "plans", current, created_at, provenance, state="completed")
        write_plan_program_conn(conn, plan_id, created_at, provenance)
        return {**result, "state": "completed"}
    task_ids = abandon_ready_tasks_conn(conn, plan_id, members, plan_id, created_at, provenance)
    update_head_conn(conn, "plans", current, created_at, provenance, state="abandoned", abandon_reason=reason)
    write_plan_program_conn(conn, plan_id, created_at, provenance)
    return {**result, "state": "abandoned", "abandon_reason": reason, "abandoned_task_ids": task_ids}

__all__ = ['transition_plan']

