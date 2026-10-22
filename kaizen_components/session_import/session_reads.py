"""Bounded reads over the provider session plane: ``check`` and ``search``.

``check`` is the rich read verb, every argument named in its help. ``search`` answers the question
``check`` cannot, which is which session said a given thing, and is the reason to import at all.

Both are pure reads. ``--drift`` compares file lengths with verified prefix lengths; it does not
read transcript contents or prove that an equal-length prefix is unchanged.
"""

from __future__ import annotations

from kaizen_components.language_text import flag, word

import os
from typing import Any, NoReturn

from ..db import read_retry
from ..denials import KaizenDenied
from .parsers import PROVIDERS
from .session_search import search_retained
from .storage import source_sql
from . import group_reads

MAX_SESSION_IDS = 42
DEFAULT_LIMIT = 50
SESSION_TABLES = {"claude": "claude_agent_sessions", "codex": "codex_agent_sessions"}
RECORD_TABLES = {"claude": "claude_session_record", "codex": "codex_session_record"}
SESSION_KEYS = {"claude": "claude_session_id", "codex": "codex_session_id"}
SESSION_STATES = ("active", "sealed")
_SUMMARY = ("id", "native_session_id", "provider", "transcript_path", "state", "first_seen_at",
            "last_seen_at", "record_count", "observed_byte_length", "verified_prefix_bytes")
_RELATIONSHIPS = {"claude": ("parent_session_id", "agent_id"),
                  "codex": ("root_session_id", "parent_thread_id")}


def _deny(code: str, **fields: Any) -> NoReturn:
    raise KaizenDenied(code, fields, exit_code=2)


def _planes(provider: Any) -> list[str]:
    if provider is None:
        return list(PROVIDERS)
    if provider not in PROVIDERS:
        _deny("DENIED_IMPORT_PROVIDER_UNKNOWN", provider=provider, allowed=list(PROVIDERS),
              required_action=word('runtime.manage.session.provider_unknown', value=f"{', '.join(PROVIDERS)}", flag_provider=flag('--provider')))
    return [str(provider)]


def _session_ids(value: Any) -> list[str]:
    ids = [item.strip() for item in str(value).split(",") if item.strip()]
    if not ids:
        _deny("DENIED_SESSION_ID_REQUIRED",
              required_action=word('runtime.manage.session.ids_required', flag_by_session_id=flag('--by_session_id')))
    if len(ids) > MAX_SESSION_IDS:
        _deny("DENIED_SESSION_ID_LIMIT", supplied=len(ids), maximum=MAX_SESSION_IDS,
              required_action=word('runtime.manage.session.ids_limit', MAX_SESSION_IDS=f'{MAX_SESSION_IDS}'))
    return ids


def _rows(conn: Any, sql: str, values: tuple, columns: tuple[str, ...]) -> list[dict[str, Any]]:
    return [dict(zip(columns, row)) for row in conn.execute(sql, values).fetchall()]


def _child_counts(conn: Any, provider: str, session_id: str) -> dict[str, int]:
    """Row counts per child table for one session, which is what makes coverage visible.

    Every table on the plane is counted, including the grandchildren that reach the session only
    through a parent. The join path is walked from the declared reference map rather than listed
    here, so a table added to the plane is counted without editing this read.
    """
    from .schema import SESSION_IMPORT_REFERENCES, SESSION_IMPORT_TABLES

    key = SESSION_KEYS[provider]
    # One parent per table, the link that leads toward the session. A table can declare more than
    # one reference; `import_attempt` is lineage, not containment, so it never wins.
    parents = {
        child: (column, parent)
        for child, column, parent, _ in SESSION_IMPORT_REFERENCES
        if parent.startswith(provider)
    }
    counts: dict[str, int] = {}
    for table in SESSION_IMPORT_TABLES:
        if not table.startswith(f"{provider}_session"):
            continue
        sql = _count_sql(conn, table, parents, key)
        if sql is not None:
            counts[table] = int(conn.execute(sql, (session_id,)).fetchone()[0])
    return counts


