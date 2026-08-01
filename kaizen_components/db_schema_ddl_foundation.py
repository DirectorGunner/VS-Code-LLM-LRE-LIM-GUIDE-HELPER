"""Bounded ordered kaizen.db DDL statements."""

DDL_PART = [
    """
    CREATE TABLE IF NOT EXISTS schema_version (
        id TEXT PRIMARY KEY,
        schema_version INTEGER NOT NULL,
        migration_id TEXT NOT NULL,
        applied_at TEXT NOT NULL,
        tool_version TEXT NOT NULL,
        manifest_hash TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS gotcha (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        scope TEXT NOT NULL,
        status TEXT NOT NULL,
        title TEXT NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        source_task_id TEXT,
        source_command TEXT,
        writer_role TEXT,
        artifact_ids_json TEXT,
        content_hash TEXT NOT NULL,
        current_revision_id TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS gotcha_revision (
        id TEXT PRIMARY KEY,
        gotcha_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        revision_number INTEGER NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        status TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        previous_hash TEXT,
        source_command TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS learning (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        scope TEXT NOT NULL,
        status TEXT NOT NULL,
        title TEXT NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        source_task_id TEXT,
        source_command TEXT,
        writer_role TEXT,
        artifact_ids_json TEXT,
        source_gotcha_id TEXT,
        content_hash TEXT NOT NULL,
        current_revision_id TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS learning_revision (
        id TEXT PRIMARY KEY,
        learning_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        revision_number INTEGER NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        status TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        previous_hash TEXT,
        source_command TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS learned (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        scope TEXT NOT NULL,
        status TEXT NOT NULL,
        title TEXT NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        source_task_id TEXT,
        source_command TEXT,
        writer_role TEXT,
        artifact_ids_json TEXT,
        source_learning_id TEXT,
        content_hash TEXT NOT NULL,
        current_revision_id TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS learned_revision (
        id TEXT PRIMARY KEY,
        learned_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        revision_number INTEGER NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        status TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        previous_hash TEXT,
        source_command TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS tasks (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        scope TEXT NOT NULL,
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
    CREATE TABLE IF NOT EXISTS task_revision (
        id TEXT PRIMARY KEY,
        task_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        revision_number INTEGER NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        status TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        previous_hash TEXT,
        source_command TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS plans (
        id TEXT PRIMARY KEY,
        task_id TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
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
    CREATE TABLE IF NOT EXISTS plan_revision (
        id TEXT PRIMARY KEY,
        plan_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        revision_number INTEGER NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        status TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        previous_hash TEXT,
        source_command TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ledger_events (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        task_id TEXT,
        scope TEXT NOT NULL,
        status TEXT NOT NULL,
        title TEXT NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        source_command TEXT,
        writer_role TEXT,
        content_hash TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS verification_events (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        task_id TEXT,
        proof_id TEXT,
        conclusion TEXT NOT NULL,
        evidence_locations_json TEXT NOT NULL,
        findings_json TEXT NOT NULL,
        remedies_json TEXT NOT NULL,
        severity TEXT,
        scope_label TEXT,
        actionability TEXT,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        artifact_ids_json TEXT,
        content_hash TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS artifacts (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        task_id TEXT,
        kind TEXT NOT NULL,
        path TEXT NOT NULL,
        sha256 TEXT,
        bytes INTEGER,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        content_hash TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS eval_cases (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        category TEXT NOT NULL,
        scope TEXT NOT NULL,
        status TEXT NOT NULL,
        title TEXT NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        fixture_path TEXT,
        expected_json TEXT,
        content_hash TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS eval_runs (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        eval_case_id TEXT,
        status TEXT NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        artifact_ids_json TEXT,
        content_hash TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS source_locks (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        source_id TEXT NOT NULL,
        authority_tier TEXT NOT NULL,
        url_or_repository TEXT NOT NULL,
        version_or_commit TEXT,
        retrieved_at TEXT,
        content_hash TEXT,
        license TEXT,
        supersedes TEXT,
        summary TEXT NOT NULL,
        body TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS irl_reviews (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        review_id TEXT NOT NULL,
        event_type TEXT NOT NULL,
        status TEXT NOT NULL,
        decision TEXT NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        content_hash TEXT NOT NULL
    )
    """,
]
