"""Immutable reference edges bind permanent identities and optional exact historical revisions."""

REFERENCE_DDL = [
    """
    CREATE TABLE IF NOT EXISTS doctrine_reference (
        owner_revision_id TEXT NOT NULL,
        reference_order INTEGER NOT NULL CHECK (reference_order >= 1),
        target_entity_id TEXT NOT NULL,
        target_revision_id TEXT,
        target_revision_sha256 TEXT,
        PRIMARY KEY (owner_revision_id, reference_order),
        CHECK ((target_revision_id IS NULL) = (target_revision_sha256 IS NULL))
    )
    """,
    """
    CREATE TRIGGER IF NOT EXISTS doctrine_reference_insert_target
    BEFORE INSERT ON doctrine_reference
    WHEN NOT EXISTS (
        SELECT 1 FROM doctrine_revision r JOIN doctrine_entity owner ON owner.id = r.entity_id
        JOIN doctrine_entity target ON target.id = NEW.target_entity_id
        WHERE r.id = NEW.owner_revision_id AND owner.namespace_id = target.namespace_id
          AND owner.audience = target.audience)
      OR (NEW.target_revision_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM doctrine_revision WHERE id = NEW.target_revision_id
          AND entity_id = NEW.target_entity_id AND revision_sha256 = NEW.target_revision_sha256))
    BEGIN SELECT RAISE(ABORT, 'reference target must match its identity and namespace'); END
    """,
]

for _event in ("UPDATE", "DELETE"):
    REFERENCE_DDL.append(f"""
        CREATE TRIGGER IF NOT EXISTS doctrine_reference_no_{_event.lower()}
        BEFORE {_event} ON doctrine_reference
        BEGIN SELECT RAISE(ABORT, 'authored reference edges are immutable'); END
    """)

REFERENCE_TABLES = ("doctrine_reference",)
REFERENCE_LINKS = [
    ("doctrine_reference", "owner_revision_id", "doctrine_revision", "id"),
    ("doctrine_reference", "target_entity_id", "doctrine_entity", "id"),
    ("doctrine_reference", "target_revision_id", "doctrine_revision", "id"),
]
