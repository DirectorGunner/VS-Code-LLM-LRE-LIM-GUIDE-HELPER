"""The situation report: the current state of the ADAPT cycle around one goal, program, plan, or
research record, computed from record states in one read, and the search that lists the records
it accepts.

Position derives from order, never from time: the last completed item is the highest-ordered
completed task, member, or listed record, and the next item is the first one still open. A record on
a work item nests that item's report, so a program shows the plan it is on and a goal the record it
is on. The path above a record names the program whose manifest lists it and the goal whose work
list names it or that program. Blockers and lessons are the open blockers and active lessons on the
tasks under the record. The report stores nothing and knows no caller: every caller naming the same
id reads the same answer, and the id comes from the caller's own record.
"""

from __future__ import annotations

import json
from typing import Any

from kaizen_components.db import read_retry
from kaizen_components.denials import KaizenDenied
from kaizen_components.plan_task_support import _members
from kaizen_components.program_support import _manifest

_TERMINAL = ("completed", "abandoned")
_NOT_FOUND_ACTION = "name a goal, program, plan, or research id; `adapt situation search` lists them"
_PLAN_COLUMNS = "id,plan_type,title,state,current_revision_id,updated_at"
_PROGRAM_COLUMNS = "id,title,state,current_revision_id,updated_at"
_GOAL_COLUMNS = "id,title,state,current_revision_id,updated_at"


def _placeholders(ids: list[str]) -> str:
    return ",".join("?" * len(ids))


def _plan_item(row: tuple[Any, ...], order: int | None = None) -> dict[str, Any]:
    item = {"type": row[1], "id": row[0], "title": row[2], "state": row[3], "revision_id": row[4],
            "updated_at": row[5]}
    if order is not None:
        item["order"] = order
    return item


def _program_item(row: tuple[Any, ...]) -> dict[str, Any]:
    return {"type": "program", "id": row[0], "title": row[1], "state": row[2], "revision_id": row[3],
            "updated_at": row[4]}


def _goal_item(row: tuple[Any, ...]) -> dict[str, Any]:
    return {"type": "goal", "id": row[0], "title": row[1], "state": row[2], "revision_id": row[3],
            "updated_at": row[4]}


def _goal_row(conn: Any, goal_id: str) -> dict[str, Any] | None:
    row = conn.execute(f"SELECT {_GOAL_COLUMNS} FROM goals WHERE id=?", (goal_id,)).fetchone()
    return None if row is None else _goal_item(row)


def _plan_row(conn: Any, plan_id: str) -> dict[str, Any] | None:
    row = conn.execute(f"SELECT {_PLAN_COLUMNS} FROM plans WHERE id=?", (plan_id,)).fetchone()
    return None if row is None else _plan_item(row)


def _program_row(conn: Any, program_id: str) -> dict[str, Any] | None:
    row = conn.execute(f"SELECT {_PROGRAM_COLUMNS} FROM programs WHERE id=?", (program_id,)).fetchone()
    return None if row is None else _program_item(row)


def _record(conn: Any, anchor: str) -> dict[str, Any]:
    found = None
    if anchor.startswith("g_"):
        found = _goal_row(conn, anchor)
    elif anchor.startswith("prg_"):
        found = _program_row(conn, anchor)
    elif anchor.startswith("p_"):
        found = _plan_row(conn, anchor)
    if found is None:
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND", {"id": anchor, "required_action": _NOT_FOUND_ACTION}, exit_code=1,
        )
    return found


def _program_members(conn: Any, program: dict[str, Any]) -> list[dict[str, Any]]:
    """The members of the program's current revision in manifest order, each at its current state."""
    manifest = _manifest(conn, program["revision_id"])
    if not manifest:
        return []
    ids = [entry["plan_id"] for entry in manifest]
    rows = conn.execute(f"SELECT {_PLAN_COLUMNS} FROM plans WHERE id IN ({_placeholders(ids)})", ids).fetchall()
    by_id = {row[0]: row for row in rows}
    return [_plan_item(by_id[entry["plan_id"]], entry["execution_order"]) for entry in manifest]


def _goal_work(conn: Any, goal_id: str) -> list[dict[str, Any]]:
    """The records the goal lists in list order, each at its current state."""
    work_ids = json.loads(conn.execute("SELECT work_ids FROM goals WHERE id=?", (goal_id,)).fetchone()[0])
    items = []
    for order, record_id in enumerate(work_ids, start=1):
        found = _program_row(conn, record_id) if record_id.startswith("prg_") else _plan_row(conn, record_id)
        if found is not None:
            items.append({**found, "order": order})
    return items


