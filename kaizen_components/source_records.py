"""Source records."""
from __future__ import annotations

from typing import Any, TYPE_CHECKING

from kaizen_components import db
from kaizen_components.task_records import inspect_record
from kaizen_components.text_search import like_pattern

if TYPE_CHECKING:
    from types import SimpleNamespace


def source_query(args: SimpleNamespace) -> dict[str, Any]:
    query = args.query or ""
    pattern = like_pattern(query)
    rows = db.fetch_all(
        "SELECT id, source_id, authority_tier, url_or_repository, version_or_commit, summary FROM source_locks "
        "WHERE (source_id LIKE ? ESCAPE '\\' OR url_or_repository LIKE ? ESCAPE '\\' "
        "OR summary LIKE ? ESCAPE '\\') "
        "ORDER BY created_at DESC LIMIT ?",
        (pattern, pattern, pattern, args.limit or 20),
    )
    return {
        "status": "OK",
        "records": [
            {"id": r[0], "source_id": r[1], "authority_tier": r[2], "url_or_repository": r[3], "version_or_commit": r[4], "summary": r[5]}
            for r in rows
        ],
    }


def source_inspect(args: SimpleNamespace) -> dict[str, Any]:
    return inspect_record("source_locks", args)

