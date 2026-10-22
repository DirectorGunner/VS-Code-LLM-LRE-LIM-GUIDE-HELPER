"""Durable non-reused identity allocation and immutable individual draft receipts."""

DRAFT_DDL = [
    """
    CREATE TABLE IF NOT EXISTS doctrine_identity_counter (
        namespace_id TEXT PRIMARY KEY,
        allocated INTEGER NOT NULL CHECK (allocated >= 1)
    )
    """,
    """
    CREATE TRIGGER IF NOT EXISTS doctrine_identity_counter_increase
    BEFORE UPDATE ON doctrine_identity_counter
    WHEN NEW.namespace_id != OLD.namespace_id OR NEW.allocated != OLD.allocated + 1
    BEGIN SELECT RAISE(ABORT, 'authored identity allocation must increase by one'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS doctrine_identity_counter_no_delete
    BEFORE DELETE ON doctrine_identity_counter
    BEGIN SELECT RAISE(ABORT, 'authored identity counters are permanent'); END
    """,
    """
    CREATE TABLE IF NOT EXISTS doctrine_draft_request (
        request_id TEXT PRIMARY KEY,
        namespace_id TEXT NOT NULL,
        request_sha256 TEXT NOT NULL CHECK (length(request_sha256) = 64),
        entity_id TEXT NOT NULL,
        revision_id TEXT NOT NULL,
        provenance_json TEXT NOT NULL CHECK (json_valid(provenance_json)),
        created_at TEXT NOT NULL
    )
    """,
]
for _event in ("UPDATE", "DELETE"):
    DRAFT_DDL.append(f"""
        CREATE TRIGGER IF NOT EXISTS doctrine_draft_request_no_{_event.lower()}
        BEFORE {_event} ON doctrine_draft_request
        BEGIN SELECT RAISE(ABORT, 'draft request receipts are immutable'); END
    """)

DRAFT_TABLES = ("doctrine_identity_counter", "doctrine_draft_request")
DRAFT_REFERENCES = [
    ("doctrine_draft_request", "entity_id", "doctrine_entity", "id"),
    ("doctrine_draft_request", "revision_id", "doctrine_revision", "id"),
]
