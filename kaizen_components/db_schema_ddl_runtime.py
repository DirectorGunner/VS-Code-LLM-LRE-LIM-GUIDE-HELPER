"""Bounded ordered kaizen.db DDL statements."""

DDL_PART = [
    # Authoritative orchestration ledger (additive; SCHEMA_VERSION stays 1). agent_runs is one
    # execution ENVELOPE per tracked agent run (runtime host/sandbox/approval reproducibility fields,
    # SOFT-linked to task_id like the other annotational task_id columns). state/failure_category are a
    # DENORMALIZED cache for R0/T7 display ONLY -- never authoritative: gates and the K1 child-leak
    # invariant recompute run state from agent_events (the source of truth). is_test comes via the
    # ADDITIVE path (root table -> TEST_ROOT_TABLES), so it is not in this CREATE DDL.
    """
    CREATE TABLE IF NOT EXISTS agent_runs (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        task_id TEXT,
        agent_type TEXT NOT NULL,
        surface TEXT NOT NULL,
        host TEXT,
        sandbox_mode TEXT,
        approval_mode TEXT,
        os TEXT,
        extension_version TEXT,
        agent_version TEXT,
        model TEXT,
        worktree_path TEXT,
        cwd TEXT,
        git_branch TEXT,
        git_commit TEXT,
        state TEXT,
        failure_category TEXT,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        content_hash TEXT NOT NULL
    )
    """,
    # Append-only lifecycle events for one run (child of agent_runs via the HARD agent_run_id link,
    # K1-orphan-scanned). This is the AUTHORITATIVE input the reducer folds into run state. Each row is
    # (event_kind x marker) with an optional correlation_id span key (child/approval/turn/tool id).
    # sequence_no is a harness-assigned gapless MAX+1 per run (never emitter-supplied). source_event_id
    # is a nullable vendor dedup key; the partial UNIQUE index + INSERT OR IGNORE make replay idempotent.
    # No is_test column: purged via the parent run's is_test (TEST_PURGE_SQL cascade), like revisions.
    """
    CREATE TABLE IF NOT EXISTS agent_events (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        agent_run_id TEXT NOT NULL,
        sequence_no INTEGER NOT NULL,
        source_event_id TEXT,
        correlation_id TEXT,
        event_kind TEXT NOT NULL,
        marker TEXT NOT NULL,
        code TEXT,
        name TEXT,
        status_message TEXT,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        content_hash TEXT NOT NULL
    )
    """,
    # Orchestration session records (v8 M2 / C1-C5, additive; SCHEMA_VERSION stays 1). agent_sessions
    # is one controlled session envelope: controller/mode carry the v8 workflow enums (see
    # orchestration.modes CONTROLLERS / SESSION_MODES), auth_mode the billing lane (none|subscription|api-key -- the
    # subscription/api-key value space is RESERVED for the deferred M-CLAUDE Claude lanes, accepted now
    # with no live producer). owning_node/node_epoch are the fleet fence columns (NULL until the daemon
    # writes them); vendor_session_root_id/vendor_thread_id key back to the vendor session (forks keep
    # the root). is_test via the ADDITIVE path (root table -> TEST_ROOT_TABLES), not this CREATE DDL.
    """
    CREATE TABLE IF NOT EXISTS agent_sessions (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        task_id TEXT,
        controller TEXT NOT NULL,
        mode TEXT NOT NULL,
        engine TEXT,
        auth_mode TEXT NOT NULL,
        owning_node TEXT,
        node_epoch INTEGER,
        vendor_session_root_id TEXT,
        vendor_thread_id TEXT,
        cwd TEXT,
        git_branch TEXT,
        state TEXT NOT NULL,
        summary TEXT NOT NULL,
        content_hash TEXT NOT NULL
    )
    """,
    # Exact plaintext SDK-boundary occurrences and immutable user revisions (v6 D15). Payloads are
    # deliberately unencrypted BLOBs; hashes provide byte integrity, not confidentiality or identity.
    """
    CREATE TABLE IF NOT EXISTS model_io_entries (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        session_id TEXT NOT NULL,
        agent_run_id TEXT NOT NULL,
        created_event_id TEXT NOT NULL,
        turn_id TEXT,
        source_event_id TEXT NOT NULL,
        direction TEXT NOT NULL CHECK (direction IN ('outbound', 'inbound', 'internal')),
        boundary_kind TEXT NOT NULL CHECK (boundary_kind IN ('query_configuration', 'user_message', 'sdk_message', 'callback_input', 'callback_output', 'control_request', 'control_result', 'revision')),
        payload_format TEXT NOT NULL CHECK (payload_format IN ('sdk-json-v1', 'revision-json-v1')),
        payload BLOB NOT NULL,
        payload_sha256 TEXT NOT NULL CHECK (length(payload_sha256) = 64),
        payload_bytes INTEGER NOT NULL CHECK (payload_bytes >= 0 AND payload_bytes <= 33554432),
        delivery_state TEXT NOT NULL CHECK (delivery_state IN ('prepared', 'accepted', 'committed', 'uncertain', 'recorded')),
        CHECK (
            (direction = 'outbound' AND boundary_kind IN ('query_configuration', 'user_message', 'callback_output', 'control_request') AND payload_format = 'sdk-json-v1' AND delivery_state IN ('prepared', 'accepted', 'committed', 'uncertain'))
            OR (direction = 'inbound' AND boundary_kind IN ('sdk_message', 'callback_input', 'control_result') AND payload_format = 'sdk-json-v1' AND delivery_state = 'committed')
            OR (direction = 'internal' AND boundary_kind = 'revision' AND payload_format = 'revision-json-v1' AND delivery_state = 'recorded')
        )
    )
    """,
    # Exact provider-visible occurrences captured from CLI/extension Observe surfaces. This table is
    # additive and deliberately separate from model_io_entries: provider capture has a wider event
    # vocabulary and must not weaken or rebuild the pinned SDK-boundary CHECK matrix.
    """
    CREATE TABLE IF NOT EXISTS provider_io_entries (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        session_id TEXT NOT NULL,
        agent_run_id TEXT NOT NULL,
        created_event_id TEXT NOT NULL,
        projected_event_id TEXT NOT NULL,
        ingress_event_id TEXT NOT NULL,
        transport_id TEXT NOT NULL CHECK (transport_id IN ('codex-vscode', 'claude-vscode', 'codex-cli', 'claude-cli', 'codex-hook', 'claude-hook', 'ollama', 'llama-cpp')),
        provider TEXT NOT NULL CHECK (provider IN ('codex', 'claude', 'ollama', 'llama.cpp')),
        vendor_session_root_id TEXT NOT NULL,
        vendor_thread_id TEXT,
        vendor_turn_id TEXT,
        source_event_id TEXT,
        source_sequence INTEGER CHECK (source_sequence IS NULL OR source_sequence >= 0),
        source_timestamp TEXT,
        capture_kind TEXT NOT NULL CHECK (capture_kind IN ('user_prompt', 'assistant_delta', 'assistant_message', 'assistant_final', 'visible_reasoning_summary', 'action_start', 'action_progress', 'action_result', 'approval_request', 'approval_result', 'error', 'status', 'session_start', 'session_end', 'gap')),
        visibility TEXT NOT NULL CHECK (visibility IN ('displayed_to_user', 'capture_gap')),
        display_text TEXT NOT NULL,
        supersedes_provider_io_id TEXT,
        payload_format TEXT NOT NULL CHECK (payload_format = 'provider-event-bytes-v1'),
        payload BLOB NOT NULL,
        payload_sha256 TEXT NOT NULL CHECK (length(payload_sha256) = 64),
        payload_bytes INTEGER NOT NULL CHECK (payload_bytes >= 0 AND payload_bytes <= 33554432),
        CHECK ((capture_kind = 'gap') = (visibility = 'capture_gap'))
    )
    """,
    # Session-scoped user instruction records (child of agent_sessions via session_id). Append-only:
    # one row per instruction the controller injects into a session. seq is a per-session gapless
    # ordinal so C5 renders instructions in submission order. is_test via the ADDITIVE path.
    """
    CREATE TABLE IF NOT EXISTS user_instructions (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        session_id TEXT NOT NULL,
        seq INTEGER NOT NULL,
        instruction TEXT NOT NULL,
        summary TEXT NOT NULL,
        content_hash TEXT NOT NULL
    )
    """,
    # Goal create/update lifecycle (child of agent_sessions). The Kaizen goal is the canonical
    # cross-vendor goal projection (engines with no native goal store map to C3). state tracks the
    # goal lifecycle; C3 update rewrites the row in place (no revision table -- goals are lightweight
    # and their history is the session timeline). is_test via the ADDITIVE path.
    """
    CREATE TABLE IF NOT EXISTS goals (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        session_id TEXT NOT NULL,
        state TEXT NOT NULL,
        title TEXT NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        content_hash TEXT NOT NULL
    )
    """,
    # Approval-request view projection (child of agent_sessions). correlation_id keys back to an
    # agent_events span (the supervisor's approval span); request_type/state are the C4 state machine
    # (state {open, approved, denied, canceled, cleared_by_engine, deferred}). decided_by {auto|human}
    # and rule_id stay NULL until a decision lands. C4 update is the state machine: an already-decided
    # request refuses re-decision. is_test via the ADDITIVE path.
    """
    CREATE TABLE IF NOT EXISTS approval_requests (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        session_id TEXT NOT NULL,
        correlation_id TEXT,
        request_type TEXT NOT NULL,
        state TEXT NOT NULL,
        decided_by TEXT,
        rule_id TEXT,
        summary TEXT NOT NULL,
        content_hash TEXT NOT NULL
    )
    """,
    # Named per-engine mode profiles (v8 M2 exit criterion). profile_json is an EXTENSIBLE per-engine
    # JSON mapping keyed by engine (validated per-engine at consume time): Claude's permission-mode /
    # allow-rules shape drops in additively at M-CLAUDE with ZERO migration -- this shape is the hard
    # contract. Config-like root table; carries is_test via the ADDITIVE path so live-test profiles purge.
    """
    CREATE TABLE IF NOT EXISTS mode_profiles (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        name TEXT NOT NULL,
        profile_json TEXT NOT NULL,
        summary TEXT NOT NULL,
        content_hash TEXT NOT NULL
    )
    """,
    # Typed policy-authority rules for the M3 decision chokepoint (additive; SCHEMA_VERSION stays 1).
    # Each row is one DB-overridable allow/ask/deny rule the PolicyEngine layers UNDER the code
    # INVARIANTS (a rule can never widen a hard-deny). rule_type {allow,ask,deny}; verb the policy verb
    # ('any' = every verb); match_kind {exact_command, path_prefix}; pattern the normal-form command or
    # canonical path prefix; engine NULL matches any engine, else must equal the actor engine; enabled
    # gates the row (disabled = ignored). SCHEMA-ONLY until a live producer -- validated via the
    # 'authority_rule' kind and stored/loaded by orchestration.policy (store_rule/load_rules); no CLI op
    # or args.py wiring lands here (the mode_profiles precedent). is_test via the ADDITIVE path (root
    # table -> TEST_ROOT_TABLES), so it is not in this CREATE DDL.
    """
    CREATE TABLE IF NOT EXISTS authority_rules (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        rule_type TEXT NOT NULL,
        verb TEXT NOT NULL,
        match_kind TEXT NOT NULL,
        pattern TEXT NOT NULL,
        engine TEXT,
        enabled INTEGER NOT NULL DEFAULT 1,
        summary TEXT NOT NULL,
        content_hash TEXT NOT NULL
    )
    """,
    # v8 M13 backend registry (B8) -- remote model endpoints normalized into kaizen.db (relational >
    # JSON blob, plan §C.3). One row per advertised endpoint: base_url + the lanes it serves
    # (JSON list subset of ["embed","text","judge","rerank"]) + the model it exposes. priority orders
    # failover (lower = tried first, matching how a preference list reads); health/last_probe are the
    # B8 --probe health cache the resolver reads WITHOUT re-probing (no hot loop); enabled gates a row
    # out of resolution without deleting it. node_id soft-links a fleet node (the model-server that
    # advertises it; NULL for a plain local/env endpoint). Env vars remain the zero-config single-endpoint
    # path -- an empty table means resolve_endpoint() returns None and callers fall back to the env-var
    # backend UNCHANGED. is_test via the ADDITIVE path (root table -> TEST_ROOT_TABLES), not this CREATE DDL.
    # content_hash remains nullable for legacy schema compatibility; backend_registry always writes it.
    """
    CREATE TABLE IF NOT EXISTS backend_endpoints (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        node_id TEXT,
        base_url TEXT NOT NULL,
        lanes TEXT NOT NULL,
        model TEXT NOT NULL,
        priority INTEGER NOT NULL DEFAULT 100,
        health TEXT,
        last_probe TEXT,
        enabled INTEGER NOT NULL DEFAULT 1,
        content_hash TEXT
    )
    """,
    # Validated skill-context snapshots (additive; SCHEMA_VERSION stays 1). Python skill-management
    # code is authoritative for discovery, validation, links, indexes, and host policy. These tables
    # retain only portable metadata, complete snapshot provenance, and reconciliation events; skill
    # prose and machine-absolute paths remain on disk and are read only after a live hash check.
    """
    CREATE TABLE IF NOT EXISTS skill_context_syncs (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        completed_at TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('complete')),
        plan_hash TEXT NOT NULL,
        inventory_hash TEXT NOT NULL,
        skill_count INTEGER NOT NULL CHECK (skill_count >= 0),
        surface_count INTEGER NOT NULL CHECK (surface_count >= 0),
        hosts_json TEXT NOT NULL,
        is_current INTEGER NOT NULL DEFAULT 0 CHECK (is_current IN (0, 1)),
        summary TEXT NOT NULL,
        content_hash TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS skill_contexts (
        id TEXT PRIMARY KEY,
        sync_id TEXT NOT NULL,
        skill_name TEXT NOT NULL,
        description TEXT NOT NULL,
        covers_json TEXT NOT NULL,
        skill_md_relpath TEXT NOT NULL,
        skill_sha256 TEXT NOT NULL,
        package_sha256 TEXT NOT NULL,
        validation_status TEXT NOT NULL CHECK (validation_status IN ('valid', 'invalid')),
        validation_errors_json TEXT NOT NULL,
        content_hash TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS skill_context_surfaces (
        id TEXT PRIMARY KEY,
        context_id TEXT NOT NULL,
        host TEXT NOT NULL CHECK (host IN ('codex', 'claude')),
        surface_relpath TEXT NOT NULL,
        path_kind TEXT NOT NULL CHECK (path_kind IN ('link', 'real_directory', 'missing')),
        validation_status TEXT NOT NULL CHECK (
            validation_status IN ('missing', 'correct', 'wrong_target', 'dangling_link', 'real_directory')
        ),
        content_hash TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS skill_context_events (
        id TEXT PRIMARY KEY,
        sync_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        event_type TEXT NOT NULL CHECK (event_type IN ('added', 'updated', 'retired', 'snapshot_applied')),
        skill_name TEXT,
        summary TEXT NOT NULL,
        payload_json TEXT NOT NULL,
        content_hash TEXT NOT NULL
    )
    """,
    # ARC-039 durable capability snapshot (owner-authorized table; SCHEMA_VERSION stays 1, but this add
    # DOES shift ddl_sha256 / the manifest -- the next ordinary K1 reconciles it, ARC-067). One row per
    # (workspace_root, engine_id): the EXACT engine capability wire object (snapshot_json) plus the
    # endpoint_config_hash the probe observed and the probed_at instant. Written per-engine after each
    # successful probe so one slow engine never blocks persisting the others (ARC-040); read instantly by
    # session/capabilities without refresh (ARC-039). Config-like root: carries is_test via the ADDITIVE
    # path (TEST_ROOT_TABLES) so live-test rows purge under K7. content_hash covers the row core.
    """
    CREATE TABLE IF NOT EXISTS capability_snapshots (
        workspace_root TEXT NOT NULL,
        engine_id TEXT NOT NULL,
        snapshot_json TEXT NOT NULL,
        endpoint_config_hash TEXT,
        probed_at TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        PRIMARY KEY (workspace_root, engine_id)
    )
    """,
    # ARC-068 durable session request receipt. One row per accepted session/start or session/turn,
    # keyed by the client's own correlation id: `client_request_id` is the PRIMARY KEY, so SQLite's
    # automatic unique index IS the exactly-once serializer -- a concurrent duplicate loses the insert
    # instead of forking the conversation. No second CREATE UNIQUE INDEX is declared, because a
    # non-INTEGER PRIMARY KEY already carries one and a redundant index is write amplification.
    #
    # The row records IDENTITY and STATE only. `request_sha256` is the canonical authority-relevant
    # request digest, never the request: the prompt plaintext already lives in agent_events.body, and
    # ARC-068 bars prompt text, model reply, credential, and absolute path outright. `response_code` is
    # a bounded DENIED_/ERROR_/OK token, not a response body -- the OK response carries
    # `workspace_root`, which is an absolute path that assert_redacted's HOME-only patterns would not
    # catch. Declaring no free-text column is what keeps that true later.
    #
    # Manifest-SHIFTING (a new declared table), which under ARC-067 is the expected-additive class:
    # the next ordinary K1 applies it and reconciles the stamp inside the same transaction, and no
    # write is denied in between. That is asserted, not assumed, by ReceiptManifestGatePart.
    """
    CREATE TABLE IF NOT EXISTS session_request_receipts (
        client_request_id TEXT PRIMARY KEY,
        operation TEXT NOT NULL CHECK (operation IN ('session/start', 'session/turn')),
        request_sha256 TEXT NOT NULL,
        state TEXT NOT NULL CHECK (state IN ('claimed', 'accepted', 'terminal')),
        session_id TEXT,
        agent_run_id TEXT,
        response_code TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        is_test INTEGER NOT NULL DEFAULT 0
    )
    """,
    # ARC-068 phase one of the two-phase claim: the durable INTENT a request records BEFORE it opens
    # a vendor child. The receipt above cannot move earlier -- it commits with the initial
    # authoritative record effects in one transaction, and on the resume path those do not exist
    # until the conversation has been rebuilt, by which time the Codex child is already open. This
    # row is what covers that window: a daemon that dies between the spawn and the claim leaves an
    # intent with no receipt, which recovery refuses instead of letting a retry spawn a second child.
    #
    # `intent_id` is the key rather than `client_request_id`, because the orphaned CHILD has to be
    # reconcilable whether or not the client sent a correlation id; `client_request_id` is UNIQUE so
    # that when one IS sent, SQLite's index is the same serializer the receipt's PRIMARY KEY is.
    #
    # `vendor_runtime_key` is the BOUNDED LEAF NAME of the runtime directory, never its path: the
    # base is `AI/work/orchestration/runtime/vendor-driving` under the repo root and is reconstructed
    # at reconciliation time with its containment re-proven. ARC-068 bars an absolute path from a
    # request record, and `assert_redacted` would not catch a `D:\dev` one. `child_pid` is evidence
    # for a liveness check, never a kill target: a pid is not an identity across a restart, so a live
    # one becomes a recovery requirement (the rule `orphan_reconcile.py:87-95` already applies to the
    # writer lease's own tracked children).
    #
    # Manifest-SHIFTING (a new declared table) -- the expected-additive class under ARC-067, applied
    # and reconciled inside the next ordinary K1 transaction with no write denied in between.
    """
    CREATE TABLE IF NOT EXISTS session_request_intents (
        intent_id TEXT PRIMARY KEY,
        client_request_id TEXT UNIQUE,
        operation TEXT NOT NULL CHECK (operation IN ('session/start', 'session/turn')),
        request_sha256 TEXT NOT NULL,
        daemon_nonce TEXT NOT NULL,
        vendor_runtime_key TEXT,
        child_pid INTEGER,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        is_test INTEGER NOT NULL DEFAULT 0
    )
    """,
]
