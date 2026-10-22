"""Program records: a program is its own record with revisions, each revision holding the manifest of the plan
and research records of its plan group in execution order, and a state held on its head row."""
from __future__ import annotations

from kaizen_components.language_text import command, flag, word

from typing import Any
from kaizen_components.db import fetch_all, new_id, read_retry
from kaizen_components.denials import KaizenDenied
from kaizen_components.planning_support import decode_page_cursor, encode_page_cursor, page_limit
from kaizen_components.plan_task_support import _plan_row
from kaizen_components.planning_digests import PROVENANCE, program_chain
from kaizen_components.program_support import _MEMBER_KEYS, _PROGRAM_FIELDS, _group_program, _insert_program_revision, _manifest, _program_row, _validated_members

_REVISION_COLUMNS = ("id", "program_id", "created_at", "revision_number", *_PROGRAM_FIELDS, "member_manifest_hash",
                     "content_hash", "previous_hash", *PROVENANCE)


def _reject_group_collision(conn: Any, plan_group_id: str, program_id: str) -> None:
    """Refuse a second program in a plan group."""

    held = conn.execute("SELECT id FROM programs WHERE plan_group_id=? AND id<>?",
                        (plan_group_id, program_id)).fetchone()
    if held is not None:
        raise KaizenDenied(
            "DENIED_GROUP_PROGRAM_EXISTS",
            {"plan_group_id": plan_group_id, "program_id": held[0],
             "required_action": word('runtime.savmi.planning.group_program_exists', value=f'{held[0]}', command_scope_program_revise=command('scope', 'program', 'revise'), flag_id=flag('--id'))},
            exit_code=2,
        )


def _revision_number(conn: Any, program_id: str) -> int:
    return int(conn.execute(
        "SELECT COALESCE(MAX(revision_number),0)+1 FROM program_revision WHERE program_id=?", (program_id,)
    ).fetchone()[0])


def _advance_head(conn: Any, program: dict[str, Any], revision_id: str, content_hash: str, created_at: str,
                  provenance: dict[str, Any], fields: dict[str, Any] | None = None) -> list[str]:
    """Point the head row at a new revision, with the revision's text when it changed. The state stays for the
    caller to write; every goal listing the program returns unless the goal is abandoned.

    Returns the ids of the goals returned."""

    from kaizen_components.goal_records import return_listing_goals_conn

    text = fields or program
    conn.execute(
        "UPDATE programs SET updated_at=?,title=?,summary=?,"
        "body=?,current_revision_id=?,content_hash=?,model_execution_id=?,machine_id_hash=?,creator_kind=? "
        "WHERE id=? AND current_revision_id=?",
        (created_at, text["title"], text["summary"], text["body"], revision_id, content_hash,
         provenance["model_execution_id"], provenance["machine_id_hash"], provenance["creator_kind"],
         program["id"], program["current_revision_id"]),
    )
    return return_listing_goals_conn(conn, [program["id"]], created_at, provenance)


