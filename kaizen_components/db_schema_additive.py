"""Manifest-neutral additive columns, indexes, and retired-test write guards."""

# Additive columns applied to EXISTING DBs (CREATE TABLE IF NOT EXISTS never alters a live table).
# Idempotent: applied only when PRAGMA table_info shows the column absent. (table, column, type-def).
# These retain the legacy is_test marker without rebuilding existing production tables. New test
# data belongs in the regular quoted tests table; guards below reject any new is_test=1 root row.
# Added via the ADDITIVE path (not CREATE TABLE DDL) so old databases keep their exact table shape.
_IS_TEST = "INTEGER NOT NULL DEFAULT 0"
# Root record tables that carry is_test (evidence_documents/trace_events/pii_scan already had it).
TEST_ROOT_TABLES: tuple[str, ...] = (
    "gotcha", "learning", "learned", "tasks", "plans", "ledger_events", "verification_events",
    "artifacts", "eval_cases", "eval_runs", "eval_scores", "source_locks", "irl_reviews",
    "subagent_packets", "diagnostic_packets", "anti_patterns", "agentgateway_events", "reports",
    "private_policy", "improvement_proposals", "generative_runs",
    "evidence_documents", "trace_events", "pii_scan", "agent_runs",
    # v8 M2 session records (each is a root that carries is_test via the ADDITIVE path).
    "agent_sessions", "user_instructions", "goals", "approval_requests", "mode_profiles",
    # v8 M3 policy authority rules (root; is_test via the ADDITIVE path).
    "authority_rules",
    # v8 M13 backend registry endpoints (legacy root; marker retained for compatibility).
    "backend_endpoints",
    # Skill context snapshot root; product child access resolves through its owning sync.
    "skill_context_syncs",
    # ARC-039 capability snapshot root (composite PK; legacy marker retained).
    "capability_snapshots",
    # ARC-068 session request receipts. is_test is in the CREATE body (the table is new, so it shifts
    # the manifest either way and the column belongs with the shape); listing it here is the idempotent
    # warm-database path -- _apply_additive_columns skips a column PRAGMA table_info already reports.
    "session_request_receipts",
    # ARC-068 two-phase claim intents. Same reasoning as the receipts above: is_test is in the CREATE
    # body because the table is new; listing it here is the idempotent warm-database path.
    "session_request_intents",
)
# Every control-plane table that directly retains an ``is_test`` marker. The route table shipped
# with the marker in its original CREATE body, so it does not belong in the additive-column list,
# but it must receive the same write guards as every additive legacy root.
LEGACY_TEST_MARKED_TABLES: tuple[str, ...] = (*TEST_ROOT_TABLES, "generative_run_routes")