def _plan_tasks(conn: Any, plan: dict[str, Any]) -> list[dict[str, Any]]:
    """The tasks of the plan's current revision in manifest order, each at its current state."""
    members = _members(conn, plan["revision_id"])
    if not members:
        return []
    ids = [member["task_id"] for member in members]
    rows = conn.execute(
        f"SELECT id,title,state,current_revision_id FROM tasks WHERE id IN ({_placeholders(ids)})", ids,
    ).fetchall()
    by_id = {row[0]: row for row in rows}
    return [
        {"type": "task", "id": member["task_id"], "title": by_id[member["task_id"]][1],
         "state": by_id[member["task_id"]][2], "revision_id": by_id[member["task_id"]][3],
         "number": member["task_number"]}
        for member in members
    ]


def _item(entry: dict[str, Any]) -> dict[str, Any]:
    """The item's identity: a task's permanent number, or another record's place in its manifest or work list."""
    return {key: entry[key] for key in ("type", "id", "title", "order", "number", "revision_id") if key in entry}


def _position(items: list[dict[str, Any]]) -> tuple[dict[str, int], dict[str, Any] | None, dict[str, Any] | None]:
    """Counts by state, the last completed item by order, and the first item still open."""
    counts: dict[str, int] = {}
    for entry in items:
        counts[entry["state"]] = counts.get(entry["state"], 0) + 1
    completed = [entry for entry in items if entry["state"] == "completed"]
    current = next((entry for entry in items if entry["state"] not in _TERMINAL), None)
    return counts, (completed[-1] if completed else None), current


def _move(record: dict[str, Any]) -> str | None:
    """The state move the record can take next: complete once the tooling has written it implemented."""
    return "complete" if record["state"] == "implemented" else None


def _nested(conn: Any, items: list[dict[str, Any]], record_ids: set[str]) -> tuple[tuple[str, dict[str, Any]] | None, list[str]]:
    """The report of the first open item, keyed by its type, and the ids of the tasks under every item."""
    task_ids: list[str] = []
    nested = None
    for entry in items:
        builder = _program_report if entry["type"] == "program" else _plan_report
        report, ids = builder(conn, entry, record_ids)
        task_ids.extend(ids)
        if nested is None and entry["state"] not in _TERMINAL:
            nested = (entry["type"], report)
    return nested, task_ids


def _assemble(record: dict[str, Any], key: str, items: list[dict[str, Any]],
              nested: tuple[str, dict[str, Any]] | None) -> dict[str, Any]:
    counts, last, current = _position(items)
    report: dict[str, Any] = {
        "record": {name: record[name] for name in ("type", "id", "title", "state", "revision_id")},
    }
    if counts:
        report[key] = counts
    if last is not None:
        report["last_completed"] = _item(last)
    if nested is not None:
        report[nested[0]] = nested[1]
    elif current is not None:
        report["next"] = _item(current)
    move = _move(record)
    if move is not None:
        report["move"] = move
    return report


def _plan_report(conn: Any, plan: dict[str, Any], record_ids: set[str]) -> tuple[dict[str, Any], list[str]]:
    tasks = _plan_tasks(conn, plan)
    record_ids.add(plan["id"])
    record_ids.update(task["id"] for task in tasks)
    return _assemble(plan, "tasks", tasks, None), [task["id"] for task in tasks]


def _program_report(conn: Any, program: dict[str, Any], record_ids: set[str]) -> tuple[dict[str, Any], list[str]]:
    record_ids.add(program["id"])
    members = _program_members(conn, program)
    nested, task_ids = _nested(conn, members, record_ids)
    return _assemble(program, "members", members, nested), task_ids


def _goal_report(conn: Any, goal: dict[str, Any], record_ids: set[str]) -> tuple[dict[str, Any], list[str]]:
    record_ids.add(goal["id"])
    work = _goal_work(conn, goal["id"])
    nested, task_ids = _nested(conn, work, record_ids)
    return _assemble(goal, "work", work, nested), task_ids


def _path(conn: Any, record: dict[str, Any]) -> dict[str, str]:
    """The records above the anchor: the program whose current manifest lists a plan or research record, and the
    goal whose work list names the record or that program."""
    if record["type"] == "goal":
        return {}
    path: dict[str, str] = {}
    listed = [record["id"]]
    if record["type"] != "program":
        row = conn.execute(
            "SELECT p.id FROM programs p JOIN program_member m ON m.program_revision_id=p.current_revision_id "
            "WHERE m.plan_id=? ORDER BY p.created_at,p.id LIMIT 1",
            (record["id"],),
        ).fetchone()
        if row is not None:
            path["program"] = str(row[0])
            listed.append(str(row[0]))
    for record_id in listed:
        row = conn.execute(
            "SELECT id FROM goals WHERE instr(work_ids, ?) > 0 ORDER BY created_at,id LIMIT 1", (f'"{record_id}"',),
        ).fetchone()
        if row is not None:
            path["goal"] = str(row[0])
            break
    return path


