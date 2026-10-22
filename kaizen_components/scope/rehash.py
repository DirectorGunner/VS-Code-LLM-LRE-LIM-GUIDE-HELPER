"""Scope rehash: restamp a program's, plan's, research record's or task's stored revision digests from its stored
content, in place, as bounded maintenance of the computed columns only.

Each verb runs in one write transaction. It first determines the affected set: the revisions whose digest changes,
for a plan or research record the programs with a revision pinning a restamped plan revision, the plan-QA questions
anchored at a restamped revision, and any doctrine publication still holding one of those questions, which refuses
the rehash before any write. It then writes content_hash, previous_hash and member_manifest_hash only where they
differ, and the head's content_hash. No plan_qa row changes, so an approval anchored at a restamped digest goes
stale and waits for a new answer. A revision table's update trigger is dropped only inside the transaction and only
when one of its rows differs, then re-created from the definition read in the same transaction and compared with it.
"""

from __future__ import annotations

from kaizen_components.language_text import command, word

import json
from typing import Any

from kaizen_components.db import write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine.publication_schema import PUBLICATION_TRANSITIONS
from kaizen_components.plan_aggregate_records import plan_digests_verified_conn, plan_revisions_conn
from kaizen_components.plan_owned_task_records import task_digests_verified_conn, task_revisions_conn
from kaizen_components.plan_task_support import _plan_row, _task_row
from kaizen_components.planning_digests import plan_chain, program_chain, task_chain
from kaizen_components.program_records import program_digests_verified_conn, program_revisions_conn
from kaizen_components.program_support import _program_row

# Each record kind's revision table, the one update trigger guarding it, its head table and the computed columns a
# rehash may write. Fixed here: no caller names a table or a trigger.
_KINDS = {
    "program": ("program_revision", "trg_program_revision_no_update", "programs",
                ("content_hash", "member_manifest_hash", "previous_hash")),
    "plan": ("plan_revision", "trg_plan_revision_no_update", "plans", ("content_hash", "previous_hash")),
    "task": ("task_revision", "trg_task_revision_no_update", "tasks", ("content_hash", "previous_hash")),
}
# A publication in a state with a next state re-checks the approvals it holds when it stages or promotes.
_HOLDING_STATES = tuple(state for state, following in PUBLICATION_TRANSITIONS.items() if following)
_ROLLED_BACK = 'runtime.scope.records.rehash_rollback'


def _change(kind: str, head: dict[str, Any], revisions: list[dict[str, Any]],
            chain: list[dict[str, Any]]) -> dict[str, Any]:
    """The computed values of one record's revisions that differ from their recomputation, and its head's digest."""

    columns = _KINDS[kind][3]
    updates: dict[str, dict[str, Any]] = {}
    for revision, link in zip(revisions, chain, strict=True):
        differing = {column: link[column] for column in columns if revision[column] != link[column]}
        if differing:
            updates[revision["id"]] = differing
    digests = {revision["id"]: link["content_hash"] for revision, link in zip(revisions, chain, strict=True)}
    if head["current_revision_id"] not in digests:
        raise KaizenDenied(
            "DENIED_PLANNING_RECORD_CORRUPT",
            {"record_type": kind, "record_id": head["id"], "reason": "current_revision_missing",
             "required_action": word('runtime.scope.records.rehash_missing_revision')},
            exit_code=1,
        )
    digest = digests[head["current_revision_id"]]
    return {"kind": kind, "id": head["id"], "updates": updates, "digests": digests,
            "replaced": sorted({revision["content_hash"] for revision in revisions
                                if "content_hash" in updates.get(revision["id"], {})}
                               | ({head["content_hash"]} if head["content_hash"] != digest else set())),
            "head_hash": None if head["content_hash"] == digest else digest}


def _cascade(conn: Any, plan: dict[str, Any]) -> list[dict[str, Any]]:
    """The programs with a revision that pins a restamped plan revision, each recomputed over the new plan digests."""

    restamped = [revision_id for revision_id, values in plan["updates"].items() if "content_hash" in values]
    if not restamped:
        return []
    program_ids = [row[0] for row in conn.execute(
        "SELECT DISTINCT r.program_id FROM program_member m JOIN program_revision r ON r.id=m.program_revision_id "
        f"WHERE m.plan_revision_id IN ({','.join('?' for _ in restamped)}) ORDER BY r.program_id",
        tuple(restamped),
    ).fetchall()]
    changes = []
    for program_id in program_ids:
        revisions = program_revisions_conn(conn, program_id)
        for revision in revisions:
            for member in revision["members"]:
                member["plan_revision_hash"] = plan["digests"].get(member["plan_revision_id"],
                                                                   member["plan_revision_hash"])
        changes.append(_change("program", _program_row(conn, program_id), revisions, program_chain(revisions)))
    return changes