def admit_member_conn(conn: Any, plan_group_id: str | None, created_at: str,
                      provenance: dict[str, Any]) -> dict[str, Any] | None:
    """Admit the plan or research record just created into a group to the group's program.

    A group without a program gets one on its second record, its members in creation order; a group with one
    appends the record as the last member of a new program revision, which returns the program to progressing when
    a member has left ready and to ready otherwise. A record created alone or into a group of one is admitted to
    nothing."""

    if not plan_group_id:
        return None
    group_records = conn.execute(
        "SELECT id, current_revision_id FROM plans WHERE plan_group_id=? ORDER BY created_at, id",
        (plan_group_id,),
    ).fetchall()
    program = _group_program(conn, plan_group_id)
    if program is None:
        if len(group_records) < 2:
            return None
        program_id, revision_id = new_id("prg"), new_id("prgr")
        fields = {"plan_group_id": plan_group_id, "title": f"Program {plan_group_id}",
                  "summary": f"The plan and research records of group {plan_group_id}, in creation order.",
                  "body": ""}
        members = _validated_members(
            conn, plan_group_id, [{"plan_id": row[0], "plan_revision_id": row[1]} for row in group_records],
        )
        content_hash = _insert_program_revision(
            conn, program_id=program_id, revision_id=revision_id, revision_number=1, created_at=created_at,
            fields=fields, members=members, previous_hash=None, provenance=provenance,
        )
        conn.execute(
            "INSERT INTO programs (id,created_at,updated_at,plan_group_id,state,title,summary,body,"
            "current_revision_id,content_hash,model_execution_id,machine_id_hash,creator_kind) "
            "VALUES (?,?,?,?,'ready',?,?,?,?,?,?,?,?)",
            (program_id, created_at, created_at, plan_group_id, fields["title"], fields["summary"], fields["body"],
             revision_id, content_hash, provenance["model_execution_id"], provenance["machine_id_hash"],
             provenance["creator_kind"]),
        )
        return {"action": "created", "program_id": program_id, "program_revision_id": revision_id,
                "member_count": len(members)}
    if program["state"] == "abandoned":
        raise KaizenDenied(
            "DENIED_RECORD_ABANDONED",
            {"id": program["id"], "abandon_reason": program["abandon_reason"], "abandoned_by": program["abandoned_by"],
             "required_action": word('runtime.savmi.planning.group_program_abandoned')},
            exit_code=2,
        )
    current = _manifest(conn, program["current_revision_id"])
    listed = {member["plan_id"] for member in current}
    additions = [row for row in group_records if row[0] not in listed]
    if not additions:
        return {"action": "unchanged", "program_id": program["id"]}
    inputs = [{key: member[key] for key in ("plan_id", "plan_revision_id")} for member in current]
    inputs.extend({"plan_id": row[0], "plan_revision_id": row[1]} for row in additions)
    members = _validated_members(conn, plan_group_id, inputs)
    revision_id = new_id("prgr")
    content_hash = _insert_program_revision(
        conn, program_id=program["id"], revision_id=revision_id, revision_number=_revision_number(conn, program["id"]),
        created_at=created_at, fields={field: program[field] for field in _PROGRAM_FIELDS}, members=members,
        previous_hash=program["content_hash"], provenance=provenance,
    )
    _advance_head(conn, program, revision_id, content_hash, created_at, provenance)
    from kaizen_components.program_state import write_program_state_conn

    write_program_state_conn(conn, program["id"], created_at, provenance, revised=True)
    return {"action": "revised", "program_id": program["id"], "program_revision_id": revision_id,
            "member_count": len(members)}


def return_above_conn(conn: Any, plan_id: str, created_at: str, provenance: dict[str, Any]) -> dict[str, Any]:
    """A plan's revision, or work under it, writes its program's state as returned work gives it: an abandoned
    program stays abandoned, and any other takes the state its members give. Every goal listing the plan or its
    program returns unless the goal is abandoned.

    Returns returned_program_id when this write changed the program's state, and returned_goal_ids when a goal was
    returned."""

    from kaizen_components.program_state import write_program_state_conn
    from kaizen_components.goal_records import return_listing_goals_conn

    row = conn.execute(
        "SELECT p.id, p.state FROM programs p JOIN program_member m ON m.program_revision_id=p.current_revision_id "
        "WHERE m.plan_id=?",
        (plan_id,),
    ).fetchone()
    returned: dict[str, Any] = {}
    listed = [plan_id]
    if row is not None:
        listed.append(str(row[0]))
        if write_program_state_conn(conn, str(row[0]), created_at, provenance, returned=True) != row[1]:
            returned["returned_program_id"] = str(row[0])
    goal_ids = return_listing_goals_conn(conn, listed, created_at, provenance)
    if goal_ids:
        returned["returned_goal_ids"] = goal_ids
    return returned


def program_revisions_conn(conn: Any, program_id: str) -> list[dict[str, Any]]:
    """Every revision of a program in revision_number order with the stored values its digest covers: its members
    as stored, each with the stored digest of the plan revision it pins."""

    revisions: list[dict[str, Any]] = [dict(zip(_REVISION_COLUMNS, row, strict=True)) for row in conn.execute(
        f"SELECT {','.join(_REVISION_COLUMNS)} FROM program_revision WHERE program_id=? ORDER BY revision_number",
        (program_id,),
    ).fetchall()]
    for revision in revisions:
        revision["members"] = [dict(zip(_MEMBER_KEYS, row, strict=True)) for row in conn.execute(
            "SELECT m.execution_order,m.plan_id,m.plan_revision_id,r.content_hash FROM program_member m "
            "LEFT JOIN plan_revision r ON r.id=m.plan_revision_id "
            "WHERE m.program_revision_id=? ORDER BY m.execution_order",
            (revision["id"],),
        ).fetchall()]
    return revisions


