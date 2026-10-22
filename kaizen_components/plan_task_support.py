"""Shared validation, hashing, and query helpers for plan-owned task aggregates."""

from __future__ import annotations

from kaizen_components.language_text import command, word

from typing import Any

from .configuration_settings import integer
from .denials import KaizenDenied
from .hashing import utc_text_hash
from .hashing import validate_character_limit, validate_summary, validate_text_fields
from .planning_support import optional_text, required_text


# Execution roles are recorded as a per-member field. "either" is the
# explicit way to say a plan is open to both, distinct from NULL, which means nobody has decided.
_EXECUTORS = frozenset({"owner", "model", "either"})
# The content a revision holds. The record's state lives on its head row and enters no digest.
_PLAN_FIELDS = (
    "plan_type", "plan_group_id", "title", "summary", "body",
    "executor", "design_spec_json", "doctrine_ids",
)
_TASK_FIELDS = ("title", "summary", "body", "action", "target", "destination")
# The task fields that hold text a caller writes, each held to its character limit.
_TASK_TEXT = ("title", "summary", "body", "target", "destination")
# The one verb a task performs on its target. A task created before the action columns existed holds none.
_TASK_ACTIONS = ("create", "edit", "move", "read", "query", "run", "delete")
# No payload names the type: `scope plan create` and `scope research create` each author their own, and a
# revision keeps the record's. The specification binding and the doctrine ids are admitted by their own authoring code.
_PLAN_PAYLOAD_FIELDS = tuple(
    field for field in _PLAN_FIELDS[1:] if field not in ("design_spec_json", "doctrine_ids"))


def _plan_definition(payload: dict[str, Any], current: dict[str, Any] | None = None, *,
                     plan_type: str | None = None) -> dict[str, Any]:
    """The content of the next revision: the payload over the current record. A revision keeps the record's type;
    a creation takes the creating leaf's."""

    base = current or {}
    kind = base["plan_type"] if current is not None else plan_type
    group = payload.get("plan_group_id", base.get("plan_group_id"))
    if group is not None and (not isinstance(group, str) or not group.strip()):
        raise KaizenDenied("DENIED_FIELD_VALUE", {"field": "plan_group_id", "expected": word('runtime.core.answer.nonblank_string_null'),
                           "required_action": word('runtime.scope.plan.group_type')}, exit_code=2)
    group = group.strip() if isinstance(group, str) else None
    title = required_text(payload, "title") if "title" in payload else str(base.get("title", ""))
    summary = required_text(payload, "summary") if "summary" in payload else str(base.get("summary", ""))
    body = optional_text(payload, "body", str(base.get("body", "")))
    if not title or not summary:
        missing = [name for name, value in (("title", title), ("summary", summary)) if not value]
        raise KaizenDenied("DENIED_REQUIRED_FIELDS",
                           {"fields": missing, "required_action": word('runtime.scope.plan.required_fields', fields=word('runtime.savmi.list.and').join(missing))},
                           exit_code=2)
    validate_character_limit("plan.title", title, limit=integer("record_text.plan_title_character_limit"))
    validate_summary(summary, where="plan")
    validate_character_limit("plan.body", body, limit=integer("record_text.plan_body_character_limit"))
    result = {
        "plan_type": kind, "plan_group_id": group,
        "title": title, "summary": summary, "body": body,
    }
    # Who may execute this plan. NULL means unassigned, which every plan is until stated, so the
    # field never silently implies an authority nobody granted.
    executor = payload.get("executor", base.get("executor"))
    if isinstance(executor, str):
        executor = executor.strip() or None
    if executor is not None and executor not in _EXECUTORS:
        raise KaizenDenied(
            "DENIED_FIELD_VALUE",
            {"field": "executor", "allowed": sorted(_EXECUTORS), "executor": executor,
             "required_action": word('runtime.scope.plan.executor')},
            exit_code=2,
        )
    result["executor"] = executor
    result["design_spec_json"] = base.get("design_spec_json")
    result["doctrine_ids"] = base.get("doctrine_ids")
    return result


