"""Retained tests/temp table constraints, typed access, and vector replacement preservation."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import struct
import unittest
from pathlib import Path
from unittest import mock

from kaizen_components.db_schema_additive import LEGACY_TEST_GUARD_SQL
from kaizen_components.db_schema_test_data import CONTROL_TEST_DATA_DDL, VECTOR_TEST_DATA_DDL
from kaizen_components.test_data_store import (
    TestDataError,
    append_control_test_row,
    append_vector_test_row,
    preserve_test_rows,
    read_test_run,
    snapshot_test_rows,
    test_rows_fingerprint,
)
from kaizen_components import vector_store
from kaizen_components.vector_funnel import _configure_connection_temp
from kaizen_components.workspace_allocation import (
    allocate_test_component,
    cleanup_test_component,
    cleanup_test_context,
    resolve_test_context,
)
from tests.retained_test_data_cases.allocation import RetainedAllocationPart


RUN_ID = "20260801T123456123456Z"
STAMP = "2026-08-01T12:34:56.123456Z"
REPO_ROOT = Path(__file__).resolve().parents[1]


def _database(statements: tuple[str, ...]) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:", isolation_level=None)
    for statement in statements:
        conn.execute(statement)
    return conn


class RetainedTestDataTests(RetainedAllocationPart, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.context = resolve_test_context(REPO_ROOT)
        cls.sandbox = allocate_test_component(cls.context, "fixtures", "retained-data-")

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            cleanup_test_component(cls.context, cls.sandbox)
        finally:
            if cls.context.outer:
                cleanup_test_context(cls.context)

    def test_control_append_is_canonical_immutable_and_has_run_row(self) -> None:
        conn = _database(CONTROL_TEST_DATA_DDL)
        try:
            stored = append_control_test_row(
                conn,
                run_id=RUN_ID,
                sequence_no=1,
                record_kind="datum",
                datum_kind="protocol",
                datum_key="request",
                producer="unit_test",
                payload_json={"z": 1, "a": [2, 3]},
                created_at=STAMP,
            )
            rows = read_test_run(conn, run_id=RUN_ID)
            self.assertEqual([row["record_kind"] for row in rows], ["run", "datum"])
            self.assertEqual(stored["payload_json"], '{"a":[2,3],"z":1}')
            self.assertEqual(stored["id"], stored["content_sha256"])
            self.assertEqual(len(stored["content_sha256"]), 64)
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute('UPDATE "tests" SET producer = ? WHERE id = ?', ("changed", stored["id"]))
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute('DELETE FROM "tests" WHERE id = ?', (stored["id"],))
        finally:
            conn.close()

    def test_exact_payload_and_sequence_constraints(self) -> None:
        conn = _database(CONTROL_TEST_DATA_DDL)
        try:
            with self.assertRaises(TestDataError):
                append_control_test_row(
                    conn,
                    run_id=RUN_ID,
                    sequence_no=0,
                    record_kind="datum",
                    datum_kind="protocol",
                    datum_key="zero",
                    producer="unit_test",
                    payload_json={},
                    created_at=STAMP,
                )
            with self.assertRaises(TestDataError):
                append_control_test_row(
                    conn,
                    run_id=RUN_ID,
                    sequence_no=1,
                    record_kind="datum",
                    datum_kind="protocol",
                    datum_key="both",
                    producer="unit_test",
                    payload_json={},
                    payload_blob=b"x",
                    created_at=STAMP,
                )
            with self.assertRaises(TestDataError):
                append_control_test_row(
                    conn,
                    run_id=RUN_ID,
                    sequence_no=1,
                    record_kind="result",
                    datum_kind="oversize",
                    datum_key="json",
                    producer="unit_test",
                    payload_json={"value": "x" * (64 * 1024)},
                    created_at=STAMP,
                )
            with self.assertRaises(TestDataError):
                append_control_test_row(
                    conn,
                    run_id=RUN_ID,
                    sequence_no=1,
                    record_kind="result",
                    datum_kind="oversize",
                    datum_key="blob",
                    producer="unit_test",
                    payload_blob=b"x" * (1024 * 1024 + 1),
                    created_at=STAMP,
                )
        finally:
            conn.close()

    def test_schema_rejects_impossible_run_id_calendar_values(self) -> None:
        invalid = (
            "00000101T000000000000Z",
            "20230229T000000000000Z",
            "20240230T000000000000Z",
            "20241301T000000000000Z",
            "20240101T240000000000Z",
            "20240101T006000000000Z",
            "20240101T000060000000Z",
        )
        test_conn = _database(CONTROL_TEST_DATA_DDL)
        temp_conn = _database(CONTROL_TEST_DATA_DDL)
        try:
            for run_id in invalid:
                with self.subTest(table="tests", run_id=run_id), self.assertRaises(sqlite3.IntegrityError):
                    test_conn.execute(
                        'INSERT INTO "tests" ('
                        'id,run_id,sequence_no,record_kind,store_kind,corpus_id,datum_kind,datum_key,'
                        'producer,payload_format,payload_json,payload_blob,content_sha256,created_at'
                        ') VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                        (
                            "a" * 64,
                            run_id,
                            0,
                            "run",
                            "control",
                            None,
                            "run",
                            run_id,
                            "unit_test",
                            "json",
                            "{}",
                            None,
                            "a" * 64,
                            STAMP,
                        ),
                    )
                with self.subTest(table="temp", run_id=run_id), self.assertRaises(sqlite3.IntegrityError):
                    temp_conn.execute(
                        'INSERT INTO "temp" VALUES (?,?,?,?,?,?,?,?,?,?)',
                        (
                            "b" * 64,
                            run_id,
                            "ordinary_work",
                            "schema_review",
                            f"AI/work/{run_id}/schema_review",
                            STAMP,
                            "owned",
                            "active",
                            None,
                            "b" * 64,
                        ),
                    )
        finally:
            test_conn.close()
            temp_conn.close()

    def test_vector_rows_require_corpus_and_reject_source_or_machine_paths(self) -> None:
        conn = _database(VECTOR_TEST_DATA_DDL)
        try:
            stored = append_vector_test_row(
                conn,
                corpus_id="code-vectors",
                run_id=RUN_ID,
                sequence_no=1,
                record_kind="result",
                datum_kind="vector",
                datum_key="self_smoke",
                producer="unit_test",
                payload_json={
                    "storage": "float64",
                    "code": "DENIED_VECTOR_SCOPE_UNKNOWN",
                    "metrics": {"distance": 0.0, "exact": True},
                },
                created_at=STAMP,
            )
            self.assertEqual(stored["store_kind"], "vector")
            self.assertEqual(stored["corpus_id"], "code-vectors")
            for payload in (
                {"source_text": "print('secret')"},
                {"artifact": "D:\\private\\source.py"},
                {"nested": {"file_path": "relative.py"}},
                {"nested": {"value": "print('secret')"}},
                {"nested": [{"value": "line one\nline two"}]},
                {"nested": {"value": "../source.py"}},
                {"nested": {"value": "café"}},
            ):
                with self.assertRaises(TestDataError):
                    append_vector_test_row(
                        conn,
                        corpus_id="code-vectors",
                        run_id=RUN_ID,
                        sequence_no=2,
                        record_kind="datum",
                        datum_kind="vector",
                        datum_key="bad",
                        producer="unit_test",
                        payload_json=payload,
                        created_at=STAMP,
                    )
            invalid_metadata = (
                {"corpus_id": "code/vectors"},
                {"corpus_id": "CodeVectors"},
                {"corpus_id": "cafÃ©"},
                {"datum_kind": "vector/path"},
                {"datum_key": "prefixD:\\private\\source.py"},
                {"datum_key": "../source.py"},
                {"datum_key": "cafÃ©"},
                {"producer": "unit test"},
                {"producer": "../pytest"},
            )
            base = {
                "corpus_id": "code-vectors",
                "datum_kind": "vector",
                "datum_key": "metadata",
                "producer": "unit_test",
            }
            for override in invalid_metadata:
                with self.subTest(metadata=override), self.assertRaises(TestDataError):
                    append_vector_test_row(
                        conn,
                        **{**base, **override},
                        run_id=RUN_ID,
                        sequence_no=2,
                        record_kind="datum",
                        payload_json={"value": 1},
                        created_at=STAMP,
                    )
        finally:
            conn.close()

    def test_vector_blobs_use_closed_binary_encodings(self) -> None:
        conn = _database(VECTOR_TEST_DATA_DDL)
        try:
            stored = append_vector_test_row(
                conn,
                corpus_id="code-vectors",
                run_id=RUN_ID,
                sequence_no=1,
                record_kind="datum",
                datum_kind="vector_f32le",
                datum_key="embedding",
                producer="unit_test",
                payload_blob=struct.pack("<2f", 0.25, -1.5),
                created_at=STAMP,
            )
            self.assertEqual(stored["payload_format"], "blob")
            invalid = (
                ("serialization", "datum", b"different"),
                ("vector_f32le", "datum", b"test"),
                ("vector_f32le", "datum", b"C:\\private\\source.py"),
                ("vector_f32le", "datum", b"\x00\x01\x02"),
                ("vector_f32le", "datum", struct.pack("<f", float("nan"))),
                ("result_sha256", "datum", bytes(range(32))),
                ("result_sha256", "result", b"a" * 32),
            )
            for datum_kind, record_kind, blob in invalid:
                with self.subTest(datum_kind=datum_kind, record_kind=record_kind), self.assertRaises(TestDataError):
                    append_vector_test_row(
                        conn,
                        corpus_id="code-vectors",
                        run_id=RUN_ID,
                        sequence_no=2,
                        record_kind=record_kind,
                        datum_kind=datum_kind,
                        datum_key="bad_blob",
                        producer="unit_test",
                        payload_blob=blob,
                        created_at=STAMP,
                    )
        finally:
            conn.close()

    def test_vector_replacement_preserves_exact_rows_count_and_hashes(self) -> None:
        source = _database(VECTOR_TEST_DATA_DDL)
        replacement = _database(VECTOR_TEST_DATA_DDL)
        try:
            append_vector_test_row(
                source,
                corpus_id="evidence",
                run_id=RUN_ID,
                sequence_no=1,
                record_kind="datum",
                datum_kind="vector_f32le",
                datum_key="blob",
                producer="unit_test",
                payload_blob=struct.pack("<f", 1.0),
                created_at=STAMP,
            )
            expected = snapshot_test_rows(source)
            proof = preserve_test_rows(source, replacement)
            self.assertEqual(snapshot_test_rows(replacement), expected)
            self.assertEqual(proof, test_rows_fingerprint(expected))
            self.assertEqual(proof["count"], 2)

            other = _database(VECTOR_TEST_DATA_DDL)
            try:
                append_vector_test_row(
                    other,
                    corpus_id="evidence",
                    run_id=RUN_ID,
                    sequence_no=1,
                    record_kind="datum",
                    datum_kind="vector_f32le",
                    datum_key="different",
                    producer="unit_test",
                    payload_blob=struct.pack("<f", 2.0),
                    created_at=STAMP,
                )
                with self.assertRaises(TestDataError):
                    preserve_test_rows(source, other)
            finally:
                other.close()
        finally:
            source.close()
            replacement.close()

    def test_legacy_root_guard_retains_old_rows_and_denies_new_marked_rows(self) -> None:
        conn = sqlite3.connect(":memory:")
        try:
            conn.execute("CREATE TABLE gotcha (id TEXT PRIMARY KEY, is_test INTEGER NOT NULL DEFAULT 0)")
            conn.execute("INSERT INTO gotcha (id, is_test) VALUES ('legacy', 1)")
            conn.execute(LEGACY_TEST_GUARD_SQL[0])
            conn.execute(LEGACY_TEST_GUARD_SQL[1])
            self.assertEqual(conn.execute("SELECT is_test FROM gotcha WHERE id='legacy'").fetchone()[0], 1)
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO gotcha (id, is_test) VALUES ('new-test', 1)")
            conn.execute("INSERT INTO gotcha (id, is_test) VALUES ('normal', 0)")
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE gotcha SET is_test=1 WHERE id='normal'")
        finally:
            conn.close()

    def test_hashes_are_application_generated_from_canonical_content(self) -> None:
        conn = _database(CONTROL_TEST_DATA_DDL)
        try:
            row = append_control_test_row(
                conn,
                run_id=RUN_ID,
                sequence_no=1,
                record_kind="result",
                datum_kind="hash",
                datum_key="canonical",
                producer="unit_test",
                payload_json={"b": 2, "a": 1},
                created_at=STAMP,
            )
            self.assertEqual(row["content_sha256"], row["id"])
            self.assertNotEqual(
                row["content_sha256"],
                hashlib.sha256(json.dumps({"b": 2, "a": 1}).encode("utf-8")).hexdigest(),
            )
        finally:
            conn.close()

    def test_stopped_funnel_reads_never_spawn_and_return_not_evaluated(self) -> None:
        with (
            mock.patch.object(vector_store, "_send", side_effect=ConnectionError("stopped")),
            mock.patch.object(vector_store, "_spawn_funnel") as spawn,
        ):
            for operation in sorted(vector_store.READ_ONLY_OPS):
                response = vector_store.request("code-vectors", operation, {})
                self.assertEqual(response["status"], "NOT_EVALUATED", operation)
                self.assertFalse(response["available"], operation)
                self.assertFalse(response["evaluated"], operation)
        spawn.assert_not_called()

    def test_vector_connections_use_memory_temp_storage(self) -> None:
        conn = sqlite3.connect(":memory:")
        try:
            _configure_connection_temp(conn)
            self.assertEqual(conn.execute("PRAGMA temp_store").fetchone()[0], 2)
        finally:
            conn.close()

if __name__ == "__main__":
    unittest.main()
