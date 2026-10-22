"""Manifest-neutral additive columns and indexes.

Additive columns are applied to existing databases, because CREATE TABLE IF NOT EXISTS never alters
a live table. Each is applied only when PRAGMA table_info shows the column absent, so the path is
idempotent, and it runs outside the CREATE DDL so an existing database keeps its table shape.
"""

# Every table that owns a record rather than hanging off one. record_purge_tables builds its set of
# purgeable roots from this tuple: a root is addressable by identifier and its children follow
# through declared references.
ROOT_RECORD_TABLES: tuple[str, ...] = (
    "gotcha", "learning", "learned", "tasks", "plans", "programs", "verification_events",
    "artifacts", "eval_cases", "eval_runs", "source_locks",
    "subagent_packets", "diagnostic_packets", "anti_patterns", "reports",
    "retrospective", "improvement_proposals", "generative_runs",
    "pii_scan",
    "kaizen_agent_sessions", "user_instructions",
    "model_execution",
    "goals",
    "approval_requests", "mode_profiles",
    "authority_rules",
    "backend_endpoints",
    # Skill context snapshot root; product child access resolves through its owning sync.
    "skill_context_syncs",
    # Capability snapshot root, composite primary key.
    "capability_snapshots",
    # Two-phase claim intents.
    "session_request_intents",
)
ADDITIVE_COLUMNS: list[tuple[str, str, str]] = [
    ("operation_receipt", "result_json", "TEXT"),
    ("plan_qa", "decision", "TEXT CHECK (decision IN ('approved','rejected'))"),
]
# fleet fence columns on kaizen.db root tables (NULL-default; the ADDITIVE path adds them, outside
# ddl_sha256 and the manifest). SCHEMA-ONLY
# here: the daemon fills node_id/owning_node/node_epoch when coordination is active.
# owning_node/node_epoch also appear in current CREATE DDL for fresh databases; retaining them here
# migrates older live databases that predate those inline columns.
ADDITIVE_COLUMNS += [
    ("kaizen_agent_sessions", "owning_node", "TEXT"),
    ("kaizen_agent_sessions", "node_epoch", "INTEGER"),
]
# conversation-profile columns (all nullable; the ADDITIVE path adds them, outside ddl_sha256 and
# the manifest). kaizen_agent_sessions carries the REQUESTED (owner-selected)
# model/effort + the UI permission_mode (plan|ask|agent|full, distinct from kaizen_agent_sessions.mode, which
# keeps orchestration semantics) + the immutable profile_hash. Session rows with NULL profile metadata
# stay readable everywhere.
ADDITIVE_COLUMNS += [
    ("kaizen_agent_sessions", "requested_model", "TEXT"),
    ("kaizen_agent_sessions", "requested_reasoning_effort", "TEXT"),
    ("kaizen_agent_sessions", "permission_mode", "TEXT"),
    ("kaizen_agent_sessions", "profile_hash", "TEXT"),
    # The session title. Nullable keeps a session without a title, such as an externally
    # controlled one, readable; Kaizen-controlled starts derive the canonical value before the
    # session is created.
    ("kaizen_agent_sessions", "title", "TEXT"),
    # Thread review authority. Both nullable columns remain manifest-neutral;
    # existing threads are unrated and a cleared rating has no residual timestamp.
    (
        "kaizen_agent_sessions",
        "user_rating",
        "TEXT CHECK (user_rating IN ('poor','acceptable','excellent'))",
    ),
    ("kaizen_agent_sessions", "user_rating_updated_at", "TEXT"),
    # Conversation continuation: the session row stores its immutable policy snapshot
    # JSON so a daemon restart rehydrates the ORIGINAL captured inputs (never live rules); NULL on
    # rows that captured none (simply not resumable). vendor_session_root_id (base column) carries the
    # Kaizen-controlled session's vendor resume key, mirroring its use on externally
    # controlled sessions.
    ("kaizen_agent_sessions", "policy_snapshot", "TEXT"),
    # Profile and harness attribution: every session records the
    # immutable profile id it ran under, defaulting to the built-in default profile,
    # and the harness identity controlling its loop when that identity is known.
    # A row carrying neither reads as default-profile, unknown-harness.
    ("kaizen_agent_sessions", "profile_id", "TEXT NOT NULL DEFAULT 'default'"),
    ("kaizen_agent_sessions", "harness_id", "TEXT"),
]
# Skill-context lifecycle dimensions remain schema-v1 additive metadata. Existing snapshot rows receive
# NULL and therefore fail closed in snapshot integrity checks until a freshly confirmed `manage skills reconcile` apply writes
# the finite values and recomputed content hashes.
ADDITIVE_COLUMNS += [
    (
        "skill_contexts",
        "publication_status",
        "TEXT CHECK (publication_status IN ('published', 'staged'))",
    ),
    ("skill_contexts", "publication_reason", "TEXT"),
]
# Code audit identifier allocators' highest issued ids, one per hard-deleting inventory table. Declared in BOTH the
# CREATE TABLE body and here (the owning_node/node_epoch precedent above) because the CREATE body
# is what a fresh database gets and this ALTER is what a warm one gets. Routing warm databases through
# schema_difference.apply_missing_columns instead would drop the CHECK: PRAGMA table_info cannot see a
# CHECK written inside a CREATE TABLE body, so that path reproduces type/NOT NULL/DEFAULT only
# (schema_difference.py:229-244) and its own docstring names this declaration as the fix.
# Manifest-SHIFTING, unlike the entries above, because the columns are in the hashed DDL text; KAI-328
# applies and restamps them inside the next reconcile transaction. Order here matches the CREATE body, so a
# fresh and a warm database reach the same column order for the two SELECT * readers over this table.
ADDITIVE_COLUMNS += [
    (
        "verification_code_inventory_state",
        "highest_file_id",
        "INTEGER NOT NULL DEFAULT 0 CHECK (highest_file_id >= 0)",
    ),
]
# The per-file metrics the audit measures beyond the three line counts, on the current row and on the
# archive that records what a row held before it changed. Zero on a warm database until the next
# complete audit rewrites every file row, which is the same pass that measured them in the first place.
ADDITIVE_COLUMNS += [
    (
        table,
        column,
        definition,
    )
    for table in ("verification_code_files", "verification_code_file_history")
    for column, definition in (
        ("blank_line_count",
         "INTEGER NOT NULL DEFAULT 0 CHECK (blank_line_count >= 0 "
         "AND blank_line_count <= total_line_count)"),
        ("longest_line_characters",
         "INTEGER NOT NULL DEFAULT 0 CHECK (longest_line_characters >= 0)"),
        ("token_count", "INTEGER NOT NULL DEFAULT 0 CHECK (token_count >= 0)"),
    )
]
# Per-invocation telemetry as counts and durations on the
# invocation row itself. No payload of any kind; cost is nullable and always accompanied
# by its basis; the exact rate used is frozen on the row. Also in the CREATE body for
# fresh databases; these entries migrate warm ones.
ADDITIVE_COLUMNS += [
    ("model_execution", "prompt_tokens",
     "INTEGER CHECK (prompt_tokens IS NULL OR prompt_tokens >= 0)"),
    ("model_execution", "completion_tokens",
     "INTEGER CHECK (completion_tokens IS NULL OR completion_tokens >= 0)"),
    ("model_execution", "total_tokens",
     "INTEGER CHECK (total_tokens IS NULL OR total_tokens >= 0)"),
    ("model_execution", "latency_ms",
     "INTEGER CHECK (latency_ms IS NULL OR latency_ms >= 0)"),
    ("model_execution", "cost", "REAL CHECK (cost IS NULL OR cost >= 0)"),
    ("model_execution", "cost_basis",
     "TEXT CHECK (cost_basis IS NULL OR cost_basis IN "
     "('rate_card','local_no_currency','unavailable'))"),
    ("model_execution", "cost_rate", "TEXT"),
]
# Sync receipt counts. Defaults let a warm predecessor database acquire the columns; a sync
# records exact projection counts on the new sync row.
ADDITIVE_COLUMNS += [
    (
        "doctrine_sync",
        "definition_count",
        "INTEGER NOT NULL DEFAULT 0 CHECK (definition_count >= 0)",
    ),
    (
        "doctrine_sync",
        "rule_definition_count",
        "INTEGER NOT NULL DEFAULT 0 CHECK (rule_definition_count >= 0)",
    ),
]
# Lesson pipeline data. A LEARNING carries the observed problem's category, priority, and write-once
# evidence, copied into each of its revisions so triage edits retain their history; a GOTCHA names the
# LEARNED it was promoted from and the plan that carries its fix. All columns stay nullable. A NULL
# category is interpreted as the behavior fallback.
ADDITIVE_COLUMNS += [
    ("gotcha", "source_learned_id", "TEXT"),
    ("gotcha", "fix_plan_id", "TEXT"),
    ("learning", "category", "TEXT"),
    ("learning", "priority", "TEXT"),
    ("learning", "surfaced_by_command", "TEXT"),
    ("learning", "exit_code", "INTEGER"),
    ("learning", "error_excerpt", "TEXT"),
    ("learning", "commit_sha", "TEXT"),
    ("learning", "commit_dirty", "INTEGER"),
    ("learning", "repro", "TEXT"),
    ("learning_revision", "category", "TEXT"),
    ("learning_revision", "priority", "TEXT"),
    ("learned", "root_cause", "TEXT"),
    ("learned", "rejected_alternative", "TEXT"),
    ("learned", "evidence_ids", "TEXT"),
    ("learned", "evidence_hash", "TEXT"),
    ("verification_events", "source_command", "TEXT"),
]
# Endpoint probe answers: the model ids the last probe read at GET <base_url>/models and whether the
# registered model was among them. Declared in BOTH the CREATE body and here so fresh and warm
# databases converge on the same trailing column order.
ADDITIVE_COLUMNS += [
    ("backend_endpoints", "advertised_models", "TEXT"),
    (
        "backend_endpoints",
        "model_advertised",
        "INTEGER CHECK (model_advertised IS NULL OR model_advertised IN (0, 1))",
    ),
]
# Approval preview: the broker's active preview (body, revision, negotiated flag, and
# the owning in-process run key) lives on the approval row itself. Declared in BOTH the CREATE
# body and here (the highest_file_id
# precedent) so fresh and warm databases converge on the same trailing column order.
ADDITIVE_COLUMNS += [
    ("approval_requests", "active_agent_run_id", "TEXT"),
    ("approval_requests", "active_body", "TEXT"),
    (
        "approval_requests",
        "active_revision",
        "INTEGER CHECK (active_revision IS NULL OR active_revision > 0)",
    ),
    (
        "approval_requests",
        "active_negotiated",
        "INTEGER CHECK (active_negotiated IS NULL OR active_negotiated IN (0, 1))",
    ),
]
# Disabled item identities ride the sync receipt. Declared in BOTH the CREATE body and here so
# fresh and warm databases converge on the same trailing column order.
ADDITIVE_COLUMNS += [
    ("doctrine_sync", "disabled_count",
     "INTEGER NOT NULL DEFAULT 0 CHECK (disabled_count >= 0)"),
    ("doctrine_sync", "disabled_ids",
     "TEXT NOT NULL DEFAULT '[]' CHECK (length(disabled_ids) >= 2)"),
]
# additive indexes: applied alongside ADDITIVE_COLUMNS at connect, deliberately NOT in the
# hashed INDEXES list (the FTS_INDEX_SQL precedent), folding them in would shift
# expected_manifest_hash for every existing DB, which reconcile then settles inside the next
# ordinary reconcile transaction; keeping them out avoids the churn rather than a blocked write.
ADDITIVE_INDEX_SQL: list[str] = []

