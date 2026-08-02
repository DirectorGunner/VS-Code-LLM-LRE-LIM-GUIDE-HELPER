"""Declare the additive Kaizen and fleet schemas, indexes, purge rules, integrity references, and manifest hashes."""

from __future__ import annotations

import hashlib

from .code_line_audit_schema import (
    CODE_AUDIT_DDL,
    CODE_AUDIT_INDEXES,
    CODE_AUDIT_REFERENCES,
    CODE_AUDIT_TABLES,
)
from .code_vectors.control_schema import CODE_VECTOR_DDL, CODE_VECTOR_TABLES


# The schema baseline stays at 1 until the repository has outside adopters. Forward version numbers
# only earn their cost when someone else's database must be carried across a shape change, and until
# then a bump is ceremony that churns manifests and test literals for no reader. _migrate() is
# shape-driven rather than version-gated, so it keeps repairing warm databases at any baseline.
SCHEMA_VERSION = 1
MIGRATION_ID = "v1"


from .db_schema_additive import (
    ADDITIVE_COLUMNS,
    ADDITIVE_INDEX_SQL,
    LEGACY_TEST_GUARD_SQL,
    TEST_ROOT_TABLES,
)
from .db_schema_ddl_foundation import DDL_PART as _DDL_FOUNDATION
from .db_schema_ddl_records import DDL_PART as _DDL_RECORDS
from .db_schema_ddl_runtime import DDL_PART as _DDL_RUNTIME
from .db_schema_fleet import FLEET_DDL, FLEET_INDEXES, FLEET_SCHEMA_VERSION
from .db_schema_indexes import INDEXES
from .db_schema_test_data import CONTROL_TEST_DATA_DDL
from .vector_registry import VECTOR_CORPORA_DDL


DDL = [*_DDL_FOUNDATION, *_DDL_RECORDS, *_DDL_RUNTIME]
DDL.extend(CODE_AUDIT_DDL)
DDL.extend(CODE_VECTOR_DDL)
DDL.append(VECTOR_CORPORA_DDL)
DDL.extend(CONTROL_TEST_DATA_DDL)


def ddl_sha256() -> str:
    """Hash of the actual DDL + index text, so manifest comparisons catch edits that
    change table shapes without a SCHEMA_VERSION/MIGRATION_ID bump.

    Deliberately covers ONLY kaizen.db's DDL/INDEXES -- fleet.db's FLEET_DDL/FLEET_INDEXES are a
    separate, disposable, hub-syncable schema and must NOT shift kaizen.db's manifest hash."""
    text = "\n".join(stmt.strip() for stmt in (*DDL, *INDEXES))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# Referential-integrity map for the read-only K1 --integrity scan (the schema ships no FK
