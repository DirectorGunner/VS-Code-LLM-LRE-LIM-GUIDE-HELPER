"""DDL for the twelve Codex rollout tables.

Independent of the Claude plane and of the Kaizen-driven chain. ``codex_session_record_part`` is
column-identical to its Claude counterpart on purpose, so one query reads content across both
providers without a union of differing shapes.

``codex_session_compaction_message`` stores membership rather than a re-copy. Measured on one
rollout, 11,221 replacement messages held 1,174 distinct contents and 1,139 of those already
existed as ordinary records in the same file, so the table carries the content hash and a link to
the record that already holds the text, and stores a value only for the 35 that exist nowhere else.
"""

from __future__ import annotations

from ..claude_code.schema import OBSERVED_COLUMNS

_HASH = "CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash))"
_CREATOR = "CHECK (creator_kind IN ('model','human','deterministic_tool'))"
_BOOL = "IN (0, 1)"

CODEX_SESSION_DDL: list[str] = [
    f"""
    CREATE TABLE IF NOT EXISTS codex_agent_sessions (
        id TEXT PRIMARY KEY,
        native_session_id TEXT NOT NULL UNIQUE,
        transcript_path TEXT NOT NULL CHECK (length(trim(transcript_path)) > 0),
        provider TEXT NOT NULL CHECK (provider = 'codex'),
{OBSERVED_COLUMNS}
        thread_name TEXT,
        thread_goal TEXT,
        thread_settings TEXT,
        cwd TEXT,
        originator TEXT,
        cli_version TEXT,
        source TEXT,
        thread_source TEXT,
        model_provider TEXT,
        base_instructions_sha256 TEXT CHECK (
            base_instructions_sha256 IS NULL OR length(base_instructions_sha256) = 64),
        multi_agent_version TEXT,
        first_seen_at TEXT NOT NULL,
        last_seen_at TEXT NOT NULL,
        updated_at TEXT,
        record_count INTEGER NOT NULL CHECK (record_count >= 0),
        state TEXT NOT NULL CHECK (state IN ('active', 'sealed')),
        created_at TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH},
        creator_kind TEXT NOT NULL {_CREATOR},
        root_session_id TEXT,
        parent_thread_id TEXT
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS codex_session_record (
        id TEXT PRIMARY KEY,
        codex_session_id TEXT NOT NULL,
        import_attempt_id TEXT NOT NULL,
        native_type TEXT NOT NULL,
        native_payload_type TEXT,
        kaizen_family TEXT NOT NULL,
        ordinal INTEGER,
        turn_id TEXT,
        thread_id TEXT,
        call_id TEXT,
        item_id TEXT,
        role TEXT,
        phase TEXT,
        model TEXT,
        occurred_at TEXT NOT NULL,
        byte_start INTEGER NOT NULL CHECK (byte_start >= 0),
        byte_length INTEGER NOT NULL CHECK (byte_length > 0),
        line INTEGER NOT NULL CHECK (line >= 1),
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH},
        creator_kind TEXT NOT NULL {_CREATOR},
        message_sha256 TEXT CHECK (message_sha256 IS NULL OR length(message_sha256) = 64),
        author TEXT,
        recipient TEXT,
        UNIQUE (codex_session_id, line)
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS codex_session_record_part (
        id TEXT PRIMARY KEY,
        record_id TEXT NOT NULL,
        part_index INTEGER NOT NULL CHECK (part_index >= 0),
        part_type TEXT NOT NULL,
        tool_name TEXT,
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
    CREATE TABLE IF NOT EXISTS codex_session_token_usage (
        id TEXT PRIMARY KEY,
        record_id TEXT NOT NULL,
        input_tokens INTEGER,
        cached_input_tokens INTEGER,
        output_tokens INTEGER,
        reasoning_output_tokens INTEGER,
        total_tokens INTEGER,
        rate_limit_primary_used_percent REAL,
        rate_limit_secondary_used_percent REAL,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH},
        creator_kind TEXT NOT NULL {_CREATOR},
        cache_write_input_tokens INTEGER,
        last_input_tokens INTEGER,
        last_cached_input_tokens INTEGER,
        last_cache_write_input_tokens INTEGER,
        last_output_tokens INTEGER,
        last_reasoning_output_tokens INTEGER,
        last_total_tokens INTEGER,
        model_context_window INTEGER,
        UNIQUE (record_id)
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS codex_session_turn (
        id TEXT PRIMARY KEY,
        codex_session_id TEXT NOT NULL,
        turn_id TEXT NOT NULL,
        model TEXT,
        model_context_window INTEGER,
        collaboration_mode_kind TEXT,
        started_at TEXT,
        completed_at TEXT,
        duration_ms INTEGER,
        time_to_first_token_ms INTEGER,
        turn_state TEXT NOT NULL CHECK (turn_state IN ('started', 'completed', 'aborted')),
        abort_reason TEXT,
        error TEXT,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH},
        creator_kind TEXT NOT NULL {_CREATOR},
        UNIQUE (codex_session_id, turn_id)
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS codex_session_world_state (
        id TEXT PRIMARY KEY,
        record_id TEXT NOT NULL,
        trigger_turn TEXT,
        cwd TEXT,
        workspace_roots TEXT,
        approval_policy TEXT,
        approvals_reviewer TEXT,
        sandbox_policy TEXT,
        permission_profile TEXT,
        model TEXT,
        current_date TEXT,
        timezone TEXT,
        is_full INTEGER CHECK (is_full IS NULL OR is_full {_BOOL}),
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH},
        creator_kind TEXT NOT NULL {_CREATOR}
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS codex_session_patch (
        id TEXT PRIMARY KEY,
        record_id TEXT NOT NULL,
        call_id TEXT,
        turn_id TEXT,
        success INTEGER CHECK (success IS NULL OR success {_BOOL}),
        status TEXT,
        changed_path_count INTEGER,
        stdout_sha256 TEXT CHECK (stdout_sha256 IS NULL OR length(stdout_sha256) = 64),
        stderr_sha256 TEXT CHECK (stderr_sha256 IS NULL OR length(stderr_sha256) = 64),
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH},
        creator_kind TEXT NOT NULL {_CREATOR}
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS codex_session_subagent (
        id TEXT PRIMARY KEY,
        codex_session_id TEXT NOT NULL,
        event_id TEXT,
        agent_thread_id TEXT,
        agent_path TEXT,
        kind TEXT NOT NULL,
        occurred_at_ms INTEGER,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH},
        creator_kind TEXT NOT NULL {_CREATOR},
        record_id TEXT,
        source_line INTEGER CHECK (source_line IS NULL OR source_line >= 1),
        trigger_turn TEXT
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS codex_session_compaction (
        id TEXT PRIMARY KEY,
        record_id TEXT NOT NULL,
        window_number INTEGER,
        window_id TEXT,
        previous_window_id TEXT,
        first_window_id TEXT,
        summary_message TEXT,
        replacement_count INTEGER NOT NULL CHECK (replacement_count >= 0),
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH},
        creator_kind TEXT NOT NULL {_CREATOR}
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS codex_session_compaction_message (
        id TEXT PRIMARY KEY,
        compaction_id TEXT NOT NULL,
        message_index INTEGER NOT NULL CHECK (message_index >= 0),
        native_message_id TEXT,
        role TEXT,
        author TEXT,
        recipient TEXT,
        turn_id TEXT,
        codex_session_record_id TEXT,
        value TEXT CHECK (value IS NULL OR length(value) <= 16384),
        value_sha256 TEXT NOT NULL CHECK (length(value_sha256) = 64),
        value_bytes INTEGER NOT NULL CHECK (value_bytes >= 0),
        truncated INTEGER NOT NULL DEFAULT 0 CHECK (truncated {_BOOL}),
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH},
        creator_kind TEXT NOT NULL {_CREATOR},
        UNIQUE (compaction_id, message_index)
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS codex_session_web_search (
        id TEXT PRIMARY KEY,
        record_id TEXT NOT NULL,
        call_id TEXT,
        query TEXT,
        action_type TEXT,
        action_url TEXT,
        action_queries TEXT,
        action_pattern TEXT,
        result_count INTEGER NOT NULL CHECK (result_count >= 0),
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH},
        creator_kind TEXT NOT NULL {_CREATOR}
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS codex_session_web_search_result (
        id TEXT PRIMARY KEY,
        web_search_id TEXT NOT NULL,
        result_index INTEGER NOT NULL CHECK (result_index >= 0),
        result_type TEXT,
        ref_id TEXT,
        title TEXT,
        snippet TEXT,
        domain TEXT,
        url TEXT,
        thumbnail_url TEXT,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH},
        creator_kind TEXT NOT NULL {_CREATOR},
        UNIQUE (web_search_id, result_index)
    )
    """,
]