def _stale_questions(conn: Any, changes: list[dict[str, Any]]) -> list[str]:
    """The plan-QA questions whose asked or answered anchor names a restamped revision at another digest."""

    stale: set[str] = set()
    for change in changes:
        for revision_id in change["updates"]:
            digest = change["digests"][revision_id]
            stale.update(row[0] for row in conn.execute(
                "SELECT id FROM plan_qa WHERE record_id=? AND "
                "((asked_at_revision_id=? AND asked_at_revision_content_hash IS NOT ?) OR "
                "(answered_at_revision_id=? AND answered_at_revision_content_hash IS NOT ?))",
                (change["id"], revision_id, digest, revision_id, digest),
            ).fetchall())
    return sorted(stale)


def _refuse_held(conn: Any, stale: list[str]) -> None:
    """Refuse before any write when a publication that re-checks its approvals holds a question the rehash stales."""

    if not stale:
        return
    rows = conn.execute(
        "SELECT p.request_id,p.request_json,(SELECT e.state FROM doctrine_publication_event e "
        "WHERE e.request_id=p.request_id ORDER BY e.sequence DESC LIMIT 1) FROM doctrine_publication p "
        "ORDER BY p.request_id"
    ).fetchall()
    for request_id, request_json, state in rows:
        if state not in _HOLDING_STATES:
            continue
        request = json.loads(request_json)
        sources = request.get("authorization") if isinstance(request, dict) else None
        ids = {source_id for source in sources if isinstance(source, dict)
               and isinstance(source_id := source.get("id"), str)} if isinstance(sources, list) else set()
        held = sorted(ids & set(stale))
        if held:
            raise KaizenDenied(
                "DENIED_REHASH_PUBLICATION_HOLDS_APPROVAL",
                {"request_id": request_id, "state": state, "question_ids": held,
                 "required_action": word('runtime.scope.records.rehash_pending_publication')},
                exit_code=2,
            )


def _pending_dependents(conn: Any, changes: list[dict[str, Any]]) -> list[str]:
    """Pending or active operation receipts and prepared, unaccepted delegation packets holding a replaced digest."""

    found: set[str] = set()
    for digest in sorted({digest for change in changes for digest in change["replaced"]}):
        found.update(row[0] for row in conn.execute(
            "SELECT request_id FROM operation_receipt WHERE state IN ('claimed','prepared') AND (result_hash=? OR "
            "instr(COALESCE(result_json,''),?)>0 OR instr(COALESCE(reconciliation_facts,''),?)>0)",
            (digest, digest, digest),
        ).fetchall())
        found.update(row[0] for row in conn.execute(
            "SELECT p.id FROM subagent_packets p WHERE p.packet_type='request' AND NOT EXISTS "
            "(SELECT 1 FROM subagent_packets r WHERE r.request_id=p.id AND r.packet_type='ingest') AND "
            "(instr(p.payload_json,?)>0 OR instr(p.body,?)>0)",
            (digest, digest),
        ).fetchall())
    return sorted(found)


def _row(conn: Any, table: str, record_id: str) -> dict[str, Any]:
    cursor = conn.execute(f"SELECT * FROM {table} WHERE id=?", (record_id,))
    return dict(zip((item[0] for item in cursor.description), cursor.fetchone(), strict=True))


def _guard(conn: Any, table: str, trigger: str) -> tuple[Any, ...] | None:
    row = conn.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE type='trigger' AND name=? "
                       "AND tbl_name=?", (trigger, table)).fetchone()
    return None if row is None else tuple(row)


def _require_written(conn: Any, table: str, before: dict[str, Any], written: dict[str, Any]) -> None:
    """Abort unless the row now holds exactly its prior values with the written columns replaced."""

    after = _row(conn, table, before["id"])
    expected = {**before, **written}
    if after != expected:
        raise KaizenDenied(
            "DENIED_REHASH_ROW_CHANGED",
            {"table": table, "id": before["id"],
             "columns": sorted(key for key in expected if after.get(key) != expected[key]),
             "required_action": word(_ROLLED_BACK)},
            exit_code=1,
        )


