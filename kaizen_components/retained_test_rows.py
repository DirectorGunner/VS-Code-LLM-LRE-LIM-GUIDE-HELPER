"""Typed immutable access to retained control and vector test rows."""

from __future__ import annotations

from kaizen_components.json_text import json_text
from kaizen_components import message_display as display

import base64
import hashlib
import json
import math
import re
import struct
from typing import Any, Iterable, Mapping

from .db_schema_test_data import TEST_ROW_COLUMNS
from .test_data_contract import TestDataError, bounded_text, normalize_created_at, validate_run_id


_ABSOLUTE_PATH_RE = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\|//|/|file:)", re.IGNORECASE)
_VECTOR_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_VECTOR_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.+-]{0,127}$")
_VECTOR_CORPUS_RE = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
_VECTOR_PRODUCER_RE = re.compile(r"^[a-z][a-z0-9_.-]{0,63}$")
_VECTOR_BLOB_STRIDES = {"vector_f32le": ("<f", 4), "vector_f64le": ("<d", 8)}
_VECTOR_FORBIDDEN_KEYS = frozenset(
    {
        "absolute_path",
        "body",
        "content",
        "file_path",
        "machine_path",
        "path",
        "source",
        "source_path",
        "source_text",
        "text",
    }
)
_TEST_COLUMNS_SQL = ",".join(f'"{name}"' for name in TEST_ROW_COLUMNS)
_TEST_PLACEHOLDERS = ",".join("?" for _ in TEST_ROW_COLUMNS)
_INSERT_TEST_SQL = f'INSERT INTO "tests" ({_TEST_COLUMNS_SQL}) VALUES ({_TEST_PLACEHOLDERS})'
_SELECT_TEST_SQL = f'SELECT {_TEST_COLUMNS_SQL} FROM "tests" ORDER BY run_id, sequence_no'
_SELECT_RUN_SQL = (
    f'SELECT {_TEST_COLUMNS_SQL} FROM "tests" '
    "WHERE run_id = ? ORDER BY sequence_no"
)


def _canonical_json(value: Any) -> str:
    try:
        encoded = json_text(value, allow_nan=False, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError) as error:
        raise TestDataError("payload_json must be canonicalizable JSON") from error
    if len(encoded.encode("utf-8")) > 64 * 1024:
        raise TestDataError("payload_json exceeds 64 KiB")
    return encoded


def _payload(
    *, payload_json: Any | None, payload_blob: bytes | bytearray | memoryview | None
) -> tuple[str, str | None, bytes | None]:
    if (payload_json is None) == (payload_blob is None):
        raise TestDataError("exactly one of payload_json or payload_blob is required")
    if payload_blob is not None:
        if not isinstance(payload_blob, (bytes, bytearray, memoryview)):
            raise TestDataError("payload_blob must be bytes-like")
        blob = bytes(payload_blob)
        if len(blob) > 1024 * 1024:
            raise TestDataError("payload_blob exceeds 1 MiB")
        return "blob", None, blob
    return "json", _canonical_json(payload_json), None


def _validate_vector_json(value: Any, *, depth: int = 0) -> None:
    """Admit bounded structured facts, never free-form/source/path strings."""

    if depth > 8:
        raise TestDataError("vector payload nesting exceeds eight levels")
    if isinstance(value, Mapping):
        for key, child in value.items():
            if not isinstance(key, str) or _VECTOR_KEY_RE.fullmatch(key) is None:
                raise TestDataError("vector payload keys must be lowercase ASCII identifiers")
            normalized = key.strip().lower()
            if normalized in _VECTOR_FORBIDDEN_KEYS or normalized.endswith("_path"):
                raise TestDataError(f"vector payload field {key!r} may expose source text or a path")
            _validate_vector_json(child, depth=depth + 1)
        return
    if isinstance(value, list):
        for child in value:
            _validate_vector_json(child, depth=depth + 1)
        return
    if isinstance(value, str):
        if _ABSOLUTE_PATH_RE.match(value) or "/" in value or "\\" in value:
            raise TestDataError("vector payloads must not contain machine or relative paths")
        if _VECTOR_TOKEN_RE.fullmatch(value) is None:
            raise TestDataError("vector string values must be bounded ASCII tokens, not free-form text")
        return
    if value is None or isinstance(value, (bool, int, float)):
        return
    raise TestDataError("vector payload values must be JSON scalars, arrays, or objects")