CODEX_SESSION_TABLES = (
    "codex_agent_sessions", "codex_session_record", "codex_session_record_part",
    "codex_session_token_usage", "codex_session_turn", "codex_session_world_state",
    "codex_session_patch", "codex_session_subagent", "codex_session_compaction",
    "codex_session_compaction_message", "codex_session_web_search",
    "codex_session_web_search_result",
)

CODEX_SESSION_REFERENCES: list[tuple[str, str, str, str]] = [
    ("codex_session_record", "codex_session_id", "codex_agent_sessions", "id"),
    ("codex_session_record", "import_attempt_id", "import_attempt", "id"),
    ("codex_session_record_part", "record_id", "codex_session_record", "id"),
    ("codex_session_token_usage", "record_id", "codex_session_record", "id"),
    ("codex_session_turn", "codex_session_id", "codex_agent_sessions", "id"),
    ("codex_session_world_state", "record_id", "codex_session_record", "id"),
    ("codex_session_patch", "record_id", "codex_session_record", "id"),
    ("codex_session_subagent", "codex_session_id", "codex_agent_sessions", "id"),
    ("codex_session_subagent", "record_id", "codex_session_record", "id"),
    ("codex_session_compaction", "record_id", "codex_session_record", "id"),
    ("codex_session_compaction_message", "compaction_id", "codex_session_compaction", "id"),
    ("codex_session_web_search", "record_id", "codex_session_record", "id"),
    ("codex_session_web_search_result", "web_search_id", "codex_session_web_search", "id"),
]

# codex_session_compaction_message.codex_session_record_id is deliberately absent from the
# reference map: it is a best-effort link to the record already holding the same text, left NULL
# when the content exists nowhere else, and an unresolved link is data rather than an orphan.

__all__ = ["CODEX_SESSION_DDL", "CODEX_SESSION_REFERENCES", "CODEX_SESSION_TABLES"]
