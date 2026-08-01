"""Manifest-neutral additive columns, indexes, and test-purge contracts."""

# Additive columns applied to EXISTING DBs (CREATE TABLE IF NOT EXISTS never alters a live table).
# Idempotent: applied only when PRAGMA table_info shows the column absent. (table, column, type-def).
# These carry the is_test marker so live-integration test rows can be purged safely (K7 purge-test).
# is_test marks a row as a removable live-test record (K7 purge-test). Every ROOT record table an op
# writes carries it; revision/child tables inherit removal via their parent link (below), so they need
# no column. Added via the ADDITIVE path (not the CREATE TABLE DDL), so ddl_sha256 / the manifest is
# UNCHANGED -- no SCHEMA_VERSION bump and no K1 --restamp-manifest required.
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
    # v8 M13 backend registry endpoints (root; is_test via the ADDITIVE path so live-test rows purge).
    "backend_endpoints",
    # Skill context snapshot root; contexts/surfaces/events purge through their owning sync.
    "skill_context_syncs",
    # ARC-039 capability snapshot root (composite PK; is_test via the ADDITIVE path so live-test rows purge).
    "capability_snapshots",
    # ARC-068 session request receipts. is_test is in the CREATE body (the table is new, so it shifts
    # the manifest either way and the column belongs with the shape); listing it here is the idempotent
    # warm-database path -- _apply_additive_columns skips a column PRAGMA table_info already reports --
    # and it is what earns the K7 count/purge entries below.
    "session_request_receipts",
    # ARC-068 two-phase claim intents. Same reasoning as the receipts above: is_test is in the CREATE
    # body because the table is new, and listing it here is the idempotent warm-database path plus the
    # K7 count/purge entries below.
    "session_request_intents",
)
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


