"""Program continuation: the resume note appended as a checkpoint, the bounded resume that derives the next
ready work from the live states of the program's members, and the discovery of a plan group in its program's
order."""

from __future__ import annotations

from kaizen_components.language_text import command, flag, word

from typing import Any, NoReturn

from kaizen_components.db import new_id, now, read_retry, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import utc_text_hash
from kaizen_components.planning_support import creator_provenance, reject_unknown, required_id
from kaizen_components.plan_task_support import _members, _plan_row
from kaizen_components.program_support import (
    _CHECKPOINT_COLUMNS,
    _checkpoint_hash,
    _group_program,
    _manifest,
    _member_manifest_hash,
    _program_row,
)

RESUME_CONTEXT_MAX_BYTES = 8192


def _deny(code: str, **fields: Any) -> NoReturn:
    raise KaizenDenied(code, fields, exit_code=2)


def _nullable_id(payload: dict[str, Any], field: str) -> str | None:
    value = payload.get(field)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        _deny("DENIED_FIELD_TYPE", field=field, expected=word('runtime.adapt.answer.nonblank_string_null'),
              required_action=word('runtime.adapt.planning.checkpoint_nullable_id', field=f'{field}'))
    return value.strip()


def _resume_context(payload: dict[str, Any]) -> str:
    if "resume_context" not in payload or not isinstance(payload["resume_context"], str):
        _deny("DENIED_FIELD_TYPE", field="resume_context", expected="string",
              required_action=word('runtime.adapt.planning.checkpoint_context_type'))
    context = payload["resume_context"].strip()
    observed = len(context.encode("utf-8"))
    if observed > RESUME_CONTEXT_MAX_BYTES:
        _deny(
            "DENIED_RESUME_CONTEXT_LIMIT",
            observed_bytes=observed,
            limit_bytes=RESUME_CONTEXT_MAX_BYTES,
            required_action=word('runtime.adapt.planning.checkpoint_context_limit'),
        )
    return context


def _checkpoints(conn: Any, program_id: str) -> list[dict[str, Any]]:
    """The program's checkpoints in order, each verified against its number, its chain and its digest."""

    rows = conn.execute(
        f"SELECT {','.join(_CHECKPOINT_COLUMNS)} FROM program_checkpoint "
        "WHERE program_id=? ORDER BY checkpoint_number,id",
        (program_id,),
    ).fetchall()
    checkpoints: list[dict[str, Any]] = []
    previous_hash = None
    for number, row in enumerate(rows, start=1):
        checkpoint: dict[str, Any] = dict(zip(_CHECKPOINT_COLUMNS, row, strict=True))
        if (
            int(checkpoint["checkpoint_number"]) != number
            or checkpoint["previous_hash"] != previous_hash
            or checkpoint["content_hash"] != _checkpoint_hash(checkpoint)
        ):
            raise KaizenDenied(
                "DENIED_PLANNING_RECORD_CORRUPT",
                {"record_type": "program_checkpoint", "record_id": checkpoint["id"]},
                exit_code=1,
            )
        previous_hash = checkpoint["content_hash"]
        checkpoints.append(checkpoint)
    return checkpoints


