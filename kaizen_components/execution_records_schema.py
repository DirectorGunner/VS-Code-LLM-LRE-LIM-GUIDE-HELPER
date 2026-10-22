"""DDL for execution records schema."""

_CREATOR_CHECK = "CHECK (creator_kind IN ('human','model','deterministic_tool','service_import'))"
_HASH_CHECK = "CHECK (length(machine_id_hash) = 64)"

EXECUTION_DDL = [
    f"""
    CREATE TABLE IF NOT EXISTS model_host (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        host_kind TEXT NOT NULL CHECK (host_kind IN ('runtime','service')),
        control_mode TEXT NOT NULL CHECK (control_mode IN ('kaizen','external')),
        access_type TEXT NOT NULL CHECK (access_type IN ('local','api','external')),
        name TEXT NOT NULL,
        version TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK},
        content_hash TEXT NOT NULL,
        CHECK (
            (access_type = 'external' AND control_mode = 'external')
            OR (access_type IN ('local','api') AND control_mode = 'kaizen')
        )
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS model (
        id TEXT PRIMARY KEY,
        model_host_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        name TEXT NOT NULL,
        version TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK},
        content_hash TEXT NOT NULL
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS model_execution (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        completed_at TEXT,
        session_id TEXT NOT NULL,
        turn_id TEXT NOT NULL,
        parent_model_execution_id TEXT,
        model_id TEXT NOT NULL,
        execution_role TEXT NOT NULL CHECK (
            execution_role IN ('implementation','observation','helper','vectorization')
        ),
        request_sha256 TEXT NOT NULL CHECK (length(request_sha256) = 64),
        request_delivery_state TEXT NOT NULL CHECK (
            request_delivery_state IN ('prepared','accepted','committed','uncertain','rejected')
        ),
        delivery_updated_at TEXT NOT NULL,
        execution_state TEXT NOT NULL CHECK (
            execution_state IN ('prepared','running','completed','failed','canceled')
        ),
        terminal_kind TEXT CHECK (terminal_kind IN ('completed','failed','canceled')),
        terminal_code TEXT CHECK (
            terminal_code IS NULL OR (length(terminal_code) BETWEEN 1 AND 120)
        ),
        terminal_summary TEXT CHECK (
            terminal_summary IS NULL OR (length(trim(terminal_summary)) BETWEEN 1 AND 1000)
        ),
        terminal_message_id TEXT,
        creator_model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK},
        content_hash TEXT NOT NULL,
        prompt_tokens INTEGER CHECK (prompt_tokens IS NULL OR prompt_tokens >= 0),
        completion_tokens INTEGER CHECK (completion_tokens IS NULL OR completion_tokens >= 0),
        total_tokens INTEGER CHECK (total_tokens IS NULL OR total_tokens >= 0),
        latency_ms INTEGER CHECK (latency_ms IS NULL OR latency_ms >= 0),
        cost REAL CHECK (cost IS NULL OR cost >= 0),
        cost_basis TEXT CHECK (cost_basis IS NULL OR cost_basis IN
            ('rate_card','local_no_currency','unavailable')),
        cost_rate TEXT,
        CHECK (cost IS NULL OR (cost_basis = 'rate_card' AND cost_rate IS NOT NULL)),
        CHECK (
            (
                execution_state IN ('prepared','running')
                AND completed_at IS NULL
                AND terminal_kind IS NULL
                AND terminal_code IS NULL
                AND terminal_summary IS NULL
                AND terminal_message_id IS NULL
            )
            OR (
                execution_state IN ('completed','failed','canceled')
                AND completed_at IS NOT NULL
                AND terminal_kind = execution_state
                AND terminal_summary IS NOT NULL
            )
        ),
        CHECK (execution_state != 'completed' OR request_delivery_state = 'committed'),
        CHECK (
            (creator_kind = 'model' AND creator_model_execution_id IS NOT NULL)
            OR (creator_kind != 'model' AND creator_model_execution_id IS NULL)
        )
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS session_turn (
        id TEXT PRIMARY KEY,
        session_id TEXT NOT NULL,
        turn_number INTEGER NOT NULL CHECK (turn_number > 0),
        client_request_id TEXT NOT NULL CHECK (
            length(trim(client_request_id)) BETWEEN 1 AND 200
        ),
        request_sha256 TEXT NOT NULL CHECK (length(request_sha256) = 64),
        accepted_at TEXT NOT NULL,
        completed_at TEXT,
        turn_state TEXT NOT NULL CHECK (
            turn_state IN ('running','completed','failed','canceled')
        ),
        terminal_code TEXT CHECK (
            terminal_code IS NULL OR (length(terminal_code) BETWEEN 1 AND 120)
        ),
        terminal_summary TEXT CHECK (
            terminal_summary IS NULL OR (length(trim(terminal_summary)) BETWEEN 1 AND 1000)
        ),
        content_hash TEXT NOT NULL,
        creator_model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK},
        CHECK (
            (creator_kind = 'model' AND creator_model_execution_id IS NOT NULL)
            OR (creator_kind != 'model' AND creator_model_execution_id IS NULL)
        ),
        CHECK (
            (
                turn_state = 'running'
                AND completed_at IS NULL
                AND terminal_code IS NULL
                AND terminal_summary IS NULL
            )
            OR (
                turn_state IN ('completed','failed','canceled')
                AND completed_at IS NOT NULL
                AND terminal_summary IS NOT NULL
            )
        )
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS session_message (
        id TEXT PRIMARY KEY,
        session_id TEXT NOT NULL,
        turn_id TEXT NOT NULL,
        message_number INTEGER NOT NULL CHECK (message_number > 0),
        role TEXT NOT NULL CHECK (role IN ('user','assistant')),
        model_execution_id TEXT,
        created_at TEXT NOT NULL,
        completed_at TEXT,
        message_state TEXT NOT NULL CHECK (message_state IN ('streaming','complete','failed')),
        terminal_code TEXT CHECK (
            terminal_code IS NULL OR (length(terminal_code) BETWEEN 1 AND 120)
        ),
        terminal_summary TEXT CHECK (
            terminal_summary IS NULL OR (length(trim(terminal_summary)) BETWEEN 1 AND 1000)
        ),
        segment_count INTEGER NOT NULL DEFAULT 0 CHECK (segment_count >= 0),
        last_segment_hash TEXT CHECK (
            last_segment_hash IS NULL OR length(last_segment_hash) = 64
        ),
        content_hash TEXT NOT NULL,
        creator_model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK},
        CHECK (
            (role = 'user' AND model_execution_id IS NULL)
            OR (role = 'assistant' AND model_execution_id IS NOT NULL)
        ),
        CHECK (
            (creator_kind = 'model' AND creator_model_execution_id IS NOT NULL)
            OR (creator_kind != 'model' AND creator_model_execution_id IS NULL)
        ),
        CHECK (
            (segment_count = 0 AND last_segment_hash IS NULL)
            OR (segment_count > 0 AND last_segment_hash IS NOT NULL)
        ),
        CHECK (
            (
                message_state = 'streaming'
                AND completed_at IS NULL
                AND terminal_code IS NULL
                AND terminal_summary IS NULL
            )
            OR (
                message_state = 'complete'
                AND completed_at IS NOT NULL
                AND terminal_code IS NULL
                AND terminal_summary IS NULL
            )
            OR (
                message_state = 'failed'
                AND completed_at IS NOT NULL
                AND terminal_summary IS NOT NULL
            )
        ),
        CHECK (role != 'user' OR message_state IN ('streaming','complete'))
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS session_message_text_segment (
        id TEXT PRIMARY KEY,
        message_id TEXT NOT NULL,
        segment_number INTEGER NOT NULL CHECK (segment_number BETWEEN 1 AND 65535),
        created_at TEXT NOT NULL,
        text TEXT NOT NULL CHECK (length(text) BETWEEN 1 AND 16384),
        text_sha256 TEXT NOT NULL CHECK (length(text_sha256) = 64),
        previous_hash TEXT CHECK (previous_hash IS NULL OR length(previous_hash) = 64),
        content_hash TEXT NOT NULL CHECK (length(content_hash) = 64),
        creator_model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK},
        CHECK (
            (creator_kind = 'model' AND creator_model_execution_id IS NOT NULL)
            OR (creator_kind != 'model' AND creator_model_execution_id IS NULL)
        )
    )
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_session_message_segment_gapless_insert
    BEFORE INSERT ON session_message_text_segment
    WHEN NEW.segment_number != COALESCE(
        (SELECT MAX(segment_number) FROM session_message_text_segment WHERE message_id = NEW.message_id),
        0
    ) + 1
    BEGIN
        SELECT RAISE(ABORT, 'session message segment sequence must be gapless');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_session_message_segment_chain_insert
    BEFORE INSERT ON session_message_text_segment
    WHEN NEW.previous_hash IS NOT (
        SELECT content_hash
        FROM session_message_text_segment
        WHERE message_id = NEW.message_id
        ORDER BY segment_number DESC
        LIMIT 1
    )
    BEGIN
        SELECT RAISE(ABORT, 'session message segment hash chain mismatch');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_session_message_segment_open_insert
    BEFORE INSERT ON session_message_text_segment
    WHEN NOT EXISTS (
        SELECT 1 FROM session_message
        WHERE id = NEW.message_id AND message_state = 'streaming'
    )
    BEGIN
        SELECT RAISE(ABORT, 'session message is not open for text segments');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_session_message_segment_no_update
    BEFORE UPDATE ON session_message_text_segment
    BEGIN
        SELECT RAISE(ABORT, 'session message text segments are append-only');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_session_message_segment_no_delete
    BEFORE DELETE ON session_message_text_segment
    BEGIN
        SELECT RAISE(ABORT, 'session message text segments are append-only');
    END
    """,
]
