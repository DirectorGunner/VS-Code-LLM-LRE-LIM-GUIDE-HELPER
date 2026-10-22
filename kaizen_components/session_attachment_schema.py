"""Typed session-provenance links and controller-vocabulary validation."""

from __future__ import annotations

from kaizen_components.message_display import capture, exception

from typing import Any

from .orchestration.modes import CONTROLLERS as SESSION_CONTROLLERS


_CREATOR_CHECK = "CHECK (creator_kind IN ('human','model','deterministic_tool','service_import'))"
_HASH_CHECK = "CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash))"
_CONTENT_HASH_CHECK = "CHECK (length(content_hash) = 64 AND content_hash = lower(content_hash))"


def _attachment_ddl(table: str, target_column: str) -> str:
    return f"""
    CREATE TABLE IF NOT EXISTS {table} (
        id TEXT PRIMARY KEY CHECK (length(trim(id)) > 0),
        session_id TEXT NOT NULL CHECK (length(trim(session_id)) > 0),
        {target_column} TEXT NOT NULL CHECK (length(trim({target_column})) > 0),
        role TEXT NOT NULL CHECK (length(trim(role)) > 0),
        attached_at TEXT NOT NULL CHECK (length(trim(attached_at)) > 0),
        content_hash TEXT NOT NULL {_CONTENT_HASH_CHECK},
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK},
        UNIQUE (session_id, {target_column}, role)
    )
    """


SESSION_ATTACHMENT_DDL = (
    _attachment_ddl("session_goal", "goal_revision_id"),
    _attachment_ddl("session_plan", "plan_revision_id"),
    _attachment_ddl("session_task", "task_revision_id"),
    _attachment_ddl("session_gotcha", "gotcha_revision_id"),
    _attachment_ddl("session_learning", "learning_revision_id"),
    _attachment_ddl("session_learned", "learned_revision_id"),
)


SESSION_ATTACHMENT_TABLES = (
    "session_goal",
    "session_plan",
    "session_task",
    "session_gotcha",
    "session_learning",
    "session_learned",
)


SESSION_ATTACHMENT_INDEXES = tuple(
    f"CREATE INDEX IF NOT EXISTS idx_{table}_session ON {table}(session_id, attached_at, id)"
    for table in SESSION_ATTACHMENT_TABLES
)


_TARGET_REFERENCES = (
    ("session_goal", "goal_revision_id", "goal_revision", "id"),
    ("session_plan", "plan_revision_id", "plan_revision", "id"),
    ("session_task", "task_revision_id", "task_revision", "id"),
    ("session_gotcha", "gotcha_revision_id", "gotcha_revision", "id"),
    ("session_learning", "learning_revision_id", "learning_revision", "id"),
    ("session_learned", "learned_revision_id", "learned_revision", "id"),
)


SESSION_ATTACHMENT_REFERENCES = (
    *((table, "session_id", "kaizen_agent_sessions", "id") for table in SESSION_ATTACHMENT_TABLES),
    *_TARGET_REFERENCES,
    *((table, "model_execution_id", "model_execution", "id") for table in SESSION_ATTACHMENT_TABLES),
)


def validate_session_controllers(conn: Any) -> None:
    """Refuse kaizen_agent_sessions.controller values outside the canonical vocabulary."""

    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='kaizen_agent_sessions'"
    ).fetchone()
    if exists is None:
        return
    placeholders = ",".join("?" for _ in SESSION_CONTROLLERS)
    unsupported = conn.execute(
        f"SELECT controller, COUNT(*) FROM kaizen_agent_sessions "
        f"WHERE controller NOT IN ({placeholders}) "
        "GROUP BY controller ORDER BY controller",
        SESSION_CONTROLLERS,
    ).fetchall()
    if unsupported:
        raise exception(RuntimeError, 'runtime.manage.session_intake.controllers',
                  values=capture(", ".join(f"{value!r} ({count})" for value, count in unsupported)))


__all__ = [
    "SESSION_ATTACHMENT_DDL",
    "SESSION_ATTACHMENT_INDEXES",
    "SESSION_ATTACHMENT_REFERENCES",
    "SESSION_ATTACHMENT_TABLES",
    "SESSION_CONTROLLERS",
    "validate_session_controllers",
]
