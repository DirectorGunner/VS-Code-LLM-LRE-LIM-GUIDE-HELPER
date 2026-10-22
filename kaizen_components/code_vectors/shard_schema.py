"""Per-corpus Turso vector-shard schema: DDL and typed op SQL per corpus type.

A shard file under db/vectors/ holds ONLY derived, rebuildable vector data; its
funnel daemon (vector_funnel) is the single process that may open it. One corpus type
exists: "code" (file/chunk code vectors with their profile/status/build/calibration/capacity lane).
Shards run Turso's default journal mode, never MVCC, so backup snapshots stay standard files.

``storage_type`` admits only a layout that has a payload table. A compact layout belongs to a
separately approved candidate index rather than to shard storage; the measurement is in
docs/research/qwen3-code-line-vector-benchmark.md.
"""

from __future__ import annotations

import base64
from typing import Any

from ..db_schema_test_data import VECTOR_TEST_DATA_DDL

CORPUS_TYPES = ("code",)

# The never-swept marker stamped on a freshly seeded code_vector_maintenance_state row, matching the
# epoch the build-control singleton uses for "never transitioned". Named because the seed and the
# tests that prove a reopen does not reset an advanced applied revision must agree on it exactly.
NEVER_SWEPT_AT = "1970-01-01T00:00:00+00:00"