def _looks_like_text(blob: bytes) -> bool:
    try:
        decoded = blob.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return bool(decoded) and all(character.isprintable() or character in "\r\n\t" for character in decoded)


def _validate_vector_blob(record_kind: str, datum_kind: str, blob: bytes) -> None:
    """Admit only closed binary encodings and fail closed on printable source/path bytes."""

    if _looks_like_text(blob):
        raise TestDataError("vector payload_blob must be binary data, not UTF-8 text or a path")
    if datum_kind == "result_sha256":
        if record_kind != "result" or len(blob) != 32:
            raise TestDataError("result_sha256 blobs require one 32-byte result row")
        return
    encoding = _VECTOR_BLOB_STRIDES.get(datum_kind)
    if encoding is None:
        raise TestDataError("vector blobs require datum_kind vector_f32le, vector_f64le, or result_sha256")
    format_code, stride = encoding
    if not blob or len(blob) % stride:
        raise TestDataError(f"{datum_kind} payload size must be a positive multiple of {stride}")
    if any(not math.isfinite(value[0]) for value in struct.iter_unpack(format_code, blob)):
        raise TestDataError(f"{datum_kind} payload values must all be finite")


def _validate_vector_content(
    *,
    corpus_id: str,
    record_kind: str,
    datum_kind: str,
    datum_key: str,
    producer: str,
    payload_json: Any | None,
    payload_blob: bytes | None,
) -> None:
    if _VECTOR_CORPUS_RE.fullmatch(corpus_id) is None:
        raise TestDataError("vector corpus_id must be a bounded lowercase path-free ASCII identifier")
    if _VECTOR_KEY_RE.fullmatch(datum_kind) is None:
        raise TestDataError("vector datum_kind must be a bounded lowercase path-free ASCII identifier")
    if _VECTOR_TOKEN_RE.fullmatch(datum_key) is None:
        raise TestDataError("vector datum_key must be a bounded path-free ASCII token")
    if _VECTOR_PRODUCER_RE.fullmatch(producer) is None:
        raise TestDataError("vector producer must be a bounded lowercase path-free ASCII identifier")
    if payload_blob is not None:
        _validate_vector_blob(record_kind, datum_kind, payload_blob)
        return
    if payload_json is None:
        return
    if isinstance(payload_json, str):
        raise TestDataError("vector JSON payloads must be structured, not source text")
    _validate_vector_json(payload_json)