def _blockers(conn: Any, task_ids: list[str]) -> list[dict[str, Any]]:
    if not task_ids:
        return []
    rows = conn.execute(
        "SELECT b.id,b.title,b.category,tr.task_id FROM blocker b JOIN task_revision tr ON tr.id=b.task_revision_id "
        f"WHERE b.state='open' AND tr.task_id IN ({_placeholders(task_ids)}) ORDER BY b.created_at,b.id",
        task_ids,
    ).fetchall()
    return [{"id": row[0], "title": row[1], "category": row[2], "task_id": row[3]} for row in rows]


def _lessons(conn: Any, table: str, task_ids: list[str]) -> list[dict[str, Any]]:
    """Active lessons filed from the tasks under the record."""
    if not task_ids:
        return []
    rows = conn.execute(
        f"SELECT id,title,source_task_id FROM {table} WHERE status='active' "
        f"AND source_task_id IN ({_placeholders(task_ids)}) ORDER BY created_at,id",
        task_ids,
    ).fetchall()
    return [{"id": row[0], "title": row[1], "task_id": row[2]} for row in rows]


def situation_report(anchor: str) -> dict[str, Any]:
    """The report for one goal, program, plan, or research id, read in one transaction."""

    def reader(conn: Any) -> dict[str, Any]:
        record = _record(conn, anchor)
        builder = {"goal": _goal_report, "program": _program_report}.get(record["type"], _plan_report)
        record_ids: set[str] = set()
        body, task_ids = builder(conn, record, record_ids)
        report: dict[str, Any] = {"status": "OK", "record": body.pop("record")}
        path = _path(conn, record)
        if path:
            report["path"] = path
        report.update(body)
        from kaizen_components.delegation_reads import open_requests

        delegations = open_requests(conn, sorted(record_ids))
        if delegations:
            report["delegations"] = delegations
        blockers = _blockers(conn, task_ids)
        if blockers:
            report["blockers"] = blockers
        for table in ("learning", "learned"):
            lessons = _lessons(conn, table, task_ids)
            if lessons:
                report[table] = lessons
        return report

    def transaction(conn: Any) -> dict[str, Any]:
        conn.execute("BEGIN")
        try:
            return reader(conn)
        finally:
            conn.execute("ROLLBACK")

    return read_retry(transaction)


def _counts_by_owner(conn: Any, sql: str) -> dict[str, dict[str, int]]:
    counts: dict[str, dict[str, int]] = {}
    for owner, state, number in conn.execute(sql).fetchall():
        counts.setdefault(str(owner), {})[str(state)] = int(number)
    return counts


def search_situations(limit: int | None) -> dict[str, Any]:
    """The records the report accepts, most recently touched first, each with its items counted by state."""

    def reader(conn: Any) -> dict[str, Any]:
        rows = [_goal_item(row) for row in conn.execute(f"SELECT {_GOAL_COLUMNS} FROM goals").fetchall()]
        rows.extend(_program_item(row) for row in conn.execute(f"SELECT {_PROGRAM_COLUMNS} FROM programs").fetchall())
        rows.extend(_plan_item(row) for row in conn.execute(f"SELECT {_PLAN_COLUMNS} FROM plans").fetchall())
        rows.sort(key=lambda entry: (entry["updated_at"], entry["id"]), reverse=True)
        if limit is not None:
            rows = rows[:limit]
        tasks = _counts_by_owner(conn, "SELECT plan_id,state,COUNT(*) FROM tasks GROUP BY plan_id,state")
        members = _counts_by_owner(conn, (
            "SELECT p.id,pl.state,COUNT(*) FROM programs p "
            "JOIN program_member m ON m.program_revision_id=p.current_revision_id JOIN plans pl ON pl.id=m.plan_id "
            "GROUP BY p.id,pl.state"))
        for entry in rows:
            if entry["type"] == "goal":
                counts, _, _ = _position(_goal_work(conn, entry["id"]))
                if counts:
                    entry["work"] = counts
                continue
            key, source = ("members", members) if entry["type"] == "program" else ("tasks", tasks)
            if entry["id"] in source:
                entry[key] = source[entry["id"]]
        return {"status": "OK", "count": len(rows), "records": rows}

    return read_retry(reader)


__all__ = ["search_situations", "situation_report"]