def _profile_table(scope: str) -> str:
    table = f"code_vector_{scope}_profiles"
    return f"""
    CREATE TABLE IF NOT EXISTS {table} (
        profile_key INTEGER PRIMARY KEY CHECK (profile_key > 0),
        profile_id TEXT NOT NULL CHECK (length(trim(profile_id)) > 0),
        generator_id TEXT NOT NULL CHECK (length(trim(generator_id)) > 0),
        generator_revision TEXT NOT NULL CHECK (length(trim(generator_revision)) > 0),
        dimensions INTEGER NOT NULL CHECK (dimensions >= 1),
        storage_type TEXT NOT NULL CHECK (storage_type IN ('float32','float64')),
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
    _profile_table("chunk"),
    # One syntactic block of one file: a function, a class, or a run of module-level statements. The
    # span and the hash of its exact source text are what a chunk vector is OF, and the control store
    # holds neither (it records files) so the chunk is identified here, beside the vectors.
    """
    CREATE TABLE IF NOT EXISTS code_vector_chunks (
        chunk_id INTEGER PRIMARY KEY CHECK (chunk_id > 0),
        file_id INTEGER NOT NULL CHECK (file_id > 0),
        start_line INTEGER NOT NULL CHECK (start_line >= 1),
        end_line INTEGER NOT NULL CHECK (end_line >= start_line),
        chunk_sha256 TEXT NOT NULL CHECK (length(chunk_sha256) = 64 AND chunk_sha256 = lower(chunk_sha256)),
        registered_at TEXT NOT NULL CHECK (length(trim(registered_at)) > 0)
    )
    """,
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
    CREATE TABLE IF NOT EXISTS code_vector_chunk_f32 (
        profile_key INTEGER NOT NULL CHECK (profile_key > 0),
        chunk_id INTEGER NOT NULL CHECK (chunk_id > 0),
        vector F32_BLOB(4096) NOT NULL,
        PRIMARY KEY (profile_key, chunk_id)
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
    CREATE TABLE IF NOT EXISTS code_vector_chunk_f64 (
        profile_key INTEGER NOT NULL CHECK (profile_key > 0),
        chunk_id INTEGER NOT NULL CHECK (chunk_id > 0),
        vector F64_BLOB NOT NULL,
        PRIMARY KEY (profile_key, chunk_id)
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
        chunk_profile_key INTEGER,
        fenced_inventory_revision INTEGER CHECK (fenced_inventory_revision >= 0),
        lease_token TEXT,
        started_at TEXT,
        heartbeat_at TEXT,
        lease_expires_at TEXT,
        last_error_code TEXT,
        updated_at TEXT NOT NULL CHECK (length(trim(updated_at)) > 0),
        CHECK (
            (state = 'idle' AND file_profile_key IS NULL AND chunk_profile_key IS NULL
             AND fenced_inventory_revision IS NULL AND lease_token IS NULL AND started_at IS NULL
             AND heartbeat_at IS NULL AND lease_expires_at IS NULL AND last_error_code IS NULL)
            OR
            (state IN ('building','validating','awaiting_promotion','promoting','smoke_testing','cleaning','rolling_back')
             AND (file_profile_key IS NOT NULL OR chunk_profile_key IS NOT NULL)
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
        storage_type TEXT NOT NULL CHECK (storage_type IN ('float32','float64')),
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
    # Every build is a test run: its vectors land here, keyed by profile, scope, path and line
    # range, and never in the payload tables search reads.
    """
    CREATE TABLE IF NOT EXISTS code_vector_test_embeds (
        profile_key INTEGER NOT NULL CHECK (profile_key > 0),
        scope TEXT NOT NULL CHECK (scope IN ('file','chunk')),
        path TEXT NOT NULL CHECK (length(trim(path)) > 0),
        line_start INTEGER NOT NULL CHECK (line_start >= 1),
        line_end INTEGER NOT NULL CHECK (line_end >= line_start),
        vector F32_BLOB(4096) NOT NULL,
        generated_at TEXT NOT NULL CHECK (length(trim(generated_at)) > 0),
        PRIMARY KEY (profile_key, scope, path, line_start, line_end)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS code_vector_capacity_projection (
        storage_layout_id TEXT PRIMARY KEY CHECK (length(trim(storage_layout_id)) > 0),
        file_profile_key INTEGER,
        chunk_profile_key INTEGER,
        inventory_revision INTEGER NOT NULL CHECK (inventory_revision >= 0),
        projection_sha256 TEXT NOT NULL CHECK (length(projection_sha256) = 64 AND projection_sha256 = lower(projection_sha256)),
        audited_file_count INTEGER NOT NULL CHECK (audited_file_count >= 0),
        eligible_file_vector_count INTEGER NOT NULL CHECK (eligible_file_vector_count >= 0),
        eligible_chunk_vector_count INTEGER NOT NULL CHECK (eligible_chunk_vector_count >= 0),
        eligible_vector_count INTEGER NOT NULL CHECK (
            eligible_vector_count = eligible_file_vector_count + eligible_chunk_vector_count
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
        CHECK (file_profile_key IS NOT NULL OR chunk_profile_key IS NOT NULL),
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
    # How far derived-state convergence has been applied, the position the incremental reconcile
    # resumes from, mirroring the control plane's verification_code_inventory_state.inventory_revision
    # (code_line_audit_schema.py:8-13) in the same singleton shape. This bounds how OFTEN the sweep
    # runs, never whether its result is trusted: control stays the authority and the shard stays
    # rebuildable, so an applied revision that is behind only costs one extra sweep while one that is
    # ahead is impossible:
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
    # (reranker profiles are control records); the code-vector status merges both sides.
    """
    CREATE VIEW IF NOT EXISTS code_vector_build_status_view AS
    SELECT c.state,
           CASE WHEN c.state IN ('building','validating','awaiting_promotion','promoting','smoke_testing',
                                 'cleaning','rolling_back') THEN 1 ELSE 0 END AS is_building,
           fp.profile_id AS file_profile_id,
           cp.profile_id AS chunk_profile_id,
           c.fenced_inventory_revision,
           COALESCE(fp.expected_vector_count, 0) + COALESCE(cp.expected_vector_count, 0) AS expected_vector_count,
           COALESCE(fp.committed_vector_count, 0) + COALESCE(cp.committed_vector_count, 0) AS committed_vector_count,
           c.lease_expires_at,
           c.last_error_code,
           c.updated_at
      FROM code_vector_build_control AS c
      LEFT JOIN code_vector_file_profiles AS fp ON fp.profile_key = c.file_profile_key
      LEFT JOIN code_vector_chunk_profiles AS cp ON cp.profile_key = c.chunk_profile_key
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
    SELECT 'vector-profile-failed', 'blocked', 'chunk', profile_id,
           expected_vector_count, committed_vector_count, NULL, NULL, NULL, NULL, updated_at
      FROM code_vector_chunk_profiles WHERE state = 'failed'
    UNION ALL
    SELECT 'vector-coverage-incomplete', 'warning', 'file', profile_id,
           expected_vector_count, committed_vector_count, NULL, NULL, NULL, NULL, updated_at
      FROM code_vector_file_profiles
     WHERE state = 'active' AND expected_vector_count <> committed_vector_count
    UNION ALL
    SELECT 'vector-coverage-incomplete', 'warning', 'chunk', profile_id,
           expected_vector_count, committed_vector_count, NULL, NULL, NULL, NULL, updated_at
      FROM code_vector_chunk_profiles
     WHERE state = 'active' AND expected_vector_count <> committed_vector_count
    UNION ALL
    SELECT 'vector-cleanup-pending', 'warning', 'file', profile_id,
           expected_vector_count, committed_vector_count, NULL, NULL, NULL, NULL, updated_at
      FROM code_vector_file_profiles WHERE state = 'rollback' AND payload_pruned_at IS NULL
    UNION ALL
    SELECT 'vector-cleanup-pending', 'warning', 'chunk', profile_id,
           expected_vector_count, committed_vector_count, NULL, NULL, NULL, NULL, updated_at
      FROM code_vector_chunk_profiles WHERE state = 'rollback' AND payload_pruned_at IS NULL
    """,
]

CODE_INDEXES: list[str] = [
    *[
        f"CREATE UNIQUE INDEX IF NOT EXISTS uq_code_vector_{scope}_profiles_id ON code_vector_{scope}_profiles(profile_id)"
        for scope in ("file", "chunk")
    ],
    *[
        f"CREATE UNIQUE INDEX IF NOT EXISTS uq_code_vector_{scope}_profiles_hash ON code_vector_{scope}_profiles(profile_sha256)"
        for scope in ("file", "chunk")
    ],
    *[
        f"CREATE INDEX IF NOT EXISTS idx_code_vector_{scope}_profiles_state ON code_vector_{scope}_profiles(state, updated_at)"
        for scope in ("file", "chunk")
    ],
    *[
        f"CREATE UNIQUE INDEX IF NOT EXISTS uq_code_vector_{scope}_profiles_active ON code_vector_{scope}_profiles(state) WHERE state = 'active'"
        for scope in ("file", "chunk")
    ],
    *[
        f"CREATE UNIQUE INDEX IF NOT EXISTS uq_code_vector_{scope}_profiles_rollback ON code_vector_{scope}_profiles(state) WHERE state = 'rollback'"
        for scope in ("file", "chunk")
    ],
    "CREATE INDEX IF NOT EXISTS idx_code_vector_file_status_file ON code_vector_file_status(file_id, profile_key)",
    "CREATE INDEX IF NOT EXISTS idx_code_vector_file_f32_file ON code_vector_file_f32(file_id, profile_key)",
    "CREATE INDEX IF NOT EXISTS idx_code_vector_chunk_f32_chunk ON code_vector_chunk_f32(chunk_id, profile_key)",
    # A file's chunks are looked up by the file, and one span of one file is one chunk: registering the
    # same span twice would embed the same text under two ids and count it twice against the expectation.
    "CREATE INDEX IF NOT EXISTS idx_code_vector_chunks_file ON code_vector_chunks(file_id, start_line)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_code_vector_chunks_span ON code_vector_chunks(file_id, start_line, end_line)",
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
    """All CREATE statements (tables then indexes) for one corpus type.

    An unrecognized corpus type raises ValueError."""
    if corpus_type == "code":
        return [*CODE_DDL, *CODE_INDEXES, *VECTOR_TEST_DATA_DDL]
    raise ValueError(f"unknown corpus type: {corpus_type!r}")


def _reset_retired_objects(conn: Any) -> None:
    """Drop the shard objects whose declared shape no longer exists, so the CREATE pass rebuilds them.

    Vector rows are derived data and the evidence tier starts fresh, so DROP is the whole migration:
    nothing copies. A payload keyed by a retired owner has no owner left to name, a profile counts
    vectors that will never be committed again, and a projection sizes a corpus measured the old way.
    The two status views are dropped alongside, because their definitions name the dropped tables and
    the CREATE pass skips an existing view by name, a surviving stale view would fail every status
    read for the life of the shard.
    """

    retired = [
        name for name in (
            "code_vector_line_profiles", "code_vector_line_f32", "code_vector_line_f64",
            "code_vector_build_control", "code_vector_capacity_projection", "code_vector_test_embeds",
        )
        if conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
        ).fetchone()
        and _is_retired(conn, name)
    ]
    if not retired:
        return
    for view in ("code_vector_build_status_view", "code_vector_warning_view"):
        conn.execute(f"DROP VIEW IF EXISTS {view}")
    for name in retired:
        conn.execute(f"DROP TABLE IF EXISTS {name}")


def _is_retired(conn: Any, table: str) -> bool:
    """True when the stored table still carries the retired owner vocabulary.

    The three payload and profile tables are retired by their name alone. The three that keep their
    name are retired by a column: the build control paired a file profile with a line profile, the
    projection sized a line corpus, and the test-embed scope check admitted a line row.
    """

    if table.startswith("code_vector_line_"):
        return True
    columns = {str(row[1]) for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if table == "code_vector_test_embeds":
        sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        return "'line'" in str(sql[0] if sql else "")
    return any(column.startswith("line_") or "_line_" in column for column in columns)


def ensure_shard_schema(conn: Any, corpus_type: str) -> None:
    """Idempotently create the shard's tables, indexes, and views on an open connection.

    pyturso 0.6.1 does not honour IF NOT EXISTS on CREATE VIEW. It raises a parse error instead,
    so existing views are skipped by name, otherwise a funnel could never reopen its own shard."""

    if corpus_type == "code":
        _reset_retired_objects(conn)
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
        # reset an advanced applied revision to zero each time, so the control revision would always
        # look ahead of it and the sweep this bounds would run on every open, the exact cost the
        # applied revision exists to remove. Seeded at revision 0 rather than from the control revision so
        # a shard can never claim a convergence it did not perform; a newly seeded shard therefore
        # sweeps once, then converges.
        conn.execute(
            "INSERT OR IGNORE INTO code_vector_maintenance_state "
            "(state_id, last_applied_inventory_revision, updated_at) VALUES (1, 0, ?)",
            (NEVER_SWEPT_AT,),
        )


def pack_f32(values: list[float]) -> bytes:
    """Pack an embedding as the little-endian float32 payload F32_BLOB stores."""
    import struct

    return struct.pack(f"<{len(values)}f", *values)


def encode_blob(blob: bytes | bytearray | memoryview) -> str:
    """JSON-safe wire form for one vector payload (loopback frames are bounded at 1 MiB)."""
    return base64.b64encode(bytes(blob)).decode("ascii")


def decode_blob(text: str) -> bytes:
    return base64.b64decode(text.encode("ascii"), validate=True)