def _task_definition(
    payload: dict[str, Any], current: dict[str, Any] | None = None, *, where: str | None = None
) -> dict[str, Any]:
    base = current or {}
    title = required_text(payload, "title") if "title" in payload else str(base.get("title", ""))
    summary = required_text(payload, "summary") if "summary" in payload else str(base.get("summary", ""))
    body = optional_text(payload, "body", str(base.get("body", "")))
    if not title or not summary:
        missing = [f"{where}.{name}" if where else name
                   for name, value in (("title", title), ("summary", summary)) if not value]
        raise KaizenDenied("DENIED_REQUIRED_FIELDS",
                           {"fields": missing, "required_action": word('runtime.scope.plan.required_fields', fields=word('runtime.savmi.list.and').join(missing))},
                           exit_code=2)
    validate_task_text({"title": title, "summary": summary, "body": body}, where=where)
    action = _task_action(payload, base, where)
    validate_task_text(action, where=where)
    return {"title": title, "summary": summary, "body": body, **action}


def validate_task_text(fields: dict[str, Any], *, where: str | None = None) -> None:
    """Refuse a task's title, summary, body, target or destination past its limit: the summary's shared bound and
    record_text.task_<field>_character_limit for the rest. Only the text fields present are checked, so a draft line
    and a revision's named fields meet the limits a stored task meets."""

    validate_text_fields({name: fields[name] for name in _TASK_TEXT if isinstance(fields.get(name), str)},
                         summary_required=False, where=where, record_type="task")


def _stored_target(value: Any, field: str, where: str | None) -> str:
    """A path field in the form stored_path writes, taken from the CLI's current directory as every --input_json
    path is. Its length is checked first, because a path too long for the file system fails inside Path.resolve with
    no denial."""

    from pathlib import Path

    from .paths import stored_path

    if not isinstance(value, str) or not value.strip():
        missing = f"{where}.{field}" if where else field
        raise KaizenDenied("DENIED_REQUIRED_FIELDS",
                           {"fields": [missing], "required_action": word('runtime.scope.plan.required_fields', fields=missing)},
                           exit_code=2)
    validate_task_text({field: value.strip()}, where=where)
    return stored_path(Path(value.strip()))


def _task_action(payload: dict[str, Any], base: dict[str, Any], where: str | None) -> dict[str, Any]:
    """The action, target, and destination of the next revision. A payload naming none of the three keeps the current
    record's values, NULL on creation; a value read back from the current record is kept as stored."""

    named = [key for key in ("action", "target", "destination") if key in payload]
    action = payload.get("action", base.get("action"))
    if not named:
        return {"action": action, "target": base.get("target"), "destination": base.get("destination")}
    if action is not None and action not in _TASK_ACTIONS:
        raise KaizenDenied(
            "DENIED_FIELD_VALUE",
            {"field": f"{where}.action" if where else "action", "value": action, "allowed": list(_TASK_ACTIONS),
             "required_action": word('runtime.scope.task.action_value')},
            exit_code=2,
        )
    if action is None:
        if "target" in payload or "destination" in payload:
            missing = f"{where}.action" if where else "action"
            raise KaizenDenied("DENIED_REQUIRED_FIELDS",
                               {"fields": [missing], "required_action": word('runtime.scope.plan.required_fields', fields=missing)},
                               exit_code=2)
        return {"action": None, "target": None, "destination": None}
    if "target" in payload:
        raw = payload["target"]
        # A query's target is free text: a search, a database query, or a CLI query.
        if action == "query" and isinstance(raw, str) and raw.strip():
            target = raw.strip()
        else:
            target = _stored_target(raw, "target", where)
    else:
        target = base.get("target")
        if target is None:
            target = _stored_target(None, "target", where)
    if action == "move":
        if "destination" in payload:
            destination = _stored_target(payload["destination"], "destination", where)
        else:
            destination = base.get("destination")
            if destination is None:
                destination = _stored_target(None, "destination", where)
    else:
        if payload.get("destination") is not None:
            raise KaizenDenied(
                "DENIED_FIELD_VALUE",
                {"field": f"{where}.destination" if where else "destination", "action": action,
                 "required_action": word('runtime.scope.task.destination_move_only')},
                exit_code=2,
            )
        destination = None
    return {"action": action, "target": target, "destination": destination}


