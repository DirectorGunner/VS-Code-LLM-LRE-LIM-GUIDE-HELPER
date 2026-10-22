"""Managed exact item history, independent heads and published document membership."""

TEXT = {
    "immutable": "authored history is immutable",
    "identity": "authored identity cannot change or be removed",
    "lineage": "revision predecessor must be the prior revision of the same entity",
    "head": "head revision must belong to the same entity",
    "membership": "document membership must match item identity, namespace and kind",
}


def _digest(column: str) -> str:
    return f"{column} TEXT NOT NULL CHECK (length({column}) = 64 AND {column} NOT GLOB '*[^0-9a-f]*')"


AUTHORING_DDL = [
    """
    CREATE TABLE IF NOT EXISTS doctrine_entity (
        id TEXT PRIMARY KEY CHECK (length(id) > 0),
        namespace_id TEXT NOT NULL CHECK (length(namespace_id) > 0),
        audience TEXT NOT NULL CHECK (audience IN ('project','machine')),
        kind TEXT NOT NULL CHECK (kind IN ('rule','definition')),
        draft_revision_id TEXT,
        published_revision_id TEXT,
        created_at TEXT NOT NULL,
        CHECK (audience != 'machine' OR kind = 'rule')
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS doctrine_revision (
        id TEXT PRIMARY KEY CHECK (length(id) > 0),
        entity_id TEXT NOT NULL,
        revision_number INTEGER NOT NULL CHECK (revision_number >= 1),
        body TEXT NOT NULL,
        term TEXT NOT NULL,
        metadata_json TEXT NOT NULL CHECK (json_valid(metadata_json) AND json_type(metadata_json) = 'object'),
        placement_json TEXT NOT NULL CHECK (json_valid(placement_json) AND json_type(placement_json) = 'object'),
        {_digest('body_sha256')},
        {_digest('revision_sha256')},
        previous_revision_id TEXT,
        previous_sha256 TEXT,
        created_at TEXT NOT NULL,
        UNIQUE (entity_id, revision_number),
        CHECK ((previous_revision_id IS NULL) = (previous_sha256 IS NULL))
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS doctrine_document (
        id TEXT PRIMARY KEY CHECK (length(id) > 0),
        namespace_id TEXT NOT NULL CHECK (length(namespace_id) > 0),
        audience TEXT NOT NULL CHECK (audience IN ('project','machine')),
        kind TEXT NOT NULL CHECK (kind IN ('rules','definitions','design-reference')),
        published_revision_id TEXT,
        created_at TEXT NOT NULL,
        CHECK (audience != 'machine' OR kind = 'rules')
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS doctrine_document_revision (
        id TEXT PRIMARY KEY CHECK (length(id) > 0),
        document_id TEXT NOT NULL,
        revision_number INTEGER NOT NULL CHECK (revision_number >= 1),
        path TEXT NOT NULL CHECK (length(path) > 0),
        metadata_json TEXT NOT NULL CHECK (json_valid(metadata_json) AND json_type(metadata_json) = 'object'),
        framing_json TEXT NOT NULL CHECK (json_valid(framing_json) AND json_type(framing_json) = 'array'),
        {_digest('file_sha256')},
        {_digest('revision_sha256')},
        previous_revision_id TEXT,
        previous_sha256 TEXT,
        created_at TEXT NOT NULL,
        UNIQUE (document_id, revision_number),
        CHECK ((previous_revision_id IS NULL) = (previous_sha256 IS NULL))
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS doctrine_membership (
        document_revision_id TEXT NOT NULL,
        position INTEGER NOT NULL CHECK (position >= 1),
        entity_id TEXT NOT NULL,
        item_revision_id TEXT NOT NULL,
        PRIMARY KEY (document_revision_id, position),
        UNIQUE (document_revision_id, entity_id)
    )
    """,
]

AUTHORING_TABLES = (
    "doctrine_entity", "doctrine_revision", "doctrine_document",
    "doctrine_document_revision", "doctrine_membership",
)

