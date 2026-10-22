"""Build the generated reports `manage report create` writes.

One Markdown file per call under the report root, and one row naming it.
Inventory, periodic and topic reports use the same kind map and generator.
"""

from __future__ import annotations

from kaizen_components.language_text import word
from datetime import datetime, timedelta, timezone
from typing import Any

from kaizen_components.db import fetch_all, new_id, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import file_sha256
from kaizen_components.paths import REPORT_ROOT, stored_path
from kaizen_components.text_search import like_pattern


# The chronology reports read the unified operation_receipt, whose time ordering
# answers "what happened, in order".
REPORT_MAP = {
    "task": "tasks",
    "ledger": "operation_receipt",
    "learning": "learning",
    "evidence": "verification_events",
    "lab_case": "eval_cases",
    "source": "source_locks",
    "anti_pattern": "anti_patterns",
    "weekly": "operation_receipt",
    "monthly": "operation_receipt",
    "yearly": "operation_receipt",
    "topic": "operation_receipt",
}

# Report tables whose schema has no `body` column; text search falls back to summary only.
_NO_BODY_TABLES = {"anti_patterns"}

# Time-windowed chronology kinds: rows are limited to events within the trailing window.
_WINDOW_DAYS = {"weekly": 7, "monthly": 30, "yearly": 365}

# The kind whose rows carry a severity and an actionability, so those two filters apply to it alone.
_FILTERED_KIND = "evidence"

# Context columns surfaced per table so a report can be triaged without inspecting each
# record: the DB stores severity/actionability/conclusion etc., and dropping them made
# reports unactionable dumps (id + summary only).
_EXTRA_COLUMNS = {
    "tasks": ["state"],
    "operation_receipt": ["operation", "action", "state", "result_id"],
    "learning": ["status"],
    "verification_events": ["conclusion", "severity", "actionability", "task_id"],
    "eval_cases": ["category", "status"],
    "source_locks": ["authority_tier"],
    "anti_patterns": ["status"],
}

# operation_receipt carries no summary/body prose; reports render its identity columns
# and search over them instead.
_RECEIPT_SUMMARY_SQL = (
    "(operation || COALESCE('/' || action, '') || ' ' || state "
    "|| COALESCE(' ' || result_id, '')) AS summary"
)


def _kind(payload: dict[str, Any]) -> str:
    """The requested report kind, or a denial naming every kind this generator writes."""
    kind = payload.get("kind")
    if not isinstance(kind, str) or kind not in REPORT_MAP:
        raise KaizenDenied(
            "DENIED_REPORT_KIND_INVALID",
            {"kind": kind, "allowed": list(REPORT_MAP),
             "required_action": word('operation.manage.report.kind', value='|'.join(REPORT_MAP))},
            exit_code=2,
        )
    return kind


def _filters(payload: dict[str, Any], kind: str, table: str) -> tuple[list[str], list[Any]]:
    """SQL conditions and parameters for the query text, the two receipt filters, and the window."""
    conditions: list[str] = []
    params: list[Any] = []
    query = payload.get("query")
    if kind == "topic" and not query:
        raise KaizenDenied(
            "DENIED_QUERY_REQUIRED",
            {"kind": kind, "required_action": word('operation.manage.report.topic_query')},
            exit_code=2,
        )
    if query:
        pattern = like_pattern(query)
        if table == "operation_receipt":
            conditions.append(
                "(operation LIKE ? ESCAPE '\\' OR action LIKE ? ESCAPE '\\' "
                "OR result_id LIKE ? ESCAPE '\\' OR request_id LIKE ? ESCAPE '\\')"
            )
            params.extend((pattern, pattern, pattern, pattern))
        elif table in _NO_BODY_TABLES:
            conditions.append("summary LIKE ? ESCAPE '\\'")
            params.append(pattern)
        else:
            conditions.append("(summary LIKE ? ESCAPE '\\' OR body LIKE ? ESCAPE '\\')")
            params.extend((pattern, pattern))
    for field in ("severity", "actionability"):
        value = payload.get(field)
        if value:
            if kind != _FILTERED_KIND:
                raise KaizenDenied(
                    "DENIED_FILTER_UNSUPPORTED",
                    {
                        "field": field,
                        "kind": kind,
                        "required_action": word('operation.manage.report.filter_kind', field=field, _FILTERED_KIND=_FILTERED_KIND),
                    },
                    exit_code=2,
                )
            conditions.append(f"{field} = ?")
            params.append(value)
    window_days = _WINDOW_DAYS.get(kind)
    if window_days is not None:
        # Lexicographic >= is valid only because every created_at is written via db.now()
        # (timezone-aware UTC isoformat), matching this cutoff's format byte-for-byte.
        cutoff = (datetime.now(timezone.utc) - timedelta(days=window_days)).isoformat()
        conditions.append("created_at >= ?")
        params.append(cutoff)
    return conditions, params


def make_report(payload: dict[str, Any]) -> dict[str, Any]:
    """Write one kind of markdown report under REPORT_ROOT and record the row that names it.

    Payload fields: kind, required, one of the keys of REPORT_MAP; query, free text matched against
    the kind's table; limit, defaulting to 50; scope, defaulting to project; severity and
    actionability, which filter the evidence kind and are refused on every other kind. The topic kind
    requires a query. Returns {status, id, path, rows, columns, sha256}.
    """
    kind = _kind(payload)
    table = REPORT_MAP[kind]
    limit = int(payload.get("limit") or 50)
    conditions, params = _filters(payload, kind, table)
    where = (" WHERE " + " AND ".join(conditions)) if conditions else ""
    params.append(limit)
    extra_columns = _EXTRA_COLUMNS.get(table, [])
    select_columns = ["id", "created_at", *extra_columns, "summary"]
    query_columns = list(select_columns)
    if table == "operation_receipt":
        query_columns[0] = "request_id AS id"
        query_columns[-1] = _RECEIPT_SUMMARY_SQL
    rows = fetch_all(
        f"SELECT {', '.join(query_columns)} FROM {table}{where} "
        "ORDER BY created_at DESC LIMIT ?",
        tuple(params),
    )
    out_dir = REPORT_ROOT
    out_dir.mkdir(parents=True, exist_ok=True)
    generated = datetime.now(timezone.utc)
    generated_at = generated.isoformat()
    stamp = generated.strftime("%Y%m%dT%H%M%SZ")
    path = out_dir / f"{kind}-report-{stamp}.md"
    lines = [f"# {kind.title()} Report", "", f"Generated: {generated_at}", f"Rows: {len(rows)}", ""]
    for row in rows:
        extras = " ".join(
            f"{name}={row[2 + offset]}" for offset, name in enumerate(extra_columns) if row[2 + offset] not in (None, "")
        )
        marker = f" [{extras}]" if extras else ""
        lines.append(f"- `{row[0]}` {row[1]}{marker} - {row[-1]}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    report_id = new_id("r")
    content_hash = file_sha256(path)

    def op(conn: Any, _attempt: int) -> None:
        conn.execute(
            "INSERT INTO reports (id, created_at, report_type, scope, path, summary, content_hash) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                report_id,
                generated_at,
                kind,
                payload.get("scope") or "project",
                stored_path(path),
                f"{kind.title()} report with {len(rows)} rows.",
                content_hash,
            ),
        )

    try:
        write_tx(op)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return {
        "status": "OK",
        "id": report_id,
        "path": stored_path(path),
        "rows": len(rows),
        "columns": select_columns,
        "sha256": content_hash,
    }
