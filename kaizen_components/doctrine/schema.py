"""Authored rule/definition state and retained immutable projection history."""

from __future__ import annotations

from .authoring_schema import AUTHORING_DDL, AUTHORING_REFERENCES, AUTHORING_TABLES
from .publication_schema import PUBLICATION_DDL, PUBLICATION_REFERENCES, PUBLICATION_TABLES
from .reference_schema import REFERENCE_DDL, REFERENCE_LINKS, REFERENCE_TABLES
from .draft_schema import DRAFT_DDL, DRAFT_REFERENCES, DRAFT_TABLES
from .sync_schema import SYNC_DDL, SYNC_REFERENCES, SYNC_TABLES
from .import_schema import IMPORT_DDL, IMPORT_REFERENCES, IMPORT_TABLES
from .source_archive_schema import SOURCE_ARCHIVE_DDL, SOURCE_ARCHIVE_TABLES
from .bootstrap_schema import BOOTSTRAP_DDL, BOOTSTRAP_REFERENCES, BOOTSTRAP_TABLES


DOCTRINE_DDL = [
    """
    CREATE TABLE IF NOT EXISTS doctrine_sync (
        id TEXT PRIMARY KEY CHECK (length(trim(id)) > 0),
        created_at TEXT NOT NULL CHECK (length(trim(created_at)) > 0),
        doc_hashes TEXT NOT NULL CHECK (length(doc_hashes) > 1),
        row_count INTEGER NOT NULL CHECK (row_count >= 0),
        definition_count INTEGER NOT NULL DEFAULT 0 CHECK (definition_count >= 0),
        rule_definition_count INTEGER NOT NULL DEFAULT 0 CHECK (rule_definition_count >= 0),
        source_command TEXT,
        disabled_count INTEGER NOT NULL DEFAULT 0 CHECK (disabled_count >= 0),
        disabled_ids TEXT NOT NULL DEFAULT '[]' CHECK (length(disabled_ids) >= 2)
    )
    """,
]

DOCTRINE_TABLES: tuple[str, ...] = ("doctrine_sync",)

DOCTRINE_REFERENCES: list[tuple[str, str, str, str]] = []

DOCTRINE_DDL.extend(AUTHORING_DDL)
DOCTRINE_TABLES += AUTHORING_TABLES
DOCTRINE_REFERENCES.extend(AUTHORING_REFERENCES)
DOCTRINE_DDL.extend(PUBLICATION_DDL)
DOCTRINE_TABLES += PUBLICATION_TABLES
DOCTRINE_REFERENCES.extend(PUBLICATION_REFERENCES)
DOCTRINE_DDL.extend(REFERENCE_DDL)
DOCTRINE_TABLES += REFERENCE_TABLES
DOCTRINE_REFERENCES.extend(REFERENCE_LINKS)
DOCTRINE_DDL.extend(DRAFT_DDL)
DOCTRINE_TABLES += DRAFT_TABLES
DOCTRINE_REFERENCES.extend(DRAFT_REFERENCES)
DOCTRINE_DDL.extend(SYNC_DDL)
DOCTRINE_TABLES += SYNC_TABLES
DOCTRINE_REFERENCES.extend(SYNC_REFERENCES)
DOCTRINE_DDL.extend(IMPORT_DDL)
DOCTRINE_TABLES += IMPORT_TABLES
DOCTRINE_REFERENCES.extend(IMPORT_REFERENCES)
DOCTRINE_DDL.extend(SOURCE_ARCHIVE_DDL)
DOCTRINE_TABLES += SOURCE_ARCHIVE_TABLES
DOCTRINE_DDL.extend(BOOTSTRAP_DDL)
DOCTRINE_TABLES += BOOTSTRAP_TABLES
DOCTRINE_REFERENCES.extend(BOOTSTRAP_REFERENCES)

# The newest sync receipt: the source hashes the harness status and the itemizer compare against.
LATEST_DOCTRINE_SYNC_SQL = (
    "(SELECT id FROM doctrine_sync ORDER BY created_at DESC, id DESC LIMIT 1)"
)
