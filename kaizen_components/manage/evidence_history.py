"""Read retained evidence without assigning domain ownership or changing historical bytes."""
from __future__ import annotations

from typing import NoReturn

from kaizen_components.configuration_settings import integer
from kaizen_components.db import read_retry
from kaizen_components.denials import KaizenDenied
from kaizen_components.planning_support import required_id
from kaizen_components.savmi.catalogue import word
from kaizen_components.text_search import like_pattern


_KINDS = {
    "receipt": ("qv_", "verification_events"),
    "case": ("qe_", "eval_cases"),
    "run": ("qr_", "eval_runs"),
}
# The search row bound lives in configuration.toml so an operator can raise it without a code change.
_ROWS_LIMIT_KEY = "record_search.evidence_rows_limit"


def _deny(code, required_action, **details) -> NoReturn:
    raise KaizenDenied(code, {**details, "required_action": required_action}, exit_code=2)


def read_evidence(record_id: str) -> dict:
    """Return an exact receipt or retained case/run by its existing immutable identifier."""
    record_id = required_id({"id": record_id}, "id")
    selected = next(((kind, table) for kind, (prefix, table) in _KINDS.items()
                     if record_id.startswith(prefix)), None)
    if selected is None:
        _deny("DENIED_EVIDENCE_ID", word("evidence.history.missing"), id=record_id)
    kind, table = selected

    def read(conn):
        cursor = conn.execute(f"SELECT * FROM {table} WHERE id=?", (record_id,))
        row = cursor.fetchone()
        if row is None:
            _deny("DENIED_RECORD_NOT_FOUND", word("evidence.history.missing"), id=record_id)
        return {"status": "OK", "kind": kind,
                "record": dict(zip((column[0] for column in cursor.description), row))}

    return read_retry(read)


def search_evidence(query: str | None = None, kind: str | None = None, limit: int = 50) -> dict:
    """Return one bounded newest-first inventory, including runs without case links."""
    if kind is not None and kind not in _KINDS:
        _deny("DENIED_EVIDENCE_KIND", word("evidence.history.kind"), kind=kind)
    maximum = integer(_ROWS_LIMIT_KEY)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= maximum:
        _deny("DENIED_LIMIT_INVALID", word("evidence.history.limit", maximum=maximum), limit=limit, maximum=maximum)
    pattern = like_pattern(query) if query else None

    def read(conn):
        records = []
        for name, (_, table) in _KINDS.items():
            if kind is not None and kind != name:
                continue
            where = " WHERE (summary LIKE ? ESCAPE '\\' OR body LIKE ? ESCAPE '\\')" if pattern else ""
            values = (pattern, pattern, limit) if pattern else (limit,)
            rows = conn.execute(f"SELECT id,created_at,summary FROM {table}{where} "
                                "ORDER BY created_at DESC,id DESC LIMIT ?", values)
            records.extend({"id": row[0], "created_at": row[1], "summary": row[2], "kind": name}
                           for row in rows)
        records.sort(key=lambda row: (row["created_at"], row["id"]), reverse=True)
        selected = records[:limit]
        return {"status": "OK", "records": selected, "count": len(selected)}

    return read_retry(read)