# constraints, so this is application-level). Each entry is child (table, column) -> parent
# (table, column); a non-NULL child value with no matching parent row is an orphan. Kept
# CONSERVATIVE on purpose: only clear structural-ownership and promotion-lineage id links.
# Deliberately EXCLUDED as soft/annotational references: the optional *task_id* columns
# (ledger/gotcha/learning/tasks annotations that may point across sessions), irl_reviews.review_id
# (a grouping key, not a row id), verification proof_id, and the self-referential neighbor/parent
# links (which can transiently dangle mid-write). This is a plain dict, NOT hashed DDL.
REFERENCES: list[tuple[str, str, str, str]] = [
    ("gotcha_revision", "gotcha_id", "gotcha", "id"),
    ("learning_revision", "learning_id", "learning", "id"),
    ("learned_revision", "learned_id", "learned", "id"),
    ("task_revision", "task_id", "tasks", "id"),
    ("plan_revision", "plan_id", "plans", "id"),
    ("private_policy_revision", "policy_id", "private_policy", "id"),
    ("learning", "source_gotcha_id", "gotcha", "id"),
    ("learned", "source_learning_id", "learning", "id"),
    ("evidence_documents", "source_lock_id", "source_locks", "id"),
    ("evidence_blocks", "document_id", "evidence_documents", "id"),
    ("evidence_chunks", "document_id", "evidence_documents", "id"),
    ("evidence_chunks", "source_lock_id", "source_locks", "id"),
    # chunk_embeddings now lives in the evidence corpus shard (ARC-053); its chunk_id -> control-DB
    # boundary link is checked app-side by the partitioned integrity scan, not this same-DB map.
    ("eval_runs", "eval_case_id", "eval_cases", "id"),
    ("eval_scores", "trace_event_id", "trace_events", "id"),
    ("eval_scores", "eval_run_id", "eval_runs", "id"),
    ("eval_scores", "verification_id", "verification_events", "id"),
    ("generative_runs", "workflow_artifact_id", "artifacts", "id"),
    ("generative_run_routes", "run_id", "generative_runs", "id"),
    ("agent_events", "agent_run_id", "agent_runs", "id"),
    ("model_io_entries", "session_id", "agent_sessions", "id"),
    ("model_io_entries", "agent_run_id", "agent_runs", "id"),
    ("model_io_entries", "created_event_id", "agent_events", "id"),
    ("provider_io_entries", "session_id", "agent_sessions", "id"),
    ("provider_io_entries", "agent_run_id", "agent_runs", "id"),
    ("provider_io_entries", "created_event_id", "agent_events", "id"),
    ("provider_io_entries", "projected_event_id", "agent_events", "id"),
    ("provider_io_entries", "supersedes_provider_io_id", "provider_io_entries", "id"),
    # v8 M2 session records: session-scoped children -> their session.
    ("user_instructions", "session_id", "agent_sessions", "id"),
    ("goals", "session_id", "agent_sessions", "id"),
    ("approval_requests", "session_id", "agent_sessions", "id"),
    ("skill_contexts", "sync_id", "skill_context_syncs", "id"),
    ("skill_context_surfaces", "context_id", "skill_contexts", "id"),
    ("skill_context_events", "sync_id", "skill_context_syncs", "id"),
]
REFERENCES.extend(CODE_AUDIT_REFERENCES)


def schema_manifest() -> dict[str, object]:
    """Returns the four hashed identity inputs -- schema_version, migration_id, ddl_sha256(), and the ordered kaizen.db `tables` list, whose ordering & membership are load-bearing; a table added here shifts the manifest and the next ordinary K1 reconciles it in the same transaction (ARC-067), with no --restamp-manifest step.

    TOOL_VERSION is deliberately NOT an input. It moves on every release without changing one
    declared object, so hashing it made each release a manifest shift on every warm database while
    `schema_version.tool_version` -- the column, which stays -- already records that fact as
    provenance. The hash answers only "does this database have the shape this engine declares"."""
    return {
        "schema_version": SCHEMA_VERSION,
        "migration_id": MIGRATION_ID,
        "ddl_sha256": ddl_sha256(),
        "tables": [
            "schema_version",
            "gotcha",
            "gotcha_revision",
            "learning",
            "learning_revision",
            "learned",
            "learned_revision",
            "tasks",
            "task_revision",
            "plans",
            "plan_revision",
            "ledger_events",
            "verification_events",
            "artifacts",
            "eval_cases",
            "eval_runs",
            "source_locks",
            "irl_reviews",
            "subagent_packets",
            "diagnostic_packets",
            "anti_patterns",
            "agentgateway_events",
            "reports",
            "private_policy",
            "private_policy_revision",
            "evidence_documents",
            "evidence_blocks",
            "evidence_chunks",
            "db_settings",
            "trace_events",
            "eval_scores",
            "improvement_proposals",
            "generative_runs",
            "generative_run_routes",
            "pii_scan",
            "agent_runs",
            "agent_events",
            "agent_sessions",
            "model_io_entries",
            "provider_io_entries",
            "user_instructions",
            "goals",
            "approval_requests",
            "mode_profiles",
            "authority_rules",
            "backend_endpoints",
            "skill_context_syncs",
            "skill_contexts",
            "skill_context_surfaces",
            "skill_context_events",
            "capability_snapshots",
            "session_request_receipts",
            "session_request_intents",
            *CODE_AUDIT_TABLES,
            *CODE_VECTOR_TABLES,
            "vector_corpora",
            "tests",
            "temp",
        ],
    }

