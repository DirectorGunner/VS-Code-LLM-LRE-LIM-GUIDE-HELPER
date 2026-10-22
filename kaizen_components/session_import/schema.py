"""Typed schema for provider transcript import.

``import_attempt`` is the audit record: every register and reconcile writes one, which is what
makes an import traceable and reversible without a task binding. The provider session tables carry
the append-only prefix contract directly, because one transcript file is one session.

No column here can hold raw JSONL, a payload BLOB, hidden reasoning, or an attachment body.
Imported values are bounded TEXT beside the hash of the full original, and everything else is typed
metadata.
"""

from __future__ import annotations

from .claude_code.schema import (
    CLAUDE_SESSION_DDL,
    CLAUDE_SESSION_REFERENCES,
    CLAUDE_SESSION_TABLES,
)
from .codex.schema import (
    CODEX_SESSION_DDL,
    CODEX_SESSION_REFERENCES,
    CODEX_SESSION_TABLES,
)
from .group_schema import GROUP_DDL, GROUP_REFERENCES, GROUP_TABLES
from .campaign_schema import CAMPAIGN_DDL, CAMPAIGN_REFERENCES, CAMPAIGN_TABLES, RECEIPT_DDL

_HASH_CHECK = "CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash))"
_CREATOR_CHECK = "CHECK (creator_kind IN ('model','human','deterministic_tool'))"

_IMPORT_ATTEMPT_DDL = f"""
    CREATE TABLE IF NOT EXISTS import_attempt (
        id TEXT PRIMARY KEY,
        state TEXT NOT NULL CHECK (state IN ('preview', 'applied', 'failed')),
        provider TEXT NOT NULL CHECK (provider IN ('codex', 'claude')),
        native_session_id TEXT NOT NULL,
        source_set_digest TEXT NOT NULL CHECK (length(source_set_digest) = 64),
        parser_versions TEXT NOT NULL,
        source_ids TEXT NOT NULL,
        candidate_count INTEGER NOT NULL CHECK (candidate_count >= 0),
        imported_count INTEGER NOT NULL CHECK (imported_count >= 0),
        ignored_count INTEGER NOT NULL CHECK (ignored_count >= 0),
        error_count INTEGER NOT NULL CHECK (error_count >= 0),
        result_class TEXT NOT NULL CHECK (
            result_class IN ('previewed', 'imported', 'replayed', 'conflict', 'error')
        ),
        diagnostic TEXT CHECK (diagnostic IS NULL OR length(diagnostic) <= 2000),
        applied_at TEXT,
        created_at TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK}
    )
    """

SESSION_IMPORT_DDL: list[str] = [
    _IMPORT_ATTEMPT_DDL,
    *CLAUDE_SESSION_DDL,
    *CODEX_SESSION_DDL,
    *GROUP_DDL,
    *CAMPAIGN_DDL,
    RECEIPT_DDL,
]

SESSION_IMPORT_TABLES = (
    "import_attempt",
    *CLAUDE_SESSION_TABLES,
    *CODEX_SESSION_TABLES,
    *GROUP_TABLES,
    *CAMPAIGN_TABLES,
    "reprose_storage_move",
)

SESSION_IMPORT_REFERENCES: list[tuple[str, str, str, str]] = [
    *CLAUDE_SESSION_REFERENCES,
    *CODEX_SESSION_REFERENCES,
    *GROUP_REFERENCES,
    *CAMPAIGN_REFERENCES,
]

__all__ = ["SESSION_IMPORT_DDL", "SESSION_IMPORT_REFERENCES", "SESSION_IMPORT_TABLES"]
