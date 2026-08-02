"""Per-corpus Turso vector-shard schema (ARC-053/054): DDL and typed op SQL per corpus type.

A shard file under AI/db/vectors/ holds ONLY derived, rebuildable vector data (ARC-051); its
funnel daemon (vector_funnel) is the single process that may open it (ARC-054). Two corpus
 types exist today: "evidence" (chunk embeddings) and "code" (Q12 file/line vectors with their
profile/status/build/calibration/capacity lane). Shards run Turso's default journal mode —
never MVCC — so K3-style snapshots stay standard files.
"""

from __future__ import annotations

import base64
from typing import Any

from ..db_schema_test_data import VECTOR_TEST_DATA_DDL

CORPUS_TYPES = ("evidence", "code")
VECTOR_LEGACY_TEST_MARKED_TABLES = ("chunk_embeddings",)

# The never-swept marker stamped on a freshly seeded code_vector_maintenance_state row, matching the
# epoch the build-control singleton uses for "never transitioned". Named because the seed and the
# tests that prove a reopen does not reset an advanced watermark must agree on it exactly.
WATERMARK_EPOCH = "1970-01-01T00:00:00+00:00"

EVIDENCE_DDL: list[str] = [
    # One row per (chunk, model): several embedders may index the same corpus at once. The chunk
    # text itself is NOT here (ARC-051): rows reference control-plane chunk ids / file references.
    """
    CREATE TABLE IF NOT EXISTS chunk_embeddings (
        chunk_id        TEXT NOT NULL,
        embedding_model TEXT NOT NULL,
        dim             INTEGER NOT NULL,
        embedding       BLOB NOT NULL,
        created_at      TEXT NOT NULL,
        is_test         INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (chunk_id, embedding_model)
    )
    """,
    """
    CREATE TRIGGER IF NOT EXISTS chunk_embeddings_reject_legacy_test_insert
    BEFORE INSERT ON chunk_embeddings WHEN NEW.is_test <> 0
    BEGIN SELECT RAISE(ABORT, 'legacy is_test writes are retired'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS chunk_embeddings_reject_legacy_test_update
    BEFORE UPDATE OF is_test ON chunk_embeddings WHEN NEW.is_test <> 0
    BEGIN SELECT RAISE(ABORT, 'legacy is_test writes are retired'); END
    """,
]

EVIDENCE_INDEXES: list[str] = [
    "CREATE INDEX IF NOT EXISTS idx_chunk_embeddings_model ON chunk_embeddings(embedding_model, chunk_id)",
    "CREATE INDEX IF NOT EXISTS idx_chunk_embeddings_chunk ON chunk_embeddings(chunk_id)",
]


def _profile_table(scope: str) -> str:
    table = f"code_vector_{scope}_profiles"
    return f"""
    CREATE TABLE IF NOT EXISTS {table} (
        profile_key INTEGER PRIMARY KEY CHECK (profile_key > 0),
        profile_id TEXT NOT NULL CHECK (length(trim(profile_id)) > 0),
        generator_id TEXT NOT NULL CHECK (length(trim(generator_id)) > 0),
        generator_revision TEXT NOT NULL CHECK (length(trim(generator_revision)) > 0),
        dimensions INTEGER NOT NULL CHECK (dimensions >= 1),
        storage_type TEXT NOT NULL CHECK (storage_type IN ('float32','float64','float8','float1bit')),
        context_policy TEXT NOT NULL CHECK (length(trim(context_policy)) > 0),
        distance_metric TEXT NOT NULL CHECK (distance_metric = 'cosine'),
        generator_config_json TEXT NOT NULL CHECK (length(generator_config_json) > 1),
        profile_sha256 TEXT NOT NULL CHECK (length(profile_sha256) = 64 AND profile_sha256 = lower(profile_sha256)),
        state TEXT NOT NULL CHECK (state IN ('building','ready','active','rollback','retired','failed')),
        expected_vector_count INTEGER NOT NULL DEFAULT 0 CHECK (expected_vector_count >= 0),
        committed_vector_count INTEGER NOT NULL DEFAULT 0 CHECK (
            committed_vector_count >= 0 AND committed_vector_count <= expected_vector_count
        ),
        validated_inventory_revision INTEGER CHECK (validated_inventory_revision >= 0),
        failure_code TEXT,
        created_at TEXT NOT NULL CHECK (length(trim(created_at)) > 0),
        updated_at TEXT NOT NULL CHECK (length(trim(updated_at)) > 0),
        validated_at TEXT,
        activated_at TEXT,
        retired_at TEXT,
        payload_pruned_at TEXT,
        CHECK ((state = 'failed' AND failure_code IS NOT NULL) OR (state <> 'failed' AND failure_code IS NULL))
    )
    """


