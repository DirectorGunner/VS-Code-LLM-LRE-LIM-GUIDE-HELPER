"""Adapt program lifecycle."""
from __future__ import annotations

from kaizen_components.language_text import command, word

from typing import Any
from kaizen_components.db import new_id, now, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.planning_support import creator_provenance, reject_unknown, required_id, required_text
from kaizen_components.program_support import _manifest, _program_row


def transition_program(program_id: str, payload: dict[str, Any], action: str) -> dict[str, Any]:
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
    revision_id, created_at = new_id("prgr"), now()
    provenance = creator_provenance().as_dict()

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        current = _program_row(conn, program_id)
        if current["current_revision_id"] != expected:
            raise KaizenDenied(
                "DENIED_STALE_REVISION",
                {"expected_revision_id": expected, "current_revision_id": current["current_revision_id"],
                 "current_hash": current["content_hash"],
                 "required_action": word('runtime.savmi.planning.program_stale', command_scope_program_return=command('scope', 'program', 'return'))},
                exit_code=2,
            )
        return _move_program_state(conn, current, action, reason, created_at, provenance)

    return write_tx(operation)


def _move_program_state(conn: Any, current: dict[str, Any], action: str, reason: str | None, created_at: str,
                        provenance: dict[str, Any]) -> dict[str, Any]:
    """Apply complete or abandon to the programs head row.

    A state change moves what the program is doing, not what it says, so the program keeps its current revision
    and content hash. Complete follows only from implemented, which the tooling sets from the members' states,
    through the owner's recorded approval when the program switch is true; abandon takes every ready or progressing
    member and its ready tasks down with it, each stamped with the program's id."""

    from kaizen_components.configuration_settings import boolean
    from kaizen_components.adapt.completion_authority import _require_owner_completion_authority
    from kaizen_components.plan_cascade_records import abandon_ready_members_conn, update_head_conn

    program_id, revision_id, state = current["id"], current["current_revision_id"], current["state"]
    result: dict[str, Any] = {"status": "OK", "id": program_id, "revision_id": revision_id,
                              "content_hash": current["content_hash"], "state": state,
                              "abandon_reason": current["abandon_reason"]}
    if state == "abandoned" and action != "abandon":
        raise KaizenDenied(
            "DENIED_RECORD_ABANDONED",
            {"id": program_id, "abandon_reason": current["abandon_reason"], "abandoned_by": current["abandoned_by"],
             "required_action": word('runtime.adapt.planning.program_abandoned')},
            exit_code=2,
        )
    if state == "completed" and action != "complete":
        raise KaizenDenied(
            "DENIED_RECORD_COMPLETED",
            {"id": program_id, "required_action": word('runtime.adapt.planning.program_completed')},
            exit_code=2,
        )
    if (action, state) in (("complete", "completed"), ("abandon", "abandoned")):
        return {**result, "unchanged": True}
    members = _manifest(conn, revision_id)
    if action == "complete":
        if state != "implemented":
            raise KaizenDenied(
                "DENIED_RECORD_NOT_IMPLEMENTED",
                {"id": program_id, "state": state,
                 "required_action": word('runtime.adapt.planning.program_not_implemented')},
                exit_code=2,
            )
        if boolean("adapt.owner_completes_program", leaf="adapt program complete"):
            _require_owner_completion_authority(conn, program_id, current["content_hash"])
        update_head_conn(conn, "programs", current, created_at, provenance, state="completed")
        return {**result, "state": "completed"}
    member_ids, task_ids = abandon_ready_members_conn(conn, program_id, members, created_at, provenance)
    update_head_conn(conn, "programs", current, created_at, provenance, state="abandoned", abandon_reason=reason)
    return {**result, "state": "abandoned", "abandon_reason": reason, "abandoned_member_ids": member_ids,
            "abandoned_task_ids": task_ids}

__all__ = ['transition_program']

