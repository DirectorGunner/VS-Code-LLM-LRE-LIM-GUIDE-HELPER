"""Logical campaign views retaining original transcript identities and locators."""

from __future__ import annotations

from .group_schema import groups_present
from .storage import source_sql

MEMBER_LIMIT = 50
TIMELINE_LIMIT = 1000


def ungrouped(conn, provider, alias=""):
    if not groups_present(conn):
        return "1=1"
    prefix = alias + "." if alias else ""
    return ("NOT EXISTS (SELECT 1 FROM provider_session_member gm "
            f"WHERE gm.{provider}_session_id={prefix}id)")


def membership_source(conn, planes, state=None):
    sources = []
    values = []
    for provider in planes:
        clause = " WHERE s.state=?" if state else ""
        sources.append(
            "SELECT m.group_id,s.id,s.native_session_id,s.provider,s.transcript_path,s.state,"
            "s.first_seen_at,s.last_seen_at,s.record_count,s.observed_byte_length,s.verified_prefix_bytes "
            f"FROM provider_session_member m JOIN {source_sql(conn, provider + '_agent_sessions')} s "
            f"ON s.id=m.{provider}_session_id{clause}")
        if state:
            values.append(state)
    return " UNION ALL ".join(sources), values


def summaries(conn, planes, state=None, ids=None):
    if not groups_present(conn):
        return []
    source, values = membership_source(conn, planes)
    clause = ""
    if ids is not None:
        if not ids:
            return []
        clause = " WHERE g.id IN (" + ",".join("?" for _ in ids) + ")"
        values.extend(ids)
    cursor = conn.execute(
        "WITH members AS (" + source + ") SELECT g.id,g.title,g.campaign_path,g.evidence_ref,"
        "MIN(m.first_seen_at) AS first_seen_at,MAX(m.last_seen_at) AS last_seen_at,"
        "SUM(m.record_count) AS record_count,SUM(m.observed_byte_length) AS observed_byte_length,"
        "SUM(m.verified_prefix_bytes) AS verified_prefix_bytes,COUNT(*) AS transcript_count,"
        "GROUP_CONCAT(DISTINCT m.provider) AS providers "
        "FROM provider_session_group g JOIN members m ON m.group_id=g.id" + clause + " GROUP BY g.id", values)
    states = group_states(conn)
    rows = []
    for raw in cursor.fetchall():
        row = dict(zip((column[0] for column in cursor.description), raw))
        row["state"] = states[row["id"]]
        if state and row["state"] != state:
            continue
        row["providers"] = sorted(row["providers"].split(","))
        row.update(kind="campaign", logical_session_id=row["id"], native_session_id=None,
                   provider=row["providers"][0] if len(row["providers"]) == 1 else "mixed",
                   transcript_path=None)
        rows.append(row)
    return rows


def totals(conn, planes, state, transcript_totals):
    if not groups_present(conn):
        return dict(transcript_totals)
    groups = summaries(conn, planes, state)
    counts = {}
    for provider in planes:
        provider_groups = summaries(conn, [provider], state)
        counts[provider] = transcript_totals[provider] - member_count(conn, [provider], state) + len(provider_groups)
    counts["all"] = transcript_totals["all"] - member_count(conn, planes, state) + len(groups)
    return counts


def annotate(conn, rows):
    present = groups_present(conn)
    cache = {}
    for row in rows:
        provider = row["provider"]
        source_id = row.get("session_id", row.get("id"))
        key = provider, source_id
        if key not in cache:
            group = conn.execute(
                f"SELECT group_id FROM provider_session_member WHERE {provider}_session_id=?",
                (source_id,)).fetchone() if present else None
            cache[key] = group[0] if group else None
        row["logical_session_id"] = cache[key] or source_id
        row["campaign_group_id"] = cache[key]
    return rows


def detail(conn, planes, ids, state, timeline):
    groups = summaries(conn, planes, state, ids)
    source, values = membership_source(conn, planes)
    for group in groups:
        cursor = conn.execute("WITH members AS (" + source + ") SELECT * FROM members "
                              "WHERE group_id=? ORDER BY first_seen_at,provider,native_session_id LIMIT ?",
                              (*values, group["id"], MEMBER_LIMIT))
        group["members"] = [dict(zip((column[0] for column in cursor.description), raw))
                            for raw in cursor.fetchall()]
        group["members_truncated"] = group["transcript_count"] > MEMBER_LIMIT
        if timeline:
            group["timeline"] = _timeline(conn, planes, group["id"], None)
            group["timeline_limit"] = TIMELINE_LIMIT
            group["timeline_truncated"] = group["record_count"] > TIMELINE_LIMIT
            group["timeline_order"] = "time_merge_preserving_source_line_order"
    return groups


def _timeline(conn, planes, group_id, state):
    sources, values = [], []
    for provider in planes:
        clause = " AND s.state=?" if state else ""
        sources.append(
            "SELECT s.id AS source_session_id,s.native_session_id,s.provider,s.transcript_path,"
            "r.id AS record_id,r.line,r.occurred_at,r.native_type,r.kaizen_family,r.byte_start,r.byte_length,"
            "MAX(COALESCE(julianday(NULLIF(r.occurred_at,'')),julianday(s.first_seen_at),0)) "
            "OVER (PARTITION BY s.id ORDER BY r.line ROWS UNBOUNDED PRECEDING) AS sort_at "
            f"FROM provider_session_member m JOIN {source_sql(conn, provider + '_agent_sessions')} s "
            f"ON s.id=m.{provider}_session_id JOIN {source_sql(conn, provider + '_session_record')} r "
            f"ON r.{provider}_session_id=s.id WHERE m.group_id=?" + clause)
        values.append(group_id)
        if state:
            values.append(state)
    cursor = conn.execute("SELECT * FROM (" + " UNION ALL ".join(sources) +
                          ") ORDER BY sort_at,provider,native_session_id,line LIMIT ?", (*values, TIMELINE_LIMIT))
    return [{key: value for key, value in zip((column[0] for column in cursor.description), raw) if key != "sort_at"}
            for raw in cursor.fetchall()]


def search_clause(conn):
    if not groups_present(conn):
        return "(session_id = ? OR native_session_id = ?)", 2
    return ("(session_id = ? OR native_session_id = ? OR session_id IN ("
            "SELECT COALESCE(claude_session_id,codex_session_id) FROM provider_session_member WHERE group_id=?))", 3)


def member_count(conn, planes, state):
    source, values = membership_source(conn, planes, state)
    return conn.execute("SELECT COUNT(*) FROM (" + source + ")", values).fetchone()[0]


def _state_source(conn):
    return ("SELECT m.group_id,CASE WHEN MAX(COALESCE(c.state,x.state)='active') "
            "THEN 'active' ELSE 'sealed' END AS logical_state FROM provider_session_member m "
            f"LEFT JOIN {source_sql(conn, 'claude_agent_sessions')} c ON c.id=m.claude_session_id "
            f"LEFT JOIN {source_sql(conn, 'codex_agent_sessions')} x ON x.id=m.codex_session_id GROUP BY m.group_id")


def group_states(conn):
    return dict(conn.execute(_state_source(conn)).fetchall())


def search_state_clause(conn):
    if not groups_present(conn):
        return "state = ?"
    return ("COALESCE((SELECT gs.logical_state FROM provider_session_member gm JOIN (" +
            _state_source(conn) + ") gs ON gs.group_id=gm.group_id "
            "WHERE COALESCE(gm.claude_session_id,gm.codex_session_id)=session_id),state) = ?")
