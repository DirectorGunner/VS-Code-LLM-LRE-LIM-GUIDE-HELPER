"""Logical campaign runs and verified membership over retained provider transcripts."""

from __future__ import annotations

_PROVENANCE = """
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL CHECK (length(machine_id_hash) = 64),
        creator_kind TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool'))
"""

GROUP_DDL = [
    f"""CREATE TABLE IF NOT EXISTS provider_session_group (
        id TEXT PRIMARY KEY,
        campaign_path TEXT NOT NULL UNIQUE CHECK (length(campaign_path) BETWEEN 1 AND 2048),
        title TEXT NOT NULL CHECK (length(title) BETWEEN 1 AND 512),
        evidence_ref TEXT NOT NULL CHECK (length(evidence_ref) BETWEEN 1 AND 16384),
        created_at TEXT NOT NULL,
        {_PROVENANCE}
    )""",
    f"""CREATE TABLE IF NOT EXISTS provider_session_member (
        id TEXT PRIMARY KEY,
        group_id TEXT NOT NULL,
        provider TEXT NOT NULL CHECK (provider IN ('claude','codex')),
        claude_session_id TEXT UNIQUE,
        codex_session_id TEXT UNIQUE,
        verified_prefix_bytes INTEGER NOT NULL CHECK (verified_prefix_bytes >= 0),
        verified_prefix_sha256 TEXT NOT NULL CHECK (length(verified_prefix_sha256) = 64),
        created_at TEXT NOT NULL,
        {_PROVENANCE},
        CHECK ((provider = 'claude' AND claude_session_id IS NOT NULL AND codex_session_id IS NULL)
            OR (provider = 'codex' AND codex_session_id IS NOT NULL AND claude_session_id IS NULL))
    )""",
    "CREATE INDEX IF NOT EXISTS provider_session_member_group ON provider_session_member(group_id)",
]
GROUP_TABLES = ("provider_session_group", "provider_session_member")
GROUP_REFERENCES = [
    ("provider_session_member", "group_id", "provider_session_group", "id"),
    ("provider_session_member", "claude_session_id", "reprose_claude_source", "id"),
    ("provider_session_member", "codex_session_id", "reprose_codex_source", "id"),
]


def groups_present(conn) -> bool:
    """An absent grouping plane is an empty grouping set for read-only consumers."""
    # A table-info probe also works through the test-prefixed fixture adapter.
    return bool(conn.execute("PRAGMA table_info(provider_session_group)").fetchall())


def validate_groups(conn) -> None:
    """Validate the authoritative membership objects without creating or changing them."""
    import sqlite3

    from .schema_admission import _check_write_table, _columns, _unique_keys

    declared = sqlite3.connect(":memory:")
    try:
        for sql in GROUP_DDL:
            declared.execute(sql)
        for table in GROUP_TABLES:
            _check_write_table(conn, table, (_columns(declared, table),
                               _unique_keys(declared, table)), "campaign")
    finally:
        declared.close()


def ensure_groups(conn) -> None:
    """Apply only this additive plane and validate it inside its owning transaction."""
    import sqlite3

    from .schema_admission import _check_write_table, _columns, _unique_keys

    declared = sqlite3.connect(":memory:")
    try:
        for sql in GROUP_DDL:
            declared.execute(sql)
        for table in GROUP_TABLES:
            # Reject divergent existing objects before issuing any index DDL.
            if conn.execute(f"PRAGMA table_info({table})").fetchall():
                _check_write_table(conn, table, (_columns(declared, table),
                                   _unique_keys(declared, table)), "campaign")
        for sql in GROUP_DDL:
            conn.execute(sql)
        for table in GROUP_TABLES:
            _check_write_table(conn, table, (_columns(declared, table),
                               _unique_keys(declared, table)), "campaign")
    finally:
        declared.close()
