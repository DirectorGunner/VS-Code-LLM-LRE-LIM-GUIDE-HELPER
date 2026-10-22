"""Bounded ordered kaizen.db DDL statements."""

DDL_PART = [
    """
    CREATE TABLE IF NOT EXISTS subagent_packets (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        target_id TEXT,
        request_id TEXT,
        packet_type TEXT NOT NULL,
        title TEXT NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        payload_json TEXT NOT NULL,
        content_hash TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS diagnostic_packets (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        task_id TEXT,
        packet_type TEXT NOT NULL,
        status TEXT NOT NULL,
        title TEXT NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        payload_json TEXT NOT NULL,
        content_hash TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS anti_patterns (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        scope TEXT NOT NULL,
        status TEXT NOT NULL,
        title TEXT NOT NULL,
        symptom TEXT NOT NULL,
        maintainability_harm TEXT NOT NULL,
        trigger_evidence TEXT NOT NULL,
        preferred_correction TEXT NOT NULL,
        valid_exceptions TEXT NOT NULL,
        verification TEXT NOT NULL,
        summary TEXT NOT NULL,
        content_hash TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS reports (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        report_type TEXT NOT NULL,
        scope TEXT NOT NULL,
        path TEXT NOT NULL,
        summary TEXT NOT NULL,
        content_hash TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS improvement_proposals (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        contract TEXT NOT NULL,
        status TEXT NOT NULL,
        title TEXT NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        payload_json TEXT,
        content_hash TEXT NOT NULL,
        verdict TEXT,
        priority TEXT,
        judge_verdict TEXT,
        judge_priority TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS generative_runs (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        task_id TEXT,
        backend TEXT NOT NULL,
        template TEXT NOT NULL,
        endpoint TEXT,
        workflow_hash TEXT NOT NULL,
        workflow_artifact_id TEXT,
        seed TEXT,
        models_json TEXT,
        status TEXT NOT NULL,
        prompt_id TEXT,
        output_artifact_ids_json TEXT,
        output_dir TEXT,
        latency_ms INTEGER,
        summary TEXT NOT NULL,
        content_hash TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS pii_scan (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        task_id TEXT,
        trace_id TEXT,
        source_ref TEXT,
        regex_hit_count INTEGER NOT NULL,
        model_hit_count INTEGER NOT NULL,
        hits_json TEXT NOT NULL,
        model TEXT,
        provider TEXT,
        summary TEXT NOT NULL,
        content_hash TEXT NOT NULL
    )
    """,
    # Durable key/value settings. Holds `active_embedding_model` (the model read
    # for retrieval), so the active index is a stored fact, not an env-var guess. This config is not a
    # test-data surface.
    """
    CREATE TABLE IF NOT EXISTS db_settings (
        key        TEXT PRIMARY KEY,
        value      TEXT,
        updated_at TEXT NOT NULL
    )
    """,
    # Route/A-B execution metadata for generative runs (one row per run). Child of
    # generative_runs: route lane (api|mcp), managed-runtime profile, MCP candidate identity,
    # and the ab_pair_id grouping the two runs of an api-versus-mcp comparison pair. payload_json reserves room for
    # future route fields without another DDL change.
    """
    CREATE TABLE IF NOT EXISTS generative_run_routes (
        run_id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        route TEXT NOT NULL,
        runtime_profile TEXT,
        mcp_candidate TEXT,
        mcp_version TEXT,
        ab_pair_id TEXT,
        payload_json TEXT
    )
    """,
]
