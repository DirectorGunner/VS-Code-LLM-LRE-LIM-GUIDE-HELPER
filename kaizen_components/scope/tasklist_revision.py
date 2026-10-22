"""Apply one TASKLIST_REVISION file to a plan's tasks.

The file holds expected_revision_id and tasks. Each entry is an existing task named by id, with any changed fields,
or a new task with title, summary, action, and target and no id; the list in file order is the plan's task set. A
current task the file omits is deleted by the rule of `scope task delete`: only a ready task no blocker, blocker
evaluation or session attachment names may go, and the plan keeps at least one task. A changed entry writes a task
revision as `scope task revise` does, and a new entry inserts a task as `scope task create` does. The plan's own
revision stays, since its fields do not change. The target walk runs over the resulting list's ready tasks, since
a settled task's effect is already on disk. An added task takes the plan's next number, every other task keeps its
own, and completed and abandoned tasks keep their order among themselves.
"""
from __future__ import annotations

from typing import Any

from kaizen_components.plan_state import write_plan_state_conn
from kaizen_components.db import new_id, now, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.language_text import command, word
from kaizen_components.plan_task_support import (
    _TASK_FIELDS,
    _members,
    _plan_row,
    _raise_order_version,
    _take_task_numbers,
    _task_definition,
    _task_hash,
    _task_row,
)
from kaizen_components.planning_support import creator_provenance, reject_unknown, required_id
from kaizen_components.program_records import return_above_conn
from kaizen_components.scope.plan_authoring import file_baselines
from kaizen_components.scope.task_order_records import _delete_rows, _references
from kaizen_components.scope.task_target_walk import walk_targets


def _shape_denial(**fields: Any) -> KaizenDenied:
    return KaizenDenied("DENIED_TASKLIST_REVISION_SHAPE",
                        {**fields, "required_action": word('runtime.scope.tasklist.revision_shape')}, exit_code=2)


def _entries(payload: dict[str, Any]) -> list[dict[str, Any]]:
    entries = payload.get("tasks")
    if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
        raise _shape_denial(field="tasks")
    if not entries:
        raise KaizenDenied("DENIED_TASKLIST_EMPTY",
                           {"minimum_tasks": 1, "required_action": word('runtime.scope.tasklist.empty')}, exit_code=2)
    named = [entry["id"] for entry in entries if "id" in entry]
    if len(named) != len(set(named)):
        raise _shape_denial(repeated=sorted({task_id for task_id in named if named.count(task_id) > 1}))
    for entry in entries:
        reject_unknown(entry, (*_TASK_FIELDS, "id"))
    return entries


def _require_settled_order(members: list[dict[str, Any]], planned: list[dict[str, Any]]) -> None:
    """Refuse a list that changes the order of completed or abandoned tasks among themselves, since the situation
    report reads that order as the order they ran in. A task the file revises returns to ready, and so may move."""

    settled = [item["task"]["id"] for item in planned if item["task"] is not None and item["state"] != "ready"]
    kept = set(settled)
    held = [member["task_id"] for member in members if member["task_id"] in kept]
    if settled != held:
        raise KaizenDenied(
            "DENIED_TASK_SETTLED",
            {"task_ids": [task_id for task_id, before in zip(settled, held, strict=True) if task_id != before],
             "required_action": word('runtime.scope.planning.task_move_settled')},
            exit_code=2,
        )