def _task_hash(task_id: str, revision_id: str, plan_id: str, revision_number: int, created_at: str,
               fields: dict[str, Any], previous_hash: str | None, provenance: dict[str, Any]) -> str:
    """Digest of one task revision from its own row: the plan it belongs to, its position and its state are facts
    the tasks row holds, so none of them is task content."""

    content = {key: fields[key] for key in ("title", "summary", "body")}
    # The action fields join the digest only when the task has an action, so a revision written before the columns
    # existed, or by a caller that holds only title, summary, and body, keeps verifying.
    if fields.get("action") is not None:
        content.update({key: fields.get(key) for key in ("action", "target", "destination")})
    return utc_text_hash({
        "kind": "task_revision", "task_id": task_id, "revision_id": revision_id, "plan_id": plan_id,
        "revision_number": revision_number, "created_at": created_at,
        **content,
        "previous_hash": previous_hash, **provenance,
    })


def _plan_hash(plan_id: str, revision_id: str, revision_number: int, created_at: str,
               fields: dict[str, Any], previous_hash: str | None,
               provenance: dict[str, Any], *, owner_explicit: bool = False) -> str:
    """Digest of one plan revision from its own fields: the plan's tasks live in the tasks table, each under its own
    digest, so no task joins this one."""
    payload = {
        "kind": "plan_revision", "plan_id": plan_id, "revision_id": revision_id,
        "revision_number": revision_number, "created_at": created_at, **fields,
        "previous_hash": previous_hash, **provenance,
    }
    # A field that holds nothing joins no digest, so a revision written before the field existed keeps verifying.
    for name in ("design_spec_json", "doctrine_ids"):
        if payload.get(name) is None:
            payload.pop(name, None)
    if owner_explicit:
        # Joins the hash only when set, so a revision without the stamp keeps verifying. 0 is the default.
        payload["owner_explicit"] = 1
    return utc_text_hash(payload)


def _insert_plan_revision(conn: Any, *, plan_id: str, revision_id: str, revision_number: int,
                          created_at: str, fields: dict[str, Any], previous_hash: str | None,
                          provenance: dict[str, Any]) -> str:
    """Write one plan revision from the plan's own fields and return its digest."""
    content_hash = _plan_hash(plan_id, revision_id, revision_number, created_at, fields, previous_hash, provenance)
    conn.execute(
        "INSERT INTO plan_revision "
        "(id,plan_id,created_at,revision_number,plan_type,plan_group_id,"
        "title,summary,body,"
        "executor,design_spec_json,doctrine_ids,content_hash,previous_hash,model_execution_id,machine_id_hash,"
        "creator_kind) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            revision_id, plan_id, created_at, revision_number, fields["plan_type"], fields["plan_group_id"],
            fields["title"], fields["summary"], fields["body"],
            fields["executor"],
            fields.get("design_spec_json"), fields.get("doctrine_ids"),
            content_hash, previous_hash, provenance["model_execution_id"], provenance["machine_id_hash"],
            provenance["creator_kind"],
        ),
    )
    return content_hash


