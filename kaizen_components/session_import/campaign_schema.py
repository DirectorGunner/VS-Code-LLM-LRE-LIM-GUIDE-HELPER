"""Campaign-only copies of provider evidence shapes and typed relocation receipts."""

from __future__ import annotations

from kaizen_components.message_display import text

import re
import sqlite3

from .claude_code.schema import CLAUDE_SESSION_DDL, CLAUDE_SESSION_REFERENCES
from .codex.schema import CODEX_SESSION_DDL, CODEX_SESSION_REFERENCES
from .storage import PROVIDER_TABLES, TABLE_MAP

PROVIDER_REFERENCES = {"claude": CLAUDE_SESSION_REFERENCES, "codex": CODEX_SESSION_REFERENCES}
_NAMES = re.compile(r"\b(" + "|".join(TABLE_MAP) + r")\b")
CAMPAIGN_DDL = [_NAMES.sub(lambda match: TABLE_MAP[match[0]], sql)
                for sql in (*CLAUDE_SESSION_DDL, *CODEX_SESSION_DDL)]
CAMPAIGN_TABLES = tuple(TABLE_MAP.values())
CAMPAIGN_REFERENCES = [(TABLE_MAP[child], field, TABLE_MAP.get(parent, parent), key)
                       for refs in PROVIDER_REFERENCES.values() for child, field, parent, key in refs]
RECEIPT_DDL = """CREATE TABLE IF NOT EXISTS reprose_storage_move (
    id TEXT PRIMARY KEY,
    migration_id TEXT NOT NULL,
    provider TEXT NOT NULL CHECK (provider IN ('claude','codex')),
    source_table TEXT NOT NULL,
    target_table TEXT NOT NULL,
    moved_rows INTEGER NOT NULL CHECK (moved_rows >= 0),
    rows_sha256 TEXT NOT NULL CHECK (length(rows_sha256) = 64),
    preview_digest TEXT NOT NULL CHECK (length(preview_digest) = 64),
    created_at TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    model_execution_id TEXT,
    machine_id_hash TEXT NOT NULL CHECK (length(machine_id_hash) = 64),
    creator_kind TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')),
    UNIQUE (migration_id, source_table)
)"""


def ensure_campaign_schema(conn, provider):
    """Validate existing objects before adding only the selected campaign evidence tables."""
    from .schema_admission import _check_write_table, _columns, _unique_keys

    tables = tuple(TABLE_MAP[name] for name in PROVIDER_TABLES[provider])
    declarations = dict(zip(CAMPAIGN_TABLES, CAMPAIGN_DDL))
    probe = sqlite3.connect(":memory:")
    try:
        for table in tables:
            probe.execute(declarations[table])
            expected = (_columns(probe, table), _unique_keys(probe, table))
            if conn.execute(f"PRAGMA table_info({table})").fetchall():
                _check_write_table(conn, table, expected, provider)
            conn.execute(declarations[table])
            _check_write_table(conn, table, expected, provider)
            if _columns(conn, table) != expected[0]:
                from .schema_admission import _deny

                _deny("DENIED_SCHEMA_DRIFT", provider, table=table, reason=text('runtime.manage.session_intake.schema.campaign_columns'))
    finally:
        probe.close()


def ensure_receipt_schema(conn):
    """Refuse altered audit targets before recording any migration receipt."""
    from .schema_admission import _check_write_table, _columns, _unique_keys

    table = "reprose_storage_move"
    probe = sqlite3.connect(":memory:")
    try:
        probe.execute(RECEIPT_DDL)
        expected = (_columns(probe, table), _unique_keys(probe, table))
        if conn.execute(f"PRAGMA table_info({table})").fetchall():
            _check_write_table(conn, table, expected, "campaign")
        conn.execute(RECEIPT_DDL)
        _check_write_table(conn, table, expected, "campaign")
    finally:
        probe.close()
