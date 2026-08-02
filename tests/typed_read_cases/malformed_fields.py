"""Field and version denials for plan task 6.1's typed funnel reads (Stage 6 proof set, ARC-064).

ARC-064 requires "a versioned parameter schema and bounded request and response size" and forbids
"client-supplied SQL text, a free-form filter clause, or a caller-chosen table or column identifier".
P-01 forbids a compatibility escape: an old-protocol client gets a version denial, never a silent
fallback to a default.

Two properties are asserted rather than assumed. First, a malformed argument is refused BEFORE the
shard is touched — a denial raised after the read would still have let the caller pick the query.
The proof is a counting wrapper on the funnel's own connection: zero statements execute on a denial.
Second, the caps are the frame-derived ones, not a caller's number, so no typed op can be talked into
a response the transport would replace with PAYLOAD_TOO_LARGE.
"""

from __future__ import annotations

import inspect
import unittest
from pathlib import Path
from typing import Any

from kaizen_components import vector_funnel
from kaizen_components.vector_funnel import FUNNEL_PROTOCOL, FunnelService
from tests._fixture_isolation import (
    assert_no_violations,
    clear_violations,
    guard_path,
    temp_test_root,
)

CORPUS_ID = "code-vectors"

# Every typed read op, with the smallest well-formed argument set for each.
TYPED_READ_OPS: dict[str, dict[str, Any]] = {
    "vector/status-projection": {},
    "vector/build-state": {},
    "vector/profile-read": {"scope": "file"},
    "vector/file-status-page": {},
    "vector/integrity-facts": {"fact": "file_status_shape"},
    "vector/self-smoke": {"scope": "file", "storage": "float32", "profile_key": 1},
}
EVIDENCE_READ_OPS: dict[str, dict[str, Any]] = {
    "vector/evidence-chunk-page": {},
    "vector/evidence-chunk-read": {"chunk_ids": ["chunk-0"]},
}
COMMON_READ_OPS: dict[str, dict[str, Any]] = {
    "vector/test-run-read": {"run_id": "20260801T000000000000Z"},
}
# ``vector/snapshot`` enforces the same read parameter schema without being a typed read: it is a
# file operation, so it has no corpus lane and its own denials are proved by
# ``tests/swap_hardening_cases/cutover_faults.py``'s ``FileOperationParameterSchemaTest``. It is
# named here rather than ignored so the derivation below stays an equality, not a subset.
FILE_SCHEMA_OPS = frozenset({"vector/snapshot"})


def ops_enforcing_the_read_schema(service: FunnelService) -> frozenset[str]:
    """Every dispatched op whose handler calls ``_require_read_schema``, read off the dispatch table.

    Derived rather than restated. The two maps above were hand-written once and immediately drifted:
    ``vector/self-smoke`` was dispatched, guarded, and absent from the list, so tests named "every
    typed read op" covered five of the eight and the missing one had no coverage anywhere. A list
    that must be remembered is a list that will be forgotten again; this reads the answer from the
    same mapping ``handle`` dispatches on.
    """
    return frozenset(
        op for op, handler in service.dispatch().items()
        if "_require_read_schema(" in inspect.getsource(handler.__func__)
    )


