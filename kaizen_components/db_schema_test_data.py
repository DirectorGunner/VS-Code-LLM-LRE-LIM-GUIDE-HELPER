"""Retained test-data and ordinary-work allocation schemas.

The quoted ``tests`` table is a regular retained table shared by the control database and every
vector shard. The quoted ``temp`` table exists only in the control database; its name describes
ordinary work allocation metadata, not SQLite temporary storage.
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

TEMP_TABLE_DDL = f"""
CREATE TABLE IF NOT EXISTS "temp" (
    allocation_id TEXT PRIMARY KEY CHECK (
        length(allocation_id) = 64
        AND allocation_id = lower(allocation_id)
        AND allocation_id NOT GLOB '*[^0-9a-f]*'
    ),
    run_id TEXT NOT NULL UNIQUE CHECK (
        length(run_id) = 22
        AND run_id GLOB '{_RUN_ID_GLOB}'
        AND {_RUN_ID_CALENDAR_CHECK}
    ),
    allocation_kind TEXT NOT NULL CHECK (allocation_kind = 'ordinary_work'),
    subject TEXT NOT NULL CHECK (
        length(subject) BETWEEN 1 AND 32
        AND subject NOT GLOB '*[^a-z_]*'
        AND substr(subject, 1, 1) <> '_'
        AND substr(subject, -1, 1) <> '_'
        AND instr(subject, '__') = 0
        AND length(subject) - length(replace(subject, '_', '')) BETWEEN 0 AND 3
        AND subject NOT IN (
            'con', 'prn', 'aux', 'nul',
            'com1', 'com2', 'com3', 'com4', 'com5', 'com6', 'com7', 'com8', 'com9',
            'lpt1', 'lpt2', 'lpt3', 'lpt4', 'lpt5', 'lpt6', 'lpt7', 'lpt8', 'lpt9'
        )
    ),
    relative_path TEXT NOT NULL UNIQUE CHECK (
        relative_path = 'AI/work/' || run_id || '/' || subject
    ),
    created_at TEXT NOT NULL CHECK (length(trim(created_at)) > 0),
    ownership_state TEXT NOT NULL CHECK (length(trim(ownership_state)) BETWEEN 1 AND 64),
    cleanup_state TEXT NOT NULL CHECK (length(trim(cleanup_state)) BETWEEN 1 AND 64),
    cleanup_time TEXT,
    integrity_sha256 TEXT NOT NULL CHECK (
        length(integrity_sha256) = 64
        AND integrity_sha256 = lower(integrity_sha256)
        AND integrity_sha256 NOT GLOB '*[^0-9a-f]*'
    )
) STRICT
"""

CONTROL_TEST_DATA_DDL: tuple[str, ...] = (
    TESTS_TABLE_DDL,
    *TESTS_IMMUTABLE_DDL,
    TEMP_TABLE_DDL,
)

VECTOR_TEST_DATA_DDL: tuple[str, ...] = (
    TESTS_TABLE_DDL,
    *TESTS_IMMUTABLE_DDL,
)


__all__ = (
    "CONTROL_TEST_DATA_DDL",
    "TEMP_TABLE_DDL",
    "TEST_ROW_COLUMNS",
    "TESTS_IMMUTABLE_DDL",
    "TESTS_TABLE_DDL",
    "VECTOR_TEST_DATA_DDL",
)