def revise_tasklist(plan_id: str, payload: dict[str, Any], *, request: Any) -> dict[str, Any]:
    """Add, revise, delete, and reorder the plan's tasks from one file, writing no plan revision."""

    reject_unknown(payload, ("expected_revision_id", "tasks"))
    expected = required_id(payload, "expected_revision_id")
    entries = _entries(payload)
    created_at, provenance = now(), creator_provenance().as_dict()

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        from kaizen_components.plan_request_files import record_consumed

        plan = _plan_row(conn, plan_id)
        if plan["current_revision_id"] != expected:
            raise KaizenDenied(
                "DENIED_STALE_REVISION",
                {"expected_revision_id": expected, "current_revision_id": plan["current_revision_id"],
                 "current_hash": plan["content_hash"],
                 "required_action": word('runtime.scope.planning.plan_stale',
                                         command_scope_plan_return=command('scope', 'plan', 'return'))},
                exit_code=2,
            )
        members = _members(conn, expected)
        current = {member["task_id"]: member for member in members}
        unknown = [entry["id"] for entry in entries if "id" in entry and entry["id"] not in current]
        if unknown:
            raise KaizenDenied("DENIED_TASK_NOT_IN_CURRENT_PLAN",
                               {"task_ids": unknown, "plan_id": plan_id, "plan_revision_id": expected,
                                "required_action": word('runtime.scope.tasklist.revision_shape')}, exit_code=2)
        listed = {entry["id"] for entry in entries if "id" in entry}
        deleted = [task_id for task_id in current if task_id not in listed]
        for task_id in deleted:
            state = _task_row(conn, task_id)["state"]
            if state != "ready":
                raise KaizenDenied(
                    "DENIED_TASK_HAS_WORK",
                    {"task_id": task_id, "state": state,
                     "required_action": word('runtime.scope.planning.task_delete_has_work',
                                             command_adapt_task_abandon=command('adapt', 'task', 'abandon'))},
                    exit_code=2,
                )
            references = _references(conn, task_id)
            if references:
                raise KaizenDenied(
                    "DENIED_TASK_REFERENCED",
                    {"task_id": task_id, "plan_id": plan_id, "references": references,
                     "required_action": word('runtime.scope.planning.task_delete_referenced',
                                             command_adapt_task_abandon=command('adapt', 'task', 'abandon'))},
                    exit_code=2,
                )

        # Each resulting task: its place, its number, its next revision's fields, whether it gets a new revision, and
        # its state. An added task takes the plan's next number in file order.
        next_number = _take_task_numbers(conn, plan_id, sum(1 for entry in entries if "id" not in entry))
        planned: list[dict[str, Any]] = []
        for place, entry in enumerate(entries, start=1):
            where = f"tasks[{place - 1}]"
            if "id" in entry:
                task = _task_row(conn, entry["id"])
                base = {key: task[key] for key in _TASK_FIELDS}
                fields = _task_definition({key: value for key, value in entry.items() if key != "id"}, base,
                                          where=where)
                changed = any(fields[key] != base[key] for key in _TASK_FIELDS)
                planned.append({"place": place, "task_number": task["task_number"], "task": task, "fields": fields,
                                "changed": changed, "state": "ready" if changed else task["state"]})
            else:
                fields = _task_definition(entry, where=where)
                planned.append({"place": place, "task_number": next_number, "task": None, "fields": fields,
                                "changed": True, "state": "ready"})
                next_number += 1
        _require_settled_order(members, planned)
        walk_targets([{"task_number": item["task_number"], "title": item["fields"]["title"], **{
            key: item["fields"][key] for key in ("action", "target", "destination")}}
            for item in planned if item["state"] == "ready"])

        for task_id in deleted:
            _delete_rows(conn, task_id)
        offset = int(conn.execute(
            "SELECT COALESCE(MAX(task_order),0) FROM tasks WHERE plan_id=?", (plan_id,)
        ).fetchone()[0]) + len(planned)
        # tasks holds each position under a unique (plan_id, task_order) index, so every row of the plan first
        # steps past every position the new list uses, and each listed task then takes its own.
        conn.execute("UPDATE tasks SET task_order=task_order+? WHERE plan_id=?", (offset, plan_id))
        held = {member["task_id"]: place for place, member in enumerate(members, start=1)}
        added, revised, moved = [], [], []
        for item in planned:
            fields, task, order = item["fields"], item["task"], item["place"]
            if task is None:
                task_id, revision_id = new_id("t"), new_id("tr")
                task_hash = _task_hash(task_id, revision_id, plan_id, 1, created_at, fields, None, provenance)
                baselines = file_baselines(fields, created_at)
                conn.execute(
                    "INSERT INTO tasks "
                    "(id,plan_id,created_at,updated_at,task_order,task_number,title,summary,body,action,target,"
                    "destination,file2edit_sha256,file2edit_timestamp,file2move_sha256,file2move_timestamp,state,"
                    "current_revision_id,content_hash,model_execution_id,machine_id_hash,creator_kind) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'ready',?,?,?,?,?)",
                    (task_id, plan_id, created_at, created_at, order, item["task_number"], fields["title"],
                     fields["summary"],
                     fields["body"], fields["action"], fields["target"], fields["destination"],
                     baselines["file2edit_sha256"], baselines["file2edit_timestamp"], baselines["file2move_sha256"],
                     baselines["file2move_timestamp"], revision_id, task_hash, provenance["model_execution_id"],
                     provenance["machine_id_hash"], provenance["creator_kind"]),
                )
                _insert_task_revision(conn, revision_id, task_id, plan_id, 1, created_at, fields, task_hash, None,
                                      provenance)
                added.append(task_id)
            elif item["changed"]:
                task_id, revision_id = task["id"], new_id("tr")
                number = int(conn.execute(
                    "SELECT COALESCE(MAX(revision_number),0)+1 FROM task_revision WHERE task_id=?", (task_id,)
                ).fetchone()[0])
                task_hash = _task_hash(task_id, revision_id, plan_id, number, created_at, fields,
                                       task["content_hash"], provenance)
                _insert_task_revision(conn, revision_id, task_id, plan_id, number, created_at, fields, task_hash,
                                      task["content_hash"], provenance)
                baselines = (file_baselines(fields, created_at)
                             if (fields["action"], fields["target"]) != (task["action"], task["target"])
                             else {key: task[key] for key in ("file2edit_sha256", "file2edit_timestamp",
                                                              "file2move_sha256", "file2move_timestamp")})
                conn.execute(
                    "UPDATE tasks SET updated_at=?,task_order=?,title=?,summary=?,body=?,action=?,target=?,"
                    "destination=?,file2edit_sha256=?,file2edit_timestamp=?,file2move_sha256=?,"
                    "file2move_timestamp=?,state='ready',abandon_reason=NULL,abandoned_by=NULL,"
                    "current_revision_id=?,content_hash=?,model_execution_id=?,machine_id_hash=?,creator_kind=? "
                    "WHERE id=?",
                    (created_at, order, fields["title"], fields["summary"], fields["body"], fields["action"],
                     fields["target"], fields["destination"], baselines["file2edit_sha256"],
                     baselines["file2edit_timestamp"], baselines["file2move_sha256"],
                     baselines["file2move_timestamp"], revision_id, task_hash, provenance["model_execution_id"],
                     provenance["machine_id_hash"], provenance["creator_kind"], task_id),
                )
                revised.append(task_id)
            else:
                task_id = task["id"]
                conn.execute("UPDATE tasks SET task_order=?,updated_at=? WHERE id=?", (order, created_at, task_id))
            if task is not None and held[task_id] != order:
                moved.append(task_id)
        if moved or deleted:
            _raise_order_version(conn, plan_id)
        conn.execute("UPDATE plans SET updated_at=? WHERE id=?", (created_at, plan_id))
        # A task the file added or returned to ready returns an implemented, completed, or abandoned plan to
        # progressing; otherwise the plan takes the state its tasks give.
        returned = bool(added) or any(item["changed"] and item["task"]["state"] != "ready"
                                      for item in planned if item["task"] is not None)
        plan_state = write_plan_state_conn(conn, plan_id, created_at, provenance, returned=returned)
        return_above_conn(conn, plan_id, created_at, provenance)
        record_consumed(conn, plan_id, request, expected)
        return {"status": "OK", "id": plan_id, "revision_id": expected, "content_hash": plan["content_hash"],
                "plan_state": plan_state, "added_task_ids": added, "revised_task_ids": revised,
                "deleted_task_ids": deleted, "moved_task_ids": moved, "task_count": len(planned)}

    return write_tx(operation)


def _insert_task_revision(conn: Any, revision_id: str, task_id: str, plan_id: str, number: int, created_at: str,
                          fields: dict[str, Any], task_hash: str, previous_hash: str | None,
                          provenance: dict[str, Any]) -> None:
    conn.execute(
        "INSERT INTO task_revision "
        "(id,task_id,plan_id,created_at,revision_number,title,summary,body,action,target,destination,"
        "content_hash,previous_hash,model_execution_id,machine_id_hash,creator_kind) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (revision_id, task_id, plan_id, created_at, number, fields["title"], fields["summary"], fields["body"],
         fields["action"], fields["target"], fields["destination"], task_hash, previous_hash,
         provenance["model_execution_id"], provenance["machine_id_hash"], provenance["creator_kind"]),
    )


__all__ = ["revise_tasklist"]