# owner_explicit distinguishes a record an owner made from one a model made. Binary by construction
# (no third value, no null) and 0 is the safe default: an unmarked row is a model row, so a
# missing stamp can never be mistaken for owner authority. The hash includes it only when it is 1,
# so a revision without the stamp keeps verifying.
_OWNER_EXPLICIT = "INTEGER NOT NULL DEFAULT 0 CHECK (owner_explicit IN (0, 1))"
ADDITIVE_COLUMNS += [
    ("plans", "owner_explicit", _OWNER_EXPLICIT),
    ("plan_revision", "owner_explicit", _OWNER_EXPLICIT),
    ("plan_qa", "owner_explicit", _OWNER_EXPLICIT),
]

# owner_explicit=1 is otherwise an assertion. This is what makes it checkable: the transcript
# record the answer was taken from, so any reader can go re-read the owner saying it.
#
# NOT a filesystem path. The owner relocates transcript stores for performance: D:\dev\
# my_ai_experiences\ exists because closed-provider clients slow down as their session directory
# grows, and moving the history is the fix. A pointer that hardcodes a default location is
# therefore broken by an ordinary maintenance action. The reference names a REGISTERED SOURCE and
# a position inside it (source id, file, line, timestamp); resolution goes through the source
# registry, which is the thing that knows where a store currently lives. The observed-source
# registry owns the roots and the relocation contract.
#
# NULL means no evidence recorded, which is every existing row and every model-authored answer.
_EVIDENCE_REF = "TEXT"
ADDITIVE_COLUMNS += [
    ("plan_qa", "evidence_ref", _EVIDENCE_REF),
]

