"""DDL for the eleven Claude transcript tables.

The Claude plane is independent: nothing here references the Kaizen-driven chain or the Codex
plane. ``claude_agent_sessions`` carries the append-only prefix columns directly, because one
transcript file is one session and a separate source table only added an indirection.

No column can hold raw JSONL or a payload BLOB. Content arrives as bounded TEXT beside the hash of
its full original, and hidden reasoning is stored as hash and byte count with no value at all.
"""

from __future__ import annotations

_HASH = "CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash))"
_CREATOR = "CHECK (creator_kind IN ('model','human','deterministic_tool'))"
_BOOL = "IN (0, 1)"

# Columns every observed provider session carries: the append-only contract plus the identity of
# the machine the transcript was read on. One transcript file is one session, so they belong on the
# session row rather than behind an indirection.
OBSERVED_COLUMNS = """
        parser_version TEXT NOT NULL,
        controller_classification TEXT NOT NULL CHECK (
            controller_classification IN ('externally_controlled', 'kaizen_controlled')
        ),
        source_machine_id_hash TEXT NOT NULL CHECK (
            length(source_machine_id_hash) = 64
            AND source_machine_id_hash = lower(source_machine_id_hash)
        ),
        observed_byte_length INTEGER NOT NULL CHECK (observed_byte_length >= 0),
        verified_prefix_bytes INTEGER NOT NULL CHECK (verified_prefix_bytes >= 0),
        verified_prefix_sha256 TEXT NOT NULL CHECK (length(verified_prefix_sha256) = 64),
"""