# Test-record purge cascade (K7): delete children by their parent link first, then every flagged root.
# The schema ships no FK constraints, so order is logical-only, but children-first keeps the intent clear.
# Every row removed is either is_test=1 or a descendant of an is_test=1 root.
TEST_PURGE_SQL: list[str] = [
    # revision tables -> by their owning record's is_test
    "DELETE FROM gotcha_revision WHERE gotcha_id IN (SELECT id FROM gotcha WHERE is_test = 1)",
    "DELETE FROM learning_revision WHERE learning_id IN (SELECT id FROM learning WHERE is_test = 1)",
    "DELETE FROM learned_revision WHERE learned_id IN (SELECT id FROM learned WHERE is_test = 1)",
    "DELETE FROM task_revision WHERE task_id IN (SELECT id FROM tasks WHERE is_test = 1)",
    "DELETE FROM plan_revision WHERE plan_id IN (SELECT id FROM plans WHERE is_test = 1)",
    "DELETE FROM private_policy_revision WHERE policy_id IN (SELECT id FROM private_policy WHERE is_test = 1)",
    # evidence children -> by their document's is_test (chunk embeddings live in the evidence
    # corpus shard now; K7 purges them through that shard's funnel, not this control-DB cascade).
    "DELETE FROM evidence_chunks WHERE document_id IN (SELECT id FROM evidence_documents WHERE is_test = 1)",
    "DELETE FROM evidence_blocks WHERE document_id IN (SELECT id FROM evidence_documents WHERE is_test = 1)",
    # eval_scores/eval_runs -> own flag OR any is_test parent link
    "DELETE FROM eval_scores WHERE is_test = 1 "
    "OR trace_event_id IN (SELECT id FROM trace_events WHERE is_test = 1) "
    "OR eval_run_id IN (SELECT id FROM eval_runs WHERE is_test = 1) "
    "OR verification_id IN (SELECT id FROM verification_events WHERE is_test = 1)",
    "DELETE FROM eval_runs WHERE is_test = 1 OR eval_case_id IN (SELECT id FROM eval_cases WHERE is_test = 1)",
    # roots
    "DELETE FROM gotcha WHERE is_test = 1",
    "DELETE FROM learning WHERE is_test = 1",
    "DELETE FROM learned WHERE is_test = 1",
    "DELETE FROM tasks WHERE is_test = 1",
    "DELETE FROM plans WHERE is_test = 1",
    "DELETE FROM ledger_events WHERE is_test = 1",
    "DELETE FROM verification_events WHERE is_test = 1",
    "DELETE FROM artifacts WHERE is_test = 1",
    "DELETE FROM eval_cases WHERE is_test = 1",
    "DELETE FROM source_locks WHERE is_test = 1",
    "DELETE FROM irl_reviews WHERE is_test = 1",
    "DELETE FROM subagent_packets WHERE is_test = 1",
    "DELETE FROM diagnostic_packets WHERE is_test = 1",
    "DELETE FROM anti_patterns WHERE is_test = 1",
    "DELETE FROM agentgateway_events WHERE is_test = 1",
    "DELETE FROM reports WHERE is_test = 1",
    "DELETE FROM private_policy WHERE is_test = 1",
    "DELETE FROM improvement_proposals WHERE is_test = 1",
    "DELETE FROM generative_run_routes WHERE is_test = 1 OR run_id IN (SELECT id FROM generative_runs WHERE is_test = 1)",
    "DELETE FROM generative_runs WHERE is_test = 1",
    "DELETE FROM evidence_documents WHERE is_test = 1",
    "DELETE FROM trace_events WHERE is_test = 1",
    "DELETE FROM pii_scan WHERE is_test = 1",
    # Model-I/O is a logical child of sessions/runs/events and has no is_test column. Remove every
    # descendant of a test run or test session before correlated events and parent records.
    "DELETE FROM model_io_entries WHERE agent_run_id IN (SELECT id FROM agent_runs WHERE is_test = 1) "
    "OR session_id IN (SELECT id FROM agent_sessions WHERE is_test = 1)",
    "DELETE FROM provider_io_entries WHERE agent_run_id IN (SELECT id FROM agent_runs WHERE is_test = 1) "
    "OR session_id IN (SELECT id FROM agent_sessions WHERE is_test = 1)",
    # ARC-068 receipts: own flag OR descended from a test session. A receipt whose session is NOT
    # is_test is never touched here, so K7 cannot drop a nonterminal conversation's receipt.
    "DELETE FROM session_request_receipts WHERE is_test = 1 "
    "OR session_id IN (SELECT id FROM agent_sessions WHERE is_test = 1)",
    # ARC-068 intents carry no session link -- they exist only between a request's vendor spawn and
    # its claim -- so the row's own flag is the whole rule.
    "DELETE FROM session_request_intents WHERE is_test = 1",
    # agent_events (child) first, then every run explicitly marked test or descended from a test session.
    "DELETE FROM agent_events WHERE agent_run_id IN (SELECT id FROM agent_runs WHERE is_test = 1 "
    "OR session_id IN (SELECT id FROM agent_sessions WHERE is_test = 1))",
    "DELETE FROM agent_runs WHERE is_test = 1 "
    "OR session_id IN (SELECT id FROM agent_sessions WHERE is_test = 1)",
    # v8 M2 session records: session-scoped children (own is_test OR parent session is_test) first,
    # then the flagged session/profile roots. mode_profiles is standalone (no session link).
    "DELETE FROM user_instructions WHERE is_test = 1 "
    "OR session_id IN (SELECT id FROM agent_sessions WHERE is_test = 1)",
    "DELETE FROM goals WHERE is_test = 1 "
    "OR session_id IN (SELECT id FROM agent_sessions WHERE is_test = 1)",
    "DELETE FROM approval_requests WHERE is_test = 1 "
    "OR session_id IN (SELECT id FROM agent_sessions WHERE is_test = 1)",
    "DELETE FROM agent_sessions WHERE is_test = 1",
    "DELETE FROM mode_profiles WHERE is_test = 1",
    # v8 M3 policy authority rules (standalone root; no session link).
    "DELETE FROM authority_rules WHERE is_test = 1",
    # v8 M13 backend registry (standalone config root; no children).
    "DELETE FROM backend_endpoints WHERE is_test = 1",
    # Skill context snapshot children first, then their flagged sync root.
    "DELETE FROM skill_context_surfaces WHERE context_id IN "
    "(SELECT id FROM skill_contexts WHERE sync_id IN (SELECT id FROM skill_context_syncs WHERE is_test = 1))",
    "DELETE FROM skill_context_events WHERE sync_id IN (SELECT id FROM skill_context_syncs WHERE is_test = 1)",
    "DELETE FROM skill_contexts WHERE sync_id IN (SELECT id FROM skill_context_syncs WHERE is_test = 1)",
    "DELETE FROM skill_context_syncs WHERE is_test = 1",
    # ARC-039 capability snapshots (standalone config root; no children).
    "DELETE FROM capability_snapshots WHERE is_test = 1",
]
# Count query per root table so K7 can report what it removed (captured before the deletes run).
TEST_COUNT_SQL: dict[str, str] = {t: f"SELECT COUNT(*) FROM {t} WHERE is_test = 1" for t in TEST_ROOT_TABLES}
TEST_COUNT_SQL.update(
    {
        "generative_run_routes": "SELECT COUNT(*) FROM generative_run_routes WHERE is_test = 1",
        "model_io_entries": "SELECT COUNT(*) FROM model_io_entries WHERE agent_run_id IN "
        "(SELECT id FROM agent_runs WHERE is_test = 1) OR session_id IN "
        "(SELECT id FROM agent_sessions WHERE is_test = 1)",
        "provider_io_entries": "SELECT COUNT(*) FROM provider_io_entries WHERE agent_run_id IN "
        "(SELECT id FROM agent_runs WHERE is_test = 1) OR session_id IN "
        "(SELECT id FROM agent_sessions WHERE is_test = 1)",
        "agent_runs": "SELECT COUNT(*) FROM agent_runs WHERE is_test = 1 OR session_id IN "
        "(SELECT id FROM agent_sessions WHERE is_test = 1)",
        "session_request_receipts": "SELECT COUNT(*) FROM session_request_receipts WHERE is_test = 1 "
        "OR session_id IN (SELECT id FROM agent_sessions WHERE is_test = 1)",
    }
)


__all__ = tuple(name for name in globals() if not name.startswith("__"))