# Answer provenance: who answered, and the session turn when the caller knows it. NULL means not
# recorded.
_ANSWERED_BY = "TEXT CHECK (answered_by IN ('owner','model','joint'))"
ADDITIVE_COLUMNS += [
    ("plan_qa", "answered_by", _ANSWERED_BY),
    ("plan_qa", "answered_turn_id", "TEXT"),
]

# A note on code names the lines it concerns. Both present or both absent, and inside the file,
# is checked in the write path: the overlay carries types only.
ADDITIVE_COLUMNS += [
    ("annotation_notes", "line_start", "INTEGER"),
    ("annotation_notes", "line_end", "INTEGER"),
]

# An evaluation answers yes or no and carries a priority level; it never carries a number. A
# proposal keeps the owner verdict and priority apart from the advisory judge pair, so an
# advisory suggestion can never read as the decision. Declared in BOTH the CREATE bodies and here
# (the highest_file_id precedent) and appended in the same order, so a fresh and a warm database reach
# the same trailing column order. Every column is nullable: an unjudged, undecided proposal is
# the ordinary state. The closed vocabularies are enforced by the record schemas.
ADDITIVE_COLUMNS += [
    ("improvement_proposals", "verdict", "TEXT"),
    ("improvement_proposals", "priority", "TEXT"),
    ("improvement_proposals", "judge_verdict", "TEXT"),
    ("improvement_proposals", "judge_priority", "TEXT"),
    ("eval_runs", "verdict", "TEXT"),
    ("eval_runs", "priority", "TEXT"),
]