def program_digests_verified_conn(conn: Any, program: dict[str, Any], revisions: list[dict[str, Any]]) -> bool:
    """Whether every stored digest, member manifest digest and link of the program's revisions recomputes, and the
    head holds its current revision's digest and text."""

    current = next((revision for revision in revisions if revision["id"] == program["current_revision_id"]), None)
    return (current is not None
            and all(revision[key] == link[key]
                    for revision, link in zip(revisions, program_chain(revisions), strict=True) for key in link)
            and program["content_hash"] == current["content_hash"]
            and all(program[key] == current[key] for key in _PROGRAM_FIELDS))


def inspect_program(program_id: str) -> dict[str, Any]:
    def reader(conn: Any) -> dict[str, Any]:
        current = _program_row(conn, program_id)
        current["members"] = []
        for member in _manifest(conn, current["current_revision_id"]):
            plan = _plan_row(conn, member["plan_id"])
            current["members"].append({**member, "plan_type": plan["plan_type"], "state": plan["state"],
                                       "title": plan["title"]})
        revisions = conn.execute(
            "SELECT id,revision_number,created_at,member_manifest_hash,content_hash,previous_hash "
            "FROM program_revision WHERE program_id=? ORDER BY revision_number",
            (program_id,),
        ).fetchall()
        history, prior = [], None
        for row in revisions:
            item: dict[str, Any] = dict(zip(
                ("id", "revision_number", "created_at", "member_manifest_hash", "content_hash", "previous_hash"),
                row, strict=True,
            ))
            item["members"] = [
                {"execution_order": order, "plan_id": plan_id, "plan_revision_id": plan_revision_id}
                for order, plan_id, plan_revision_id in conn.execute(
                    "SELECT execution_order,plan_id,plan_revision_id FROM program_member "
                    "WHERE program_revision_id=? ORDER BY execution_order", (item["id"],),
                ).fetchall()
            ]
            item["linked"] = item["previous_hash"] == prior
            prior = item["content_hash"]
            history.append(item)
        verified = program_digests_verified_conn(conn, current, program_revisions_conn(conn, program_id))
        return {"status": "OK", "record": current, "revisions": history, "content_hash_verified": verified,
                "links_ok": bool(history) and all(item["linked"] for item in history)}

    return read_retry(reader)


def list_programs(limit: int = 100, cursor: str | None = None) -> dict[str, Any]:
    bounded = page_limit(limit)
    after = decode_page_cursor(cursor, scope="programs", value_count=2)
    parameters: tuple[Any, ...] = ()
    cursor_where = ""
    if after is not None:
        if not all(isinstance(value, str) and value for value in after):
            raise KaizenDenied(
                "DENIED_CURSOR_INVALID",
                {"scope": "programs", "required_action": word('runtime.savmi.planning.list_cursor')},
                exit_code=2,
            )
        cursor_where = "WHERE (updated_at,id) > (?,?) "
        parameters = tuple(after)
    rows = fetch_all(
        "SELECT id,plan_group_id,state,title,summary,current_revision_id,updated_at FROM programs "
        f"{cursor_where}ORDER BY updated_at,id LIMIT ?",
        (*parameters, bounded + 1),
    )
    has_more = len(rows) > bounded
    page = rows[:bounded]
    next_cursor = encode_page_cursor("programs", [page[-1][6], page[-1][0]]) if has_more and page else None
    return {"status": "OK", "records": [
        {"id": row[0], "plan_group_id": row[1], "state": row[2], "title": row[3], "summary": row[4],
         "current_revision_id": row[5], "updated_at": row[6]}
        for row in page
    ], "count": len(page), "has_more": has_more, "next_cursor": next_cursor}



__all__ = ['admit_member_conn', 'inspect_program', 'list_programs', 'program_digests_verified_conn',
           'program_revisions_conn', 'return_above_conn']

