"""Durable key/value settings in db_settings, including the active embedding model."""

from __future__ import annotations

from typing import Any

from .schema_connections import now


def get_active_embedding_model(default: str | None = None) -> str | None:
    """The active embedding model recorded in db_settings (retrieval ranks against this model's index),
    or ``default`` when unset. Stored fact, not an env guess: it survives across processes and
    embedder-config changes, so retrieval always targets the index the operator activated."""
    from kaizen_components.database_lifecycle.queries_and_integrity import fetch_one

    row = fetch_one("SELECT value FROM db_settings WHERE key = 'active_embedding_model'")
    return row[0] if row and row[0] else default


def set_active_embedding_model(model: str) -> None:
    """Point retrieval at ``model``'s index. Upsert on the kv row."""
    from kaizen_components.database_lifecycle.queries_and_integrity import write_tx

    def op(conn: Any, _attempt: int) -> None:
        conn.execute(
            "INSERT OR REPLACE INTO db_settings (key, value, updated_at) VALUES ('active_embedding_model', ?, ?)",
            (model, now()),
        )

    write_tx(op)


def get_setting(key: str, default: str | None = None) -> str | None:
    """Read a durable key/value setting (db_settings), or ``default`` when unset. Generic
    accessor for stored facts like the pinned MCP candidate (``active_comfy_mcp``)."""
    from kaizen_components.database_lifecycle.queries_and_integrity import fetch_one

    row = fetch_one("SELECT value FROM db_settings WHERE key = ?", (key,))
    return row[0] if row and row[0] else default


def set_setting(key: str, value: str) -> None:
    """Upsert a durable key/value setting (db_settings)."""
    from kaizen_components.database_lifecycle.queries_and_integrity import write_tx

    def op(conn: Any, _attempt: int) -> None:
        conn.execute(
            "INSERT OR REPLACE INTO db_settings (key, value, updated_at) VALUES (?, ?, ?)",
            (key, value, now()),
        )

    write_tx(op)
