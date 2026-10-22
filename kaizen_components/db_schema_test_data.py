"""Retained test-data schema.

The quoted ``tests`` table is a regular retained table shared by the control database and every
vector shard. Ordinary-work allocations live in operation_receipt rows, not here.
"""

from __future__ import annotations


_RUN_ID_GLOB = "[0-9]" * 8 + "T" + "[0-9]" * 12 + "Z"
_RUN_ID_DATE_SQL = (
    "substr(run_id, 1, 4) || '-' || substr(run_id, 5, 2) || '-' || substr(run_id, 7, 2)"
)
_RUN_ID_CALENDAR_CHECK = f"""
        CAST(substr(run_id, 1, 4) AS INTEGER) BETWEEN 1 AND 9999
        AND COALESCE(date({_RUN_ID_DATE_SQL}) = {_RUN_ID_DATE_SQL}, 0)
        AND CAST(substr(run_id, 10, 2) AS INTEGER) BETWEEN 0 AND 23
        AND CAST(substr(run_id, 12, 2) AS INTEGER) BETWEEN 0 AND 59
        AND CAST(substr(run_id, 14, 2) AS INTEGER) BETWEEN 0 AND 59
""".strip()

TEST_ROW_COLUMNS: tuple[str, ...] = (
    "id",
    "run_id",
    "sequence_no",
    "record_kind",
    "store_kind",
    "corpus_id",
    "datum_kind",
    "datum_key",
    "producer",
    "payload_format",
    "payload_json",
    "payload_blob",
    "content_sha256",
    "created_at",
)

TESTS_TABLE_DDL = f"""
CREATE TABLE IF NOT EXISTS "tests" (
    id TEXT PRIMARY KEY
        CHECK (length(id) = 64 AND id = lower(id) AND id NOT GLOB '*[^0-9a-f]*'),
    run_id TEXT NOT NULL CHECK (
        length(run_id) = 22
        AND run_id GLOB '{_RUN_ID_GLOB}'
        AND {_RUN_ID_CALENDAR_CHECK}
    ),
    sequence_no INTEGER NOT NULL CHECK (sequence_no >= 0),
    record_kind TEXT NOT NULL CHECK (record_kind IN ('run', 'datum', 'result')),
    store_kind TEXT NOT NULL CHECK (store_kind IN ('control', 'vector')),
    corpus_id TEXT,
    datum_kind TEXT NOT NULL CHECK (length(trim(datum_kind)) BETWEEN 1 AND 128),
    datum_key TEXT NOT NULL CHECK (length(trim(datum_key)) BETWEEN 1 AND 512),
    producer TEXT NOT NULL CHECK (length(trim(producer)) BETWEEN 1 AND 128),
    payload_format TEXT NOT NULL CHECK (payload_format IN ('json', 'blob')),
    payload_json TEXT,
    payload_blob BLOB,
    content_sha256 TEXT NOT NULL CHECK (
        length(content_sha256) = 64
        AND content_sha256 = lower(content_sha256)
        AND content_sha256 NOT GLOB '*[^0-9a-f]*'
    ),
    created_at TEXT NOT NULL CHECK (length(trim(created_at)) > 0),
    UNIQUE (run_id, sequence_no),
    CHECK (
        (store_kind = 'control' AND corpus_id IS NULL)
        OR
        (store_kind = 'vector' AND corpus_id IS NOT NULL AND length(trim(corpus_id)) > 0)
    ),
    CHECK (
        store_kind <> 'vector'
        OR (
            length(corpus_id) BETWEEN 1 AND 64
            AND substr(corpus_id, 1, 1) GLOB '[a-z]'
            AND corpus_id NOT GLOB '*[^a-z0-9_-]*'
            AND length(datum_kind) BETWEEN 1 AND 64
            AND substr(datum_kind, 1, 1) GLOB '[a-z]'
            AND datum_kind NOT GLOB '*[^a-z0-9_]*'
            AND length(datum_key) BETWEEN 1 AND 128
            AND substr(datum_key, 1, 1) GLOB '[A-Za-z0-9]'
            AND datum_key NOT GLOB '*[^A-Za-z0-9_.+_-]*'
            AND length(producer) BETWEEN 1 AND 64
            AND substr(producer, 1, 1) GLOB '[a-z]'
            AND producer NOT GLOB '*[^a-z0-9_.-]*'
        )
    ),
    CHECK (
        store_kind <> 'vector'
        OR payload_format <> 'blob'
        OR (
            (datum_kind = 'vector_f32le' AND length(payload_blob) >= 4 AND length(payload_blob) % 4 = 0)
            OR
            (datum_kind = 'vector_f64le' AND length(payload_blob) >= 8 AND length(payload_blob) % 8 = 0)
            OR
            (record_kind = 'result' AND datum_kind = 'result_sha256' AND length(payload_blob) = 32)
        )
    ),
    CHECK (
        (payload_format = 'json'
         AND payload_json IS NOT NULL
         AND payload_blob IS NULL
         AND json_valid(payload_json)
         AND length(CAST(payload_json AS BLOB)) <= 65536)
        OR
        (payload_format = 'blob'
         AND payload_json IS NULL
         AND payload_blob IS NOT NULL
         AND typeof(payload_blob) = 'blob'
         AND length(payload_blob) <= 1048576)
    ),
    CHECK (
        (record_kind = 'run' AND sequence_no = 0)
        OR
        (record_kind IN ('datum', 'result') AND sequence_no > 0)
    ),
    CHECK (id = content_sha256)
) STRICT
"""

TESTS_IMMUTABLE_DDL: tuple[str, ...] = (
    """
    CREATE TRIGGER IF NOT EXISTS tests_reject_update
    BEFORE UPDATE ON "tests"
    BEGIN
        SELECT RAISE(ABORT, 'retained tests rows are immutable');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS tests_reject_delete
    BEFORE DELETE ON "tests"
    BEGIN
        SELECT RAISE(ABORT, 'retained tests rows cannot be deleted');
    END
    """,
)

CONTROL_TEST_DATA_DDL: tuple[str, ...] = (
    TESTS_TABLE_DDL,
    *TESTS_IMMUTABLE_DDL,
)

VECTOR_TEST_DATA_DDL: tuple[str, ...] = (
    TESTS_TABLE_DDL,
    *TESTS_IMMUTABLE_DDL,
)


__all__ = (
    "CONTROL_TEST_DATA_DDL",
    "TEST_ROW_COLUMNS",
    "TESTS_IMMUTABLE_DDL",
    "TESTS_TABLE_DDL",
    "VECTOR_TEST_DATA_DDL",
)
