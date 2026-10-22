"""Immutable supplied-file bytes and per-item sync outcomes."""

SYNC_DDL = [
    """
    CREATE TABLE IF NOT EXISTS doctrine_sync_source (
        request_id TEXT PRIMARY KEY,
        namespace_id TEXT NOT NULL,
        audience TEXT NOT NULL CHECK (audience IN ('project','machine')),
        kind TEXT NOT NULL CHECK (kind IN ('rule','definition')),
        source_path TEXT NOT NULL,
        source_bytes BLOB NOT NULL,
        source_sha256 TEXT NOT NULL CHECK (length(source_sha256) = 64),
        request_sha256 TEXT NOT NULL CHECK (length(request_sha256) = 64),
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS doctrine_sync_item (
        request_id TEXT NOT NULL,
        item_number INTEGER NOT NULL CHECK (item_number >= 1),
        packet_start INTEGER NOT NULL CHECK (packet_start >= 0),
        packet_end INTEGER NOT NULL CHECK (packet_end >= packet_start),
        body_start INTEGER,
        body_end INTEGER,
        revision_id TEXT,
        findings_json TEXT NOT NULL CHECK (json_valid(findings_json)),
        PRIMARY KEY (request_id,item_number),
        CHECK ((body_start IS NULL AND body_end IS NULL) OR
               (body_start >= packet_start AND body_end >= body_start AND body_end <= packet_end))
    )
    """,
]
for _table in ("doctrine_sync_source", "doctrine_sync_item"):
    for _event in ("UPDATE", "DELETE"):
        SYNC_DDL.append(f"""
            CREATE TRIGGER IF NOT EXISTS {_table}_no_{_event.lower()}
            BEFORE {_event} ON {_table}
            BEGIN SELECT RAISE(ABORT, 'supplied originals and sync outcomes are immutable'); END
        """)

SYNC_TABLES = ("doctrine_sync_source", "doctrine_sync_item")
SYNC_REFERENCES = [("doctrine_sync_item", "request_id", "doctrine_sync_source", "request_id"),
                     ("doctrine_sync_item", "revision_id", "doctrine_revision", "id")]
