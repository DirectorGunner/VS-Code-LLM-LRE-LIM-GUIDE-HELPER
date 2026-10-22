"""Preserve the resolution of Codex's optional cross-record compaction links."""

from kaizen_components.message_display import text

from .storage import source_sql


def _links(conn, where, params):
    messages = source_sql(conn, "codex_session_compaction_message")
    return conn.execute(
        "SELECT m.id,m.codex_session_record_id,COALESCE(o.id,c.id) "
        f"FROM {messages} m LEFT JOIN codex_session_record o ON o.id=m.codex_session_record_id "
        "LEFT JOIN reprose_codex_record c ON c.id=m.codex_session_record_id "
        f"WHERE {where} ORDER BY m.id", params).fetchall()


def capture_links(conn, selected, params):
    """Include moved messages and retained messages that point to moving records."""
    return _links(conn,
        "m.id IN (SELECT id FROM codex_session_compaction_message "
        f"WHERE {selected['codex_session_compaction_message']}) OR "
        "m.codex_session_record_id IN (SELECT id FROM codex_session_record "
        f"WHERE {selected['codex_session_record']})", params + params)


def verify_links(conn, before):
    from .campaign_move import deny

    for offset in range(0, len(before), 400):
        expected = before[offset:offset + 400]
        identities = tuple(row[0] for row in expected)
        observed = _links(conn, "m.id IN (" + ",".join("?" for _ in identities) + ")", identities)
        if observed != expected:
            deny(text('runtime.manage.session_intake.move.compaction'), table="codex_session_compaction_message")
