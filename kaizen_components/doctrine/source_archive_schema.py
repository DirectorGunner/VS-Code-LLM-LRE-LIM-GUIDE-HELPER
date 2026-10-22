"""Immutable private source archives remain retrievable after active source retirement."""

SOURCE_ARCHIVE_TABLES = ("doctrine_source_archive",)
SOURCE_ARCHIVE_DDL = ["""
    CREATE TABLE IF NOT EXISTS doctrine_source_archive (
        id TEXT PRIMARY KEY,
        request_id TEXT NOT NULL UNIQUE,
        kind TEXT NOT NULL,
        payload_json TEXT NOT NULL CHECK (json_valid(payload_json)),
        payload_sha256 TEXT NOT NULL CHECK (length(payload_sha256)=64),
        created_at TEXT NOT NULL
    )
"""]
for _event in ("UPDATE", "DELETE"):
    SOURCE_ARCHIVE_DDL.append(f"""
        CREATE TRIGGER IF NOT EXISTS doctrine_source_archive_no_{_event.lower()}
        BEFORE {_event} ON doctrine_source_archive
        BEGIN SELECT RAISE(ABORT, 'source archives are immutable'); END
    """)
