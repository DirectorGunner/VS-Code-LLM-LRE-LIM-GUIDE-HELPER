"""Delete GOTCHA records by id, with their revisions and the session attachments to those revisions. A GOTCHA is the
last rung of the lesson pipeline, so nothing hangs below it: the LEARNED it was promoted from and that LEARNED's
LEARNING stay as they are. No database backup is asked for, and this module makes no owner check: the owner's
instruction to purge is the caller's to hold."""

from __future__ import annotations

from typing import Any

from kaizen_components.db import write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.planning_support import named_ids, reject_unknown

_FIELDS = frozenset({"gotcha_ids"})


def _placeholders(values: list[str]) -> str:
    return ",".join("?" for _ in values)


def _delete(conn: Any, table: str, column: str, values: list[str]) -> int:
    if not values:
        return 0
    return conn.execute(f"DELETE FROM {table} WHERE {column} IN ({_placeholders(values)})", values).rowcount or 0


def purge_gotchas(payload: dict[str, Any]) -> dict[str, Any]:
    """Delete the named GOTCHAs with their revisions and session attachments."""
    reject_unknown(payload, _FIELDS)
    ids = named_ids(payload, "gotcha_ids", "DENIED_GOTCHA_PURGE_EMPTY", "GOTCHA")

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        marks = _placeholders(ids)
        present = {str(row[0]) for row in conn.execute(f"SELECT id FROM gotcha WHERE id IN ({marks})", ids)}
        missing = [item for item in ids if item not in present]
        if missing:
            raise KaizenDenied(
                "DENIED_RECORD_NOT_FOUND", {"id": missing[0], "table": "gotcha", "missing": missing}, exit_code=1,
            )
        revision_ids = [str(row[0]) for row in conn.execute(
            f"SELECT id FROM gotcha_revision WHERE gotcha_id IN ({marks})", ids)]
        deleted = {
            "session_gotcha": _delete(conn, "session_gotcha", "gotcha_revision_id", revision_ids),
            "gotcha_revision": _delete(conn, "gotcha_revision", "gotcha_id", ids),
            "gotcha": _delete(conn, "gotcha", "id", ids),
        }
        remaining = int(conn.execute("SELECT COUNT(*) FROM gotcha").fetchone()[0])
        return {"status": "OK", "purged": ids, "count": len(ids), "deleted": deleted, "remaining": remaining}

    return write_tx(operation)


__all__ = ["purge_gotchas"]
