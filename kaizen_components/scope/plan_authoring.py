"""Scope plan authoring."""
from __future__ import annotations

from kaizen_components.language_text import word

from typing import Any
from kaizen_components.db import new_id, now, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.planning_support import creator_provenance, reject_unknown, required_id
from kaizen_components.plan_doctrine_ids import requested_ids, stored_pairs
from kaizen_components.plan_task_support import (
    _PLAN_FIELDS,
    _PLAN_PAYLOAD_FIELDS,
    _TASK_FIELDS,
    _insert_plan_revision,
    _plan_definition,
    _plan_hash,
    _plan_row,
    _task_definition,
    _task_hash,
)
from kaizen_components.program_records import admit_member_conn, return_above_conn
from kaizen_components.scope.task_target_walk import walk_targets


def file_baselines(spec: dict[str, Any], at: str) -> dict[str, Any]:
    """The hash and time of an edit task's target, or of a move task's source, read when that file exists now.
    Every other task, and a target not yet on disk, holds none."""

    from kaizen_components.hashing import file_sha256
    from kaizen_components.paths import resolve_user_path

    baselines: dict[str, str | None] = {"file2edit_sha256": None, "file2edit_timestamp": None,
                                        "file2move_sha256": None, "file2move_timestamp": None}
    prefix = {"edit": "file2edit", "move": "file2move"}.get(spec.get("action", ""))
    if prefix is None:
        return baselines
    path = resolve_user_path(spec["target"], require_file=False)
    if path.is_file():
        baselines[f"{prefix}_sha256"] = file_sha256(path)
        baselines[f"{prefix}_timestamp"] = at
    return baselines