def _plan_row(conn: Any, plan_id: str, plan_type: str | None = None) -> dict[str, Any]:
    """The head row of a plan or research record. With plan_type, the `plan` and `research` areas each admit only
    their own records; without it, a reader that serves both takes either."""

    row = conn.execute(
        "SELECT id,created_at,updated_at,plan_type,plan_group_id,state,title,summary,"
        "body,current_revision_id,content_hash,"
        "executor,abandon_reason,abandoned_by,design_spec_json,doctrine_ids,work_path FROM plans WHERE id=?",
        (plan_id,),
    ).fetchone()
    if row is None:
        raise KaizenDenied("DENIED_RECORD_NOT_FOUND", {"id": plan_id, "table": "plans",
                           "required_action": word('runtime.scope.plan.record_unknown', command_scope_plan_search=command('scope', 'plan', 'search'), command_scope_research_search=command('scope', 'research', 'search'))}, exit_code=1)
    names = (
        "id", "created_at", "updated_at", "plan_type", "plan_group_id", "state",
        "title", "summary", "body", "current_revision_id",
        "content_hash", "executor",
        "abandon_reason", "abandoned_by", "design_spec_json", "doctrine_ids", "work_path",
    )
    record: dict[str, Any] = dict(zip(names, row, strict=True))
    if plan_type is not None and record["plan_type"] != plan_type:
        raise KaizenDenied(
            "DENIED_RECORD_TYPE",
            {"id": plan_id, "plan_type": record["plan_type"], "expected": plan_type,
             "required_action": word('runtime.scope.plan.record_type', plan_type=record['plan_type'], plan_type_2=record['plan_type'])},
            exit_code=2,
        )
    return record


def _members(conn: Any, plan_revision_id: str) -> list[dict[str, Any]]:
    """The task set of the plan a revision belongs to, in task order, each task at its current revision with its
    permanent number.

    The tasks table holds which tasks a plan has and in what order; a task's revision moves without a plan revision,
    so the revision and hash come from the task row. A place never leaves this reader: places run 1 to N or the list
    is refused, so a member's place is its index plus one."""
    rows = conn.execute(
        "SELECT t.task_order,t.task_number,t.id,t.current_revision_id,t.content_hash "
        "FROM plan_revision pr JOIN tasks t ON t.plan_id = pr.plan_id "
        "WHERE pr.id=? ORDER BY t.task_order",
        (plan_revision_id,),
    ).fetchall()
    if [row[0] for row in rows] != list(range(1, len(rows) + 1)):
        raise KaizenDenied("DENIED_STORED_ORDER_INVALID", {"plan_revision_id": plan_revision_id}, exit_code=1)
    return [
        {"task_number": row[1], "task_id": row[2], "task_revision_id": row[3], "task_revision_hash": row[4]}
        for row in rows
    ]


def _task_row(conn: Any, task_id: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT id,plan_id,created_at,updated_at,task_number,title,summary,body,state,current_revision_id,"
        "content_hash,abandon_reason,abandoned_by,action,target,destination,file2edit_sha256,file2edit_timestamp,"
        "file2move_sha256,file2move_timestamp FROM tasks WHERE id=?", (task_id,),
    ).fetchone()
    if row is None:
        raise KaizenDenied("DENIED_RECORD_NOT_FOUND", {"id": task_id, "table": "tasks"}, exit_code=1)
    return dict(zip(
        ("id", "plan_id", "created_at", "updated_at", "task_number", "title", "summary", "body",
         "state", "current_revision_id", "content_hash", "abandon_reason", "abandoned_by", "action", "target",
         "destination", "file2edit_sha256", "file2edit_timestamp", "file2move_sha256", "file2move_timestamp"),
        row, strict=True,
    ))


def _take_task_numbers(conn: Any, plan_id: str, count: int) -> int:
    """The first of count new task numbers from the plan's next_task_number, which the same write raises past them, so
    no number is given twice, a deleted task's included."""

    first = int(conn.execute("SELECT next_task_number FROM plans WHERE id=?", (plan_id,)).fetchone()[0])
    conn.execute("UPDATE plans SET next_task_number=? WHERE id=?", (first + count, plan_id))
    return first


def _raise_order_version(conn: Any, plan_id: str) -> None:
    """Mark a change of the plan's task places, so a task listing read in pages refuses a cursor from before it."""

    conn.execute("UPDATE plans SET order_version=order_version+1 WHERE id=?", (plan_id,))


__all__ = [
    "_PLAN_FIELDS", "_PLAN_PAYLOAD_FIELDS", "_TASK_FIELDS",
    "_insert_plan_revision",
    "_members", "_plan_definition", "_plan_hash", "_plan_row", "_raise_order_version",
    "_take_task_numbers", "_task_definition", "_task_hash", "_task_row", "validate_task_text",
]
