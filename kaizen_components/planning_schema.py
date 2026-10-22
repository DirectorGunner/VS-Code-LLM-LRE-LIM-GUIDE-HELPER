"""Planning schema currency: whether a database holds the planning shape this engine declares."""

from __future__ import annotations

from typing import Any


def _columns(conn: Any, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f'PRAGMA table_info("{table}")').fetchall()}


def planning_schema_is_current(conn: Any) -> bool:
    """Return whether all replaced root families have their planning-foundation columns."""

    plan_revision = _columns(conn, "plan_revision")
    return (
        {"current_revision_id", "goal_text", "work_ids", "state", "machine_id_hash"} <= _columns(conn, "goals")
        and "work_ids" in _columns(conn, "goal_revision")
        and {"plan_type", "plan_group_id", "state"} <= _columns(conn, "plans")
        and "program_manifest_hash" not in plan_revision
        and {"plan_id", "task_order", "state"} <= _columns(conn, "tasks")
        and {"plan_group_id", "state", "current_revision_id"} <= _columns(conn, "programs")
        and {"program_id", "member_manifest_hash"} <= _columns(conn, "program_revision")
        and {"program_revision_id", "plan_revision_id"} <= _columns(conn, "program_member")
        and {"program_id", "checkpoint_number"} <= _columns(conn, "program_checkpoint")
        and "plan_id" not in _columns(conn, "plan_qa")
    )