CODE_DDL: list[str] = [
    _profile_table("file"),
    _profile_table("line"),
    """
    CREATE TABLE IF NOT EXISTS code_vector_file_status (
        profile_key INTEGER NOT NULL CHECK (profile_key > 0),
        file_id INTEGER NOT NULL CHECK (file_id > 0),
        source_sha256 TEXT NOT NULL CHECK (length(source_sha256) = 64 AND source_sha256 = lower(source_sha256)),
        token_count INTEGER NOT NULL CHECK (token_count >= 0),
        context_limit INTEGER NOT NULL CHECK (context_limit >= 1),
        state TEXT NOT NULL CHECK (
            state IN ('pending','ready','ineligible_empty','blocked_context','blocked_resource','failed')
        ),
        reason_code TEXT,
        last_checked TEXT NOT NULL CHECK (length(trim(last_checked)) > 0),
        PRIMARY KEY (profile_key, file_id),
        CHECK (
            (state IN ('ready','ineligible_empty','pending') AND reason_code IS NULL)
            OR (state IN ('blocked_context','blocked_resource','failed') AND reason_code IS NOT NULL)
        )
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS code_vector_file_f32 (
        profile_key INTEGER NOT NULL CHECK (profile_key > 0),
        file_id INTEGER NOT NULL CHECK (file_id > 0),
        vector F32_BLOB(4096) NOT NULL,
        PRIMARY KEY (profile_key, file_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS code_vector_line_f32 (
        profile_key INTEGER NOT NULL CHECK (profile_key > 0),
        line_id INTEGER NOT NULL CHECK (line_id > 0),
        vector F32_BLOB(4096) NOT NULL,
        PRIMARY KEY (profile_key, line_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS code_vector_file_f64 (
        profile_key INTEGER NOT NULL CHECK (profile_key > 0),
        file_id INTEGER NOT NULL CHECK (file_id > 0),
        vector F64_BLOB NOT NULL,
        PRIMARY KEY (profile_key, file_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS code_vector_line_f64 (
        profile_key INTEGER NOT NULL CHECK (profile_key > 0),
        line_id INTEGER NOT NULL CHECK (line_id > 0),
        vector F64_BLOB NOT NULL,
        PRIMARY KEY (profile_key, line_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS code_vector_build_control (
        control_id INTEGER PRIMARY KEY CHECK (control_id = 1),
        state TEXT NOT NULL DEFAULT 'idle' CHECK (
            state IN ('idle','building','validating','awaiting_promotion','promoting','smoke_testing',
                      'cleaning','rolling_back','interrupted','failed')
        ),
        file_profile_key INTEGER,
        line_profile_key INTEGER,
        fenced_inventory_revision INTEGER CHECK (fenced_inventory_revision >= 0),
        lease_token TEXT,
        started_at TEXT,
        heartbeat_at TEXT,
        lease_expires_at TEXT,
        last_error_code TEXT,
        updated_at TEXT NOT NULL CHECK (length(trim(updated_at)) > 0),
        CHECK (
            (state = 'idle' AND file_profile_key IS NULL AND line_profile_key IS NULL
             AND fenced_inventory_revision IS NULL AND lease_token IS NULL AND started_at IS NULL
             AND heartbeat_at IS NULL AND lease_expires_at IS NULL AND last_error_code IS NULL)
            OR
            (state IN ('building','validating','awaiting_promotion','promoting','smoke_testing','cleaning','rolling_back')
             AND (file_profile_key IS NOT NULL OR line_profile_key IS NOT NULL)
             AND fenced_inventory_revision IS NOT NULL AND lease_token IS NOT NULL
             AND started_at IS NOT NULL AND heartbeat_at IS NOT NULL AND lease_expires_at IS NOT NULL)
            OR
            (state IN ('interrupted','failed') AND lease_token IS NULL AND heartbeat_at IS NULL
             AND lease_expires_at IS NULL)
        )
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS code_vector_storage_calibration (
        storage_layout_id TEXT PRIMARY KEY CHECK (length(trim(storage_layout_id)) > 0),
        storage_type TEXT NOT NULL CHECK (storage_type IN ('float32','float64','float8','float1bit')),
        dimensions INTEGER NOT NULL CHECK (dimensions >= 1),
        raw_bytes_per_vector INTEGER NOT NULL CHECK (raw_bytes_per_vector >= 1),
        baseline_sample_vector_count INTEGER NOT NULL CHECK (baseline_sample_vector_count >= 0),
        baseline_allocated_page_bytes INTEGER NOT NULL CHECK (baseline_allocated_page_bytes >= 0),
        baseline_peak_transient_bytes INTEGER NOT NULL CHECK (baseline_peak_transient_bytes >= 0),
        local_sample_vector_count INTEGER NOT NULL DEFAULT 0 CHECK (local_sample_vector_count >= 0),
        local_allocated_page_bytes INTEGER NOT NULL DEFAULT 0 CHECK (local_allocated_page_bytes >= 0),
        local_peak_transient_bytes INTEGER NOT NULL DEFAULT 0 CHECK (local_peak_transient_bytes >= 0),
        calibration_version INTEGER NOT NULL CHECK (calibration_version >= 1),
        last_checked TEXT NOT NULL CHECK (length(trim(last_checked)) > 0),
        CHECK (
            (baseline_sample_vector_count = 0 AND baseline_allocated_page_bytes = 0)
            OR baseline_sample_vector_count > 0
        )
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS code_vector_capacity_projection (
        storage_layout_id TEXT PRIMARY KEY CHECK (length(trim(storage_layout_id)) > 0),
        file_profile_key INTEGER,
        line_profile_key INTEGER,
        inventory_revision INTEGER NOT NULL CHECK (inventory_revision >= 0),
        projection_sha256 TEXT NOT NULL CHECK (length(projection_sha256) = 64 AND projection_sha256 = lower(projection_sha256)),
        audited_file_count INTEGER NOT NULL CHECK (audited_file_count >= 0),
        eligible_file_vector_count INTEGER NOT NULL CHECK (eligible_file_vector_count >= 0),
        eligible_line_vector_count INTEGER NOT NULL CHECK (eligible_line_vector_count >= 0),
        eligible_vector_count INTEGER NOT NULL CHECK (
            eligible_vector_count = eligible_file_vector_count + eligible_line_vector_count
        ),
        committed_target_vector_count INTEGER NOT NULL CHECK (
            committed_target_vector_count >= 0 AND committed_target_vector_count <= eligible_vector_count
        ),
        remaining_vector_count INTEGER NOT NULL CHECK (
            remaining_vector_count = eligible_vector_count - committed_target_vector_count
        ),
        effective_bytes_per_vector INTEGER NOT NULL CHECK (effective_bytes_per_vector >= 1),
        projected_persistent_bytes INTEGER NOT NULL CHECK (
            projected_persistent_bytes = eligible_vector_count * effective_bytes_per_vector
        ),
        projected_remaining_payload_bytes INTEGER NOT NULL CHECK (
            projected_remaining_payload_bytes = remaining_vector_count * effective_bytes_per_vector
        ),
        reusable_page_bytes INTEGER NOT NULL CHECK (reusable_page_bytes >= 0),
        projected_filesystem_growth_bytes INTEGER NOT NULL CHECK (projected_filesystem_growth_bytes >= 0),
        peak_transient_bytes INTEGER NOT NULL CHECK (peak_transient_bytes >= 0),
        required_free_bytes INTEGER NOT NULL CHECK (
            required_free_bytes = projected_filesystem_growth_bytes + peak_transient_bytes
        ),
        available_free_bytes INTEGER NOT NULL CHECK (available_free_bytes >= 0),
        projected_remaining_bytes INTEGER NOT NULL,
        calculation_source TEXT NOT NULL CHECK (calculation_source IN ('shipped_baseline','shipped_and_local')),
        state TEXT NOT NULL CHECK (state IN ('ready','approval_required','insufficient_space')),
        approval_kind TEXT CHECK (approval_kind IN ('initial_bulk','profile_upgrade')),
        confirmed_projection_sha256 TEXT,
        confirmed_at TEXT,
        last_checked TEXT NOT NULL CHECK (length(trim(last_checked)) > 0),
        CHECK (file_profile_key IS NOT NULL OR line_profile_key IS NOT NULL),
        CHECK (
            projected_filesystem_growth_bytes =
                CASE WHEN projected_remaining_payload_bytes > reusable_page_bytes
                     THEN projected_remaining_payload_bytes - reusable_page_bytes ELSE 0 END
        ),
        CHECK (projected_remaining_bytes = available_free_bytes - required_free_bytes),
        CHECK (
            (state = 'ready' AND approval_kind IS NULL)
            OR (state = 'approval_required' AND approval_kind IS NOT NULL)
            OR (state = 'insufficient_space')
        )
    )
    """,
    # How far derived-state convergence has been applied, mirroring the control plane's
    # verification_code_inventory_state.inventory_revision (code_line_audit_schema.py:8-13) in the
    # same singleton shape. This bounds how OFTEN the sweep runs, never whether its result is
    # trusted: control stays the authority (ARC-024/ARC-051) and the shard stays rebuildable, so a
    # watermark that is behind only costs one extra sweep while one that is ahead is impossible --
    # it is stamped inside the same funnel transaction as the deletions it describes.
    #
    # A TABLE rather than a column on code_vector_build_control because ensure_shard_schema issues
    # only CREATE statements: CREATE TABLE IF NOT EXISTS converges on the shard that already exists,
    # and there is no shard ALTER TABLE path anywhere in the engine for a new column to arrive by.
    """
    CREATE TABLE IF NOT EXISTS code_vector_maintenance_state (
        state_id INTEGER PRIMARY KEY CHECK (state_id = 1),
        last_applied_inventory_revision INTEGER NOT NULL DEFAULT 0 CHECK (
            last_applied_inventory_revision >= 0
        ),
        updated_at TEXT NOT NULL CHECK (length(trim(updated_at)) > 0)
    )
    """,
    # Shard-local status views. The reranker-failed warning leg stays with the control database
    # (reranker profiles are control records); Q12 status merges both sides.
    """
    CREATE VIEW IF NOT EXISTS code_vector_build_status_view AS
    SELECT c.state,
           CASE WHEN c.state IN ('building','validating','awaiting_promotion','promoting','smoke_testing',
                                 'cleaning','rolling_back') THEN 1 ELSE 0 END AS is_building,
           fp.profile_id AS file_profile_id,
           lp.profile_id AS line_profile_id,
           c.fenced_inventory_revision,
           COALESCE(fp.expected_vector_count, 0) + COALESCE(lp.expected_vector_count, 0) AS expected_vector_count,
           COALESCE(fp.committed_vector_count, 0) + COALESCE(lp.committed_vector_count, 0) AS committed_vector_count,
           c.lease_expires_at,
           c.last_error_code,
           c.updated_at
      FROM code_vector_build_control AS c
      LEFT JOIN code_vector_file_profiles AS fp ON fp.profile_key = c.file_profile_key
      LEFT JOIN code_vector_line_profiles AS lp ON lp.profile_key = c.line_profile_key
     WHERE c.control_id = 1
    """,
    """
    CREATE VIEW IF NOT EXISTS code_vector_warning_view AS
    SELECT 'vector-capacity-approval-required' AS code, 'warning' AS state, 'repository' AS scope,
           NULL AS profile_id, NULL AS expected_vector_count, NULL AS committed_vector_count,
           required_free_bytes, available_free_bytes, projected_remaining_bytes,
           NULL AS lease_expires_at, last_checked AS checked_at
      FROM code_vector_capacity_projection WHERE state = 'approval_required'
    UNION ALL
    SELECT 'vector-capacity-insufficient', 'blocked', 'repository', NULL, NULL, NULL,
           required_free_bytes, available_free_bytes, projected_remaining_bytes, NULL, last_checked
      FROM code_vector_capacity_projection WHERE state = 'insufficient_space'
    UNION ALL
    SELECT 'vector-build-interrupted', 'warning', 'repository', NULL, NULL, NULL,
           NULL, NULL, NULL, lease_expires_at, updated_at
      FROM code_vector_build_control WHERE control_id = 1 AND state = 'interrupted'
    UNION ALL
    SELECT 'vector-profile-failed', 'blocked', 'file', profile_id,
           expected_vector_count, committed_vector_count, NULL, NULL, NULL, NULL, updated_at
      FROM code_vector_file_profiles WHERE state = 'failed'
    UNION ALL
    SELECT 'vector-profile-failed', 'blocked', 'line', profile_id,
           expected_vector_count, committed_vector_count, NULL, NULL, NULL, NULL, updated_at
      FROM code_vector_line_profiles WHERE state = 'failed'
    UNION ALL
    SELECT 'vector-coverage-incomplete', 'warning', 'file', profile_id,
           expected_vector_count, committed_vector_count, NULL, NULL, NULL, NULL, updated_at
      FROM code_vector_file_profiles
     WHERE state = 'active' AND expected_vector_count <> committed_vector_count
    UNION ALL
    SELECT 'vector-coverage-incomplete', 'warning', 'line', profile_id,
           expected_vector_count, committed_vector_count, NULL, NULL, NULL, NULL, updated_at
      FROM code_vector_line_profiles
     WHERE state = 'active' AND expected_vector_count <> committed_vector_count
    UNION ALL
    SELECT 'vector-cleanup-pending', 'warning', 'file', profile_id,
           expected_vector_count, committed_vector_count, NULL, NULL, NULL, NULL, updated_at
      FROM code_vector_file_profiles WHERE state = 'rollback' AND payload_pruned_at IS NULL
    UNION ALL
    SELECT 'vector-cleanup-pending', 'warning', 'line', profile_id,
           expected_vector_count, committed_vector_count, NULL, NULL, NULL, NULL, updated_at
      FROM code_vector_line_profiles WHERE state = 'rollback' AND payload_pruned_at IS NULL
    """,
]

