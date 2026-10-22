"""Manage annotation records."""
from __future__ import annotations

from kaizen_components.language_text import word

from typing import Any
from kaizen_components.db import now, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import utc_text_hash
from kaizen_components.planning_support import creator_provenance, reject_unknown


def purge_annotations(payload: dict[str, Any]) -> dict[str, Any]:
    """Delete notes by id on the owner's instruction: the only deletion path there is."""
    reject_unknown(payload, {"annotation_ids"})
    named = payload.get("annotation_ids")
    if (not isinstance(named, list) or not named
            or any(not isinstance(item, str) or not item.strip() for item in named)):
        raise KaizenDenied(
            "DENIED_ANNOTATION_PURGE_EMPTY",
            {"required_action": word('runtime.manage.records.annotation_purge_ids')},
            exit_code=2,
        )
    ids = list(dict.fromkeys(item.strip() for item in named))
    provenance = creator_provenance().as_dict()
    created_at = now()

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        placeholders = ",".join("?" for _ in ids)
        present = {
            str(row[0]) for row in conn.execute(
                f"SELECT id FROM annotation_notes WHERE id IN ({placeholders})", ids,
            ).fetchall()
        }
        missing = [item for item in ids if item not in present]
        if missing:
            raise KaizenDenied(
                "DENIED_RECORD_NOT_FOUND",
                {"id": missing[0], "table": "annotation_notes", "missing": missing},
                exit_code=1,
            )
        conn.execute(f"DELETE FROM annotation_notes WHERE id IN ({placeholders})", ids)
        remaining = int(conn.execute("SELECT COUNT(*) FROM annotation_notes").fetchone()[0])
        result_hash = utc_text_hash({"purged": ids, "created_at": created_at})
        result = {
            "status": "OK",
            "purged": ids,
            "count": len(ids),
            "remaining": remaining,
        }
        return result

    return write_tx(operation)

__all__ = ['purge_annotations']

