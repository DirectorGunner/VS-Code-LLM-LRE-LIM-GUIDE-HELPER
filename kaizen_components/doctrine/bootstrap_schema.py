"""Synced BOOTSTRAP.md generations and their sections, immutable once written; renders read the newest."""

from .authoring_schema import _digest

BOOTSTRAP_TABLES = ("bootstrap_sync", "bootstrap_section")
BOOTSTRAP_REFERENCES = [("bootstrap_section", "sync_id", "bootstrap_sync", "sync_id")]
BOOTSTRAP_DDL = [
    f"""
    CREATE TABLE IF NOT EXISTS bootstrap_sync (
        sync_id TEXT PRIMARY KEY CHECK (length(sync_id) > 0),
        namespace_id TEXT NOT NULL CHECK (length(namespace_id) > 0),
        path TEXT NOT NULL CHECK (length(path) > 0),
        {_digest('file_sha256')},
        content TEXT NOT NULL,
        created_at TEXT NOT NULL CHECK (length(created_at) > 0),
        authorization_kind TEXT NOT NULL CHECK (authorization_kind IN ('scope', 'direct')),
        authorization_ref TEXT NOT NULL CHECK (length(authorization_ref) > 0),
        {_digest('request_sha256')}
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS bootstrap_section (
        sync_id TEXT NOT NULL CHECK (length(sync_id) > 0),
        ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
        heading TEXT NOT NULL,
        targets_json TEXT NOT NULL CHECK (json_valid(targets_json) AND json_type(targets_json) = 'array'),
        body TEXT NOT NULL,
        {_digest('body_sha256')},
        PRIMARY KEY (sync_id, ordinal)
    )
    """,
]
for _table in BOOTSTRAP_TABLES:
    for _event in ("UPDATE", "DELETE"):
        BOOTSTRAP_DDL.append(f"""
            CREATE TRIGGER IF NOT EXISTS {_table}_no_{_event.lower()}
            BEFORE {_event} ON {_table}
            BEGIN SELECT RAISE(ABORT, 'synced template generations are immutable'); END
        """)
