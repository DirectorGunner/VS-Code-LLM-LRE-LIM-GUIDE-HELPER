"""Declare the additive Kaizen and fleet schemas, indexes, purge rules, integrity references, and manifest hashes."""

from __future__ import annotations

import hashlib
from typing import Any

from kaizen_components.verify.code_line_audit_schema import CODE_AUDIT_DDL
from kaizen_components.verify.code_line_audit_schema import CODE_AUDIT_REFERENCES
from kaizen_components.verify.code_line_audit_schema import CODE_AUDIT_TABLES
from .code_vectors.control_schema import CODE_VECTOR_DDL, CODE_VECTOR_TABLES


# The repository is still pre-adoption, so shape replacement remains inside the v1 contract.
# Shape migration is explicit and auditable, but incrementing this integer would add ceremony without
# preserving a compatibility promise for an adopted external database.
SCHEMA_VERSION = 1
MIGRATION_ID = "v1"


from .db_schema_additive import (
    ADDITIVE_COLUMNS,
    ADDITIVE_INDEX_SQL,
)
from .db_schema_ddl_foundation import DDL_PART as _DDL_FOUNDATION
from .db_schema_ddl_records import DDL_PART as _DDL_RECORDS
from .db_schema_ddl_runtime import DDL_PART as _DDL_RUNTIME
from .db_schema_fleet import FLEET_DDL, FLEET_INDEXES, FLEET_SCHEMA_VERSION
from .db_schema_indexes import INDEXES
from .db_schema_test_data import CONTROL_TEST_DATA_DDL
from .db_schema_test_timing import TEST_TIMING_DDL, TEST_TIMING_TABLES
from .glld_schema import GLLD_REFERENCES
from kaizen_components.manage.harness_registry import HARNESS_DDL
from kaizen_components.manage.harness_registry import HARNESS_TABLES
from .profile_registry import PROFILE_DDL, PROFILE_TABLES
from .project_registry import POINTER_DDL, POINTER_TABLES
from .doctrine.schema import (
    DOCTRINE_DDL,
    DOCTRINE_REFERENCES,
    DOCTRINE_TABLES,
)
from .plan_qa_schema import PLAN_QA_DDL, PLAN_QA_REFERENCES, PLAN_QA_TABLES
from .planning_schema_declarations import (
    PLANNING_DDL,
    PLANNING_REFERENCES,
    PLANNING_TABLES,
)
from .session_attachment_schema import (
    SESSION_ATTACHMENT_DDL,
    SESSION_ATTACHMENT_REFERENCES,
    SESSION_ATTACHMENT_TABLES,
)
from .session_import.schema import (
    SESSION_IMPORT_DDL,
    SESSION_IMPORT_REFERENCES,
    SESSION_IMPORT_TABLES,
)
from .vector_registry import VECTOR_CORPORA_DDL


_REPLACED_PLANNING_PREFIXES = tuple(
    f"CREATE TABLE IF NOT EXISTS {table}" for table in ("tasks", "task_revision", "plans", "plan_revision")
)
DDL = [
    statement
    for statement in (*_DDL_FOUNDATION, *_DDL_RECORDS, *_DDL_RUNTIME)
    if not statement.strip().startswith(_REPLACED_PLANNING_PREFIXES)
]
DDL.extend(PLANNING_DDL)
DDL.extend(PLAN_QA_DDL)
DDL.extend(SESSION_ATTACHMENT_DDL)
DDL.extend(SESSION_IMPORT_DDL)
DDL.extend(CODE_AUDIT_DDL)
DDL.extend(CODE_VECTOR_DDL)
DDL.extend(DOCTRINE_DDL)
DDL.extend(HARNESS_DDL)
DDL.extend(PROFILE_DDL)
DDL.extend(POINTER_DDL)
DDL.append(VECTOR_CORPORA_DDL)
DDL.extend(CONTROL_TEST_DATA_DDL)
DDL.extend(TEST_TIMING_DDL)


def ddl_sha256() -> str:
    """Hash of the actual DDL + index text, so manifest comparisons catch edits that
    change table shapes without a SCHEMA_VERSION/MIGRATION_ID bump.

    Deliberately covers ONLY kaizen.db's DDL/INDEXES, fleet.db's FLEET_DDL/FLEET_INDEXES are a
    separate, disposable, hub-syncable schema and must NOT shift kaizen.db's manifest hash."""
    text = "\n".join(stmt.strip() for stmt in (*DDL, *INDEXES))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# Referential-integrity map for the read-only integrity scan (the schema ships no FK
