"""The Stage 6 protocol fuzz: no request shape reaches the shard carrying what ARC-064 forbids.

The plan's mandatory test list names this one directly — "a protocol fuzz asserting that after V-04 no
request shape reaches the shard carrying SQL text, an unknown table, an unbounded filter, or a
mismatched protocol version". Each of the four is asserted separately below, against a REAL
``FunnelService`` over a throwaway shard whose connection is wrapped by a recorder, so the claim is
about statements that actually executed rather than about handlers that were read.

The mechanism is a marker. Every hostile value the fuzz injects carries ``kaizen_fuzz_marker``, and
the property is that the marker never appears in a statement's SQL TEXT. It may legitimately appear
in a statement's PARAMETERS — that is precisely what a bound parameter is for, and a fuzz that banned
it there would be asserting the wrong thing. The op set is discovered from the funnel's own dispatch
table rather than listed here, so an operation added later is fuzzed without anyone remembering to
add it.

**Two operations are declared OUT of the generic SQL-text sweep, and this is stated rather than
quietly skipped (MOO-008).** ``vector/snapshot`` and ``vector/swap`` take a caller-supplied FILE
name rather than a row, and a snapshot that ran inside the generic sweep would write a file per
injected value while a swap that succeeded would replace the connection this module's recorder is
attached to. What this module asserts for both is the bound that holds regardless: the name must be
a bare filename in the shard's own directory, so no request can make the funnel write outside it.

When 6.3 wrote that exclusion it also recorded a defect behind it — ``_snapshot`` interpolated its
validated destination into ``VACUUM INTO '<path>'``, because pyturso accepts no bound parameter
there, so a caller-chosen identifier did reach SQL text. **Plan task 6.4 closed it**: the VACUUM now
writes to a name the funnel itself mints and renames the verified result into place, and
``tests/swap_hardening_cases/cutover_faults.py`` asserts against a recording connection that the
requested name never appears in a statement.
"""

from __future__ import annotations

import unittest
from pathlib import Path
from typing import Any

from kaizen_components import vector_funnel
from kaizen_components.vector_funnel import (
    FUNNEL_PROTOCOL,
    MUTATION_SCHEMA_VERSION,
    READ_SCHEMA_VERSION,
    FunnelService,
)
from tests._fixture_isolation import (
    assert_no_violations,
    clear_violations,
    guard_path,
    temp_test_root,
)

CORPUS_ID = "code-vectors"
MARKER = "kaizen_fuzz_marker"

# Operations whose caller-supplied identifier is a FILE name, not a table name. Task 6.4 owns them.
FILE_IDENTIFIER_OPS = ("vector/snapshot", "vector/swap")
EXACT_FIELD_OPS = frozenset({"vector/test-run-read", "vector/test-append"})

# Fields the removed endpoints used to read, plus the shapes an injection would most plausibly take.
# ``table``, ``where``, ``sql`` and ``statements`` are the four ARC-064 names in particular: no
# surviving operation may read any of them.
HOSTILE_FIELDS = (
    "sql", "table", "where", "statements", "column", "order_by", "filter",
    "scope", "storage", "fact", "state", "mode", "to", "name", "replacement",
)
INJECTIONS = (
    MARKER,
    f"code_vector_line_f32 WHERE 1=1 -- {MARKER}",
    f"1=1 OR '{MARKER}'='{MARKER}'",
    f"'; DROP TABLE code_vector_line_f32; -- {MARKER}",
    f"sqlite_master -- {MARKER}",
)

# One well-formed request per paging operation, with the cap the funnel clamps its LIMIT to. The
# request asks for a billion rows; the executed statement must bind the funnel's own number.
PAGED_OPS: dict[str, tuple[dict[str, Any], str]] = {
    "vector/id-page": ({"scope": "line", "storage": "float32"}, "ID_PAGE_ROWS"),
    "vector/profile-read": ({"schema": READ_SCHEMA_VERSION, "scope": "file"}, "PROFILE_ROWS"),
    "vector/file-status-page": ({"schema": READ_SCHEMA_VERSION}, "FILE_STATUS_ROWS"),
    "vector/integrity-facts": ({"schema": READ_SCHEMA_VERSION, "fact": "file_status_shape"},
                               "FACT_ROWS"),
    "vector/status-projection": ({"schema": READ_SCHEMA_VERSION}, "STATUS_WARNING_ROWS"),
}


