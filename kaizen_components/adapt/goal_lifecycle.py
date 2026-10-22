"""Adapt goal lifecycle."""
from __future__ import annotations

from kaizen_components.language_text import command, word

from typing import Any
from kaizen_components.db import new_id, now, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.planning_support import creator_provenance, reject_unknown, required_id, required_text
from kaizen_components.goal_records import _goal_row
from kaizen_components.goal_records import _work_states


def transition_goal(goal_id: str, payload: dict[str, Any], *, action: str) -> dict[str, Any]:
    if action == "abandon":
        allowed = {"reason", "expected_revision_id"}
    else:
        allowed = {"expected_revision_id"}
    reject_unknown(payload, allowed)
    expected = required_id(payload, "expected_revision_id")
    reason = required_text(payload, "reason") if action == "abandon" else None
    revision_id, created_at = new_id("gr"), now()
    provenance = creator_provenance().as_dict()

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        current = _goal_row(conn, goal_id)
        if current["current_revision_id"] != expected:
            raise KaizenDenied(
                "DENIED_STALE_REVISION",
                {"expected_revision_id": expected, "current_revision_id": current["current_revision_id"],
                 "current_hash": current["content_hash"],
                 "required_action": word('runtime.savmi.planning.goal_stale', command_scope_goal_return=command('scope', 'goal', 'return'))},
                exit_code=2,
            )
        return _move_goal_state(conn, current, action, reason, created_at, provenance)

    return write_tx(operation)


def _move_goal_state(conn: Any, current: dict[str, Any], action: str, reason: str | None, created_at: str,
                     provenance: dict[str, Any]) -> dict[str, Any]:
    """Apply implement, complete or abandon to the goals head row.

    A state change moves what the goal is doing, not what it says, so the goal keeps its current revision and content
    hash. Implement refuses while a listed record is ready; complete follows only from implemented, through the
    owner's recorded approval when the goal switch is true; abandon moves the goal alone, since nothing under a goal
    is abandoned with it."""

    from kaizen_components.configuration_settings import boolean
    from kaizen_components.adapt.completion_authority import _require_owner_completion_authority
    from kaizen_components.plan_cascade_records import update_head_conn

    goal_id, revision_id, state = current["id"], current["current_revision_id"], current["state"]
    result: dict[str, Any] = {"status": "OK", "id": goal_id, "revision_id": revision_id,
                              "content_hash": current["content_hash"], "state": state,
                              "abandon_reason": current["abandon_reason"]}
    if state == "abandoned" and action != "abandon":
        raise KaizenDenied(
            "DENIED_RECORD_ABANDONED",
            {"id": goal_id, "abandon_reason": current["abandon_reason"],
             "required_action": word('runtime.adapt.planning.goal_abandoned')},
            exit_code=2,
        )
    if state == "completed" and action != "complete":
        raise KaizenDenied(
            "DENIED_RECORD_COMPLETED",
            {"id": goal_id, "required_action": word('runtime.adapt.planning.goal_completed')},
            exit_code=2,
        )
    if (action, state) in (("implement", "implemented"), ("complete", "completed"), ("abandon", "abandoned")):
        return {**result, "unchanged": True}
    if action == "implement":
        states = _work_states(conn, current["work_ids"])
        ready = [record_id for record_id in current["work_ids"] if states.get(record_id) == "ready"]
        if ready:
            raise KaizenDenied(
                "DENIED_RECORD_ITEMS_READY",
                {"id": goal_id, "ready_work_ids": ready,
                 "required_action": word('runtime.adapt.planning.goal_ready_work')},
                exit_code=2,
            )
        update_head_conn(conn, "goals", current, created_at, provenance, state="implemented")
        return {**result, "state": "implemented"}
    if action == "complete":
        if state != "implemented":
            raise KaizenDenied(
                "DENIED_RECORD_NOT_IMPLEMENTED",
                {"id": goal_id, "state": state,
                 "required_action": word('runtime.adapt.planning.goal_not_implemented')},
                exit_code=2,
            )
        if boolean("adapt.owner_completes_goal", leaf="adapt goal complete"):
            _require_owner_completion_authority(conn, goal_id, current["content_hash"])
        update_head_conn(conn, "goals", current, created_at, provenance, state="completed")
        return {**result, "state": "completed"}
    update_head_conn(conn, "goals", current, created_at, provenance, state="abandoned", abandon_reason=reason)
    return {**result, "state": "abandoned", "abandon_reason": reason}

__all__ = ['transition_goal']