AUTHORING_REFERENCES = [
    ("doctrine_entity", "draft_revision_id", "doctrine_revision", "id"),
    ("doctrine_entity", "published_revision_id", "doctrine_revision", "id"),
    ("doctrine_revision", "entity_id", "doctrine_entity", "id"),
    ("doctrine_revision", "previous_revision_id", "doctrine_revision", "id"),
    ("doctrine_document", "published_revision_id", "doctrine_document_revision", "id"),
    ("doctrine_document_revision", "document_id", "doctrine_document", "id"),
    ("doctrine_document_revision", "previous_revision_id", "doctrine_document_revision", "id"),
    ("doctrine_membership", "document_revision_id", "doctrine_document_revision", "id"),
    ("doctrine_membership", "entity_id", "doctrine_entity", "id"),
    ("doctrine_membership", "item_revision_id", "doctrine_revision", "id"),
]

for _table in ("doctrine_revision", "doctrine_document_revision", "doctrine_membership"):
    for _event in ("UPDATE", "DELETE"):
        AUTHORING_DDL.append(f"""
            CREATE TRIGGER IF NOT EXISTS {_table}_no_{_event.lower()}
            BEFORE {_event} ON {_table}
            BEGIN SELECT RAISE(ABORT, '{TEXT['immutable']}'); END
        """)

for _parent, _revision, _owner in (
    ("doctrine_entity", "doctrine_revision", "entity_id"),
    ("doctrine_document", "doctrine_document_revision", "document_id"),
):
    for _event in ("UPDATE OF id, namespace_id, audience, kind, created_at", "DELETE"):
        _suffix = _event.split()[0].lower()
        AUTHORING_DDL.append(f"""
            CREATE TRIGGER IF NOT EXISTS {_parent}_identity_{_suffix}
            BEFORE {_event} ON {_parent}
            BEGIN SELECT RAISE(ABORT, '{TEXT['identity']}'); END
        """)
    AUTHORING_DDL.append(f"""
        CREATE TRIGGER IF NOT EXISTS {_revision}_insert_lineage
        BEFORE INSERT ON {_revision}
        WHEN NOT EXISTS (SELECT 1 FROM {_parent} WHERE id = NEW.{_owner})
          OR (NEW.revision_number = 1 AND NEW.previous_revision_id IS NOT NULL)
          OR (NEW.revision_number > 1 AND NOT EXISTS (
            SELECT 1 FROM {_revision} WHERE id = NEW.previous_revision_id
              AND {_owner} = NEW.{_owner} AND revision_number = NEW.revision_number - 1
              AND revision_sha256 = NEW.previous_sha256))
        BEGIN SELECT RAISE(ABORT, '{TEXT['lineage']}'); END
    """)
    _heads = ("draft_revision_id", "published_revision_id") if _owner == "entity_id" else ("published_revision_id",)
    for _head in _heads:
        for _event in ("INSERT", "UPDATE"):
            AUTHORING_DDL.append(f"""
                CREATE TRIGGER IF NOT EXISTS {_parent}_{_head}_{_event.lower()}
                BEFORE {_event} ON {_parent}
                WHEN NEW.{_head} IS NOT NULL AND NOT EXISTS (
                    SELECT 1 FROM {_revision} WHERE id = NEW.{_head} AND {_owner} = NEW.id)
                BEGIN SELECT RAISE(ABORT, '{TEXT['head']}'); END
            """)

AUTHORING_DDL.append(f"""
    CREATE TRIGGER IF NOT EXISTS doctrine_membership_insert_target
    BEFORE INSERT ON doctrine_membership
    WHEN NOT EXISTS (
        SELECT 1 FROM doctrine_document_revision d
        JOIN doctrine_document c ON c.id = d.document_id
        JOIN doctrine_revision r ON r.id = NEW.item_revision_id AND r.entity_id = NEW.entity_id
        JOIN doctrine_entity e ON e.id = r.entity_id
        WHERE d.id = NEW.document_revision_id AND c.namespace_id = e.namespace_id
          AND c.audience = e.audience
          AND ((c.kind = 'rules' AND e.kind = 'rule') OR (c.kind = 'definitions' AND e.kind = 'definition'))
    )
    BEGIN SELECT RAISE(ABORT, '{TEXT['membership']}'); END
""")
