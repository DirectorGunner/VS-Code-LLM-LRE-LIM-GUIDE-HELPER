"""Q12 control-database schema for non-payload vector profile state."""

from __future__ import annotations


CODE_VECTOR_DDL = [
    """
    CREATE TABLE IF NOT EXISTS code_vector_reranker_profiles (
        reranker_profile_key INTEGER PRIMARY KEY CHECK (reranker_profile_key > 0),
        profile_id TEXT NOT NULL CHECK (length(trim(profile_id)) > 0),
        generator_id TEXT NOT NULL CHECK (length(trim(generator_id)) > 0),
        generator_revision TEXT NOT NULL CHECK (length(trim(generator_revision)) > 0),
        context_policy TEXT NOT NULL CHECK (length(trim(context_policy)) > 0),
        generator_config_json TEXT NOT NULL CHECK (length(generator_config_json) > 1),
        profile_sha256 TEXT NOT NULL CHECK (
            length(profile_sha256) = 64 AND profile_sha256 = lower(profile_sha256)
        ),
        default_candidate_count INTEGER NOT NULL DEFAULT 128,
        maximum_candidate_count INTEGER NOT NULL DEFAULT 256,
        default_result_count INTEGER NOT NULL DEFAULT 20,
        preceding_line_count INTEGER NOT NULL DEFAULT 8 CHECK (preceding_line_count >= 0),
        following_line_count INTEGER NOT NULL DEFAULT 8 CHECK (following_line_count >= 0),
        query_token_limit INTEGER NOT NULL DEFAULT 32768 CHECK (query_token_limit >= 1),
        pair_token_limit INTEGER NOT NULL DEFAULT 32768 CHECK (pair_token_limit >= 1),
        state TEXT NOT NULL CHECK (state IN ('building','ready','active','retired','failed')),
        failure_code TEXT,
        created_at TEXT NOT NULL CHECK (length(trim(created_at)) > 0),
        updated_at TEXT NOT NULL CHECK (length(trim(updated_at)) > 0),
        validated_at TEXT,
        activated_at TEXT,
        retired_at TEXT,
        CHECK (
            1 <= default_result_count AND default_result_count <= default_candidate_count
            AND default_candidate_count <= maximum_candidate_count
            AND maximum_candidate_count <= 256
        ),
        CHECK (query_token_limit <= pair_token_limit AND pair_token_limit <= 32768),
        CHECK (
            (state = 'failed' AND failure_code IS NOT NULL)
            OR
            (state <> 'failed' AND failure_code IS NULL)
        )
    )
    """,
    # The no-start status projection (task 7.1). Every column here is a shard fact that otherwise
    # costs a funnel to read, so a status surface can answer from the control database alone
    # (ARC-063). Control-plane facts -- inventory revision, reranker profile state -- are deliberately
    # NOT copied here: they are already readable without a funnel, and duplicating them would create
    # a second authority for a fact that already has one.
    #
    # There is no `ready`, `healthy`, or `ok` column, and that absence is load-bearing rather than an
    # oversight. A row is a timestamped record of a past observation; ARC-063 bars reporting an
    # inferred clean state about data that was not read, and a stored verdict is precisely how that
    # inference gets made by accident. Readers are handed `observed_at` and decide for themselves.
    #
    # One row per corpus, so the table cannot grow with poll volume; the warning summary is counts
    # plus the distinct codes from a closed vocabulary, never the warning payloads themselves.
    """
    CREATE TABLE IF NOT EXISTS code_vector_status_projection (
        corpus_id TEXT PRIMARY KEY CHECK (length(trim(corpus_id)) > 0),
        build_state TEXT,
        -- Nullable, not NOT NULL DEFAULT 0: a shard that was never read must report nothing, and
        -- `is_building = 0` on an unread shard is an inferred clean state (ARC-063).
        is_building INTEGER CHECK (is_building IS NULL OR is_building IN (0,1)),
        file_profile_id TEXT,
        line_profile_id TEXT,
        fenced_inventory_revision INTEGER CHECK (
            fenced_inventory_revision IS NULL OR fenced_inventory_revision >= 0
        ),
        applied_inventory_revision INTEGER CHECK (
            applied_inventory_revision IS NULL OR applied_inventory_revision >= 0
        ),
        expected_vector_count INTEGER CHECK (
            expected_vector_count IS NULL OR expected_vector_count >= 0
        ),
        committed_vector_count INTEGER CHECK (
            committed_vector_count IS NULL OR committed_vector_count >= 0
        ),
        lease_expires_at TEXT,
        last_error_code TEXT,
        -- When the shard's own build-control row last changed, as the shard reported it. Distinct
        -- from `observed_at` below, which is when this engine looked.
        build_updated_at TEXT,
        warning_count INTEGER NOT NULL DEFAULT 0 CHECK (warning_count >= 0),
        blocked_warning_count INTEGER NOT NULL DEFAULT 0 CHECK (
            blocked_warning_count >= 0 AND blocked_warning_count <= warning_count
        ),
        warning_codes TEXT,
        rebuild_required INTEGER NOT NULL DEFAULT 0 CHECK (rebuild_required IN (0,1)),
        -- Last KNOWN funnel process identity. Evidence for an operator, never permission for the
        -- engine: adoption and termination decide on the lifetime lock and the published identity
        -- file, never on this row. The endpoint is an absolute pipe or socket path and the token is
        -- a credential, so neither is stored -- both stay in the runtime identity file.
        funnel_pid INTEGER,
        funnel_nonce TEXT,
        funnel_observed_at TEXT,
        -- When the SHARD state above was actually read, and when this row was written. They differ
        -- whenever a lane records facts it observed earlier in its own transaction.
        --
        -- Nullable, and that is the whole definition of "evaluated". A row can exist carrying only a
        -- funnel identity or only the rebuild flag, and neither is an observation of shard state; a
        -- NOT NULL stamp here would make every such row read as a state report nobody made. The
        -- reader derives `evaluated` from this column being present and from nothing else.
        observed_at TEXT CHECK (observed_at IS NULL OR length(trim(observed_at)) > 0),
        source TEXT NOT NULL CHECK (
            source IN ('build','promotion','maintenance','funnel','reset')
        ),
        updated_at TEXT NOT NULL CHECK (length(trim(updated_at)) > 0)
    )
    """,
]

CODE_VECTOR_INDEXES = [
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_code_vector_reranker_profiles_id "
    "ON code_vector_reranker_profiles(profile_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_code_vector_reranker_profiles_hash "
    "ON code_vector_reranker_profiles(profile_sha256)",
    "CREATE INDEX IF NOT EXISTS idx_code_vector_reranker_profiles_state "
    "ON code_vector_reranker_profiles(state, updated_at)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_code_vector_reranker_profiles_active "
    "ON code_vector_reranker_profiles(state) WHERE state = 'active'",
]

# Spliced into `db_schema.schema_manifest()["tables"]` at `db_schema.py:168`, so a name added here
# shifts the manifest hash without any edit to `db_schema.py`. Under ARC-067 that shift is the
# expected-additive class: the K1 DDL loop creates the table, `schema_difference.classify` then sees
# no missing declared object, and the stamp reconciles inside the same transaction.
CODE_VECTOR_TABLES = ["code_vector_reranker_profiles", "code_vector_status_projection"]


__all__ = ["CODE_VECTOR_DDL", "CODE_VECTOR_INDEXES", "CODE_VECTOR_TABLES"]
