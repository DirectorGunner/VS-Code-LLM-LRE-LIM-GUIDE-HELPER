"""Bounded ordered kaizen.db DDL statements."""

DDL_PART = [
    # Orchestration session records. kaizen_agent_sessions
    # is one controlled session envelope: controller/mode carry the workflow enums (see
    # orchestration.modes CONTROLLERS / SESSION_MODES), auth_mode the billing lane (none|subscription|api-key, the
    # Claude lanes require subscription and Codex accepts subscription or api-key). owning_node/node_epoch
    # are the fleet fence columns (NULL until the daemon writes them); vendor_session_root_id/vendor_thread_id
    # key back to the vendor session (forks keep the root).
    """
    CREATE TABLE IF NOT EXISTS kaizen_agent_sessions (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        task_id TEXT,
        controller TEXT NOT NULL CHECK (controller IN ('kaizen_controlled', 'externally_controlled')),
        mode TEXT NOT NULL,
        engine TEXT,
        auth_mode TEXT NOT NULL,
        owning_node TEXT,
        node_epoch INTEGER,
        vendor_session_root_id TEXT,
        vendor_thread_id TEXT,
        cwd TEXT,
        git_branch TEXT,
        state TEXT NOT NULL CHECK (state IN ('open', 'closed', 'canceled', 'failed')),
        summary TEXT NOT NULL,
        content_hash TEXT NOT NULL
    )
    """,
    # Session-scoped user instruction records (child of kaizen_agent_sessions via session_id). Append-only:
    # one row per instruction the controller injects into a session. seq is a per-session gapless
    # ordinal so the session timeline renders instructions in submission order.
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
    # Approval-request projection (child of kaizen_agent_sessions). correlation_id is the harness request key;
    # request_type/state are the approval state machine
    # (state {open, approved, denied, canceled, cleared_by_engine, deferred}). decided_by {auto|human}
    # and rule_id stay NULL until a decision lands. An approval update is the state machine: an already-decided
    # request refuses re-decision.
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
        content_hash TEXT NOT NULL,
        active_agent_run_id TEXT,
        active_body TEXT,
        active_revision INTEGER CHECK (active_revision IS NULL OR active_revision > 0),
        active_negotiated INTEGER CHECK (active_negotiated IS NULL OR active_negotiated IN (0, 1))
    )
    """,
    # Named per-engine mode profiles. profile_json is an EXTENSIBLE per-engine
    # JSON mapping keyed by engine (validated per-engine at consume time): Claude's permission-mode /
    # allow-rules shape drops in additively with ZERO migration, this shape is the hard
    # contract.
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
    # Typed policy-authority rules for the decision chokepoint.
    # Each row is one DB-overridable allow/ask/deny rule the PolicyEngine layers UNDER the code
    # INVARIANTS (a rule can never widen a hard-deny). rule_type {allow,ask,deny}; verb the policy verb
    # ('any' = every verb); match_kind {exact_command, path_prefix}; pattern the normal-form command or
    # canonical path prefix; engine NULL matches any engine, else must equal the actor engine; enabled
    # gates the row (disabled = ignored). SCHEMA-ONLY until a live producer, validated via the
    # 'authority_rule' kind and stored/loaded by orchestration.policy (store_rule/load_rules); no CLI leaf
    # wiring lands here (the mode_profiles precedent).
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
    # backend registry, remote model endpoints normalized into kaizen.db (relational >
    # JSON blob). One row per advertised endpoint: base_url + the lanes it serves
    # (JSON list subset of ["embed","text","judge","rerank"]) + the model it exposes. priority orders
    # failover (lower = tried first, matching how a preference list reads); health/last_probe are the
    # probe health cache the resolver reads WITHOUT re-probing (no hot loop); enabled gates a row
    # out of resolution without deleting it. node_id soft-links a fleet node (the model-server that
    # advertises it; NULL for a plain local/env endpoint). Env vars remain the zero-config single-endpoint
    # path, an empty table means resolve_endpoint() returns None and callers fall back to the env-var
    # backend UNCHANGED.
    # content_hash remains nullable for legacy schema compatibility; backend_registry always writes it.
    # advertised_models holds the JSON list of model ids the last probe read at GET <base_url>/models,
    # null when the list was unavailable, and model_advertised whether the registered model was among
    # them. Both are declared in the CREATE body and the additive list so fresh and warm databases
    # converge on the same trailing column order.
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
        content_hash TEXT,
        advertised_models TEXT,
        model_advertised INTEGER CHECK (model_advertised IS NULL OR model_advertised IN (0, 1))
    )
    """,
    # Validated skill-context snapshots. Python skill-management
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
    # Address-only responsive skill bindings on plan/task records.
    # Revision-promoted: each row binds to the exact record revision that carried
    # it; content is NEVER inlined (validated at the payload boundary), only the
    # durable store address plus its expected hash. KAI-328 additive; the next
    # ordinary reconcile settles the manifest.
    """
    CREATE TABLE IF NOT EXISTS skill_binding (
        id TEXT PRIMARY KEY,
        target_type TEXT NOT NULL CHECK (target_type IN ('plan', 'task')),
        target_id TEXT NOT NULL,
        target_revision_id TEXT NOT NULL,
        skill TEXT NOT NULL CHECK (length(trim(skill)) BETWEEN 1 AND 120),
        path TEXT NOT NULL CHECK (
            length(trim(path)) > 0 AND path NOT LIKE '/%' AND path NOT LIKE '%..%'
        ),
        line_start INTEGER CHECK (line_start IS NULL OR line_start >= 1),
        line_end INTEGER CHECK (line_end IS NULL OR line_end >= line_start),
        content_sha256 TEXT NOT NULL CHECK (length(content_sha256) = 64),
        reason TEXT NOT NULL CHECK (length(trim(reason)) BETWEEN 1 AND 200),
        discovery_source TEXT,
        created_at TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL CHECK (
            length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)
        ),
        creator_kind TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')),
        CHECK ((line_start IS NULL) = (line_end IS NULL))
    )
    """,
    # Durable capability snapshot. One row per
    # (workspace_root, engine_id): the EXACT engine capability wire object (snapshot_json) plus the
    # endpoint_config_hash the probe observed and the probed_at instant. Written per-engine after each
    # successful probe so one slow engine never blocks persisting the others; read instantly by
    # session/capabilities without refresh.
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
    # Session request receipts now live in the unified operation_receipt table::
    # the exactly-once serializer is that table's request_id PRIMARY KEY.
    # Phase one of the two-phase claim: the durable INTENT a request records BEFORE it opens
    # a vendor child. The receipt above cannot move earlier, it commits with the initial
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
    # base is `runtime/orchestration/runtime/vendor-driving` under the project data root and is reconstructed
    # at reconciliation time with its containment re-proven. EXT-201 bars an absolute path from a
    # request record, and `assert_redacted` would not catch a `D:\dev` one. `child_pid` is evidence
    # for a liveness check, never a kill target: a pid is not an identity across a restart, so a live
    # one becomes a recovery requirement (the rule `orphan_reconcile.py:87-95` already applies to the
    # writer lease's own tracked children).
    #
    # Manifest-SHIFTING (a new declared table), the expected-additive class under KAI-328, applied
    # and reconciled inside the next ordinary reconcile transaction with no write denied in between.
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
        updated_at TEXT NOT NULL
    )
    """,
]