def _restamp(conn: Any, change: dict[str, Any]) -> None:
    """Write one record's differing computed values, lifting its revision table's update trigger only meanwhile."""

    table, trigger, head_table, _columns = _KINDS[change["kind"]]
    if change["updates"]:
        guard = _guard(conn, table, trigger)
        if guard is None:
            raise KaizenDenied(
                "DENIED_REHASH_GUARD_MISSING",
                {"table": table, "trigger": trigger,
                 "required_action": word('runtime.scope.records.rehash_restore_trigger', command_manage_database_reconcile=command('manage', 'database', 'reconcile'))},
                exit_code=1,
            )
        before = {revision_id: _row(conn, table, revision_id) for revision_id in change["updates"]}
        conn.execute(f'DROP TRIGGER "{trigger}"')
        for revision_id, values in change["updates"].items():
            conn.execute(f"UPDATE {table} SET {','.join(f'{column}=?' for column in values)} WHERE id=?",
                         (*values.values(), revision_id))
        conn.execute(guard[3])
        restored = _guard(conn, table, trigger)
        if restored != guard:
            raise KaizenDenied(
                "DENIED_REHASH_GUARD_CHANGED",
                {"table": table, "trigger": trigger, "required_action": word(_ROLLED_BACK)},
                exit_code=1,
            )
        for revision_id, values in change["updates"].items():
            _require_written(conn, table, before[revision_id], values)
    if change["head_hash"] is not None:
        before = _row(conn, head_table, change["id"])
        conn.execute(f"UPDATE {head_table} SET content_hash=? WHERE id=?", (change["head_hash"], change["id"]))
        _require_written(conn, head_table, before, {"content_hash": change["head_hash"]})


def _apply(conn: Any, changes: list[dict[str, Any]]) -> dict[str, Any]:
    """Determine the approvals and dependents the changes affect, refuse a held approval, then write the changes."""

    stale = _stale_questions(conn, changes)
    _refuse_held(conn, stale)
    pending = _pending_dependents(conn, changes)
    for change in changes:
        _restamp(conn, change)
    return {"status": "OK", "id": changes[0]["id"],
            "restamped_revision_ids": [revision_id for change in changes for revision_id in change["updates"]],
            "stale_question_ids": stale, "pending_dependent_ids": pending}


def rehash_program(program_id: str) -> dict[str, Any]:
    """Restamp a program's stored revision digests and member manifest digests from its stored content."""

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        head = _program_row(conn, program_id)
        revisions = program_revisions_conn(conn, program_id)
        answer = _apply(conn, [_change("program", head, revisions, program_chain(revisions))])
        head = _program_row(conn, program_id)
        return {**answer, "content_hash": head["content_hash"],
                "content_hash_verified": program_digests_verified_conn(conn, head,
                                                                       program_revisions_conn(conn, program_id))}

    return write_tx(operation)


def rehash_plan(plan_id: str, plan_type: str) -> dict[str, Any]:
    """Restamp a plan's or research record's stored revision digests, then, in the same transaction, those of every
    program with a revision that pins a restamped plan revision. Each area admits only records of its own type."""

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        head = _plan_row(conn, plan_id, plan_type)
        revisions = plan_revisions_conn(conn, plan_id)
        change = _change("plan", head, revisions, plan_chain(revisions))
        cascade = _cascade(conn, change)
        answer = _apply(conn, [change, *cascade])
        head = _plan_row(conn, plan_id, plan_type)
        return {**answer, "content_hash": head["content_hash"],
                "content_hash_verified": plan_digests_verified_conn(conn, head, plan_revisions_conn(conn, plan_id)),
                "rehashed_program_ids": [item["id"] for item in cascade if item["updates"] or item["head_hash"]]}

    return write_tx(operation)


def rehash_task(task_id: str) -> dict[str, Any]:
    """Restamp a task's stored revision digests. Manifest entries keep the digest current when each was written, so
    no plan or program changes."""

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        head = _task_row(conn, task_id)
        revisions = task_revisions_conn(conn, task_id)
        answer = _apply(conn, [_change("task", head, revisions, task_chain(revisions))])
        head = _task_row(conn, task_id)
        return {**answer, "content_hash": head["content_hash"],
                "content_hash_verified": task_digests_verified_conn(conn, head, task_revisions_conn(conn, task_id))}

    return write_tx(operation)


__all__ = ["rehash_plan", "rehash_program", "rehash_task"]