CODE_INDEXES: list[str] = [
    *[
        f"CREATE UNIQUE INDEX IF NOT EXISTS uq_code_vector_{scope}_profiles_id ON code_vector_{scope}_profiles(profile_id)"
        for scope in ("file", "line")
    ],
    *[
        f"CREATE UNIQUE INDEX IF NOT EXISTS uq_code_vector_{scope}_profiles_hash ON code_vector_{scope}_profiles(profile_sha256)"
        for scope in ("file", "line")
    ],
    *[
        f"CREATE INDEX IF NOT EXISTS idx_code_vector_{scope}_profiles_state ON code_vector_{scope}_profiles(state, updated_at)"
        for scope in ("file", "line")
    ],
    *[
        f"CREATE UNIQUE INDEX IF NOT EXISTS uq_code_vector_{scope}_profiles_active ON code_vector_{scope}_profiles(state) WHERE state = 'active'"
        for scope in ("file", "line")
    ],
    *[
        f"CREATE UNIQUE INDEX IF NOT EXISTS uq_code_vector_{scope}_profiles_rollback ON code_vector_{scope}_profiles(state) WHERE state = 'rollback'"
        for scope in ("file", "line")
    ],
    "CREATE INDEX IF NOT EXISTS idx_code_vector_file_status_file ON code_vector_file_status(file_id, profile_key)",
    "CREATE INDEX IF NOT EXISTS idx_code_vector_file_f32_file ON code_vector_file_f32(file_id, profile_key)",
    "CREATE INDEX IF NOT EXISTS idx_code_vector_line_f32_line ON code_vector_line_f32(line_id, profile_key)",
]