def _count_sql(conn: Any, table: str, parents: dict[str, tuple[str, str]], key: str) -> str | None:
    """Build the count query for one table by walking its parents up to the session.

    Returns ``None`` when no parent chain reaches the session, which means the table is not
    session-scoped and has nothing to report for one session.
    """
    joins: list[str] = []
    current, alias = table, "t0"
    for depth in range(1, 5):
        column, parent = parents.get(current, ("", ""))
        if not parent:
            return None
        if column == key:
            return (f"SELECT COUNT(*) FROM {source_sql(conn, table)} t0 {' '.join(joins)} "
                    f"WHERE {alias}.{column} = ?")
        next_alias = f"t{depth}"
        joins.append(f"JOIN {source_sql(conn, parent)} {next_alias} ON {next_alias}.id = {alias}.{column}")
        current, alias = parent, next_alias
    return None


def _by_session(conn: Any, planes: list[str], ids: list[str],
                timeline: bool, state: str | None) -> list[dict[str, Any]]:
    markers = ", ".join("?" for _ in ids)
    found = []
    for provider in planes:
        columns = (*_SUMMARY, *_RELATIONSHIPS[provider])
        clause = " AND state = ?" if state else ""
        values = (*ids, *ids, state) if state else (*ids, *ids)
        for row in _rows(
            conn,
            f"SELECT {', '.join(columns)} FROM {source_sql(conn, SESSION_TABLES[provider])} "
            f"WHERE (id IN ({markers}) OR native_session_id IN ({markers})){clause}",
            values, columns,
        ):
            row["row_counts"] = _child_counts(conn, provider, str(row["id"]))
            if timeline:
                row["timeline"] = _timeline(conn, provider, str(row["id"]))
            found.append(row)
    group_reads.annotate(conn, found)
    return found + group_reads.detail(conn, planes, ids, state, timeline)


def _timeline(conn: Any, provider: str, session_id: str) -> list[dict[str, Any]]:
    """Physical source order, retaining provider-specific thread and ordinal metadata."""
    key = SESSION_KEYS[provider]
    if provider == "claude":
        columns = ("line", "occurred_at", "native_type", "kaizen_family", "uuid", "parent_uuid",
                   "model")
    else:
        columns = ("line", "occurred_at", "native_type", "native_payload_type", "kaizen_family",
                   "turn_id", "ordinal", "model")
    return _rows(
        conn,
        f"SELECT {', '.join(columns)} FROM {source_sql(conn, RECORD_TABLES[provider])} WHERE {key} = ? "
        "ORDER BY line", (session_id,), columns)


def _recent(conn: Any, planes: list[str], count: int, state: str | None) -> list[dict[str, Any]]:
    clause, values = "", ()
    if state:
        clause, values = " AND state = ?", (state,)
    found = []
    for provider in planes:
        columns = (*_SUMMARY, *_RELATIONSHIPS[provider])
        found.extend(_rows(
            conn,
            f"SELECT {', '.join(columns)} FROM {SESSION_TABLES[provider]} s "
            f"WHERE {group_reads.ungrouped(conn, provider, 's')}{clause} "
            "ORDER BY first_seen_at DESC, id DESC LIMIT ?", (*values, count), columns))
    group_reads.annotate(conn, found)
    found.extend(group_reads.summaries(conn, planes, state))
    found.sort(key=lambda row: (str(row["first_seen_at"] or ""), str(row["id"])), reverse=True)
    return found[:count]


def _transcripts(conn: Any, planes: list[str], state: str | None) -> list[dict[str, Any]]:
    """Every registered transcript beside its current on-disk length. Feeds ``--drift``."""
    columns = ("id", "native_session_id", "provider", "transcript_path", "verified_prefix_bytes")
    clause, values = (" WHERE state = ?", (state,)) if state else ("", ())
    found = []
    for provider in planes:
        for row in _rows(conn, f"SELECT {', '.join(columns)} FROM {source_sql(conn, SESSION_TABLES[provider])}"
                               f"{clause} ORDER BY transcript_path", values, columns):
            row["current_byte_length"] = _current_length(str(row["transcript_path"]))
            found.append(row)
    return found


def _current_length(path: str) -> int | None:
    try:
        return os.path.getsize(path)
    except OSError:
        return None


def _drift(conn: Any, planes: list[str], state: str | None) -> dict[str, Any]:
    """Where the control database and the provider records disagree.

    Today that means a transcript longer than its verified prefix, a transcript shorter than it,
    which is a rewrite rather than an append, and a transcript that is no longer readable.
    """
    grown, shrunk, missing = [], [], []
    for entry in _transcripts(conn, planes, state):
        current = entry["current_byte_length"]
        verified = int(entry["verified_prefix_bytes"] or 0)
        summary = {key: entry[key] for key in
                   ("id", "native_session_id", "provider", "transcript_path")}
        summary.update({"verified_prefix_bytes": verified, "current_byte_length": current})
        if current is None:
            missing.append(summary)
        elif current > verified:
            grown.append({**summary, "grown_bytes": current - verified})
        elif current < verified:
            shrunk.append({**summary, "lost_bytes": verified - current})
    return {"grown": grown, "shrunk": shrunk, "unreadable": missing,
            "drifted_count": len(grown) + len(shrunk) + len(missing)}