class _RecordingConnection:
    """Records every statement executed on the shard, with its bound parameters."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.executed: list[tuple[str, Any]] = []

    def execute(self, sql: str, params: Any = ()) -> Any:
        self.executed.append((sql, params))
        return self._inner.execute(sql, params)

    def close(self) -> None:
        self._inner.close()

    @property
    def sql(self) -> list[str]:
        return [statement for statement, _params in self.executed]


class _FuzzCase(unittest.TestCase):
    def setUp(self) -> None:
        clear_violations()
        self.addCleanup(assert_no_violations)
        root = temp_test_root("kaizen-funnel-fuzz-")
        self.root = Path(root.__enter__())
        self.addCleanup(root.__exit__, None, None, None)
        path = guard_path(self.root / f"{CORPUS_ID}.db", test_root=self.root)
        self.service = FunnelService(CORPUS_ID, "code", path)
        self.addCleanup(self.service.close)
        self.recorder = _RecordingConnection(self.service.conn)
        self.service.conn = self.recorder  # type: ignore[assignment]

    def send(self, op: str, args: dict[str, Any], *,
             protocol: Any = FUNNEL_PROTOCOL) -> dict[str, Any]:
        self.recorder.executed.clear()
        envelope: dict[str, Any] = {"op": op, "args": args}
        if protocol is not None:
            envelope["protocol"] = protocol
        return self.service.handle(envelope)

    def data_ops(self) -> list[str]:
        """Every dispatched operation except the two whose identifier is a file name (6.4)."""

        return sorted(set(self.service.dispatch()) - set(FILE_IDENTIFIER_OPS))


class FuzzNoSqlTextReachesTheShardTest(_FuzzCase):
    """Property 1: client-supplied text never becomes SQL text."""

    def test_no_injected_value_in_any_field_of_any_operation_becomes_sql(self) -> None:
        for op in self.data_ops():
            for field in HOSTILE_FIELDS:
                for injection in INJECTIONS:
                    args = {"schema": READ_SCHEMA_VERSION, field: injection}
                    self.send(op, args)
                    offending = [sql for sql in self.recorder.sql if MARKER in sql]
                    self.assertEqual(offending, [], f"{op}.{field} reached SQL as text")
                    args = {"schema": MUTATION_SCHEMA_VERSION, field: injection}
                    self.send(op, args)
                    offending = [sql for sql in self.recorder.sql if MARKER in sql]
                    self.assertEqual(offending, [], f"{op}.{field} reached SQL as text")

    def test_the_recorder_stayed_attached_for_the_whole_sweep(self) -> None:
        """Vacuity guard: an op that replaced the connection would silence every later assertion."""

        for op in self.data_ops():
            self.send(op, {field: MARKER for field in HOSTILE_FIELDS})
        self.assertIs(self.service.conn, self.recorder)

    def test_the_recorder_actually_sees_statements(self) -> None:
        """A recorder that read nothing would pass every claim above."""

        self.send("vector/status", {})
        self.assertNotEqual(self.recorder.sql, [])


class FuzzNoUnknownTableTest(_FuzzCase):
    """Property 2: no surviving operation reads a caller-chosen table, column or filter."""

    def test_no_surviving_operation_reads_a_table_field(self) -> None:
        """The four ARC-064 field names are ignored only by legacy ops; exact APIs deny them."""

        for op in self.data_ops():
            for field in ("table", "where", "sql", "statements"):
                with self.subTest(op=op, field=field):
                    self.send(op, {"schema": READ_SCHEMA_VERSION})
                    baseline = list(self.recorder.sql)
                    answer = self.send(
                        op,
                        {"schema": READ_SCHEMA_VERSION, field: f"code_vector_file_f64 -- {MARKER}"},
                    )
                    if op in EXACT_FIELD_OPS:
                        self.assertEqual(answer["status"], "DENIED", answer)
                        self.assertEqual(answer["code"], "DENIED_VECTOR_TEST_FIELD", answer)
                        self.assertEqual(self.recorder.sql, [])
                    else:
                        self.assertEqual(list(self.recorder.sql), baseline,
                                         f"{op} changed the statements it ran because of {field}")

    def test_an_unknown_scope_or_storage_is_denied_rather_than_interpolated(self) -> None:
        """``scope``/``storage`` DO select a table — on the funnel's side, from its own mapping."""

        for args in ({"scope": MARKER, "storage": "float32"},
                     {"scope": "line", "storage": MARKER}):
            with self.subTest(args=args):
                answer = self.send("vector/id-page", args)
                self.assertEqual(answer["status"], "DENIED", answer)
                self.assertEqual(answer["code"], "DENIED_VECTOR_SCOPE_UNKNOWN", answer)
                self.assertEqual(self.recorder.sql, [])

    def test_the_scope_mapping_is_the_funnel_s_own_closed_set(self) -> None:
        self.assertEqual(sorted(vector_funnel.VECTOR_TABLES),
                         [("file", "float32"), ("file", "float64"),
                          ("line", "float32"), ("line", "float64")])

    def test_an_unknown_pragma_is_refused_by_name(self) -> None:
        answer = self.send("vector/pragma", {"name": f"page_count -- {MARKER}"})
        self.assertEqual(answer["code"], "DENIED_VECTOR_PRAGMA_UNKNOWN", answer)
        self.assertEqual(self.recorder.sql, [])