def _view_name(statement: str) -> str | None:
    """The view a CREATE VIEW statement defines, or None for any other statement."""
    words = statement.split()
    if len(words) < 3 or words[0].upper() != "CREATE" or words[1].upper() != "VIEW":
        return None
    tail = words[2:]
    if len(tail) >= 3 and [word.upper() for word in tail[:3]] == ["IF", "NOT", "EXISTS"]:
        tail = tail[3:]
    return tail[0] if tail else None


def shard_ddl(corpus_type: str) -> list[str]:
    """All CREATE statements (tables then indexes) for one corpus type; unknown types raise."""
    if corpus_type == "evidence":
        return [*EVIDENCE_DDL, *EVIDENCE_INDEXES, *VECTOR_TEST_DATA_DDL]
    if corpus_type == "code":
        return [*CODE_DDL, *CODE_INDEXES, *VECTOR_TEST_DATA_DDL]
    raise ValueError(f"unknown corpus type: {corpus_type!r}")


def ensure_shard_schema(conn: Any, corpus_type: str) -> None:
    """Idempotently create the shard's tables, indexes, and views on an open connection.

    pyturso 0.6.1 does not honour IF NOT EXISTS on CREATE VIEW — it raises a parse error instead —
    so existing views are skipped by name, otherwise a funnel could never reopen its own shard."""

    existing = {
        str(row[0]) for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='view'"
        ).fetchall()
    }
    for statement in shard_ddl(corpus_type):
        name = _view_name(statement)
        if name and name in existing:
            continue
        conn.execute(statement)
    if corpus_type == "code":
        # The build-control singleton exists in every opened code shard, so lane code never
        # handles a missing row; the epoch timestamp is the never-transitioned marker.
        conn.execute(
            "INSERT OR IGNORE INTO code_vector_build_control "
            "(control_id, state, updated_at) VALUES (1, 'idle', '1970-01-01T00:00:00+00:00')"
        )
        # OR IGNORE, never OR REPLACE: this runs on EVERY funnel open, and replacing here would
        # reset an advanced watermark to zero each time, so the control revision would always look
        # ahead of it and the sweep this bounds would run on every open -- the exact cost the
        # watermark exists to remove. Seeded at revision 0 rather than from the control revision so
        # a shard can never claim a convergence it did not perform; a warm shard therefore sweeps
        # once after this lands, then converges.
        conn.execute(
            "INSERT OR IGNORE INTO code_vector_maintenance_state "
            "(state_id, last_applied_inventory_revision, updated_at) VALUES (1, 0, ?)",
            (WATERMARK_EPOCH,),
        )


def pack_f32(values: list[float]) -> bytes:
    """Pack an embedding as the little-endian float32 payload F32_BLOB stores."""
    import struct

    return struct.pack(f"<{len(values)}f", *values)


def encode_blob(blob: bytes) -> str:
    """JSON-safe wire form for one vector payload (loopback frames are bounded at 1 MiB)."""
    return base64.b64encode(bytes(blob)).decode("ascii")


def decode_blob(text: str) -> bytes:
    return base64.b64decode(text.encode("ascii"), validate=True)