# constraints, so this is application-level). Each entry is child (table, column) -> parent
# (table, column); a non-NULL child value with no matching parent row is an orphan. Kept
# CONSERVATIVE on purpose: only clear structural-ownership and promotion-lineage id links.
# Deliberately EXCLUDED as soft/annotational references: the optional *task_id* columns
# (ledger/gotcha/learning/tasks annotations that may point across sessions), verification
# proof_id, and the self-referential neighbor/parent links that can transiently dangle
# mid-write. A delegation result's request link is the one self-reference included: the
# result is inserted only after its request is read in the same transaction, so it never
# dangles mid-write. This is a plain dict, NOT hashed DDL.
REFERENCES: list[tuple[str, str, str, str]] = [
    ("subagent_packets", "request_id", "subagent_packets", "id"),
    ("gotcha_revision", "gotcha_id", "gotcha", "id"),
    ("learning_revision", "learning_id", "learning", "id"),
    ("learned_revision", "learned_id", "learned", "id"),
    ("learned", "source_learning_id", "learning", "id"),
    ("eval_runs", "eval_case_id", "eval_cases", "id"),
    ("generative_runs", "workflow_artifact_id", "artifacts", "id"),
    ("generative_run_routes", "run_id", "generative_runs", "id"),
    # session records: session-scoped children -> their session.
    ("user_instructions", "session_id", "kaizen_agent_sessions", "id"),
    ("approval_requests", "session_id", "kaizen_agent_sessions", "id"),
    ("skill_contexts", "sync_id", "skill_context_syncs", "id"),
    ("skill_context_surfaces", "context_id", "skill_contexts", "id"),
    ("skill_context_events", "sync_id", "skill_context_syncs", "id"),
]
REFERENCES.extend(CODE_AUDIT_REFERENCES)
REFERENCES.extend(GLLD_REFERENCES)
REFERENCES.extend(DOCTRINE_REFERENCES)
REFERENCES.extend(PLAN_QA_REFERENCES)
REFERENCES.extend(PLANNING_REFERENCES)
REFERENCES.extend(SESSION_ATTACHMENT_REFERENCES)
REFERENCES.extend(SESSION_IMPORT_REFERENCES)


def schema_manifest() -> dict[str, Any]:
    """Returns the four hashed identity inputs: schema_version, migration_id, ddl_sha256(), and the ordered kaizen.db `tables` list, whose ordering & membership are load-bearing; a table added here shifts the manifest and the next ordinary reconcile settles it in the same transaction, with no restamp step.

    TOOL_VERSION is deliberately NOT an input. It moves on every release without changing one
    declared object, so hashing it would make each release a manifest shift on every warm database
    while `schema_version.tool_version` already records that fact. The hash answers only "does this
    database have the shape this engine declares"."""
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
            *PLANNING_TABLES,
            *PLAN_QA_TABLES,
            *SESSION_ATTACHMENT_TABLES,
            *SESSION_IMPORT_TABLES,
            "verification_events",
            "artifacts",
            "eval_cases",
            "eval_runs",
            "source_locks",
            "subagent_packets",
            "diagnostic_packets",
            "anti_patterns",
            "reports",
            "db_settings",
            "improvement_proposals",
            "generative_runs",
            "generative_run_routes",
            "pii_scan",
            "kaizen_agent_sessions",
            "user_instructions",
            "approval_requests",
            "mode_profiles",
            "authority_rules",
            "backend_endpoints",
            "skill_context_syncs",
            "skill_contexts",
            "skill_context_surfaces",
            "skill_context_events",
            "skill_binding",
            "capability_snapshots",
            "session_request_intents",
            *DOCTRINE_TABLES,
            *HARNESS_TABLES,
            *PROFILE_TABLES,
            *POINTER_TABLES,
            *CODE_AUDIT_TABLES,
            *CODE_VECTOR_TABLES,
            "vector_corpora",
            "tests",
            *TEST_TIMING_TABLES,
        ],
    }