def _totals(conn: Any, planes: list[str], state: str | None) -> dict[str, int]:
    clause, values = "", ()
    if state:
        clause, values = " WHERE state = ?", (state,)
    totals = {provider: int(conn.execute(
        f"SELECT COUNT(*) FROM {source_sql(conn, SESSION_TABLES[provider])}{clause}", values).fetchone()[0])
        for provider in planes}
    totals["all"] = sum(totals.values())
    return totals


def check_provider_sessions(payload: dict[str, Any]) -> dict[str, Any]:
    """The rich read. Every argument composes with ``--provider`` and ``--in_state``."""
    planes = _planes(payload.get("provider"))
    state = payload.get("in_state")
    if state is not None and state not in SESSION_STATES:
        _deny("DENIED_SESSION_STATE_UNKNOWN", in_state=state, allowed=list(SESSION_STATES),
              required_action=word('runtime.manage.session.check_state', value=f"{', '.join(SESSION_STATES)}", flag_in_state=flag('--in_state')))
    recent = payload.get("list_recent")
    if recent is not None:
        try:
            recent = int(recent)
        except (TypeError, ValueError, OverflowError):
            recent = 0
        if recent <= 0:
            _deny("DENIED_RECENT_LIMIT", list_recent=payload["list_recent"],
                  required_action=word('runtime.manage.session.recent_limit'))
    timeline = bool(payload.get("timeline", False))
    result: dict[str, Any] = {"status": "OK", "providers": planes}

    def reader(conn: Any) -> dict[str, Any]:
        asked = False
        if payload.get("by_session_id"):
            asked = True
            found = _by_session(conn, planes, _session_ids(payload["by_session_id"]), timeline, state)
            result["sessions"] = found
            result["found"] = len(found)
        elif timeline:
            _deny("DENIED_TIMELINE_TARGET_REQUIRED",
                  required_action=word('runtime.manage.session.timeline_target', flag_by_session_id=flag('--by_session_id')))
        if recent is not None:
            asked = True
            result["recent"] = _recent(conn, planes, recent, state)
        if payload.get("drift"):
            asked = True
            result["drift"] = _drift(conn, planes, state)
        if payload.get("total") or not asked:
            result["transcript_totals"] = _totals(conn, planes, state)
            result["totals"] = group_reads.totals(conn, planes, state, result["transcript_totals"])
        return result

    return read_retry(reader)


def search_provider_sessions(payload: dict[str, Any]) -> dict[str, Any]:
    """Literal search of parts, retained compaction text, and current Claude result fields.

    Results include source-table row identities, transcript paths, physical lines, and available
    byte locators. Linked compaction copies are suppressed; one bound covers all source kinds.
    """
    text = payload.get("search_text")
    if not isinstance(text, str) or not text.strip():
        _deny("DENIED_SEARCH_TEXT_REQUIRED",
              required_action=word('runtime.manage.session.search_text', flag_query=flag('--query')))
    planes = _planes(payload.get("provider"))
    session_id = payload.get("by_session_id")
    state = payload.get("state")
    if state is not None and state not in SESSION_STATES:
        _deny("DENIED_SESSION_STATE_UNKNOWN", state=state, allowed=list(SESSION_STATES),
              required_action=word('runtime.manage.session.search_state', value=f"{', '.join(SESSION_STATES)}", flag_status=flag('--status')))
    limit = int(payload["limit"]) if payload.get("limit") is not None else DEFAULT_LIMIT
    if limit <= 0:
        _deny("DENIED_SEARCH_LIMIT", limit=limit,
              required_action=word('runtime.manage.session.search_limit'))

    def reader(conn: Any) -> dict[str, Any]:
        matches = search_retained(conn, planes, text.strip(), session_id, state, limit)
        return {"status": "OK", "search_text": text.strip(), "providers": planes,
                "matches": matches, "count": len(matches),
                "limit": limit}

    return read_retry(reader)


__all__ = ["check_provider_sessions", "search_provider_sessions"]