# Who may execute a plan, held on the plan and its revisions. NULL means unassigned, which is every
# plan until an executor is stated.
_EXECUTOR ="TEXT CHECK (executor IS NULL OR executor IN ('owner', 'model', 'either'))"
ADDITIVE_COLUMNS += [
    ("plans", "executor", _EXECUTOR),
    ("plan_revision", "executor", _EXECUTOR),
]

# The rules and definitions a plan or research record follows, held on the record and its
# revisions as a JSON array of display id and permanent id pairs. Declared in BOTH the CREATE
# bodies and here. NULL means none is recorded.
ADDITIVE_COLUMNS += [
    ("plans", "doctrine_ids", "TEXT"),
    ("plan_revision", "doctrine_ids", "TEXT"),
]

# A plan's work folder, and a task's structured action with its edit and move hashes. Declared in
# BOTH the CREATE bodies and here. NULL marks a record written before the columns existed.
_TASK_ACTION = "TEXT CHECK (action IS NULL OR action IN ('create','edit','move','read','query','run','delete'))"
_FILE2EDIT_SHA256 = "TEXT CHECK (file2edit_sha256 IS NULL OR length(file2edit_sha256) = 64)"
_FILE2MOVE_SHA256 = "TEXT CHECK (file2move_sha256 IS NULL OR length(file2move_sha256) = 64)"
ADDITIVE_COLUMNS += [
    ("plans", "work_path", "TEXT"),
    ("tasks", "action", _TASK_ACTION),
    ("tasks", "target", "TEXT"),
    ("tasks", "destination", "TEXT"),
    ("tasks", "file2edit_sha256", _FILE2EDIT_SHA256),
    ("tasks", "file2edit_timestamp", "TEXT"),
    ("tasks", "file2move_sha256", _FILE2MOVE_SHA256),
    ("tasks", "file2move_timestamp", "TEXT"),
    ("task_revision", "action", _TASK_ACTION),
    ("task_revision", "target", "TEXT"),
    ("task_revision", "destination", "TEXT"),
]



