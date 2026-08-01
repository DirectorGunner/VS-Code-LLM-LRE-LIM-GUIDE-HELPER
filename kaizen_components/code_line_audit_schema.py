"""Additive schema-v1 declarations for Q11 code inventory and audit snapshots."""

from __future__ import annotations


CODE_AUDIT_DDL = [
    """
    CREATE TABLE IF NOT EXISTS verification_code_inventory_state (
        state_id INTEGER PRIMARY KEY CHECK (state_id = 1),
        inventory_revision INTEGER NOT NULL DEFAULT 0 CHECK (inventory_revision >= 0),
        updated_at TEXT NOT NULL CHECK (length(trim(updated_at)) > 0),
        line_id_watermark INTEGER NOT NULL DEFAULT 0 CHECK (line_id_watermark >= 0),
        file_id_watermark INTEGER NOT NULL DEFAULT 0 CHECK (file_id_watermark >= 0)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS verification_code_directories (
        directory_id INTEGER PRIMARY KEY CHECK (directory_id > 0),
        parent_directory_id INTEGER,
        path TEXT NOT NULL,
        path_casefold TEXT NOT NULL,
        name TEXT NOT NULL,
        name_casefold TEXT NOT NULL,
        updated_at TEXT NOT NULL CHECK (length(trim(updated_at)) > 0),
        CHECK (
            (directory_id = 1 AND parent_directory_id IS NULL AND path = '' AND path_casefold = '' AND name = '' AND name_casefold = '')
            OR
            (directory_id > 1 AND parent_directory_id > 0 AND path <> '' AND path_casefold <> '' AND name <> '' AND name_casefold <> '')
        )
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS verification_code_directory_history (
        directory_history_id INTEGER PRIMARY KEY CHECK (directory_history_id > 0),
        former_directory_id INTEGER NOT NULL CHECK (former_directory_id > 0),
        change_kind TEXT NOT NULL CHECK (change_kind IN ('rename','move','move_and_rename','deleted')),
        old_path TEXT NOT NULL,
        new_path TEXT,
        changed_at TEXT NOT NULL CHECK (length(trim(changed_at)) > 0),
        CHECK ((change_kind = 'deleted' AND new_path IS NULL) OR (change_kind <> 'deleted' AND new_path IS NOT NULL))
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS verification_code_files (
        file_id INTEGER PRIMARY KEY CHECK (file_id > 0),
        directory_id INTEGER NOT NULL CHECK (directory_id > 0),
        filename TEXT NOT NULL CHECK (length(filename) > 0),
        filename_casefold TEXT NOT NULL CHECK (length(filename_casefold) > 0),
        total_line_count INTEGER NOT NULL CHECK (total_line_count >= 0),
        comment_docstring_line_count INTEGER NOT NULL CHECK (
            comment_docstring_line_count >= 0 AND comment_docstring_line_count <= total_line_count
        ),
        code_line_count INTEGER NOT NULL CHECK (code_line_count >= 0 AND code_line_count <= total_line_count),
        content_sha256 TEXT NOT NULL CHECK (length(content_sha256) = 64 AND content_sha256 = lower(content_sha256)),
        metrics_version INTEGER NOT NULL CHECK (metrics_version >= 1),
        last_checked TEXT NOT NULL CHECK (length(trim(last_checked)) > 0)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS verification_code_file_location_history (
        file_location_history_id INTEGER PRIMARY KEY CHECK (file_location_history_id > 0),
        former_file_id INTEGER NOT NULL CHECK (former_file_id > 0),
        change_kind TEXT NOT NULL CHECK (
            change_kind IN ('rename','move','move_and_rename','directory_rename','directory_move')
        ),
        old_path TEXT NOT NULL,
        old_filename TEXT NOT NULL CHECK (length(old_filename) > 0),
        new_path TEXT NOT NULL,
        new_filename TEXT NOT NULL CHECK (length(new_filename) > 0),
        changed_at TEXT NOT NULL CHECK (length(trim(changed_at)) > 0)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS verification_code_file_history (
        file_history_id INTEGER PRIMARY KEY CHECK (file_history_id > 0),
        former_file_id INTEGER NOT NULL CHECK (former_file_id > 0),
        change_kind TEXT NOT NULL CHECK (change_kind IN ('content','metrics','content_and_metrics','deleted')),
        path TEXT NOT NULL,
        filename TEXT NOT NULL CHECK (length(filename) > 0),
        total_line_count INTEGER NOT NULL CHECK (total_line_count >= 0),
        comment_docstring_line_count INTEGER NOT NULL CHECK (
            comment_docstring_line_count >= 0 AND comment_docstring_line_count <= total_line_count
        ),
        code_line_count INTEGER NOT NULL CHECK (code_line_count >= 0 AND code_line_count <= total_line_count),
        content_sha256 TEXT NOT NULL CHECK (length(content_sha256) = 64 AND content_sha256 = lower(content_sha256)),
        metrics_version INTEGER NOT NULL CHECK (metrics_version >= 1),
        last_checked TEXT NOT NULL CHECK (length(trim(last_checked)) > 0),
        archived_at TEXT NOT NULL CHECK (length(trim(archived_at)) > 0)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS verification_code_lines (
        line_id INTEGER PRIMARY KEY CHECK (line_id > 0),
        file_id INTEGER NOT NULL CHECK (file_id > 0),
        line_number INTEGER NOT NULL CHECK (line_number >= 1),
        content_sha256 TEXT NOT NULL CHECK (length(content_sha256) = 64 AND content_sha256 = lower(content_sha256)),
        character_count INTEGER NOT NULL CHECK (character_count >= 0),
        is_blank INTEGER NOT NULL CHECK (is_blank IN (0,1)),
        is_comment_docstring INTEGER NOT NULL CHECK (is_comment_docstring IN (0,1)),
        is_code INTEGER NOT NULL CHECK (is_code IN (0,1)),
        CHECK (
            (is_blank = 1 AND is_comment_docstring = 0 AND is_code = 0)
            OR
            (is_blank = 0 AND (is_comment_docstring = 1 OR is_code = 1))
        )
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS verification_code_audit_state (
        state_id INTEGER PRIMARY KEY CHECK (state_id = 1),
        active_run_id TEXT,
        lease_token TEXT,
        heartbeat_at TEXT,
        last_complete_run_id TEXT,
        last_complete_at TEXT,
        CHECK (
            (active_run_id IS NULL AND lease_token IS NULL AND heartbeat_at IS NULL)
            OR
            (active_run_id IS NOT NULL AND lease_token IS NOT NULL AND heartbeat_at IS NOT NULL)
        )
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS verification_code_audit_runs (
        run_id TEXT PRIMARY KEY CHECK (length(trim(run_id)) > 0),
        state TEXT NOT NULL CHECK (state IN ('running','complete','incomplete','interrupted')),
        lease_token TEXT NOT NULL CHECK (length(trim(lease_token)) > 0),
        scope_json TEXT NOT NULL CHECK (length(scope_json) > 1),
        inventory_revision INTEGER,
        files_total INTEGER NOT NULL DEFAULT 0 CHECK (files_total >= 0),
        files_checked INTEGER NOT NULL DEFAULT 0 CHECK (files_checked >= 0),
        must_count INTEGER NOT NULL DEFAULT 0 CHECK (must_count >= 0),
        should_count INTEGER NOT NULL DEFAULT 0 CHECK (should_count >= 0),
        started_at TEXT NOT NULL CHECK (length(trim(started_at)) > 0),
        heartbeat_at TEXT NOT NULL CHECK (length(trim(heartbeat_at)) > 0),
        completed_at TEXT,
        failure_code TEXT,
        failure_message TEXT,
        CHECK (
            (state = 'running' AND completed_at IS NULL AND failure_code IS NULL)
            OR
            (state = 'complete' AND completed_at IS NOT NULL AND failure_code IS NULL)
            OR
            (state IN ('incomplete','interrupted') AND completed_at IS NOT NULL AND failure_code IS NOT NULL)
        )
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS verification_code_audit_findings (
        run_id TEXT NOT NULL CHECK (length(trim(run_id)) > 0),
        finding_id TEXT NOT NULL CHECK (length(finding_id) = 64 AND finding_id = lower(finding_id)),
        finding_type TEXT NOT NULL CHECK (length(trim(finding_type)) > 0),
        arc_id TEXT NOT NULL CHECK (length(trim(arc_id)) > 0),
        severity TEXT NOT NULL CHECK (severity IN ('MUST','SHOULD')),
        path TEXT NOT NULL,
        line_number INTEGER CHECK (line_number IS NULL OR line_number >= 1),
        observed_value TEXT,
        limit_value TEXT,
        message TEXT NOT NULL CHECK (length(trim(message)) > 0),
        content_identity TEXT NOT NULL CHECK (length(content_identity) = 64),
        created_at TEXT NOT NULL CHECK (length(trim(created_at)) > 0),
        PRIMARY KEY (run_id, finding_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS verification_code_token_metrics (
        run_id TEXT NOT NULL CHECK (length(trim(run_id)) > 0),
        path TEXT NOT NULL,
        content_sha256 TEXT NOT NULL CHECK (length(content_sha256) = 64),
        token_count INTEGER NOT NULL CHECK (token_count >= 0),
        tokenizer_sha256 TEXT NOT NULL CHECK (length(tokenizer_sha256) = 64),
        PRIMARY KEY (run_id, path)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS verification_code_filename_reviews (
        path TEXT NOT NULL,
        content_sha256 TEXT NOT NULL CHECK (length(content_sha256) = 64),
        model_id TEXT NOT NULL CHECK (length(trim(model_id)) > 0),
        review_contract_sha256 TEXT NOT NULL CHECK (length(review_contract_sha256) = 64),
        purpose_label TEXT NOT NULL CHECK (length(purpose_label) <= 64),
        proposed_filename TEXT NOT NULL CHECK (length(proposed_filename) <= 255),
        filename_verdict TEXT NOT NULL CHECK (filename_verdict IN ('aligned','mismatch','uncertain')),
        bounded_reason TEXT NOT NULL CHECK (length(bounded_reason) <= 1000),
        attempt_count INTEGER NOT NULL CHECK (attempt_count BETWEEN 0 AND 3),
        reviewed_at TEXT NOT NULL CHECK (length(trim(reviewed_at)) > 0),
        PRIMARY KEY (path, content_sha256, model_id, review_contract_sha256)
    )
    """,
    """
    CREATE VIEW IF NOT EXISTS verification_code_file_audit_view AS
    SELECT CASE WHEN d.path = '' THEN '.' ELSE d.path END AS path,
           f.filename,
           f.total_line_count,
           f.comment_docstring_line_count,
           f.code_line_count,
           f.content_sha256,
           f.metrics_version,
           f.last_checked
      FROM verification_code_files AS f
      JOIN verification_code_directories AS d ON d.directory_id = f.directory_id
    """,
    """
    CREATE VIEW IF NOT EXISTS verification_code_line_audit_view AS
    SELECT CASE WHEN d.path = '' THEN '.' ELSE d.path END AS path,
           f.filename,
           f.file_id,
           l.line_id,
           l.line_number,
           l.content_sha256,
           l.character_count,
           l.is_blank,
           l.is_comment_docstring,
           l.is_code
      FROM verification_code_lines AS l
      JOIN verification_code_files AS f ON f.file_id = l.file_id
      JOIN verification_code_directories AS d ON d.directory_id = f.directory_id
    """,
]


