"""Shared row construction for the provider session writers.

Every imported row carries the same provenance discipline as any other durable record: a content
hash over its own values, the creator provenance tuple, and the machine identity. Writers build
column dictionaries and hand them here, so no writer composes an INSERT by hand and no column set
drifts between the two provider planes.
"""

from __future__ import annotations

from typing import Any, Iterable, Sequence

from ..db import new_id, now
from ..hashing import utc_text_hash
from ..planning_support import creator_provenance
from .admission import validate_value


def insert_row(conn: Any, table: str, prefix: str, values: dict[str, Any],
               created_at: str | None = None) -> str:
    """Insert one row, returning its allocated id.

    ``values`` holds only the table's own columns. The identity, content hash, and provenance
    columns are added here so every table gets them identically.
    """
    row_id = new_id(prefix)
    provenance = creator_provenance().as_dict()
    payload = {"id": row_id, **values}
    for key, value in payload.items():
        validate_value(value, key)
    payload["content_hash"] = utc_text_hash(
        {key: value for key, value in payload.items() if key != "content_hash"})
    payload.update(provenance)
    if created_at is not None and "created_at" not in payload:
        payload["created_at"] = created_at
    columns = ", ".join(payload)
    markers = ", ".join("?" for _ in payload)
    cursor = conn.execute(f"INSERT INTO {table} ({columns}) VALUES ({markers}) RETURNING *",
                          tuple(payload.values()))
    stored = dict(zip((column[0] for column in cursor.description), cursor.fetchall()[0]))
    _rehash(conn, table, stored)
    return row_id


def insert_many(conn: Any, table: str, prefix: str, rows: Iterable[dict[str, Any]],
                shared: dict[str, Any] | None = None) -> list[str]:
    """Insert a batch of rows that share a parent, returning ids in order."""
    base = shared or {}
    return [insert_row(conn, table, prefix, {**base, **row}) for row in rows]


def update_row(conn: Any, table: str, row_id: str, values: dict[str, Any]) -> str:
    """Update owned columns and their hash while preserving creation provenance."""
    immutable = {"id", "created_at", "model_execution_id", "machine_id_hash", "creator_kind", "content_hash"}
    if immutable.intersection(values):
        raise ValueError("provider updates cannot replace identity or creation provenance")
    for key, value in values.items():
        validate_value(value, key)
    cursor = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,))
    row = cursor.fetchone()
    if row is None:
        raise ValueError("provider update target is missing")
    stored = dict(zip((column[0] for column in cursor.description), row))
    if not set(values).issubset(stored):
        raise ValueError("provider update contains an undeclared column")
    changed = {key: value for key, value in values.items() if value != stored[key]}
    if changed:
        assignments = ", ".join(f"{key} = ?" for key in changed)
        cursor = conn.execute(f"UPDATE {table} SET {assignments} WHERE id = ? RETURNING *",
                              (*changed.values(), row_id))
        stored = dict(zip((column[0] for column in cursor.description), cursor.fetchall()[0]))
    return _rehash(conn, table, stored)


def _rehash(conn: Any, table: str, stored: dict[str, Any]) -> str:
    """Hash SQLite's canonical column values after affinity conversion."""
    provenance = {"content_hash", "model_execution_id", "machine_id_hash", "creator_kind"}
    content_hash = utc_text_hash({key: value for key, value in stored.items() if key not in provenance})
    if content_hash != stored["content_hash"]:
        conn.execute(f"UPDATE {table} SET content_hash = ? WHERE id = ?", (content_hash, stored["id"]))
    return content_hash


def pick(source: dict[str, Any], columns: Sequence[str]) -> dict[str, Any]:
    """Project exactly the named columns, defaulting a missing one to NULL.

    Writers use this so a column the provider did not write becomes an explicit NULL rather than a
    silently absent column, which is what makes the coverage matrix able to tell "source lacked it"
    from "the writer forgot it".
    """
    return {column: source.get(column) for column in columns}


def utc_now() -> str:
    return now()


__all__ = ["insert_many", "insert_row", "pick", "update_row", "utc_now"]