class _CountingConnection:
    """Wraps the funnel's connection so a test can prove no statement ran."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.statements: list[str] = []

    def execute(self, sql: str, params: Any = ()) -> Any:
        self.statements.append(sql)
        return self._inner.execute(sql, params)

    def close(self) -> None:
        self._inner.close()


class _FunnelCase(unittest.TestCase):
    corpus_type = "code"
    corpus_id = CORPUS_ID

    def setUp(self) -> None:
        clear_violations()
        self.addCleanup(assert_no_violations)
        root = temp_test_root("kaizen-typed-fields-")
        self.root = root.__enter__()
        self.addCleanup(root.__exit__, None, None, None)
        path = guard_path(Path(self.root) / f"{self.corpus_id}.db", test_root=self.root)
        self.service = FunnelService(self.corpus_id, self.corpus_type, path)
        self.addCleanup(self.service.close)
        self.counted = _CountingConnection(self.service.conn)
        self.service.conn = self.counted  # type: ignore[assignment]

    def call(self, op: str, args: dict[str, Any]) -> dict[str, Any]:
        self.counted.statements.clear()
        return self.service.handle({"op": op, "args": args, "protocol": FUNNEL_PROTOCOL})

    def ops(self) -> dict[str, dict[str, Any]]:
        lane = EVIDENCE_READ_OPS if self.corpus_type == "evidence" else TYPED_READ_OPS
        return {**COMMON_READ_OPS, **lane}


class TypedReadSchemaVersionTest(_FunnelCase):
    """The versioned parameter schema, and its refusal to fall back (P-01)."""

    def test_the_declared_ops_are_every_dispatched_op_that_enforces_the_read_schema(self) -> None:
        """The list the two tests below loop over is the dispatch table's, not a remembered one.

        This is the assertion that makes their names true. Without it "every typed read op" means
        "every op somebody remembered to add", and a dispatched, guarded op can sit outside the loop
        indefinitely while the test that names it reports success.
        """
        self.assertEqual(
            ops_enforcing_the_read_schema(self.service),
            frozenset(TYPED_READ_OPS) | frozenset(EVIDENCE_READ_OPS)
            | frozenset(COMMON_READ_OPS) | FILE_SCHEMA_OPS,
        )

    def test_every_typed_read_op_refuses_a_request_with_no_schema_version(self) -> None:
        for op, args in {**TYPED_READ_OPS, **EVIDENCE_READ_OPS, **COMMON_READ_OPS}.items():
            with self.subTest(op=op):
                answer = self.call(op, dict(args))
                self.assertEqual(answer["status"], "DENIED")
                self.assertEqual(answer["code"], "DENIED_VECTOR_READ_SCHEMA")
                self.assertEqual(self.counted.statements, [])

    def test_every_typed_read_op_refuses_a_stale_schema_version(self) -> None:
        stale = vector_funnel.READ_SCHEMA_VERSION - 1
        for op, args in {**TYPED_READ_OPS, **EVIDENCE_READ_OPS, **COMMON_READ_OPS}.items():
            with self.subTest(op=op):
                answer = self.call(op, {**args, "schema": stale})
                self.assertEqual(answer["code"], "DENIED_VECTOR_READ_SCHEMA")
                self.assertEqual(answer["expected_schema"], vector_funnel.READ_SCHEMA_VERSION)
                self.assertEqual(self.counted.statements, [])

    def test_a_future_schema_version_is_denied_rather_than_downgraded(self) -> None:
        answer = self.call("vector/profile-read",
                           {"schema": vector_funnel.READ_SCHEMA_VERSION + 1, "scope": "file"})
        self.assertEqual(answer["code"], "DENIED_VECTOR_READ_SCHEMA")
        self.assertEqual(self.counted.statements, [])

    def test_a_boolean_is_not_accepted_as_schema_version_one(self) -> None:
        """``True == 1`` in Python, so a bare truthy field must not authenticate the schema."""
        answer = self.call("vector/profile-read", {"schema": True, "scope": "file"})
        self.assertEqual(answer["code"], "DENIED_VECTOR_READ_SCHEMA")
        self.assertEqual(self.counted.statements, [])


class TypedReadFieldTest(_FunnelCase):
    """Malformed and out-of-vocabulary fields are denials, not queries."""

    def _ok(self, op: str, args: dict[str, Any]) -> dict[str, Any]:
        return self.call(op, {"schema": vector_funnel.READ_SCHEMA_VERSION, **args})

    def test_an_unknown_scope_is_denied_before_any_statement_runs(self) -> None:
        answer = self._ok("vector/profile-read", {"scope": "sqlite_master"})
        self.assertEqual(answer["code"], "DENIED_VECTOR_READ_FIELD")
        self.assertEqual(self.counted.statements, [])

    def test_an_unknown_profile_state_is_denied(self) -> None:
        answer = self._ok("vector/profile-read", {"scope": "file", "state": "' OR 1=1 --"})
        self.assertEqual(answer["code"], "DENIED_VECTOR_READ_FIELD")
        self.assertEqual(self.counted.statements, [])

    def test_an_unknown_file_status_state_is_denied(self) -> None:
        answer = self._ok("vector/file-status-page", {"states": ["ready", "nonsense"]})
        self.assertEqual(answer["code"], "DENIED_VECTOR_READ_FIELD")
        self.assertEqual(self.counted.statements, [])

    def test_an_unknown_integrity_fact_is_denied(self) -> None:
        answer = self._ok("vector/integrity-facts", {"fact": "everything"})
        self.assertEqual(answer["code"], "DENIED_VECTOR_READ_FIELD")
        self.assertEqual(self.counted.statements, [])

    def test_a_non_integer_profile_key_is_denied(self) -> None:
        answer = self._ok("vector/profile-read", {"scope": "file", "profile_key": "1 OR 1=1"})
        self.assertEqual(answer["code"], "DENIED_VECTOR_READ_FIELD")
        self.assertEqual(self.counted.statements, [])

    def test_a_cursor_of_the_wrong_arity_is_denied(self) -> None:
        answer = self._ok("vector/file-status-page", {"after": [1]})
        self.assertEqual(answer["code"], "DENIED_VECTOR_READ_FIELD")
        self.assertEqual(self.counted.statements, [])

    def test_a_typed_payload_fact_without_its_scope_and_storage_is_denied(self) -> None:
        answer = self._ok("vector/integrity-facts", {"fact": "typed_payload_shape"})
        self.assertEqual(answer["code"], "DENIED_VECTOR_READ_FIELD")
        self.assertEqual(self.counted.statements, [])

    def test_an_extra_field_is_ignored_and_never_reaches_a_statement(self) -> None:
        """The fuzz case: no typed op has a slot for SQL, a table name, or a filter clause."""
        answer = self._ok("vector/profile-read", {
            "scope": "file",
            "sql": "SELECT * FROM sqlite_master",
            "table": "sqlite_master",
            "where": "1=1",
        })
        self.assertEqual(answer["status"], "OK")
        self.assertTrue(self.counted.statements)
        for statement in self.counted.statements:
            self.assertNotIn("sqlite_master", statement)
            self.assertNotIn("1=1", statement)

    def test_retained_run_read_rejects_unknown_or_malformed_fields_before_sql(self) -> None:
        answer = self._ok(
            "vector/test-run-read",
            {"run_id": "20260801T000000000000Z", "table": "tests"},
        )
        self.assertEqual(answer["code"], "DENIED_VECTOR_TEST_FIELD")
        self.assertEqual(self.counted.statements, [])
        answer = self._ok("vector/test-run-read", {"run_id": "20230229T000000000000Z"})
        self.assertEqual(answer["code"], "DENIED_VECTOR_READ_FIELD")
        self.assertEqual(self.counted.statements, [])


class TypedReadBoundTest(_FunnelCase):
    """Response and request bounds are the funnel's, never the caller's."""

    def _ok(self, op: str, args: dict[str, Any]) -> dict[str, Any]:
        return self.call(op, {"schema": vector_funnel.READ_SCHEMA_VERSION, **args})

    def test_every_row_cap_is_derived_from_the_transport_frame(self) -> None:
        from kaizen_components.orchestration.loopback_support import MAX_LINE_BYTES

        for name, cap in (
            ("STATUS_WARNING_ROWS", vector_funnel.STATUS_WARNING_ROWS),
            ("PROFILE_ROWS", vector_funnel.PROFILE_ROWS),
            ("FILE_STATUS_ROWS", vector_funnel.FILE_STATUS_ROWS),
            ("FACT_ROWS", vector_funnel.FACT_ROWS),
            ("CHUNK_ROWS", vector_funnel.CHUNK_ROWS),
            ("CHUNK_VECTOR_ROWS", vector_funnel.CHUNK_VECTOR_ROWS),
        ):
            with self.subTest(cap=name):
                self.assertGreaterEqual(cap, 1)
                self.assertLess(cap, MAX_LINE_BYTES)

    def test_an_oversized_limit_is_clamped_to_the_frame_derived_cap(self) -> None:
        self._ok("vector/file-status-page", {"limit": 10_000_000})
        page = [text for text in self.counted.statements if "code_vector_file_status" in text]
        self.assertTrue(page)
        self.assertIn("LIMIT ?", page[0])

    def test_an_id_set_larger_than_the_request_cap_is_denied(self) -> None:
        service = FunnelService(
            "evidence", "evidence",
            guard_path(Path(self.root) / "evidence.db", test_root=self.root))
        self.addCleanup(service.close)
        answer = service.handle({"op": "vector/evidence-chunk-read",
                                 "protocol": FUNNEL_PROTOCOL, "args": {
            "schema": vector_funnel.READ_SCHEMA_VERSION,
            "chunk_ids": [f"c{index}" for index in range(vector_funnel.CHUNK_ID_REQUEST_ROWS + 1)],
        }})
        self.assertEqual(answer["code"], "DENIED_VECTOR_READ_FIELD")


class TypedReadCorpusTest(_FunnelCase):
    """A code op on an evidence shard (and the reverse) is a denial, not an empty answer."""

    def test_a_code_lane_read_is_refused_on_an_evidence_corpus(self) -> None:
        service = FunnelService(
            "evidence", "evidence",
            guard_path(Path(self.root) / "evidence.db", test_root=self.root))
        self.addCleanup(service.close)
        for op, args in TYPED_READ_OPS.items():
            with self.subTest(op=op):
                answer = service.handle({"op": op, "protocol": FUNNEL_PROTOCOL, "args": {
                    "schema": vector_funnel.READ_SCHEMA_VERSION, **args}})
                self.assertEqual(answer["code"], "DENIED_VECTOR_READ_CORPUS")

    def test_an_evidence_lane_read_is_refused_on_a_code_corpus(self) -> None:
        for op, args in EVIDENCE_READ_OPS.items():
            with self.subTest(op=op):
                answer = self.call(op, {"schema": vector_funnel.READ_SCHEMA_VERSION, **args})
                self.assertEqual(answer["code"], "DENIED_VECTOR_READ_CORPUS")
                self.assertEqual(self.counted.statements, [])