# Child tables without their own marker. Normal product access to each child must resolve through
# at least one listed non-test owner. This is also the complete inventory consumed by the static
# legacy-exclusion regression guard; adding a new child relationship requires extending it here.
LEGACY_TEST_DESCENDANT_OWNERS: dict[str, tuple[str, ...]] = {
    "gotcha_revision": ("gotcha",),
    "learning_revision": ("learning",),
    "learned_revision": ("learned",),
    "task_revision": ("tasks",),
    "plan_revision": ("plans",),
    "private_policy_revision": ("private_policy",),
    "evidence_blocks": ("evidence_documents",),
    "evidence_chunks": ("evidence_documents",),
    "agent_events": ("agent_runs",),
    "model_io_entries": ("agent_runs",),
    "provider_io_entries": ("agent_runs",),
    "skill_contexts": ("skill_context_syncs",),
    "skill_context_surfaces": ("skill_context_syncs",),
    "skill_context_events": ("skill_context_syncs",),
}
ADDITIVE_COLUMNS: list[tuple[str, str, str]] = [(t, "is_test", _IS_TEST) for t in TEST_ROOT_TABLES]
# v8 M9 fleet fence columns on kaizen.db root tables (NULL-default; applied via the ADDITIVE path so
# ddl_sha256 / the manifest is UNCHANGED -- no SCHEMA_VERSION bump, no K1 --restamp-manifest). SCHEMA-ONLY
# in M9: no producer writes them yet (the daemon fills node_id/owning_node/node_epoch at M10a+).
# owning_node/node_epoch also appear in current CREATE DDL for fresh databases; retaining them here
# migrates older live databases that predate those inline columns.
ADDITIVE_COLUMNS += [
    ("agent_runs", "node_id", "TEXT"),
    ("agent_runs", "backend_endpoint_id", "TEXT"),
    ("agent_sessions", "owning_node", "TEXT"),
    ("agent_sessions", "node_epoch", "INTEGER"),
]
# v8 H2.1 conversation-profile columns (all nullable; applied via the ADDITIVE path so ddl_sha256 / the
# manifest is UNCHANGED -- no SCHEMA_VERSION bump). agent_sessions carries the REQUESTED (owner-selected)
# model/effort + the UI permission_mode (plan|ask|agent|full -- distinct from agent_sessions.mode, which
# keeps orchestration semantics) + the immutable profile_hash. agent_runs carries the same per-run plus
# session_id (soft link to the C1 envelope, no cascade -- runs are audit evidence), engine, auth_mode, and
# reasoning_effort (the EFFECTIVE effort; agent_runs.model stays the EFFECTIVE model). Legacy rows with
# NULL H2 metadata stay readable everywhere.
ADDITIVE_COLUMNS += [
    ("agent_sessions", "requested_model", "TEXT"),
    ("agent_sessions", "requested_reasoning_effort", "TEXT"),
    ("agent_sessions", "permission_mode", "TEXT"),
    ("agent_sessions", "profile_hash", "TEXT"),
    # Harness UI v4 P0: the sole additive schema column for this milestone. Nullable keeps every
    # pre-v4/observed session readable; driven starts derive the canonical value before C1.
    ("agent_sessions", "title", "TEXT"),
    # Owner-authorized v6 thread review authority. Both nullable columns remain manifest-neutral;
    # existing threads are unrated and a cleared rating has no residual timestamp.
    (
        "agent_sessions",
        "user_rating",
        "TEXT CHECK (user_rating IN ('poor','acceptable','excellent'))",
    ),
    ("agent_sessions", "user_rating_updated_at", "TEXT"),
    # Conversation continuation (owner ask 2026-07-10): the C1 stores its immutable policy snapshot
    # JSON so a daemon restart rehydrates the ORIGINAL captured inputs (never live rules); NULL on
    # legacy rows (simply not resumable). vendor_session_root_id (base column) carries the driven
    # vendor resume key, mirroring its observed-session use.
    ("agent_sessions", "policy_snapshot", "TEXT"),
    ("agent_runs", "session_id", "TEXT"),
    ("agent_runs", "engine", "TEXT"),
    ("agent_runs", "auth_mode", "TEXT"),
    ("agent_runs", "requested_model", "TEXT"),
    ("agent_runs", "requested_reasoning_effort", "TEXT"),
    ("agent_runs", "reasoning_effort", "TEXT"),
    ("agent_runs", "permission_mode", "TEXT"),
    ("agent_runs", "profile_hash", "TEXT"),
    # Profile-switch continuation: every linked T5 freezes its own policy inputs. Legacy runs retain
    # NULL and fall back to their C1 snapshot; the C1 and prior T5 rows remain immutable.
    ("agent_runs", "policy_snapshot", "TEXT"),
]
# Skill-context lifecycle dimensions remain schema-v1 additive metadata. Existing snapshot rows receive
# NULL and therefore fail closed in SK7/SK8 integrity checks until a freshly confirmed SK6 apply writes
# the finite values and recomputed content hashes.
ADDITIVE_COLUMNS += [
    (
        "skill_contexts",
        "publication_status",
        "TEXT CHECK (publication_status IN ('published', 'staged'))",
    ),
    ("skill_contexts", "publication_reason", "TEXT"),
    (
        "skill_context_surfaces",
        "policy_state",
        "TEXT CHECK (policy_state IN ('on', 'name-only', 'user-invocable-only', 'off'))",
    ),
    # Warm provider-I/O tables are rebuilt by db._migrate to recover the original projection text and
    # adopt the neutral claude-hook transport CHECK. This additive step makes interrupted upgrades readable.
    ("provider_io_entries", "display_text", "TEXT"),
]
# Q11 identifier-allocator watermarks, one per hard-deleting inventory table. Declared in BOTH the
# CREATE TABLE body and here -- the owning_node/node_epoch precedent above -- because the CREATE body
# is what a fresh database gets and this ALTER is what a warm one gets. Routing warm databases through
# schema_difference.apply_missing_columns instead would drop the CHECK: PRAGMA table_info cannot see a
# CHECK written inside a CREATE TABLE body, so that path reproduces type/NOT NULL/DEFAULT only
# (schema_difference.py:229-244) and its own docstring names this declaration as the fix.
# Manifest-SHIFTING, unlike the entries above, because the columns are in the hashed DDL text; ARC-067
# applies and restamps them inside the next K1 transaction. Order here matches the CREATE body, so a
# fresh and a warm database reach the same column order for the two SELECT * readers over this table.
ADDITIVE_COLUMNS += [
    (
        "verification_code_inventory_state",
        "line_id_watermark",
        "INTEGER NOT NULL DEFAULT 0 CHECK (line_id_watermark >= 0)",
    ),
    (
        "verification_code_inventory_state",
        "file_id_watermark",
        "INTEGER NOT NULL DEFAULT 0 CHECK (file_id_watermark >= 0)",
    ),
]
# v8 H2.1 additive indexes: applied alongside ADDITIVE_COLUMNS at connect, deliberately NOT in the
# hashed INDEXES list (the FTS_INDEX_SQL precedent) -- folding them in would shift
# expected_manifest_hash for every existing DB, which ARC-067 then reconciles inside the next
# ordinary K1 transaction; keeping them out avoids the churn rather than a blocked write.
ADDITIVE_INDEX_SQL: list[str] = [
    # Linked-run lookup (session/list aggregates a C1 session's ordered T5 runs by session_id).
    "CREATE INDEX IF NOT EXISTS idx_agent_runs_session_id ON agent_runs(session_id)",
]

# Legacy test roots remain in place and are excluded by product queries. These guards prevent a
# private/internal caller from bypassing the retired --test surface and creating new legacy rows.
# K1 applies them after ADDITIVE_COLUMNS, because warm tables may not have is_test until that step.
LEGACY_TEST_GUARD_SQL: tuple[str, ...] = tuple(
    statement
    for table in LEGACY_TEST_MARKED_TABLES
    for statement in (
        f'''CREATE TRIGGER IF NOT EXISTS "{table}_reject_legacy_test_insert"
            BEFORE INSERT ON "{table}" WHEN NEW.is_test <> 0
            BEGIN SELECT RAISE(ABORT, 'legacy is_test writes are retired'); END''',
        f'''CREATE TRIGGER IF NOT EXISTS "{table}_reject_legacy_test_update"
            BEFORE UPDATE OF is_test ON "{table}" WHEN NEW.is_test <> 0
            BEGIN SELECT RAISE(ABORT, 'legacy is_test writes are retired'); END''',
    )
)


__all__ = tuple(name for name in globals() if not name.startswith("__"))
