"""Scope program authoring."""
from __future__ import annotations

from kaizen_components.language_text import command, word

from typing import Any
from kaizen_components.db import new_id, now, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.planning_support import creator_provenance, reject_unknown, required_id
from kaizen_components.program_support import _PROGRAM_FIELDS, _insert_program_revision, _manifest, _member_inputs, _program_definition, _program_row, _validated_members
from kaizen_components.program_records import _advance_head
from kaizen_components.program_records import _reject_group_collision
from kaizen_components.program_records import _revision_number

_LIST_EVERY_MEMBER = ('runtime.scope.planning.program_order_all')


def create_program(payload: dict[str, Any]) -> dict[str, Any]:
    reject_unknown(payload, (*_PROGRAM_FIELDS, "members"))
    fields = _program_definition(payload)
    member_inputs = _member_inputs(payload)
    program_id, revision_id, created_at = new_id("prg"), new_id("prgr"), now()
    provenance = creator_provenance().as_dict()

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        _reject_group_collision(conn, fields["plan_group_id"], program_id)
        members = _validated_members(conn, fields["plan_group_id"], member_inputs)
        content_hash = _insert_program_revision(
            conn, program_id=program_id, revision_id=revision_id, revision_number=1, created_at=created_at,
            fields=fields, members=members, previous_hash=None, provenance=provenance,
        )
        conn.execute(
            "INSERT INTO programs (id,created_at,updated_at,plan_group_id,state,title,summary,body,"
            "current_revision_id,content_hash,model_execution_id,machine_id_hash,creator_kind) "
            "VALUES (?,?,?,?,'ready',?,?,?,?,?,?,?,?)",
            (program_id, created_at, created_at, fields["plan_group_id"], fields["title"], fields["summary"],
             fields["body"], revision_id, content_hash, provenance["model_execution_id"],
             provenance["machine_id_hash"], provenance["creator_kind"]),
        )
        return {"status": "OK", "id": program_id, "revision_id": revision_id, "content_hash": content_hash,
                "state": "ready", "member_count": len(members)}

    return write_tx(operation)


