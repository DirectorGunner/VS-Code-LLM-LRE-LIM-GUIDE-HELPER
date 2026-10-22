"""Resolve exact target, revision, and specification identities in one database snapshot."""

from __future__ import annotations

from typing import Any, NoReturn

from .denials import KaizenDenied
from .delegation_text import message
from .design_specs import read_spec
from .program_support import _manifest, _member_manifest_hash


def _deny(code: str, action: str, **facts: Any) -> NoReturn:
    raise KaizenDenied(code, {**facts, "required_action": action}, exit_code=2)


def target_kind(conn: Any, anchor: str | None) -> str | None:
    if anchor is None:
        return None
    for table, kind in (("programs", "program"), ("plans", "plan"), ("tasks", "task")):
        row = conn.execute(f"SELECT 1 FROM {table} WHERE id=?", (anchor,)).fetchone()
        if row is not None:
            if kind == "plan":
                return str(conn.execute("SELECT plan_type FROM plans WHERE id=?", (anchor,)).fetchone()[0])
            return kind
    return None


def _plan(conn: Any, plan_id: str, revision_id: str,
          expected_hash: str | None = None) -> dict[str, Any]:
    row = conn.execute(
        "SELECT plan_type,content_hash,design_spec_json "
        "FROM plan_revision WHERE id=? AND plan_id=?", (revision_id, plan_id),
    ).fetchone()
    if row is None or (expected_hash is not None and row[1] != expected_hash):
        _deny("DENIED_DELEGATION_SOURCE_CHANGED", message("plan_changed"),
              plan_id=plan_id, plan_revision_id=revision_id)
    if not row[2]:
        _deny("DENIED_DELEGATION_SPECIFICATION_REQUIRED",
              message("specification_required"),
              plan_id=plan_id, plan_revision_id=revision_id)
    entries = conn.execute(
        "SELECT t.task_order,t.id,t.current_revision_id,t.content_hash,r.content_hash "
        "FROM tasks t LEFT JOIN task_revision r ON r.id=t.current_revision_id AND r.task_id=t.id "
        "WHERE t.plan_id=? ORDER BY t.task_order", (plan_id,),
    ).fetchall()
    if ([item[0] for item in entries] != list(range(1, len(entries) + 1))
            or any(not item[2] or item[3] != item[4] for item in entries)):
        _deny("DENIED_DELEGATION_SOURCE_INTEGRITY",
              message("task_integrity"), plan_id=plan_id)
    return {
        "plan_id": plan_id, "plan_type": row[0], "plan_revision_id": revision_id,
        "plan_revision_hash": row[1],
        "tasks": [{"task_id": item[1], "task_revision_id": item[2], "task_revision_hash": item[3]}
                  for item in entries],
        "specification": read_spec(conn, row[2], include_core=True, strict=True),
    }


def capture_sources(conn: Any, anchor: str, task_ids: list[str] | None = None) -> dict[str, Any]:
    """Resolve selections once; callers compare this complete snapshot inside the write transaction."""
    kind = target_kind(conn, anchor)
    if kind not in {"program", "plan", "research", "task"}:
        _deny("DENIED_DELEGATION_TARGET", message("target_required"), anchor=anchor)
    if task_ids is not None and kind not in {"plan", "research"}:
        _deny("DENIED_DELEGATION_TASK_SELECTION", message("subset_anchor"), anchor=anchor)
    result: dict[str, Any] = {"target_id": anchor, "target_kind": kind}
    if kind == "program":
        row = conn.execute(
            "SELECT p.current_revision_id,p.content_hash,r.content_hash,r.member_manifest_hash "
            "FROM programs p LEFT JOIN program_revision r ON r.id=p.current_revision_id "
            "AND r.program_id=p.id WHERE p.id=?", (anchor,),
        ).fetchone()
        if row[2] is None or row[1] != row[2]:
            _deny("DENIED_DELEGATION_SOURCE_INTEGRITY", message("program_revision"), anchor=anchor)
        try:
            members = _manifest(conn, row[0])
        except KaizenDenied as error:
            _deny("DENIED_DELEGATION_SOURCE_INTEGRITY", message("program_order"),
                  anchor=anchor, source_denial=error.code)
        if _member_manifest_hash(members) != row[3]:
            _deny("DENIED_DELEGATION_SOURCE_INTEGRITY", message("program_manifest"), anchor=anchor)
        result["program"] = {"program_id": anchor, "program_revision_id": row[0],
                             "program_revision_hash": row[1], "member_manifest_hash": row[3]}
        plans = [{**_plan(conn, member["plan_id"], member["plan_revision_id"], member["plan_revision_hash"]),
                  "execution_order": member["execution_order"]} for member in members]
    else:
        plan_id = anchor
        if kind == "task":
            plan_id = conn.execute("SELECT plan_id FROM tasks WHERE id=?", (anchor,)).fetchone()[0]
        row = conn.execute("SELECT current_revision_id,content_hash FROM plans WHERE id=?", (plan_id,)).fetchone()
        if row is None:
            _deny("DENIED_DELEGATION_SOURCE_INTEGRITY", message("task_plan"), anchor=anchor)
        plans = [_plan(conn, plan_id, row[0], row[1])]
    available = [task["task_id"] for plan in plans for task in plan["tasks"]]
    selection = [anchor] if kind == "task" else task_ids
    if selection is not None:
        invalid = sorted(set(selection) - set(available))
        if invalid:
            _deny("DENIED_DELEGATION_TASK_SELECTION",
                  message("manifest_selection"), task_ids=invalid)
        selected = set(selection)
        for plan in plans:
            plan["tasks"] = [task for task in plan["tasks"] if task["task_id"] in selected]
        available = [task_id for task_id in available if task_id in selected]
    result.update(plans=plans, task_ids=available)
    return result
