"""Bounded literal search over retained provider text and its source locators."""

from __future__ import annotations

from typing import Any
from . import group_reads
from .storage import source_sql


_COLUMNS = ("session_id", "native_session_id", "provider", "line", "occurred_at", "part_type",
            "tool_name", "value", "source_kind", "source_id", "source_field", "record_id",
            "transcript_path", "byte_start", "byte_length", "part_index", "sort_at", "state")
_ORDER = ("sort_at", "line", "provider", "native_session_id", "source_kind", "source_field",
          "part_index", "source_id")
_OUTPUT_FIELDS = ("claim", "severity", "verdict", "file", "subplan", "question", "answer",
                  "supersedes", "original", "replacement", "rationale", "risk", "summary",
                  "evidence", "body")


def _record_source(conn: Any, provider: str) -> str:
    return (
        "SELECT s.id AS session_id, s.native_session_id, s.provider, r.line, r.occurred_at, "
        "p.part_type, p.tool_name, p.value, 'record_part' AS source_kind, p.id AS source_id, "
        "'value' AS source_field, r.id AS record_id, s.transcript_path, r.byte_start, "
        "r.byte_length, p.part_index, r.occurred_at AS sort_at, s.state "
        f"FROM {source_sql(conn, provider + '_session_record_part')} p "
        f"JOIN {source_sql(conn, provider + '_session_record')} r ON r.id = p.record_id "
        f"JOIN {source_sql(conn, provider + '_agent_sessions')} s ON s.id = r.{provider}_session_id"
    )


def _compaction_sources(conn: Any) -> tuple[str, str]:
    records = source_sql(conn, "codex_session_record")
    parts = source_sql(conn, "codex_session_record_part")
    compactions = source_sql(conn, "codex_session_compaction")
    head = "SELECT s.id, s.native_session_id, s.provider, r.line, r.occurred_at, "
    tail = (
        f"JOIN {records} r ON r.id = c.record_id "
        f"JOIN {source_sql(conn, 'codex_agent_sessions')} s ON s.id = r.codex_session_id "
    )
    summary = (
        head + "'summary', NULL, c.summary_message, 'compaction_summary', c.id, "
        "'summary_message', r.id, s.transcript_path, r.byte_start, r.byte_length, NULL, "
        f"r.occurred_at, s.state FROM {compactions} c " + tail +
        f"WHERE NOT EXISTS (SELECT 1 FROM {parts} p "
        "WHERE p.record_id = r.id AND p.value = c.summary_message)"
    )
    messages = (
        head + "'replacement', NULL, m.value, 'compaction_message', m.id, 'value', r.id, "
        "s.transcript_path, r.byte_start, r.byte_length, m.message_index, r.occurred_at, s.state "
        f"FROM {source_sql(conn, 'codex_session_compaction_message')} m "
        f"JOIN {compactions} c ON c.id = m.compaction_id " + tail +
        f"WHERE NOT EXISTS (SELECT 1 FROM {parts} p "
        f"JOIN {records} held ON held.id = p.record_id "
        "WHERE held.id = m.codex_session_record_id AND held.codex_session_id = s.id "
        "AND p.value LIKE ? ESCAPE '\\')"
    )
    return summary, messages


def _subagent_source(conn: Any) -> str:
    outputs = source_sql(conn, "claude_session_subagent_output")
    fields = " UNION ALL ".join(
        f"SELECT id, subagent_id, output_kind, output_index, '{field}' AS source_field, "
        f"{field} AS value FROM {outputs}" for field in _OUTPUT_FIELDS)
    return (
        "SELECT s.id, s.native_session_id, s.provider, a.result_line, r.occurred_at, "
        "o.output_kind, NULL, o.value, 'subagent_output', o.id, o.source_field, r.id, "
        "s.transcript_path, r.byte_start, r.byte_length, o.output_index, "
        "COALESCE(r.occurred_at, s.last_seen_at), s.state "
        f"FROM ({fields}) o JOIN {source_sql(conn, 'claude_session_subagent')} a ON a.id = o.subagent_id "
        f"JOIN {source_sql(conn, 'claude_agent_sessions')} s ON s.id = a.claude_session_id "
        f"LEFT JOIN {source_sql(conn, 'claude_session_record')} r ON r.claude_session_id = s.id "
        "AND r.line = a.result_line"
    )


def search_retained(conn: Any, planes: list[str], text: str, session_id: str | None,
                    state: str | None, limit: int) -> list[dict[str, Any]]:
    """Return one global bound, ordered by source time and physical line.

    Claude result rows without record timestamps use session activity only for sorting; the
    returned timestamp stays NULL. Output rows are the writer's current result projection.
    """
    pattern = "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    clause, values = "value LIKE ? ESCAPE '\\'", [pattern]
    if session_id:
        selector, parameter_count = group_reads.search_clause(conn)
        clause += " AND " + selector
        values.extend([session_id] * parameter_count)
    if state is not None:
        clause += " AND " + group_reads.search_state_clause(conn)
        values.append(state)
    sources: list[tuple[str, tuple[str, ...]]] = [(_record_source(conn, provider), ()) for provider in planes]
    if "codex" in planes:
        summary, messages = _compaction_sources(conn)
        sources.extend(((summary, ()), (messages, (pattern,))))
    if "claude" in planes:
        sources.append((_subagent_source(conn), ()))
    order = ", ".join(f"{column} DESC" for column in _ORDER)
    matches = []
    for source, source_values in sources:
        sql = (f"WITH retained ({', '.join(_COLUMNS)}) AS ({source}) "
               f"SELECT * FROM retained WHERE {clause} ORDER BY {order} LIMIT ?")
        parameters = (*source_values, *values, limit)
        matches.extend(dict(zip(_COLUMNS, row)) for row in conn.execute(sql, parameters))
    matches.sort(key=lambda row: tuple(
        (row[key] or 0) if key in ("line", "part_index") else str(row[key] or "")
        for key in _ORDER), reverse=True)
    result = [{key: value for key, value in row.items() if key not in ("sort_at", "state")}
              for row in matches[:limit]]
    return group_reads.annotate(conn, result)


__all__ = ["search_retained"]