def revise_program(program_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    allowed = {"title", "summary", "body", "members", "expected_revision_id"}
    reject_unknown(payload, allowed)
    expected = required_id(payload, "expected_revision_id")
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
        return _revise_program(conn, current, payload, revision_id, created_at, provenance)

    return write_tx(operation)


def _revise_program(conn: Any, current: dict[str, Any], payload: dict[str, Any], revision_id: str,
                    created_at: str, provenance: dict[str, Any]) -> dict[str, Any]:
    """Write the program's next revision. A revision returns the program to progressing when a member has left ready
    and to ready otherwise; an abandoned program's revision returns with it every record its abandonment stamped,
    each returned member taking the state its tasks give."""

    from kaizen_components.plan_state import write_plan_state_conn
    from kaizen_components.program_state import write_program_state_conn
    from kaizen_components.plan_cascade_records import return_stamped_conn

    program_id = current["id"]
    fields = _program_definition(payload, current)
    if "members" in payload:
        inputs = _member_inputs(payload)
    else:
        inputs = [{key: member[key] for key in ("plan_id", "plan_revision_id")}
                  for member in _manifest(conn, current["current_revision_id"])]
    members = _validated_members(conn, fields["plan_group_id"], inputs)
    number = _revision_number(conn, program_id)
    content_hash = _insert_program_revision(
        conn, program_id=program_id, revision_id=revision_id, revision_number=number, created_at=created_at,
        fields=fields, members=members, previous_hash=current["content_hash"], provenance=provenance,
    )
    goal_ids = _advance_head(conn, current, revision_id, content_hash, created_at, provenance, fields)
    result = {"status": "OK", "id": program_id, "revision_id": revision_id, "revision_number": number,
              "content_hash": content_hash, "member_count": len(members)}
    if current["state"] == "abandoned":
        task_ids, member_ids = return_stamped_conn(conn, program_id, created_at, provenance)
        # return_stamped_conn writes each member ready whatever its tasks hold, so each takes its derived state.
        for plan_id in member_ids:
            write_plan_state_conn(conn, plan_id, created_at, provenance)
        result["returned_member_ids"] = member_ids
        result["returned_task_ids"] = task_ids
    result["state"] = write_program_state_conn(conn, program_id, created_at, provenance, revised=True)
    if goal_ids:
        result["returned_goal_ids"] = goal_ids
    return result


def _plan_ids(payload: dict[str, Any]) -> list[str]:
    raw = payload.get("plan_ids")
    if not isinstance(raw, list) or not raw or not all(isinstance(item, str) and item.strip() for item in raw):
        raise KaizenDenied(
            "DENIED_FIELD_VALUE",
            {"field": "plan_ids", "expected": word('runtime.scope.answer.array_plan_ids'), "required_action": word(_LIST_EVERY_MEMBER, command_scope_program_return=command('scope', 'program', 'return'))},
            exit_code=2,
        )
    return [item.strip() for item in raw]


def reorder_members(program_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Write one program revision whose members run in the submitted order, each keeping its pinned revision.

    The submission names every member plan of the program once, and each takes its list position as
    execution_order; `scope program revise` changes the set. An order equal to the current one writes no
    revision.
    """

    reject_unknown(payload, ("expected_revision_id", "plan_ids"))
    expected = required_id(payload, "expected_revision_id")
    plan_ids = _plan_ids(payload)
    created_at, provenance = now(), creator_provenance().as_dict()

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        program = _program_row(conn, program_id)
        if program["current_revision_id"] != expected:
            raise KaizenDenied(
                "DENIED_STALE_REVISION",
                {"expected_revision_id": expected, "current_revision_id": program["current_revision_id"],
                 "current_hash": program["content_hash"],
                 "required_action": word('runtime.savmi.planning.program_stale', command_scope_program_return=command('scope', 'program', 'return'))},
                exit_code=2,
            )
        if program["state"] == "abandoned":
            raise KaizenDenied(
                "DENIED_RECORD_ABANDONED",
                {"id": program_id, "abandon_reason": program["abandon_reason"],
                 "abandoned_by": program["abandoned_by"],
                 "required_action": word('runtime.scope.planning.program_reorder_abandoned')},
                exit_code=2,
            )
        members = _manifest(conn, expected)
        current = [member["plan_id"] for member in members]
        if sorted(plan_ids) != sorted(current):
            raise KaizenDenied(
                "DENIED_MEMBER_ORDER_MISMATCH",
                {
                    "missing": [item for item in current if item not in plan_ids],
                    "unknown": sorted(set(plan_ids) - set(current)),
                    "repeated": sorted({item for item in plan_ids if plan_ids.count(item) > 1}),
                    "required_action": word(_LIST_EVERY_MEMBER, command_scope_program_return=command('scope', 'program', 'return')),
                },
                exit_code=2,
            )
        if plan_ids == current:
            return {"status": "OK", "id": program_id, "revision_id": expected,
                    "content_hash": program["content_hash"], "unchanged": True}
        by_id = {member["plan_id"]: member for member in members}
        next_members = [{**by_id[item], "execution_order": order} for order, item in enumerate(plan_ids, start=1)]
        revision_id = new_id("prgr")
        content_hash = _insert_program_revision(
            conn, program_id=program_id, revision_id=revision_id, revision_number=_revision_number(conn, program_id),
            created_at=created_at, fields={field: program[field] for field in _PROGRAM_FIELDS},
            members=next_members, previous_hash=program["content_hash"], provenance=provenance,
        )
        _advance_head(conn, program, revision_id, content_hash, created_at, provenance)
        from kaizen_components.program_state import write_program_state_conn

        state = write_program_state_conn(conn, program_id, created_at, provenance, revised=True)
        return {
            "status": "OK", "id": program_id, "revision_id": revision_id, "content_hash": content_hash,
            "state": state,
            "members": [{"execution_order": member["execution_order"], "plan_id": member["plan_id"],
                         "plan_revision_id": member["plan_revision_id"]} for member in next_members],
            "moved_member_count": sum(
                1 for member in next_members
                if member["execution_order"] != by_id[member["plan_id"]]["execution_order"]
            ),
        }

    return write_tx(operation)

__all__ = ['create_program', 'reorder_members', 'revise_program']

