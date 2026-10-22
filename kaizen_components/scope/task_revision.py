"""Scope task revision."""
from __future__ import annotations

from typing import Any
from kaizen_components.db import new_id, now, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.planning_support import creator_provenance, reject_unknown, require_all, required_id
from kaizen_components.plan_task_support import _TASK_FIELDS, _members, _plan_row, _task_definition, _task_hash, _task_row
from kaizen_components.program_records import return_above_conn
from kaizen_components.plan_owned_task_records import _touch
from kaizen_components.plan_state import write_plan_state_conn
from kaizen_components.scope.plan_authoring import file_baselines
from kaizen_components.scope.task_target_walk import walk_targets


def revise_task(task_id: str, payload: dict[str, Any], *, request: Any = None) -> dict[str, Any]:
    """Write the task's next revision. With request, the checked TASK_REVISION file, the ledger records it against
    the new task revision in the same write."""

    return write_tx(lambda conn, _attempt: _revise_task_conn(conn, task_id, payload, request))


def _walk_with(conn: Any, members: list[dict[str, Any]], task_id: str, fields: dict[str, Any]) -> None:
    """Run the target walk over the plan's ready tasks with the revised task in place."""

    specs = []
    for member in members:
        if member["task_id"] == task_id:
            specs.append({"task_number": member["task_number"], "title": fields["title"],
                          **{key: fields[key] for key in ("action", "target", "destination")}})
            continue
        row = _task_row(conn, member["task_id"])
        if row["state"] == "ready":
            specs.append({"task_number": member["task_number"], "title": row["title"],
                          **{key: row[key] for key in ("action", "target", "destination")}})
    walk_targets(specs)


def _revise_task_conn(conn: Any, task_id: str, payload: dict[str, Any], request: Any = None) -> dict[str, Any]:
    allowed = {"title", "summary", "body", "action", "target", "destination", "skill_bindings",
               "expected_revision_id", "expected_plan_revision_id"}
    reject_unknown(payload, allowed)
    from kaizen_components.skill_bindings import validate_bindings

    skill_bindings = validate_bindings(payload.get("skill_bindings"))
    require_all(
        payload,
        "expected_revision_id",
        "expected_plan_revision_id",
    )
    expected_task = required_id(payload, "expected_revision_id")
    expected_plan = required_id(payload, "expected_plan_revision_id")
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
    state = task["state"]
    members = _members(conn, expected_plan)
    if all(item["task_id"] != task_id for item in members):
        raise KaizenDenied("DENIED_TASK_NOT_IN_CURRENT_PLAN", {"task_id": task_id, "plan_id": task["plan_id"]}, exit_code=2)
    result = {"status": "OK", "id": task_id, "revision_id": expected_task, "plan_id": task["plan_id"],
              "plan_revision_id": expected_plan, "content_hash": task["content_hash"], "state": state,
              "abandon_reason": task["abandon_reason"]}
    fields = _task_definition(payload, {key: task[key] for key in _TASK_FIELDS})
    _walk_with(conn, members, task_id, fields)
    # The edit and move baselines follow the target: a changed action or target reads the file as it stands now.
    baselines = (file_baselines(fields, created_at)
                 if (fields["action"], fields["target"]) != (task["action"], task["target"])
                 else {key: task[key] for key in ("file2edit_sha256", "file2edit_timestamp", "file2move_sha256",
                                                  "file2move_timestamp")})
    number = int(conn.execute(
        "SELECT COALESCE(MAX(revision_number),0)+1 FROM task_revision WHERE task_id=?", (task_id,)
    ).fetchone()[0])
    task_hash = _task_hash(
        task_id, task_revision_id, task["plan_id"], number, created_at, fields, task["content_hash"], provenance,
    )
    conn.execute(
        "INSERT INTO task_revision "
        "(id,task_id,plan_id,created_at,revision_number,title,summary,body,action,target,destination,"
        "content_hash,previous_hash,model_execution_id,machine_id_hash,creator_kind) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (task_revision_id, task_id, task["plan_id"], created_at, number,
         fields["title"], fields["summary"], fields["body"], fields["action"], fields["target"],
         fields["destination"], task_hash, task["content_hash"],
         provenance["model_execution_id"], provenance["machine_id_hash"], provenance["creator_kind"]),
    )
    # A revision returns the task to ready, and its plan takes the state the published rules give: progressing when
    # it was implemented, completed, or abandoned. The plan keeps its revision and content hash, since the manifest
    # names the task and not the revision it is at.
    _touch(conn, "tasks", task_id, created_at, provenance,
           ",title=?,summary=?,body=?,action=?,target=?,destination=?,file2edit_sha256=?,file2edit_timestamp=?,"
           "file2move_sha256=?,file2move_timestamp=?,state='ready',abandon_reason=NULL,abandoned_by=NULL,"
           "current_revision_id=?,content_hash=?",
           (fields["title"], fields["summary"], fields["body"], fields["action"], fields["target"],
            fields["destination"], baselines["file2edit_sha256"], baselines["file2edit_timestamp"],
            baselines["file2move_sha256"], baselines["file2move_timestamp"], task_revision_id, task_hash))
    if request is not None:
        from kaizen_components.plan_request_files import record_consumed

        record_consumed(conn, plan["id"], request, task_revision_id)
    _touch(conn, "plans", plan["id"], created_at, provenance)
    plan_state = write_plan_state_conn(conn, plan["id"], created_at, provenance, returned=True)
    return_above_conn(conn, plan["id"], created_at, provenance)
    if skill_bindings:
        from kaizen_components.skill_bindings import store_bindings_conn

        store_bindings_conn(conn, "task", task_id, task_revision_id, skill_bindings)
    return {**result, "revision_id": task_revision_id, "revision_number": number, "content_hash": task_hash,
            "state": "ready", "abandon_reason": None, "plan_state": plan_state}

__all__ = ['revise_task']

