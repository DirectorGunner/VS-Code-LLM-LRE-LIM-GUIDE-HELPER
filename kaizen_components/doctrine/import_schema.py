"""Immutable source provenance for revisions admitted without their originating database."""

IMPORT_TABLES = ("doctrine_import_origin",)
IMPORT_REFERENCES = [("doctrine_import_origin", "revision_id", "doctrine_revision", "id")]
IMPORT_DDL = ["""
    CREATE TABLE IF NOT EXISTS doctrine_import_origin (
        revision_id TEXT PRIMARY KEY,
        source_path TEXT NOT NULL,
        source_sha256 TEXT NOT NULL CHECK (length(source_sha256)=64),
        predecessor_json TEXT NOT NULL CHECK (json_valid(predecessor_json)),
        provenance_json TEXT NOT NULL CHECK (json_valid(provenance_json)),
        created_at TEXT NOT NULL
    )
"""]
for _event in ("UPDATE", "DELETE"):
    IMPORT_DDL.append(f"""
        CREATE TRIGGER IF NOT EXISTS doctrine_import_origin_no_{_event.lower()}
        BEFORE {_event} ON doctrine_import_origin
        BEGIN SELECT RAISE(ABORT, 'imported source provenance is immutable'); END
    """)