def _canonical_row_content(
    *,
    run_id: str,
    sequence_no: int,
    record_kind: str,
    store_kind: str,
    corpus_id: str | None,
    datum_kind: str,
    datum_key: str,
    producer: str,
    payload_format: str,
    payload_json: str | None,
    payload_blob: bytes | None,
    created_at_value: str,
) -> bytes:
    content = {
        "corpus_id": corpus_id,
        "created_at": created_at_value,
        "datum_key": datum_key,
        "datum_kind": datum_kind,
        "payload_blob_b64": None
        if payload_blob is None
        else base64.b64encode(payload_blob).decode("ascii"),
        "payload_format": payload_format,
        "payload_json": payload_json,
        "producer": producer,
        "record_kind": record_kind,
        "run_id": run_id,
        "sequence_no": sequence_no,
        "store_kind": store_kind,
    }
    return json_text(content, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _build_test_row(
    *,
    run_id: str,
    sequence_no: object,
    record_kind: str,
    store_kind: str,
    corpus_id: str | None,
    datum_kind: str,
    datum_key: str,
    producer: str,
    payload_json: Any | None,
    payload_blob: bytes | bytearray | memoryview | None,
    created_at: str | None,
) -> tuple[Any, ...]:
    validate_run_id(run_id)
    if isinstance(sequence_no, bool) or not isinstance(sequence_no, int):
        raise TestDataError("sequence_no must be an integer")
    if record_kind not in {"run", "datum", "result"}:
        raise TestDataError("record_kind must be run, datum, or result")
    if (record_kind == "run") != (sequence_no == 0):
        raise TestDataError("run rows use sequence 0; datum and result rows use positive sequences")
    if sequence_no < 0:
        raise TestDataError("sequence_no must not be negative")
    if store_kind not in {"control", "vector"}:
        raise TestDataError("store_kind must be control or vector")
    if store_kind == "control" and corpus_id is not None:
        raise TestDataError("control test rows must not name a corpus")
    if store_kind == "vector":
        corpus_id = bounded_text("corpus_id", str(corpus_id or ""), 64)
    datum_kind = bounded_text("datum_kind", datum_kind, 128)
    datum_key = bounded_text("datum_key", datum_key, 512)
    producer = bounded_text("producer", producer, 128)
    payload_format, encoded_json, encoded_blob = _payload(
        payload_json=payload_json,
        payload_blob=payload_blob,
    )
    if store_kind == "vector":
        assert corpus_id is not None  # a vector row's corpus was bounded to text above
        _validate_vector_content(
            corpus_id=corpus_id,
            record_kind=record_kind,
            datum_kind=datum_kind,
            datum_key=datum_key,
            producer=producer,
            payload_json=payload_json,
            payload_blob=encoded_blob,
        )
    stamped = normalize_created_at(created_at)
    canonical = _canonical_row_content(
        run_id=run_id,
        sequence_no=sequence_no,
        record_kind=record_kind,
        store_kind=store_kind,
        corpus_id=corpus_id,
        datum_kind=datum_kind,
        datum_key=datum_key,
        producer=producer,
        payload_format=payload_format,
        payload_json=encoded_json,
        payload_blob=encoded_blob,
        created_at_value=stamped,
    )
    digest = hashlib.sha256(canonical).hexdigest()
    return (
        digest,
        run_id,
        sequence_no,
        record_kind,
        store_kind,
        corpus_id,
        datum_kind,
        datum_key,
        producer,
        payload_format,
        encoded_json,
        encoded_blob,
        digest,
        stamped,
    )


def _ensure_run(
    conn: Any,
    *,
    run_id: str,
    store_kind: str,
    corpus_id: str | None,
    producer: str,
    created_at: str | None,
) -> tuple[Any, ...]:
    existing = conn.execute(
        f'SELECT {_TEST_COLUMNS_SQL} FROM "tests" WHERE run_id = ? AND sequence_no = 0',
        (run_id,),
    ).fetchone()
    if existing is not None:
        row = tuple(existing)
        if row[3] != "run" or row[4] != store_kind or row[5] != corpus_id:
            raise TestDataError("the existing run row belongs to a different store")
        return row
    row = _build_test_row(
        run_id=run_id,
        sequence_no=0,
        record_kind="run",
        store_kind=store_kind,
        corpus_id=corpus_id,
        datum_kind="run",
        datum_key=run_id,
        producer=producer,
        payload_json={"run_id": run_id},
        payload_blob=None,
        created_at=created_at,
    )
    conn.execute(_INSERT_TEST_SQL, row)
    return row


def _append(
    conn: Any,
    *,
    store_kind: str,
    corpus_id: str | None,
    run_id: str,
    sequence_no: object,
    record_kind: str,
    datum_kind: str,
    datum_key: str,
    producer: str,
    payload_json: Any | None,
    payload_blob: bytes | bytearray | memoryview | None,
    created_at: str | None,
) -> dict[str, Any]:
    if record_kind not in {"datum", "result"}:
        raise TestDataError("append APIs accept datum or result; the per-store run row is automatic")
    _ensure_run(
        conn,
        run_id=run_id,
        store_kind=store_kind,
        corpus_id=corpus_id,
        producer=producer,
        created_at=created_at,
    )
    row = _build_test_row(
        run_id=run_id,
        sequence_no=sequence_no,
        record_kind=record_kind,
        store_kind=store_kind,
        corpus_id=corpus_id,
        datum_kind=datum_kind,
        datum_key=datum_key,
        producer=producer,
        payload_json=payload_json,
        payload_blob=payload_blob,
        created_at=created_at,
    )
    conn.execute(_INSERT_TEST_SQL, row)
    return dict(zip(TEST_ROW_COLUMNS, row))


def append_control_test_row(
    conn: Any,
    *,
    run_id: str,
    sequence_no: int,
    record_kind: str,
    datum_kind: str,
    datum_key: str,
    producer: str,
    payload_json: Any | None = None,
    payload_blob: bytes | bytearray | memoryview | None = None,
    created_at: str | None = None,
) -> dict[str, Any]:
    """Append one immutable control test datum/result and ensure its per-store run row."""

    return _append(
        conn,
        store_kind="control",
        corpus_id=None,
        run_id=run_id,
        sequence_no=sequence_no,
        record_kind=record_kind,
        datum_kind=datum_kind,
        datum_key=datum_key,
        producer=producer,
        payload_json=payload_json,
        payload_blob=payload_blob,
        created_at=created_at,
    )


def append_vector_test_row(
    conn: Any,
    *,
    corpus_id: str,
    run_id: str,
    sequence_no: object,
    record_kind: str,
    datum_kind: str,
    datum_key: str,
    producer: str,
    payload_json: Any | None = None,
    payload_blob: bytes | bytearray | memoryview | None = None,
    created_at: str | None = None,
) -> dict[str, Any]:
    """Append one immutable vector test datum/result and ensure its per-store run row."""

    return _append(
        conn,
        store_kind="vector",
        corpus_id=corpus_id,
        run_id=run_id,
        sequence_no=sequence_no,
        record_kind=record_kind,
        datum_kind=datum_kind,
        datum_key=datum_key,
        producer=producer,
        payload_json=payload_json,
        payload_blob=payload_blob,
        created_at=created_at,
    )


def read_test_run(conn: Any, *, run_id: str) -> list[dict[str, Any]]:
    """Read one retained run through the fixed typed projection."""

    validate_run_id(run_id)
    return [
        dict(zip(TEST_ROW_COLUMNS, tuple(row)))
        for row in conn.execute(_SELECT_RUN_SQL, (run_id,)).fetchall()
    ]


def snapshot_test_rows(conn: Any) -> tuple[tuple[Any, ...], ...]:
    """Return exact retained rows for internal verified vector replacement."""

    return tuple(tuple(row) for row in conn.execute(_SELECT_TEST_SQL).fetchall())


def test_rows_fingerprint(rows: Iterable[tuple[Any, ...]]) -> dict[str, Any]:
    """Return count, row content hashes, and an aggregate digest for exact-row comparison."""

    materialized = tuple(tuple(row) for row in rows)
    row_hashes = tuple(str(row[12]) for row in materialized)
    encoded = [
        [
            base64.b64encode(bytes(value)).decode("ascii")
            if isinstance(value, (bytes, bytearray, memoryview))
            else value
            for value in row
        ]
        for row in materialized
    ]
    aggregate = hashlib.sha256(
        json.dumps(encoded, sort_keys=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return {"count": len(materialized), "content_sha256": row_hashes, "rows_sha256": aggregate}


def preserve_test_rows(source_conn: Any, replacement_conn: Any) -> dict[str, Any]:
    """Copy retained rows into an empty replacement and prove exact count, hashes, and values."""

    source = snapshot_test_rows(source_conn)
    replacement = snapshot_test_rows(replacement_conn)
    if replacement and replacement != source:
        raise display.exception(TestDataError, 'core.savmi.retained_errors.conflict')
    if not replacement:
        replacement_conn.execute("BEGIN IMMEDIATE")
        try:
            for row in source:
                replacement_conn.execute(_INSERT_TEST_SQL, row)
            replacement_conn.execute("COMMIT")
        except BaseException:
            replacement_conn.execute("ROLLBACK")
            raise
    copied = snapshot_test_rows(replacement_conn)
    if copied != source or test_rows_fingerprint(copied) != test_rows_fingerprint(source):
        raise display.exception(TestDataError, 'core.savmi.retained_errors.mismatch')
    return test_rows_fingerprint(copied)
