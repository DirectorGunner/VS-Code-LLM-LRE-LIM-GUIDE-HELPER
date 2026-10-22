"""Adapt task lifecycle."""
from __future__ import annotations

from kaizen_components.language_text import word

from typing import Any
from kaizen_components.db import new_id, now, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.planning_support import creator_provenance, reject_unknown, require_all, required_id, required_text
from kaizen_components.plan_task_support import _plan_row, _task_row
from kaizen_components.plan_owned_task_records import _touch
from kaizen_components.plan_state import write_plan_state_conn


def transition_task(task_id: str, payload: dict[str, Any], action: str) -> dict[str, Any]:
    if action not in ("complete", "abandon"):
        raise KaizenDenied(
            "DENIED_ACTION_INVALID",
            {"action": action, "allowed": ["complete", "abandon"],
             "required_action": word('runtime.adapt.planning.action_invalid')},
            exit_code=2,
        )
    return write_tx(lambda conn, _attempt: _transition_task_conn(conn, task_id, payload, action))


def _rebaseline(conn: Any, task: dict[str, Any], plan: dict[str, Any], created_at: str) -> list[str]:
    """Point the baselines of the plan's later ready edit and move tasks on the file this task wrote at that file as
    it now stands, so each later task is compared with the file the earlier one left. Answers the refreshed ids."""

    from kaizen_components.hashing import file_sha256
    from kaizen_components.paths import resolve_user_path

    written = task["destination"] if task["action"] == "move" else task["target"]
    path = resolve_user_path(written, require_file=False)
    if not path.is_file():
        return []
    digest = file_sha256(path)
    refreshed = []
    # Refreshing one written file needs only the plan's matching ready tasks, not every unrelated task body in a
    # potentially very large plan.
    matching = conn.execute(
        "SELECT id,action FROM tasks WHERE plan_id=? AND state='ready' AND target=? AND action IN ('edit','move') "
        "ORDER BY task_order",
        (plan["id"], written),
    ).fetchall()
    for other_id, other_action in matching:
        columns = ("file2edit_sha256", "file2edit_timestamp") if other_action == "edit" else (
            "file2move_sha256", "file2move_timestamp")
        conn.execute(f"UPDATE tasks SET {columns[0]}=?,{columns[1]}=? WHERE id=?", (digest, created_at, other_id))
        refreshed.append(other_id)
    return refreshed


def _transition_task_conn(conn: Any, task_id: str, payload: dict[str, Any],
                      action: str) -> dict[str, Any]:
    if action == "abandon":
        allowed = {"reason", "expected_revision_id", "expected_plan_revision_id"}
    else:
        allowed = {"expected_revision_id", "expected_plan_revision_id"}
    reject_unknown(payload, allowed)
    require_all(
        payload,
        "expected_revision_id",
        "expected_plan_revision_id",
        *(("reason",) if action == "abandon" else ()),
    )
    expected_task = required_id(payload, "expected_revision_id")
    expected_plan = required_id(payload, "expected_plan_revision_id")
    reason = required_text(payload, "reason") if action == "abandon" else None
    task_revision_id, created_at = new_id("tr"), now()
    provenance = creator_provenance().as_dict()

    task = _task_row(conn, task_id)
    if task["current_revision_id"] != expected_task:
        raise KaizenDenied("DENIED_STALE_REVISION", {
            "expected_revision_id": expected_task, "current_revision_id": task["current_revision_id"],
            "current_hash": task["content_hash"]}, exit_code=2)
    plan = _plan_row(conn, task["plan_id"])
    if plan["current_revision_id"] != expected_plan:
        raise KaizenDenied("DENIED_STALE_PLAN_REVISION", {
            "expected_plan_revision_id": expected_plan, "current_plan_revision_id": plan["current_revision_id"]},
            exit_code=2)
    if plan["state"] == "abandoned":
        raise KaizenDenied(
            "DENIED_RECORD_ABANDONED",
            {"id": plan["id"], "abandon_reason": plan["abandon_reason"], "abandoned_by": plan["abandoned_by"],
             "required_action": word('runtime.adapt.planning.task_parent_abandoned')},
            exit_code=2,
        )
    state = task["state"]
    if action == "complete" and state == "abandoned":
        raise KaizenDenied(
            "DENIED_RECORD_ABANDONED",
            {"id": task_id, "abandon_reason": task["abandon_reason"], "abandoned_by": task["abandoned_by"],
             "required_action": word('runtime.adapt.planning.task_abandoned')},
            exit_code=2,
        )
    if action == "abandon" and state == "completed":
        raise KaizenDenied(
            "DENIED_RECORD_COMPLETED",
            {"id": task_id, "required_action": word('runtime.adapt.planning.task_completed')},
            exit_code=2,
        )
    result = {"status": "OK", "id": task_id, "revision_id": expected_task, "plan_id": task["plan_id"],
              "plan_revision_id": expected_plan, "content_hash": task["content_hash"], "state": state,
              "abandon_reason": task["abandon_reason"]}
    if (action, state) in (("complete", "completed"), ("abandon", "abandoned")):
        return {**result, "unchanged": True}
    if action == "complete":
        # Before any write: a delete task's target moves into the plan folder's recycle/, then the declared action
        # is checked against the file system, so a failed move or check leaves the task ready.
        if task["action"] == "delete":
            from kaizen_components.adapt.task_recycle import recycle_target

            result["recycle"] = recycle_target(task, plan)
        from kaizen_components.adapt.task_completion_check import check_completion

        result["completion"] = check_completion(task, conn)
    # A state change moves the task's head row; the task keeps its revision and content hash.
    _touch(conn, "tasks", task_id, created_at, provenance, ",state=?,abandon_reason=?,abandoned_by=NULL",
           ("completed" if action == "complete" else "abandoned", reason))
    if action == "complete" and task["action"] in ("create", "edit", "move"):
        result["rebaselined"] = _rebaseline(conn, task, plan, created_at)
    _touch(conn, "plans", plan["id"], created_at, provenance)
    plan_state = write_plan_state_conn(conn, plan["id"], created_at, provenance)
    return {**result, "state": "completed" if action == "complete" else "abandoned",
            "abandon_reason": reason, "plan_state": plan_state}

__all__ = ['transition_task']