def create_plan(payload: dict[str, Any], plan_type: str = "plan", *, permids: bool = False,
                request: Any = None) -> dict[str, Any]:
    """Author a plan, or with plan_type research a research record, with the tasks the payload lists, at least one.
    The payload names at least one published rule or definition as doctrine_ids, by display id, or by permanent id
    with permids. With request, the checked PLAN_INITIALIZE.json of an unbound allocation, the plan stores that
    allocation's work_path; the allocation is checked unbound again inside the write, so two creations cannot share
    a folder."""

    reject_unknown(payload, (*_PLAN_PAYLOAD_FIELDS, "doctrine_ids", "tasks", "skill_bindings", "design_spec_path"))
    from kaizen_components.skill_bindings import validate_bindings

    skill_bindings = validate_bindings(payload.get("skill_bindings"))
    fields = _plan_definition(payload, plan_type=plan_type)
    raw_tasks = payload.get("tasks", [])
    if not isinstance(raw_tasks, list) or not all(isinstance(item, dict) for item in raw_tasks):
        raise KaizenDenied("DENIED_TASKLIST_TYPE", {"required_action": word('runtime.scope.records.tasks_array')}, exit_code=2)
    if not raw_tasks:
        denial = {"minimum_tasks": 1, "required_action": word('runtime.scope.tasklist.empty')}
        if request is not None:
            denial["path"] = f"{request.work_path}/TASKLIST.json"
        raise KaizenDenied("DENIED_TASKLIST_EMPTY", denial, exit_code=2)
    work_path = request.work_path if request is not None else None
    task_specs = []
    for index, item in enumerate(raw_tasks):
        reject_unknown(item, _TASK_FIELDS)
        # Listed tasks run in list order, as tasks created one at a time run in creation order, and each list
        # position is both the task's first place and its permanent number.
        task_specs.append({"task_number": index + 1, **_task_definition(item, where=f"tasks[{index}]")})
    walk_targets(task_specs)
    doctrine_ids = requested_ids(payload, required=True)
    assert doctrine_ids is not None  # a creation names its doctrine ids or is refused
    plan_id, plan_revision_id, created_at = new_id("p"), new_id("pr"), now()
    for spec in task_specs:
        spec.update(file_baselines(spec, created_at))
    provenance = creator_provenance().as_dict()
    task_rows = []
    for spec in task_specs:
        task_id, task_revision_id = new_id("t"), new_id("tr")
        task_hash = _task_hash(task_id, task_revision_id, plan_id, 1, created_at, spec, None, provenance)
        task_rows.append((task_id, task_revision_id, spec, task_hash))

    def operation(conn: Any, _attempt: int, binding_json: str | None = None) -> dict[str, Any]:
        if request is not None:
            from kaizen_components.plan_request_files import resolve_request_file

            resolve_request_file(conn, str(request.path), request.path.name, bound_to=None, plan_type=plan_type)
        fields["design_spec_json"] = binding_json
        fields["doctrine_ids"] = stored_pairs(conn, doctrine_ids, permids=permids)
        plan_hash = _plan_hash(plan_id, plan_revision_id, 1, created_at, fields, None, provenance)
        conn.execute(
            "INSERT INTO plans "
            "(id,created_at,updated_at,plan_type,plan_group_id,state,title,summary,body,"
            "current_revision_id,content_hash,"
            "executor,design_spec_json,doctrine_ids,model_execution_id,machine_id_hash,creator_kind,work_path,"
            "next_task_number) "
            "VALUES (?,?,?,?,?,'ready',?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                plan_id, created_at, created_at, fields["plan_type"], fields["plan_group_id"],
                fields["title"], fields["summary"],
                fields["body"], plan_revision_id, plan_hash,
                fields["executor"], fields["design_spec_json"], fields["doctrine_ids"],
                provenance["model_execution_id"], provenance["machine_id_hash"], provenance["creator_kind"],
                work_path, len(task_rows) + 1,
            ),
        )
        stored_hash = _insert_plan_revision(
            conn, plan_id=plan_id, revision_id=plan_revision_id, revision_number=1,
            created_at=created_at, fields=fields, previous_hash=None, provenance=provenance,
        )
        if stored_hash != plan_hash:
            raise AssertionError("plan head and revision hash diverged")
        if request is not None:
            from kaizen_components.plan_request_files import record_consumed, sibling_file

            record_consumed(conn, plan_id, request, plan_revision_id)
            record_consumed(conn, plan_id, sibling_file(request, "TASKLIST.json"), plan_revision_id)
        for task_id, task_revision_id, spec, task_hash in task_rows:
            conn.execute(
                "INSERT INTO tasks "
                "(id,plan_id,created_at,updated_at,task_order,task_number,title,summary,body,action,target,"
                "destination,file2edit_sha256,file2edit_timestamp,file2move_sha256,file2move_timestamp,state,"
                "current_revision_id,content_hash,model_execution_id,machine_id_hash,creator_kind) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'ready',?,?,?,?,?)",
                (
                    task_id, plan_id, created_at, created_at, spec["task_number"], spec["task_number"],
                    spec["title"], spec["summary"],
                    spec["body"], spec["action"], spec["target"], spec["destination"],
                    spec["file2edit_sha256"], spec["file2edit_timestamp"], spec["file2move_sha256"],
                    spec["file2move_timestamp"], task_revision_id, task_hash, provenance["model_execution_id"],
                    provenance["machine_id_hash"], provenance["creator_kind"],
                ),
            )
            conn.execute(
                "INSERT INTO task_revision "
                "(id,task_id,plan_id,created_at,revision_number,title,summary,body,action,target,destination,"
                "content_hash,previous_hash,model_execution_id,machine_id_hash,creator_kind) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    task_revision_id, task_id, plan_id, created_at, 1,
                    spec["title"], spec["summary"], spec["body"], spec["action"], spec["target"], spec["destination"],
                    task_hash, None,
                    provenance["model_execution_id"], provenance["machine_id_hash"], provenance["creator_kind"],
                ),
            )
        admission = admit_member_conn(conn, fields["plan_group_id"], created_at, provenance)
        if skill_bindings:
            from kaizen_components.skill_bindings import store_bindings_conn

            store_bindings_conn(conn, "plan", plan_id, plan_revision_id, skill_bindings)
        result = {"status": "OK", "id": plan_id, "revision_id": plan_revision_id, "content_hash": plan_hash,
                  "state": "ready", "task_count": len(task_rows), "work_path": work_path}
        if admission is not None:
            result["program_admission"] = admission
        return result

    if "design_spec_path" in payload:
        from kaizen_components.design_specs import import_plan_spec

        return import_plan_spec(payload["design_spec_path"], operation, write_tx=write_tx)
    return write_tx(operation)