CLAUDE_SESSION_DDL: list[str] = [
    f"""
    CREATE TABLE IF NOT EXISTS claude_agent_sessions (
        id TEXT PRIMARY KEY,
        native_session_id TEXT NOT NULL UNIQUE,
        transcript_path TEXT NOT NULL CHECK (length(trim(transcript_path)) > 0),
        provider TEXT NOT NULL CHECK (provider = 'claude'),
{OBSERVED_COLUMNS}
        custom_title TEXT,
        ai_title TEXT,
        mode TEXT,
        permission_mode TEXT,
        last_prompt TEXT,
        last_prompt_leaf_uuid TEXT,
        bridge_session_id TEXT,
        bridge_last_sequence_num INTEGER,
        owner_account_uuid TEXT,
        owner_organization_uuid TEXT,
        entrypoint TEXT,
        user_type TEXT,
        client_version TEXT,
        slug TEXT,
        first_seen_at TEXT NOT NULL,
        last_seen_at TEXT NOT NULL,
        record_count INTEGER NOT NULL CHECK (record_count >= 0),
        state TEXT NOT NULL CHECK (state IN ('active', 'sealed')),
        created_at TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH},
        creator_kind TEXT NOT NULL {_CREATOR},
        parent_session_id TEXT,
        agent_id TEXT
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS claude_session_record (
        id TEXT PRIMARY KEY,
        claude_session_id TEXT NOT NULL,
        import_attempt_id TEXT NOT NULL,
        native_type TEXT NOT NULL,
        native_subtype TEXT,
        kaizen_family TEXT NOT NULL,
        uuid TEXT,
        parent_uuid TEXT,
        logical_parent_uuid TEXT,
        is_sidechain INTEGER CHECK (is_sidechain IS NULL OR is_sidechain {_BOOL}),
        is_compact_summary INTEGER CHECK (
            is_compact_summary IS NULL OR is_compact_summary {_BOOL}),
        is_meta INTEGER CHECK (is_meta IS NULL OR is_meta {_BOOL}),
        request_id TEXT,
        prompt_id TEXT,
        agent_id TEXT,
        source_tool_assistant_uuid TEXT,
        prompt_source TEXT,
        origin_kind TEXT,
        model TEXT,
        effort TEXT,
        stop_reason TEXT,
        cwd TEXT,
        git_branch TEXT,
        permission_mode TEXT,
        occurred_at TEXT NOT NULL,
        byte_start INTEGER NOT NULL CHECK (byte_start >= 0),
        byte_length INTEGER NOT NULL CHECK (byte_length > 0),
        line INTEGER NOT NULL CHECK (line >= 1),
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH},
        creator_kind TEXT NOT NULL {_CREATOR},
        UNIQUE (claude_session_id, line)
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS claude_session_record_part (
        id TEXT PRIMARY KEY,
        record_id TEXT NOT NULL,
        part_index INTEGER NOT NULL CHECK (part_index >= 0),
        part_type TEXT NOT NULL,
        tool_name TEXT,
        tool_use_id TEXT,
        value TEXT CHECK (value IS NULL OR length(value) <= 16384),
        value_sha256 TEXT NOT NULL CHECK (length(value_sha256) = 64),
        value_bytes INTEGER NOT NULL CHECK (value_bytes >= 0),
        truncated INTEGER NOT NULL DEFAULT 0 CHECK (truncated {_BOOL}),
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH},
        creator_kind TEXT NOT NULL {_CREATOR},
        UNIQUE (record_id, part_index)
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS claude_session_attachment (
        id TEXT PRIMARY KEY,
        record_id TEXT NOT NULL,
        hook_event TEXT,
        hook_name TEXT,
        command TEXT,
        exit_code INTEGER,
        duration_ms INTEGER,
        stdout_sha256 TEXT CHECK (stdout_sha256 IS NULL OR length(stdout_sha256) = 64),
        stderr_sha256 TEXT CHECK (stderr_sha256 IS NULL OR length(stderr_sha256) = 64),
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH},
        creator_kind TEXT NOT NULL {_CREATOR}
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS claude_session_compaction (
        id TEXT PRIMARY KEY,
        record_id TEXT NOT NULL,
        trigger TEXT,
        pre_tokens INTEGER,
        post_tokens INTEGER,
        cumulative_dropped_tokens INTEGER,
        preserved_messages INTEGER,
        duration_ms INTEGER,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH},
        creator_kind TEXT NOT NULL {_CREATOR}
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS claude_session_file_history (
        id TEXT PRIMARY KEY,
        claude_session_id TEXT NOT NULL,
        entry_kind TEXT NOT NULL CHECK (entry_kind IN ('snapshot', 'delta')),
        message_id TEXT NOT NULL,
        snapshot_message_id TEXT,
        tracking_path TEXT,
        backup_file_name TEXT,
        backup_time TEXT,
        real_parent_dir TEXT,
        is_snapshot_update INTEGER CHECK (
            is_snapshot_update IS NULL OR is_snapshot_update {_BOOL}),
        occurred_at TEXT,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH},
        creator_kind TEXT NOT NULL {_CREATOR}
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS claude_session_subagent (
        id TEXT PRIMARY KEY,
        claude_session_id TEXT NOT NULL,
        agent_id TEXT NOT NULL,
        run_key TEXT NOT NULL,
        started_line INTEGER,
        result_line INTEGER,
        returned INTEGER NOT NULL DEFAULT 0 CHECK (returned {_BOOL}),
        output_shape TEXT,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH},
        creator_kind TEXT NOT NULL {_CREATOR},
        UNIQUE (claude_session_id, run_key)
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS claude_session_subagent_output (
        id TEXT PRIMARY KEY,
        subagent_id TEXT NOT NULL,
        output_kind TEXT NOT NULL,
        output_index INTEGER NOT NULL CHECK (output_index >= 0),
        claim TEXT,
        severity TEXT,
        verdict TEXT,
        file TEXT,
        line INTEGER,
        subplan TEXT,
        question TEXT,
        answer TEXT,
        supersedes TEXT,
        original TEXT,
        replacement TEXT,
        rationale TEXT,
        risk TEXT,
        summary TEXT,
        evidence TEXT,
        body TEXT,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH},
        creator_kind TEXT NOT NULL {_CREATOR},
        value_sha256 TEXT CHECK (value_sha256 IS NULL OR length(value_sha256) = 64),
        value_bytes INTEGER CHECK (value_bytes IS NULL OR value_bytes >= 0),
        truncated INTEGER NOT NULL DEFAULT 0 CHECK (truncated {_BOOL}),
        UNIQUE (subagent_id, output_kind, output_index)
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS claude_session_queue_event (
        id TEXT PRIMARY KEY,
        claude_session_id TEXT NOT NULL,
        operation TEXT NOT NULL,
        content_sha256 TEXT CHECK (content_sha256 IS NULL OR length(content_sha256) = 64),
        occurred_at TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH},
        creator_kind TEXT NOT NULL {_CREATOR},
        source_line INTEGER CHECK (source_line IS NULL OR source_line >= 1),
        byte_start INTEGER CHECK (byte_start IS NULL OR byte_start >= 0),
        byte_length INTEGER CHECK (byte_length IS NULL OR byte_length > 0)
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS claude_session_token_usage (
        id TEXT PRIMARY KEY,
        record_id TEXT NOT NULL,
        input_tokens INTEGER NOT NULL,
        cache_creation_input_tokens INTEGER NOT NULL,
        cache_read_input_tokens INTEGER NOT NULL,
        output_tokens INTEGER NOT NULL,
        thinking_tokens INTEGER,
        cache_creation_ephemeral_5m INTEGER,
        cache_creation_ephemeral_1h INTEGER,
        service_tier TEXT,
        inference_geo TEXT,
        web_search_requests INTEGER,
        web_fetch_requests INTEGER,
        speed TEXT,
        iteration_count INTEGER,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH},
        creator_kind TEXT NOT NULL {_CREATOR},
        UNIQUE (record_id)
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS claude_session_token_iteration (
        id TEXT PRIMARY KEY,
        token_usage_id TEXT NOT NULL,
        iteration_index INTEGER NOT NULL CHECK (iteration_index >= 0),
        iteration_type TEXT,
        input_tokens INTEGER,
        output_tokens INTEGER,
        cache_read_input_tokens INTEGER,
        cache_creation_input_tokens INTEGER,
        cache_creation_ephemeral_5m INTEGER,
        cache_creation_ephemeral_1h INTEGER,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH},
        creator_kind TEXT NOT NULL {_CREATOR},
        UNIQUE (token_usage_id, iteration_index)
    )
    """,
]

