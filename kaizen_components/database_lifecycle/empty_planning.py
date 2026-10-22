"""Explicit repair of insert-blocking surplus columns in an empty planning schema."""
from __future__ import annotations

from kaizen_components.denials import KaizenDenied
from kaizen_components.language_text import word
from .schema_difference import declared_objects

TABLES = ("plans", "plan_revision", "tasks", "task_revision")
RELATED = (*TABLES, "goals", "goal_revision", "programs", "program_revision", "program_member",
           "program_checkpoint", "plan_qa")


def repair(conn) -> list[dict]:
    """Caller owns BEGIN IMMEDIATE and rollback; ordinary reconciliation does not invoke this repair."""
    declared = declared_objects()["tables"]
    candidates = []
    for table in TABLES:
        for row in conn.execute(f'PRAGMA table_info("{table}")').fetchall():
            if row[1] not in declared[table] and row[3] and row[4] is None and not row[5]:
                candidates.append({"table": table, "column": row[1], "type": row[2]})
    if not candidates:
        return []
    existing = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    populated = [table for table in RELATED if table in existing and
                 conn.execute(f'SELECT 1 FROM "{table}" LIMIT 1').fetchone() is not None]
    if populated:
        raise KaizenDenied("DENIED_PLANNING_REPAIR_HAS_RECORDS", {
            "tables": populated, "required_action": word('runtime.manage.database.empty_planning_records')}, exit_code=2)
    for candidate in candidates:
        column = candidate["column"].replace('"', '""')
        conn.execute(f'ALTER TABLE "{candidate["table"]}" DROP COLUMN "{column}"')
    return candidates