def revise_plan(plan_id: str, payload: dict[str, Any], plan_type: str | None = None, *,
                permids: bool = False, at_head: bool = False, request: Any = None) -> dict[str, Any]:
    """Revise a plan or research record; with plan_type, only a record of that type. A payload that names
    doctrine_ids replaces the stored list. With at_head the payload carries no expected_revision_id and the
    revision is written on the head read inside the write. With request, the checked PLAN_REVISION file, the
    ledger records it against the new revision in the same write."""

    allowed = {*_PLAN_PAYLOAD_FIELDS, "doctrine_ids", "skill_bindings", "expected_revision_id", "design_spec_path"}
    reject_unknown(payload, allowed)
    from kaizen_components.skill_bindings import validate_bindings

    skill_bindings = validate_bindings(payload.get("skill_bindings"))
    expected = None if at_head else required_id(payload, "expected_revision_id")
    doctrine_ids = requested_ids(payload, required=at_head)
    revision_id, created_at = new_id("pr"), now()
    provenance = creator_provenance().as_dict()

    def operation(conn: Any, _attempt: int, binding_json: str | None = None) -> dict[str, Any]:
        current = _plan_row(conn, plan_id, plan_type)
        if not at_head and current["current_revision_id"] != expected:
            raise KaizenDenied(
                "DENIED_STALE_REVISION",
                {"expected_revision_id": expected, "current_revision_id": current["current_revision_id"],
                 "current_hash": current["content_hash"]}, exit_code=2,
            )
        if "design_spec_path" in payload:
            current["design_spec_json"] = binding_json
        if doctrine_ids is not None:
            current["doctrine_ids"] = stored_pairs(conn, doctrine_ids, permids=permids)
        result = _revise_plan(conn, current, payload, skill_bindings, revision_id, created_at, provenance)
        if request is not None:
            from kaizen_components.plan_request_files import record_consumed

            record_consumed(conn, plan_id, request, revision_id)
        return result

    if "design_spec_path" in payload:
        from kaizen_components.design_specs import import_plan_spec

        return import_plan_spec(payload["design_spec_path"], operation, write_tx=write_tx)
    return write_tx(operation)


def _revise_plan(conn: Any, current: dict[str, Any], payload: dict[str, Any], skill_bindings: list[Any],
                 revision_id: str, created_at: str, provenance: dict[str, Any]) -> dict[str, Any]:
    """Write the plan's next revision when one of its own fields changes; a payload that changes none answers the
    current revision and writes nothing. A revision returns the plan to progressing when a task under it is completed
    or abandoned and to ready otherwise, and its program and every goal listing the plan or the program follow,
    each unless abandoned; an abandoned plan's revision first returns every task its abandonment stamped."""

    from kaizen_components.plan_state import write_plan_state_conn
    from kaizen_components.plan_cascade_records import return_stamped_conn

    plan_id, expected = current["id"], current["current_revision_id"]
    fields = _plan_definition(payload, current)
    stored = conn.execute(
        f"SELECT revision_number,{','.join(_PLAN_FIELDS)} FROM plan_revision WHERE id=?", (expected,)
    ).fetchone()
    if stored is not None and all(fields[field] == value for field, value in zip(_PLAN_FIELDS, stored[1:], strict=True)):
        return {"status": "OK", "id": plan_id, "revision_id": expected, "revision_number": int(stored[0]),
                "content_hash": current["content_hash"], "state": current["state"]}
    number = int(conn.execute(
        "SELECT COALESCE(MAX(revision_number),0)+1 FROM plan_revision WHERE plan_id=?", (plan_id,)
    ).fetchone()[0])
    content_hash = _insert_plan_revision(
        conn, plan_id=plan_id, revision_id=revision_id, revision_number=number, created_at=created_at,
        fields=fields, previous_hash=current["content_hash"], provenance=provenance,
    )
    returned_task_ids = (return_stamped_conn(conn, plan_id, created_at, provenance)[0]
                         if current["state"] == "abandoned" else None)
    conn.execute(
        "UPDATE plans SET updated_at=?,plan_group_id=?,abandon_reason=NULL,abandoned_by=NULL,"
        "title=?,summary=?,body=?,current_revision_id=?,content_hash=?,"
        "executor=?,design_spec_json=?,doctrine_ids=?,model_execution_id=?,machine_id_hash=?,creator_kind=? "
        "WHERE id=? AND current_revision_id=?",
        (
            created_at, fields["plan_group_id"], fields["title"], fields["summary"], fields["body"],
            revision_id, content_hash, fields["executor"], fields["design_spec_json"], fields["doctrine_ids"],
            provenance["model_execution_id"], provenance["machine_id_hash"],
            provenance["creator_kind"], plan_id, expected,
        ),
    )
    state = write_plan_state_conn(conn, plan_id, created_at, provenance, revised=True)
    result = {"status": "OK", "id": plan_id, "revision_id": revision_id, "revision_number": number,
              "content_hash": content_hash, "state": state}
    if returned_task_ids is not None:
        result["returned_task_ids"] = returned_task_ids
    result.update(return_above_conn(conn, plan_id, created_at, provenance))
    if skill_bindings:
        from kaizen_components.skill_bindings import store_bindings_conn

        store_bindings_conn(conn, "plan", plan_id, revision_id, skill_bindings)
    return result

__all__ = ['create_plan', 'file_baselines', 'revise_plan']

