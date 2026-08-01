"""Bounded ordered kaizen.db DDL statements."""

DDL_PART = [
    """
    CREATE TABLE IF NOT EXISTS subagent_packets (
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
    CREATE TABLE IF NOT EXISTS agentgateway_events (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        event_type TEXT NOT NULL,
        status TEXT NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        payload_json TEXT NOT NULL,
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
    CREATE TABLE IF NOT EXISTS private_policy (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        scope TEXT NOT NULL,
        trigger TEXT NOT NULL,
        priority TEXT NOT NULL,
        status TEXT NOT NULL,
        title TEXT NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        source_command TEXT,
        writer_role TEXT,
        content_hash TEXT NOT NULL,
        current_revision_id TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS private_policy_revision (
        id TEXT PRIMARY KEY,
        policy_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        revision_number INTEGER NOT NULL,
        trigger TEXT NOT NULL,
        priority TEXT NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        status TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        previous_hash TEXT,
        source_command TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS evidence_documents (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        source_lock_id TEXT,
        task_id TEXT,
        origin_kind TEXT NOT NULL,
        origin_ref TEXT NOT NULL,
        media_type TEXT,
        backend TEXT NOT NULL,
        backend_version TEXT,
        extraction_method TEXT,
        extraction_confidence REAL,
        block_count INTEGER,
        chunk_count INTEGER,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        is_test INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS evidence_blocks (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        document_id TEXT NOT NULL,
        block_index INTEGER NOT NULL,
        block_type TEXT NOT NULL,
        page_no INTEGER,
        bbox_json TEXT,
        section_path TEXT,
        text TEXT NOT NULL,
        image_ref TEXT,
        extraction_method TEXT,
        confidence REAL,
        content_hash TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS evidence_chunks (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        document_id TEXT NOT NULL,
        source_lock_id TEXT,
        chunk_index INTEGER NOT NULL,
        text TEXT NOT NULL,
        start_index INTEGER,
        end_index INTEGER,
        token_count INTEGER,
        context TEXT,
        chunker TEXT NOT NULL,
        backend TEXT,
        neighbor_prev_id TEXT,
        neighbor_next_id TEXT,
        content_hash TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS trace_events (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        task_id TEXT,
        trace_id TEXT,
        parent_event_id TEXT,
        kind TEXT NOT NULL,
        name TEXT,
        level TEXT NOT NULL,
        environment TEXT,
        session_id TEXT,
        status TEXT NOT NULL,
        status_message TEXT,
        model TEXT,
        provider TEXT,
        prompt_tokens INTEGER,
        completion_tokens INTEGER,
        total_tokens INTEGER,
        cost REAL,
        latency_ms INTEGER,
        tags_json TEXT,
        input_ref TEXT,
        output_ref TEXT,
        redaction_status TEXT,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        is_test INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS eval_scores (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        trace_event_id TEXT,
        eval_run_id TEXT,
        verification_id TEXT,
        name TEXT NOT NULL,
        value_num REAL,
        value_label TEXT,
        data_type TEXT NOT NULL,
        source TEXT NOT NULL,
        comment TEXT,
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
        baseline_score REAL,
        candidate_score REAL,
        metric TEXT,
        payload_json TEXT,
        content_hash TEXT NOT NULL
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
        content_hash TEXT NOT NULL,
        is_test INTEGER NOT NULL DEFAULT 0
    )
    """,
    # Durable key/value settings (additive; SCHEMA_VERSION stays 1). Holds `active_embedding_model` (the model E4/O5 read
    # for retrieval), so the active index is a stored fact, not an env-var guess. Config, NOT
    # is_test-scoped: excluded from the K7 purge.
    """
    CREATE TABLE IF NOT EXISTS db_settings (
        key        TEXT PRIMARY KEY,
        value      TEXT,
        updated_at TEXT NOT NULL
    )
    """,
    # Route/A-B execution metadata for generative runs (one row per run). Child of
    # generative_runs: route lane (api|mcp), managed-runtime profile, MCP candidate identity,
    # and the ab_pair_id grouping the two runs of a Y9 pair. payload_json reserves room for
    # future route fields without another DDL change. is_test mirrors the parent run so K7
    # purge removes it with the run. Additive-only: no SCHEMA_VERSION bump (owner freeze).
    """
    CREATE TABLE IF NOT EXISTS generative_run_routes (
        run_id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        route TEXT NOT NULL,
        runtime_profile TEXT,
        mcp_candidate TEXT,
        mcp_version TEXT,
        ab_pair_id TEXT,
        payload_json TEXT,
        is_test INTEGER NOT NULL DEFAULT 0
    )
    """,
]
