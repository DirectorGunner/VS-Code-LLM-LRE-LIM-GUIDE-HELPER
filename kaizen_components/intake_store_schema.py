"""Declared structured intake storage and its immutable retained hash-vector ledger."""
from __future__ import annotations

from kaizen_components.message_display import exception

import re
import sqlite3
from typing import Any

from .hashing import utc_text_hash


CONTRACTS = {"ingest": "youtube-ingest/v1", "digest": "youtube-digest/v1"}
TABLES = {
    "meta": "intake_meta", "package": "source_package", "asset": "source_asset",
    "unit": "source_unit", "lineage": "digest_lineage", "ledger": "test_intake_ledger",
}
PACKAGE_FIELDS = (
    "adapter", "source_key", "video_id", "video_url", "track", "language", "title", "channel",
    "transcript_path", "transcript_sha256", "transcript_bytes", "frame_manifest_path", "frame_manifest_sha256",
)
ASSET_FIELDS = ("kind", "path", "sha256", "byte_count")
UNIT_FIELDS = (
    "unit_key", "kind", "source_pointer", "text", "text_sha256", "start_seconds", "duration_seconds",
    "end_seconds", "asset_path", "asset_sha256", "time_basis", "unit_hash",
)
LINEAGE_FIELDS = ("from_store_id", "candidate_id", "verification_id")
LEDGER_FIELDS = ("record_kind", "vector", "input_text", "expected_sha256", "actual_sha256", "passed", "content_hash")


def statements() -> tuple[str, ...]:
    """Return only the closed schema's declarations; no caller supplies SQL or identifiers."""
    tables = TABLES
    package_columns = ",".join(f"{name} {'INTEGER' if name == 'transcript_bytes' else 'TEXT'}" for name in PACKAGE_FIELDS)
    unit_columns = ",".join(f"{name} TEXT" for name in UNIT_FIELDS)
    declarations = [
        f"CREATE TABLE {tables['meta']} (id INTEGER PRIMARY KEY CHECK(id=1), contract TEXT NOT NULL, schema_hash TEXT NOT NULL) STRICT",
        f"CREATE TABLE {tables['package']} (object_key TEXT NOT NULL, generation INTEGER NOT NULL CHECK(generation>0), "
        f"package_sha256 TEXT NOT NULL, {package_columns}, PRIMARY KEY(object_key,generation)) STRICT",
        f"CREATE TABLE {tables['asset']} (object_key TEXT NOT NULL, generation INTEGER NOT NULL, ordinal INTEGER NOT NULL, "
        "kind TEXT NOT NULL, path TEXT NOT NULL, sha256 TEXT NOT NULL, byte_count INTEGER NOT NULL CHECK(byte_count>=0), "
        "PRIMARY KEY(object_key,generation,ordinal)) STRICT",
        f"CREATE TABLE {tables['unit']} (object_key TEXT NOT NULL, generation INTEGER NOT NULL, ordinal INTEGER NOT NULL, "
        f"{unit_columns}, has_label INTEGER NOT NULL CHECK(has_label IN (0,1)), label TEXT, "
        "has_note INTEGER NOT NULL CHECK(has_note IN (0,1)), note TEXT, PRIMARY KEY(object_key,generation,ordinal), "
        "UNIQUE(object_key,generation,unit_key)) STRICT",
        f"CREATE TABLE {tables['lineage']} (object_key TEXT NOT NULL, generation INTEGER NOT NULL, "
        "from_store_id TEXT NOT NULL, candidate_id TEXT NOT NULL, verification_id TEXT NOT NULL, lineage_hash TEXT NOT NULL, "
        "PRIMARY KEY(object_key,generation)) STRICT",
        f"CREATE TABLE \"{tables['ledger']}\" (sequence INTEGER PRIMARY KEY, "
        "record_kind TEXT NOT NULL CHECK(record_kind IN ('run','datum','result')), vector TEXT NOT NULL, input_text TEXT, "
        "expected_sha256 TEXT, actual_sha256 TEXT, passed INTEGER CHECK(passed IN (0,1)), content_hash TEXT NOT NULL) STRICT",
    ]
    for name in tables.values():
        for action in ("UPDATE", "DELETE"):
            declarations.append(f"CREATE TRIGGER {name}_no_{action.lower()} BEFORE {action} ON \"{name}\" "
                                "BEGIN SELECT RAISE(ABORT, 'immutable intake record'); END")
    return tuple(declarations)


def _normalized(sql: str) -> str:
    return " ".join(sql.split()).rstrip(";")


def schema_matches(conn: Any, role: str) -> bool:
    expected = {}
    for sql in statements():
        match = re.match(r'CREATE (TABLE|TRIGGER) "?(\w+)"?', sql)
        assert match is not None
        expected[match[2]] = (match[1].lower(), _normalized(sql))
    observed = {name: (kind, _normalized(sql)) for name, kind, sql in conn.execute(
        "SELECT name,type,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")}
    if expected != observed:
        return False
    metadata = conn.execute(f"SELECT id,contract,schema_hash FROM {TABLES['meta']}").fetchall()
    return metadata == [(1, CONTRACTS[role], utc_text_hash({"ddl": statements()}))]


def initialize(conn: Any, role: str) -> None:
    for sql in statements():
        conn.execute(sql)
    conn.execute(f"INSERT INTO {TABLES['meta']} VALUES(1,?,?)", (CONTRACTS[role], utc_text_hash({"ddl": statements()})))
    append_hash_vector(conn)


def append_hash_vector(conn: Any) -> None:
    """Retain a known SHA-256 vector through fixed typed run, datum and result operations."""
    expected = "44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a"
    actual = utc_text_hash({})
    rows = (
        ("run", "canonical-empty-mapping/v1", None, None, None, None),
        ("datum", "canonical-empty-mapping/v1", "{}", expected, None, None),
        ("result", "canonical-empty-mapping/v1", None, expected, actual, int(actual == expected)),
    )
    existing = read_test_ledger(conn)
    first = existing[-1]["sequence"] + 1 if existing else 0
    for sequence, values in enumerate(rows, start=first):
        digest = utc_text_hash(dict(zip(LEDGER_FIELDS[:-1], values)))
        conn.execute(f"INSERT INTO \"{TABLES['ledger']}\" VALUES(?,?,?,?,?,?,?,?)", (sequence, *values, digest))
    if actual != expected:
        raise exception(ValueError, 'runtime.neutral.intake.hash')


def read_test_ledger(conn: Any) -> list[dict]:
    rows = [dict(zip(("sequence", *LEDGER_FIELDS), row)) for row in conn.execute(
        f"SELECT sequence,{','.join(LEDGER_FIELDS)} FROM \"{TABLES['ledger']}\" ORDER BY sequence")]
    if len(rows) % 3:
        raise sqlite3.DatabaseError("incomplete retained intake test run")
    for index, row in enumerate(rows):
        content = {key: value for key, value in row.items() if key not in ("sequence", "content_hash")}
        if (row["sequence"] != index or row["record_kind"] != ("run", "datum", "result")[index % 3]
                or utc_text_hash(content) != row["content_hash"]):
            raise sqlite3.DatabaseError("corrupt retained intake test row")
    return rows