CODE_AUDIT_INDEXES = [
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_verification_code_directories_path_casefold ON verification_code_directories(path_casefold)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_verification_code_directories_parent_name ON verification_code_directories(parent_directory_id, name_casefold)",
    "CREATE INDEX IF NOT EXISTS idx_verification_code_directories_parent ON verification_code_directories(parent_directory_id)",
    "CREATE INDEX IF NOT EXISTS idx_verification_code_directory_history_identity ON verification_code_directory_history(former_directory_id, changed_at)",
    "CREATE INDEX IF NOT EXISTS idx_verification_code_directory_history_old_path ON verification_code_directory_history(old_path, changed_at)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_verification_code_files_location ON verification_code_files(directory_id, filename_casefold)",
    "CREATE INDEX IF NOT EXISTS idx_verification_code_files_content_sha256 ON verification_code_files(content_sha256, file_id)",
    "CREATE INDEX IF NOT EXISTS idx_verification_code_file_location_identity ON verification_code_file_location_history(former_file_id, changed_at)",
    "CREATE INDEX IF NOT EXISTS idx_verification_code_file_location_old ON verification_code_file_location_history(old_path, old_filename)",
    "CREATE INDEX IF NOT EXISTS idx_verification_code_file_location_new ON verification_code_file_location_history(new_path, new_filename)",
    "CREATE INDEX IF NOT EXISTS idx_verification_code_file_history_identity ON verification_code_file_history(former_file_id, archived_at)",
    "CREATE INDEX IF NOT EXISTS idx_verification_code_file_history_content ON verification_code_file_history(content_sha256, archived_at)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_verification_code_lines_position ON verification_code_lines(file_id, line_number)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_verification_code_audit_runs_lease ON verification_code_audit_runs(lease_token)",
    "CREATE INDEX IF NOT EXISTS idx_verification_code_audit_runs_state ON verification_code_audit_runs(state, started_at)",
    "CREATE INDEX IF NOT EXISTS idx_verification_code_audit_findings_page ON verification_code_audit_findings(run_id, finding_type, path, line_number, finding_id)",
    "CREATE INDEX IF NOT EXISTS idx_verification_code_audit_findings_severity ON verification_code_audit_findings(run_id, severity, finding_type)",
    "CREATE INDEX IF NOT EXISTS idx_verification_code_filename_reviews_content ON verification_code_filename_reviews(content_sha256, model_id, review_contract_sha256)",
]


CODE_AUDIT_REFERENCES = [
    ("verification_code_directories", "parent_directory_id", "verification_code_directories", "directory_id"),
    ("verification_code_files", "directory_id", "verification_code_directories", "directory_id"),
    ("verification_code_lines", "file_id", "verification_code_files", "file_id"),
    ("verification_code_audit_findings", "run_id", "verification_code_audit_runs", "run_id"),
    ("verification_code_token_metrics", "run_id", "verification_code_audit_runs", "run_id"),
]


CODE_AUDIT_TABLES = [
    "verification_code_inventory_state",
    "verification_code_directories",
    "verification_code_directory_history",
    "verification_code_files",
    "verification_code_file_location_history",
    "verification_code_file_history",
    "verification_code_lines",
    "verification_code_audit_state",
    "verification_code_audit_runs",
    "verification_code_audit_findings",
    "verification_code_token_metrics",
    "verification_code_filename_reviews",
]