CLAUDE_SESSION_TABLES = (
    "claude_agent_sessions", "claude_session_record", "claude_session_record_part",
    "claude_session_attachment", "claude_session_compaction", "claude_session_file_history",
    "claude_session_subagent", "claude_session_subagent_output", "claude_session_queue_event",
    "claude_session_token_usage", "claude_session_token_iteration",
)

CLAUDE_SESSION_REFERENCES: list[tuple[str, str, str, str]] = [
    ("claude_session_record", "claude_session_id", "claude_agent_sessions", "id"),
    ("claude_session_record", "import_attempt_id", "import_attempt", "id"),
    ("claude_session_record_part", "record_id", "claude_session_record", "id"),
    ("claude_session_attachment", "record_id", "claude_session_record", "id"),
    ("claude_session_compaction", "record_id", "claude_session_record", "id"),
    ("claude_session_file_history", "claude_session_id", "claude_agent_sessions", "id"),
    ("claude_session_subagent", "claude_session_id", "claude_agent_sessions", "id"),
    ("claude_session_subagent_output", "subagent_id", "claude_session_subagent", "id"),
    ("claude_session_queue_event", "claude_session_id", "claude_agent_sessions", "id"),
    ("claude_session_token_usage", "record_id", "claude_session_record", "id"),
    ("claude_session_token_iteration", "token_usage_id", "claude_session_token_usage", "id"),
]

__all__ = ["CLAUDE_SESSION_DDL", "CLAUDE_SESSION_REFERENCES", "CLAUDE_SESSION_TABLES",
           "OBSERVED_COLUMNS"]