def append_program_checkpoint(program_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Append the program's next resume note beneath its newest one."""

    reject_unknown(payload, {"expected_checkpoint_id", "resume_context"})
    if "expected_checkpoint_id" not in payload:
        _deny(
            "DENIED_REQUIRED_FIELDS",
            fields=["expected_checkpoint_id"],
            required_action=word('runtime.adapt.planning.checkpoint_expected', command_adapt_program_resume=command('adapt', 'program', 'resume')),
        )
    expected_checkpoint_id = _nullable_id(payload, "expected_checkpoint_id")
    context = _resume_context(payload)
    checkpoint_id, created_at = new_id("pick"), now()

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        program = _program_row(conn, program_id)
        if program["state"] not in ("ready", "progressing"):
            _deny("DENIED_PROGRAM_NOT_EXECUTABLE", id=program_id, state=program["state"],
                  required_action=word('runtime.adapt.planning.checkpoint_program_ready'))
        checkpoints = _checkpoints(conn, program_id)
        last = checkpoints[-1] if checkpoints else None
        observed_checkpoint_id = None if last is None else str(last["id"])
        if observed_checkpoint_id != expected_checkpoint_id:
            _deny(
                "DENIED_STALE_CHECKPOINT_HEAD",
                id=program_id,
                expected_checkpoint_id=expected_checkpoint_id,
                observed_checkpoint_id=observed_checkpoint_id,
                required_action=word('runtime.adapt.planning.checkpoint_stale', command_adapt_program_resume=command('adapt', 'program', 'resume')),
            )
        checkpoint = {
            "id": checkpoint_id, "program_id": program_id, "checkpoint_number": len(checkpoints) + 1,
            "created_at": created_at, "resume_context": context,
            "previous_hash": None if last is None else last["content_hash"],
            **creator_provenance().as_dict(),
        }
        checkpoint["content_hash"] = _checkpoint_hash(checkpoint)
        conn.execute(
            f"INSERT INTO program_checkpoint ({','.join(_CHECKPOINT_COLUMNS)}) "
            f"VALUES ({','.join('?' * len(_CHECKPOINT_COLUMNS))})",
            tuple(checkpoint[column] for column in _CHECKPOINT_COLUMNS),
        )
        return {"status": "OK", "id": program_id, "checkpoint_id": checkpoint_id,
                "checkpoint_number": checkpoint["checkpoint_number"], "content_hash": checkpoint["content_hash"]}

    return write_tx(operation)


def _next_ready(conn: Any, members: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The first ready or progressing member in execution order and its first ready task in manifest order, from
    the live plan and task rows: a manifest names which records the program runs, and their state lives on them."""

    for member in members:
        plan = _plan_row(conn, member["plan_id"])
        if plan["state"] not in ("ready", "progressing"):
            continue
        current: dict[str, Any] = {
            "member_order": member["execution_order"],
            "member": {"id": plan["id"], "plan_type": plan["plan_type"], "title": plan["title"],
                       "state": plan["state"], "current_revision_id": plan["current_revision_id"],
                       "content_hash": plan["content_hash"]},
        }
        states = dict(conn.execute("SELECT id, state FROM tasks WHERE plan_id=?", (plan["id"],)).fetchall())
        for task in _members(conn, plan["current_revision_id"]):
            if states.get(task["task_id"]) != "ready":
                continue
            row = conn.execute("SELECT title FROM tasks WHERE id=?", (task["task_id"],)).fetchone()
            current["task_number"] = task["task_number"]
            current["task"] = {"id": task["task_id"], "title": row[0], "state": "ready",
                               "current_revision_id": task["task_revision_id"],
                               "content_hash": task["task_revision_hash"]}
            break
        return current
    return None


def resume_program(program_id: str) -> dict[str, Any]:
    """The program's state, its newest resume note and the next ready member and task derived from live states."""

    def reader(conn: Any) -> dict[str, Any]:
        program = _program_row(conn, program_id)
        members = _manifest(conn, program["current_revision_id"])
        stored = conn.execute("SELECT member_manifest_hash FROM program_revision WHERE id=?",
                              (program["current_revision_id"],)).fetchone()
        if stored is None or _member_manifest_hash(members) != stored[0]:
            raise KaizenDenied(
                "DENIED_PLANNING_RECORD_CORRUPT",
                {"record_type": "program_revision", "record_id": program["current_revision_id"]},
                exit_code=1,
            )
        checkpoints = _checkpoints(conn, program_id)
        result: dict[str, Any] = {
            "status": "OK",
            "program": {key: program[key] for key in
                        ("id", "current_revision_id", "content_hash", "state", "plan_group_id", "title")},
            "member_count": len(members),
            "checkpoint_count": len(checkpoints),
        }
        if checkpoints:
            last = checkpoints[-1]
            result["checkpoint"] = {key: last[key] for key in ("id", "checkpoint_number", "created_at")}
            result["resume_context"] = last["resume_context"]
        if program["state"] in ("completed", "abandoned"):
            result["resume_state"] = program["state"]
        elif program["state"] == "implemented":
            result["resume_state"] = "awaiting-complete"
        else:
            current = _next_ready(conn, members)
            if current is None:
                result["resume_state"] = "awaiting-task"
            else:
                result["current"] = current
                result["resume_state"] = "task" if "task" in current else "plan"
        return result

    return read_retry(reader)


def discover_plan_group(payload: dict[str, Any]) -> dict[str, Any]:
    """The plan and research records of a group, in its program's order when the group has a program."""

    reject_unknown(payload, {"plan_group_id"})
    plan_group_id = required_id(payload, "plan_group_id")

    def reader(conn: Any) -> dict[str, Any]:
        rows = conn.execute(
            "SELECT id,plan_type,state,title,current_revision_id,content_hash FROM plans "
            "WHERE plan_group_id=? ORDER BY created_at,id",
            (plan_group_id,),
        ).fetchall()
        program = _group_program(conn, plan_group_id)
        if not rows and program is None:
            _deny("DENIED_PLAN_GROUP_NOT_FOUND", plan_group_id=plan_group_id,
                  required_action=word('runtime.adapt.planning.group_missing', command_scope_plan_search=command('scope', 'plan', 'search')))
        abandoned = [row[0] for row in rows if row[2] == "abandoned"]
        if abandoned:
            _deny(
                "DENIED_PLAN_GROUP_ABANDONED_MEMBER",
                plan_group_id=plan_group_id,
                plan_ids=abandoned,
                required_action=word('runtime.adapt.planning.group_abandoned', command_scope_plan_revise=command('scope', 'plan', 'revise'), command_scope_program_revise=command('scope', 'program', 'revise')),
            )
        # Without a program the group's records run in creation order. With one, its current manifest orders
        # them, and every record of the group is one of its members.
        ordered = rows
        if program is not None:
            manifest = _manifest(conn, program["current_revision_id"])
            by_id = {row[0]: row for row in rows}
            listed = {item["plan_id"] for item in manifest}
            not_in_program = [row[0] for row in rows if row[0] not in listed]
            not_in_group = [item["plan_id"] for item in manifest if item["plan_id"] not in by_id]
            if not_in_program or not_in_group:
                _deny(
                    "DENIED_PLAN_NOT_IN_PROGRAM",
                    plan_group_id=plan_group_id,
                    program_id=program["id"],
                    not_in_program=not_in_program,
                    not_in_group=not_in_group,
                    required_action=word('runtime.adapt.planning.group_members', id=f"{program['id']}", command_scope_program_revise=command('scope', 'program', 'revise'), flag_id=flag('--id')),
                )
            ordered = [by_id[item["plan_id"]] for item in manifest]
        members = [
            {"execution_order": order, "plan_id": row[0], "plan_revision_id": row[4],
             "plan_revision_content_hash": row[5], "plan_type": row[1], "state": row[2], "title": row[3]}
            for order, row in enumerate(ordered, start=1)
        ]
        result: dict[str, Any] = {"status": "OK", "plan_group_id": plan_group_id, "members": members,
                                  "member_count": len(members)}
        if program is not None:
            result["program"] = {"program_id": program["id"], "program_revision_id": program["current_revision_id"],
                                 "program_revision_content_hash": program["content_hash"],
                                 "title": program["title"]}
        result["discovery_hash"] = utc_text_hash(
            {"plan_group_id": plan_group_id, "program": result.get("program"), "members": members},
        )
        return result

    return read_retry(reader)


__all__ = ["RESUME_CONTEXT_MAX_BYTES", "append_program_checkpoint", "discover_plan_group", "resume_program"]