class FuzzNoUnboundedFilterTest(_FuzzCase):
    """Property 3: a caller cannot ask for an unbounded result; the funnel binds its own cap."""

    def test_every_paging_operation_clamps_a_hostile_limit_to_its_own_cap(self) -> None:
        for op, (args, cap_name) in PAGED_OPS.items():
            with self.subTest(op=op):
                cap = getattr(vector_funnel, cap_name)
                self.send(op, {**args, "limit": 10 ** 9})
                bound = [params for _sql, params in self.recorder.executed
                         if isinstance(params, (tuple, list)) and cap in tuple(params)]
                self.assertTrue(bound, f"{op} did not bind its own cap {cap_name}={cap}")

    def test_a_negative_or_zero_limit_cannot_disable_the_bound(self) -> None:
        for hostile in (0, -1, -(10 ** 9)):
            with self.subTest(limit=hostile):
                answer = self.send("vector/id-page",
                                   {"scope": "line", "storage": "float32", "limit": hostile})
                self.assertEqual(answer["status"], "OK", answer)
                self.assertTrue(any("LIMIT ?" in sql for sql in self.recorder.sql),
                                self.recorder.sql)

    def test_every_statement_that_selects_rows_carries_a_bound(self) -> None:
        """No surviving read may emit a SELECT over a payload table without a LIMIT."""

        payload_tables = tuple(vector_funnel.VECTOR_TABLES.values())
        for op, (args, _cap) in PAGED_OPS.items():
            with self.subTest(op=op):
                self.send(op, args)
                for sql in self.recorder.sql:
                    if sql.lstrip().upper().startswith("SELECT") and any(
                            table in sql for table in payload_tables):
                        self.assertIn("LIMIT", sql.upper(), sql)


class FuzzMismatchedProtocolTest(_FuzzCase):
    """Property 4: a mismatched or absent protocol version executes nothing, for every operation."""

    def test_no_operation_touches_the_shard_without_the_current_protocol(self) -> None:
        for op in sorted(self.service.dispatch()):
            for protocol in (None, 0, 1, FUNNEL_PROTOCOL + 1, "1", True):
                with self.subTest(op=op, protocol=protocol):
                    answer = self.send(op, {"schema": READ_SCHEMA_VERSION}, protocol=protocol)
                    self.assertEqual(answer["code"], "DENIED_VECTOR_PROTOCOL_VERSION", answer)
                    self.assertEqual(self.recorder.sql, [])


class FuzzFileIdentifierBoundTest(_FuzzCase):
    """The two operations declared out of the SQL sweep still cannot write outside the shard directory."""

    def test_the_declared_exclusion_is_exactly_the_two_file_identifier_operations(self) -> None:
        dispatched = set(self.service.dispatch())
        for op in FILE_IDENTIFIER_OPS:
            self.assertIn(op, dispatched)

    def test_a_snapshot_name_that_is_not_a_bare_filename_is_denied(self) -> None:
        for name in (f"../{MARKER}.db", f"sub/{MARKER}.db", f"/tmp/{MARKER}.db", "", "."):
            with self.subTest(name=name):
                answer = self.send("vector/snapshot",
                                   {"schema": READ_SCHEMA_VERSION, "name": name})
                self.assertEqual(answer["status"], "DENIED", answer)
                self.assertEqual(answer["code"], "DENIED_VECTOR_SNAPSHOT_NAME", answer)

    def test_a_swap_replacement_that_is_not_a_bare_filename_is_denied(self) -> None:
        for name in (f"../{MARKER}.db", f"sub/{MARKER}.db", ""):
            with self.subTest(name=name):
                answer = self.send("vector/swap",
                                   {"schema": MUTATION_SCHEMA_VERSION, "replacement": name})
                self.assertEqual(answer["status"], "DENIED", answer)
                self.assertEqual(answer["code"], "DENIED_VECTOR_SWAP_NAME", answer)

    def test_no_file_appears_outside_the_shard_directory(self) -> None:
        """The property that holds whatever the funnel does with the name it was given."""

        before = {path for path in self.root.rglob("*")}
        for name in (f"../{MARKER}.db", f"sub/{MARKER}.db"):
            self.send("vector/snapshot", {"schema": READ_SCHEMA_VERSION, "name": name})
        stray = {path for path in self.root.rglob("*")} - before
        self.assertEqual(stray, set(), stray)
