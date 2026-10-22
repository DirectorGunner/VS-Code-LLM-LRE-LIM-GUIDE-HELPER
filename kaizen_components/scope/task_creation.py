"""Scope task creation."""
from __future__ import annotations

from kaizen_components.language_text import command, word

from typing import Any
from kaizen_components.db import new_id, now, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.planning_support import creator_provenance, reject_unknown, require_all, required_id
from kaizen_components.plan_task_support import (
    _TASK_FIELDS, _members, _plan_row, _take_task_numbers, _task_definition, _task_hash, _task_row,
)
from kaizen_components.program_records import return_above_conn
from kaizen_components.plan_state import write_plan_state_conn
from kaizen_components.scope.plan_authoring import file_baselines
from kaizen_components.scope.task_target_walk import walk_targets


def create_task(payload: dict[str, Any], *, request: Any = None) -> dict[str, Any]:
    """Add one task at the end of a plan's task list, under the plan's current revision. With request, the checked
    TASK_CREATE file, the ledger records it against that revision in the same write."""

    reject_unknown(payload, (*_TASK_FIELDS, "plan_id", "expected_plan_revision_id",
                             "skill_bindings"))
    from kaizen_components.skill_bindings import validate_bindings

    skill_bindings = validate_bindings(payload.get("skill_bindings"))
    require_all(payload, "plan_id", "expected_plan_revision_id")
    plan_id = required_id(payload, "plan_id")
    expected_plan_revision = required_id(payload, "expected_plan_revision_id")
    text = _task_definition(payload)
    task_id, task_revision_id = new_id("t"), new_id("tr")
    created_at, provenance = now(), creator_provenance().as_dict()

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        plan = _plan_row(conn, plan_id)
        if plan["current_revision_id"] != expected_plan_revision:
            raise KaizenDenied("DENIED_STALE_REVISION", {
                "expected_revision_id": expected_plan_revision,
                "current_revision_id": plan["current_revision_id"], "current_hash": plan["content_hash"],
                "required_action": word('runtime.scope.planning.plan_stale', command_scope_plan_return=command('scope', 'plan', 'return'))}, exit_code=2)
        members = _members(conn, expected_plan_revision)
        # A plan runs its tasks in the order they are created, so a new task takes the next place, and it takes the
        # plan's next number for life.
        place = len(members) + 1
        fields = {"task_number": _take_task_numbers(conn, plan_id, 1), **text}
        ready = [_task_row(conn, member["task_id"]) for member in members]
        walk_targets([*({"task_number": member["task_number"], "title": row["title"],
                         **{key: row[key] for key in ("action", "target", "destination")}}
                        for member, row in zip(members, ready, strict=True) if row["state"] == "ready"),
                      fields])
        baselines = file_baselines(fields, created_at)
        task_hash = _task_hash(task_id, task_revision_id, plan_id, 1, created_at, fields, None, provenance)
        conn.execute(
            "INSERT INTO tasks "
            "(id,plan_id,created_at,updated_at,task_order,task_number,title,summary,body,action,target,destination,"
            "file2edit_sha256,file2edit_timestamp,file2move_sha256,file2move_timestamp,state,current_revision_id,"
            "content_hash,model_execution_id,machine_id_hash,creator_kind) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'ready',?,?,?,?,?)",
            (task_id, plan_id, created_at, created_at, place, fields["task_number"], fields["title"], fields["summary"],
             fields["body"], fields["action"], fields["target"], fields["destination"],
             baselines["file2edit_sha256"], baselines["file2edit_timestamp"], baselines["file2move_sha256"],
             baselines["file2move_timestamp"], task_revision_id, task_hash, provenance["model_execution_id"],
             provenance["machine_id_hash"], provenance["creator_kind"]),
        )
        conn.execute(
            "INSERT INTO task_revision "
            "(id,task_id,plan_id,created_at,revision_number,title,summary,body,action,target,destination,"
            "content_hash,previous_hash,model_execution_id,machine_id_hash,creator_kind) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (task_revision_id, task_id, plan_id, created_at, 1,
             fields["title"], fields["summary"], fields["body"], fields["action"], fields["target"],
             fields["destination"], task_hash, None,
             provenance["model_execution_id"], provenance["machine_id_hash"], provenance["creator_kind"]),
        )
        if request is not None:
            from kaizen_components.plan_request_files import record_consumed

            record_consumed(conn, plan_id, request, expected_plan_revision)
        conn.execute("UPDATE plans SET updated_at=? WHERE id=?", (created_at, plan_id))
        plan_state = write_plan_state_conn(conn, plan_id, created_at, provenance, returned=True)
        return_above_conn(conn, plan_id, created_at, provenance)
        if skill_bindings:
            from kaizen_components.skill_bindings import store_bindings_conn

            store_bindings_conn(conn, "task", task_id, task_revision_id, skill_bindings)
        return {"status": "OK", "id": task_id, "revision_id": task_revision_id,
                "plan_id": plan_id, "plan_revision_id": expected_plan_revision, "task_number": fields["task_number"],
                "content_hash": task_hash, "state": "ready", "plan_state": plan_state}

    return write_tx(operation)

__all__ = ['create_task']