ADDITIVE_COLUMNS += [
    ("claude_agent_sessions", "parent_session_id", "TEXT"),
    ("claude_agent_sessions", "agent_id", "TEXT"),
    ("claude_session_queue_event", "source_line", "INTEGER CHECK (source_line IS NULL OR source_line >= 1)"),
    ("claude_session_queue_event", "byte_start", "INTEGER CHECK (byte_start IS NULL OR byte_start >= 0)"),
    ("claude_session_queue_event", "byte_length", "INTEGER CHECK (byte_length IS NULL OR byte_length > 0)"),
    ("claude_session_subagent_output", "value_sha256", "TEXT CHECK (value_sha256 IS NULL OR length(value_sha256) = 64)"),
    ("claude_session_subagent_output", "value_bytes", "INTEGER CHECK (value_bytes IS NULL OR value_bytes >= 0)"),
    ("claude_session_subagent_output", "truncated", "INTEGER NOT NULL DEFAULT 0 CHECK (truncated IN (0,1))"),
    ("codex_agent_sessions", "root_session_id", "TEXT"),
    ("codex_agent_sessions", "parent_thread_id", "TEXT"),
    ("codex_session_record", "message_sha256", "TEXT CHECK (message_sha256 IS NULL OR length(message_sha256) = 64)"),
    ("codex_session_subagent", "record_id", "TEXT"),
    ("codex_session_subagent", "source_line", "INTEGER CHECK (source_line IS NULL OR source_line >= 1)"),
    ("codex_session_subagent", "trigger_turn", "TEXT"),
    ("codex_session_record", "author", "TEXT"),
    ("codex_session_record", "recipient", "TEXT"),
    ("codex_session_token_usage", "cache_write_input_tokens", "INTEGER"),
    ("codex_session_token_usage", "last_input_tokens", "INTEGER"),
    ("codex_session_token_usage", "last_cached_input_tokens", "INTEGER"),
    ("codex_session_token_usage", "last_cache_write_input_tokens", "INTEGER"),
    ("codex_session_token_usage", "last_output_tokens", "INTEGER"),
    ("codex_session_token_usage", "last_reasoning_output_tokens", "INTEGER"),
    ("codex_session_token_usage", "last_total_tokens", "INTEGER"),
    ("codex_session_token_usage", "model_context_window", "INTEGER"),
]


__all__ = [
    "ADDITIVE_COLUMNS",
    "ADDITIVE_INDEX_SQL",
    "ROOT_RECORD_TABLES",
]
