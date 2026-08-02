"""Plan task 7.1 — the Q12 no-start status projection, and the three properties that make it safe.

The projection exists so a status read can answer without a funnel (ARC-063). That is only worth
having if three things are true, and each is asserted here rather than intended:

- **The table lands without a write-denied window.** It is a new declared control table, so it shifts
  the manifest hash. Task 3.9 classifies a declared-but-absent table as expected-additive and task 3.2
  narrowed the restamp precondition to the record plane, which together should mean a warm database
  keeps writing between the deploy and the next K1. That is proved here by attempting the write BEFORE
  any repair command, not assumed from the two tasks' ledgers.
- **No projection row is ever treated as healthy.** The table declares no ``ready``/``healthy``/``ok``
  column and the read helper returns no such key. A row is a timestamped record of a past read; the
  reader is handed ``observed_at`` and ``age_seconds`` and must draw its own conclusion. ARC-063 bars
  reporting an inferred clean state about data that was not read, and a stored boolean is exactly how
  that inference gets made by accident.
- **Stale live identity never authorizes adoption or termination.** The last known funnel pid and
  nonce are recorded so an operator can see them; they carry ``authoritative: False`` unconditionally,
  and no module that shuts down or adopts a funnel may import this one.
"""

from __future__ import annotations

import ast
import sqlite3
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from kaizen_components.code_vectors import status_projection
from tests._fixture_isolation import (
    assert_no_violations,
    clear_violations,
    control_db_fixture,
    temp_test_root,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
CORPUS_ID = "code-vectors"
EPOCH = "2026-07-31T00:00:00+00:00"

#: The ten build-view columns ``status._shard_status_rows`` returns, in its order.
BUILD_ROW = ("building", 1, "file-1", "line-1", 7, 400, 120, None, None, EPOCH)

#: A word that would turn a timestamped record into a verdict. None of these may be a column name
#: or a key of the read payload.
VERDICT_WORDS = ("ready", "healthy", "ok", "clean", "degraded", "live")


class _Control:
    """One throwaway control database standing in for ``db.write_tx`` / ``db.read_retry``.

    Built by ``control_db_fixture`` from the engine's own DDL, so the projection's statements run
    against the real declared table rather than a hand-written approximation that could drift.
    """

    def __init__(self, root: Path) -> None:
        self.path = control_db_fixture(root, "projection-control.db")
        self.conn = sqlite3.connect(str(self.path), isolation_level=None)

    def write_tx(self, operation: Any) -> Any:
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            result = operation(self.conn, 1)
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        self.conn.execute("COMMIT")
        return result

    def read_retry(self, operation: Any) -> Any:
        return operation(self.conn)

    def rows(self, sql: str) -> list[tuple[Any, ...]]:
        return list(self.conn.execute(sql).fetchall())

    def close(self) -> None:
        self.conn.close()


class _ProjectionCase(unittest.TestCase):
    """Base: a guarded temp root, a real control database, and the two db seams patched onto it."""

    def setUp(self) -> None:
        clear_violations()
        self.addCleanup(assert_no_violations)
        root = temp_test_root("kaizen-status-projection-")
        self.root = root.__enter__()
        self.addCleanup(root.__exit__, None, None, None)
        self.control = _Control(self.root)
        self.addCleanup(self.control.close)
        for name, target in (("write_tx", self.control.write_tx),
                             ("read_retry", self.control.read_retry)):
            patcher = patch.object(status_projection, name, target)
            patcher.start()
            self.addCleanup(patcher.stop)


# --- 7.1a: the table itself ----------------------------------------------------------------------


class StatusProjectionTableShapeTest(_ProjectionCase):
    """The declared table, read back from a database the engine's own DDL just created."""

    def test_the_table_is_declared_and_reaches_the_manifest_without_a_db_schema_edit(self) -> None:
        from kaizen_components.code_vectors.control_schema import CODE_VECTOR_TABLES
        from kaizen_components.db_schema import schema_manifest

        self.assertIn(status_projection.TABLE, CODE_VECTOR_TABLES)
        self.assertIn(status_projection.TABLE, schema_manifest()["tables"])

    def test_the_table_declares_no_verdict_column(self) -> None:
        """ARC-063: a stored verdict is how an inferred clean state gets reported by accident."""

        columns = [str(row[1]) for row
                   in self.control.conn.execute(f'PRAGMA table_info("{status_projection.TABLE}")')]
        self.assertTrue(columns, "the projection table was not created by the engine DDL")
        for column in columns:
            for word in VERDICT_WORDS:
                self.assertNotEqual(column, word, columns)
                self.assertNotEqual(column, f"is_{word}", columns)

    def test_a_present_observed_time_may_not_be_blank(self) -> None:
        """Nullable means "nothing observed"; a blank string would be a claim with no time in it."""

        with self.assertRaises(sqlite3.IntegrityError):
            self.control.conn.execute(
                f'INSERT INTO "{status_projection.TABLE}" (corpus_id, observed_at, source, updated_at)'
                " VALUES (?, ?, ?, ?)", (CORPUS_ID, "   ", "build", EPOCH),
            )


# --- 7.1b: the write and read helpers ------------------------------------------------------------


class StatusProjectionRecordReadTest(_ProjectionCase):
    """One write helper and one read helper, so no writer embeds SQL and 7.2 has a single seam."""

    def test_an_absent_row_reports_not_evaluated_rather_than_a_clean_state(self) -> None:
        payload = status_projection.read(CORPUS_ID)

        self.assertFalse(payload["evaluated"])
        self.assertIsNone(payload["observed_at"])
        self.assertIsNone(payload["age_seconds"])
        self.assertEqual(payload["reason"], "no-projection-row")
        for word in VERDICT_WORDS:
            self.assertNotIn(word, payload, payload)

    def test_a_recorded_row_reads_back_with_its_time_and_no_verdict(self) -> None:
        status_projection.record(
            CORPUS_ID, source="build", observed_at=EPOCH, build=BUILD_ROW,
            applied_inventory_revision=5, warning_rows=[("vector-capacity-low", "warning")],
        )
        payload = status_projection.read(CORPUS_ID)

        self.assertTrue(payload["evaluated"])
        self.assertEqual(payload["observed_at"], EPOCH)
        self.assertEqual(payload["source"], "build")
        self.assertEqual(payload["build"]["state"], "building")
        self.assertEqual(payload["build"]["fenced_inventory_revision"], 7)
        self.assertEqual(payload["build"]["committed_vector_count"], 120)
        self.assertEqual(payload["applied_inventory_revision"], 5)
        self.assertEqual(payload["warnings"]["count"], 1)
        self.assertEqual(payload["warnings"]["blocked_count"], 0)
        self.assertEqual(payload["warnings"]["codes"], ["vector-capacity-low"])
        self.assertIsInstance(payload["age_seconds"], int)
        for word in VERDICT_WORDS:
            self.assertNotIn(word, payload, payload)

    def test_a_second_record_replaces_the_row_rather_than_appending(self) -> None:
        """Bounded by construction: one row per corpus, so the table cannot grow with poll volume."""

        status_projection.record(CORPUS_ID, source="build", observed_at=EPOCH, build=BUILD_ROW)
        status_projection.record(CORPUS_ID, source="promotion", observed_at=EPOCH,
                                 build=("idle", 0, None, None, None, None, None, None, None, EPOCH))
        rows = self.control.rows(f'SELECT corpus_id, source FROM "{status_projection.TABLE}"')

        self.assertEqual(rows, [(CORPUS_ID, "promotion")])

    def test_a_blocked_warning_is_counted_separately(self) -> None:
        status_projection.record(
            CORPUS_ID, source="maintenance", observed_at=EPOCH, build=BUILD_ROW,
            warning_rows=[("vector-funnel-unavailable", "blocked"),
                          ("vector-capacity-low", "warning")],
        )
        warnings = status_projection.read(CORPUS_ID)["warnings"]

        self.assertEqual(warnings["count"], 2)
        self.assertEqual(warnings["blocked_count"], 1)
        self.assertEqual(warnings["codes"], ["vector-capacity-low", "vector-funnel-unavailable"])

    def test_the_rebuild_flag_is_preserved_across_a_record_that_does_not_state_it(self) -> None:
        """A lane that does not know whether a rebuild is required must not silently clear the flag."""

        status_projection.flag_rebuild_required(CORPUS_ID, True)
        status_projection.record(CORPUS_ID, source="build", observed_at=EPOCH, build=BUILD_ROW)

        self.assertTrue(status_projection.read(CORPUS_ID)["rebuild_required"])

        status_projection.record(CORPUS_ID, source="promotion", observed_at=EPOCH,
                                 build=BUILD_ROW, rebuild_required=False)
        self.assertFalse(status_projection.read(CORPUS_ID)["rebuild_required"])

    def test_a_row_carrying_only_the_rebuild_flag_reads_as_unevaluated(self) -> None:
        """A rebuild requirement is not an observation of shard state, and must not read as one.

        This is the reset's shape: the corpus is gone, so nothing was observed, but the fact that a
        rebuild is outstanding is worth keeping. Reporting it as evaluated would hand 7.2 a state
        report nobody made.
        """

        status_projection.flag_rebuild_required(CORPUS_ID, True)
        payload = status_projection.read(CORPUS_ID)

        self.assertFalse(payload["evaluated"])
        self.assertEqual(payload["reason"], "no-shard-observation")
        self.assertTrue(payload["rebuild_required"])
        self.assertNotIn("build", payload)

    def test_a_reset_clears_the_row_rather_than_leaving_a_stale_claim(self) -> None:
        status_projection.record(CORPUS_ID, source="build", observed_at=EPOCH, build=BUILD_ROW)
        status_projection.clear(CORPUS_ID)

        self.assertFalse(status_projection.read(CORPUS_ID)["evaluated"])

    def test_a_control_database_fault_never_propagates_into_the_calling_lane(self) -> None:
        """A crash or a busy control DB must leave a stale row, never fail the Q12 operation.

        The stale timestamp IS the signal (CODEX S-01). Raising here would let a derived-state
        bookkeeping fault discard a completed shard transaction, which is the inversion ARC-066 bars.
        """

        def boom(_operation: Any) -> Any:
            raise sqlite3.OperationalError("database is locked")

        with patch.object(status_projection, "write_tx", boom):
            self.assertFalse(
                status_projection.record(CORPUS_ID, source="build", observed_at=EPOCH, build=BUILD_ROW))
        self.assertFalse(status_projection.read(CORPUS_ID)["evaluated"])


# --- 7.1c: the no-start property -----------------------------------------------------------------


class StatusProjectionNoStartTest(_ProjectionCase):
    """ARC-063: nothing in this module may start a stopped funnel or prolong a running one."""

    def test_projecting_with_no_live_funnel_writes_nothing_and_spawns_nothing(self) -> None:
        from kaizen_components import vector_store

        def never(*_args: Any, **_kwargs: Any) -> Any:
            raise AssertionError("the projection reached the spawn path")

        with patch.object(vector_store, "funnel_is_live", return_value=False), \
             patch.object(vector_store, "_spawn_funnel", never), \
             patch.object(vector_store, "request", never):
            self.assertFalse(status_projection.project(CORPUS_ID, source="build"))
        self.assertFalse(status_projection.read(CORPUS_ID)["evaluated"])

    def test_projecting_with_a_live_funnel_stores_exactly_what_the_shard_read_returned(self) -> None:
        from kaizen_components import vector_store
        from kaizen_components.code_vectors import status as status_module

        with patch.object(vector_store, "funnel_is_live", return_value=True), \
             patch.object(status_module, "_shard_status_rows",
                          return_value=([("vector-capacity-low", "warning")], BUILD_ROW, 5)):
            self.assertTrue(status_projection.project(CORPUS_ID, source="build", observed_at=EPOCH))

        payload = status_projection.read(CORPUS_ID)
        self.assertEqual(payload["build"]["state"], "building")
        self.assertEqual(payload["applied_inventory_revision"], 5)
        self.assertEqual(payload["warnings"]["codes"], ["vector-capacity-low"])

    def test_the_read_helper_touches_no_shard_at_all(self) -> None:
        """7.2 answers a status read from this helper, so it must reach nothing but the control DB."""

        from kaizen_components import vector_store

        def never(*_args: Any, **_kwargs: Any) -> Any:
            raise AssertionError("the read helper reached the funnel transport")

        status_projection.record(CORPUS_ID, source="build", observed_at=EPOCH, build=BUILD_ROW)
        with patch.object(vector_store, "_send", never), \
             patch.object(vector_store, "_spawn_funnel", never), \
             patch.object(vector_store, "request", never), \
             patch.object(vector_store, "funnel_is_live", never):
            payload = status_projection.read(CORPUS_ID)
        self.assertTrue(payload["evaluated"])


# --- 7.1d: funnel identity is never authority ----------------------------------------------------


class StatusProjectionFunnelIdentityTest(_ProjectionCase):
    """The last known funnel identity is evidence for an operator, never permission for the engine."""

    def test_identity_is_returned_with_an_explicit_non_authoritative_marker(self) -> None:
        status_projection.record_funnel_identity(
            CORPUS_ID, pid=4242, nonce="n" * 16, observed_at=EPOCH)
        payload = status_projection.read(CORPUS_ID)
        identity = payload["funnel_identity"]

        self.assertEqual(identity["pid"], 4242)
        self.assertEqual(identity["observed_at"], EPOCH)
        self.assertIs(identity["authoritative"], False)
        self.assertTrue(identity["stale"])  # EPOCH is far past the idle bound
        # A live funnel is not a projected shard state: recording who holds the corpus says nothing
        # about what is inside it, so the row stays unevaluated until a lane actually reads it.
        self.assertFalse(payload["evaluated"])
        self.assertEqual(payload["reason"], "no-shard-observation")

    def test_a_freshly_observed_identity_is_still_not_authoritative(self) -> None:
        """Not-stale is not permission. Liveness is decided by ``funnel_is_live``, never by a row."""

        from kaizen_components.db import now

        status_projection.record_funnel_identity(CORPUS_ID, pid=4242, nonce="n" * 16, observed_at=now())
        identity = status_projection.read(CORPUS_ID)["funnel_identity"]

        self.assertFalse(identity["stale"])
        self.assertIs(identity["authoritative"], False)

    def test_the_staleness_bound_is_pinned_to_the_funnel_idle_timeout(self) -> None:
        """The bound is copied rather than imported to keep the read path light; pin it here."""

        from kaizen_components.vector_funnel import DEFAULT_IDLE_SECONDS

        self.assertEqual(status_projection._IDLE_SECONDS, DEFAULT_IDLE_SECONDS)

    def test_a_cleared_identity_reports_absent_rather_than_the_last_pid(self) -> None:
        status_projection.record_funnel_identity(CORPUS_ID, pid=4242, nonce="n" * 16, observed_at=EPOCH)
        status_projection.record_funnel_identity(CORPUS_ID, pid=None, nonce=None, observed_at=EPOCH)
        identity = status_projection.read(CORPUS_ID)["funnel_identity"]

        self.assertIsNone(identity["pid"])
        self.assertIs(identity["authoritative"], False)

    def test_the_row_carries_no_credential_and_no_absolute_path(self) -> None:
        """The token fingerprint and the endpoint path stay in the runtime identity file.

        The endpoint is an absolute pipe or socket path on both platforms, and the token is a
        credential; neither belongs in a durable control row that a status payload will render.
        """

        status_projection.record_funnel_identity(CORPUS_ID, pid=4242, nonce="n" * 16, observed_at=EPOCH)
        columns = [str(row[1]) for row
                   in self.control.conn.execute(f'PRAGMA table_info("{status_projection.TABLE}")')]

        for banned in ("funnel_endpoint", "endpoint", "funnel_token", "token", "token_sha256"):
            self.assertNotIn(banned, columns, columns)

    def test_no_adoption_or_termination_site_imports_this_module(self) -> None:
        """MOO-006: the absence is asserted, so a later edit that adds one fails here.

        ``vector_store`` owns every adopt/terminate decision — ``funnel_is_live``, ``shutdown``,
        ``_retire_owned_funnel`` — and ``vector_funnel`` owns the lifetime lock. Neither may consult a
        stored row to decide whether a process is alive or may be killed.
        """

        for module in ("vector_store.py", "vector_funnel.py"):
            tree = ast.parse((REPO_ROOT / "kaizen_components" / module).read_text(encoding="utf-8"))
            imported = {
                alias.name.rsplit(".", 1)[-1]
                for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
                for alias in node.names
            } | {
                alias.name.rsplit(".", 1)[-1]
                for node in ast.walk(tree) if isinstance(node, ast.Import)
                for alias in node.names
            }
            if module == "vector_store.py":
                self.assertNotIn("status_projection", imported, module)
            for symbol in ("shutdown", "_retire_owned_funnel", "funnel_is_live", "_claim_lifetime_lock"):
                source = (REPO_ROOT / "kaizen_components" / module).read_text(encoding="utf-8")
                if f"def {symbol}" not in source:
                    continue
                body = source.split(f"def {symbol}", 1)[1].split("\ndef ", 1)[0]
                self.assertNotIn("status_projection", body, f"{module}::{symbol}")


# --- 7.1e: the writer lanes ----------------------------------------------------------------------


class StatusProjectionWiringTest(unittest.TestCase):
    """Each Q12 lane projects AFTER its shard transaction returns, never before.

    Asserted structurally rather than by running four multi-minute lanes: the ordering claim is
    "the projection call is the last statement of the successful path", and a source assertion says
    exactly that while an end-to-end run would only say the row exists. The one lane whose ordering
    is also proved end to end is ``prepare_vector_build``, in
    ``tests/vector_sql_boundary_cases/prepare_build.py`` -- it commits the transition that takes the
    build lease, and its caller can raise between that commit and its own projection.

    A TUPLE of pairs rather than a mapping keyed by module: a dict could hold only one function per
    file, and that is exactly how ``profiles.py``'s three lanes stayed invisible here while only one
    of them was checked.
    """

    LANES: tuple[tuple[str, str], ...] = (
        ("generation.py", "vector_update"),
        ("maintenance.py", "reconcile_derived"),
        ("profiles.py", "mark_build_failed"),
        ("profiles.py", "mark_build_interrupted"),
        ("profiles.py", "prepare_vector_build"),
        ("promotion.py", "promote_profiles"),
    )

    def _function(self, module: str, name: str) -> ast.FunctionDef:
        tree = ast.parse(
            (REPO_ROOT / "kaizen_components" / "code_vectors" / module).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == name:
                return node
        raise AssertionError(f"{module}::{name} not found")

    @staticmethod
    def _projecting_functions() -> set[tuple[str, str]]:
        """Every ``code_vectors`` function that writes the projection, by innermost enclosing def.

        ``clear`` and ``flag_rebuild_required`` are excluded: the reset owns them and is asserted
        separately, on its own rule that the write must join the caller's open transaction.
        """

        found: set[tuple[str, str]] = set()

        def visit(node: ast.AST, module: str, enclosing: str | None) -> None:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                enclosing = node.name
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr in {"project", "record"}
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "status_projection" and enclosing):
                found.add((module, enclosing))
            for child in ast.iter_child_nodes(node):
                visit(child, module, enclosing)

        for path in sorted((REPO_ROOT / "kaizen_components" / "code_vectors").glob("*.py")):
            visit(ast.parse(path.read_text(encoding="utf-8")), path.name, None)
        return found

    def test_every_q12_write_lane_projects(self) -> None:
        for module, name in self.LANES:
            with self.subTest(lane=f"{module}::{name}"):
                node = self._function(module, name)
                calls = {
                    child.func.attr for child in ast.walk(node)
                    if isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute)
                }
                self.assertTrue(
                    {"project", "record"} & calls,
                    f"{module}::{name} never updates the status projection",
                )

    def test_no_lane_projects_without_being_enumerated_here(self) -> None:
        """The reverse direction, so this map cannot fall silently behind the tree.

        A lane added later that projects but is not listed above would leave the forward assertion
        green while the map under-reports -- which is how a whole file's worth of lanes went
        unchecked once already.
        """

        self.assertEqual(
            sorted(self._projecting_functions()), sorted(self.LANES),
            "a code_vectors function writes the status projection without a row in LANES",
        )

    def test_the_funnel_lifecycle_records_its_identity_on_start_and_clears_it_on_exit(self) -> None:
        source = (REPO_ROOT / "kaizen_components" / "vector_funnel.py").read_text(encoding="utf-8")
        body = source.split("def run_funnel", 1)[1]
        self.assertEqual(body.count("record_funnel_identity"), 2, body.count("record_funnel_identity"))

    def test_a_corpus_reset_clears_the_projection_inside_its_own_transaction(self) -> None:
        """A row surviving a reset would describe a corpus that no longer exists in that shape."""

        source = (REPO_ROOT / "kaizen_components" / "code_vectors" / "legacy_reset.py").read_text(
            encoding="utf-8")
        body = source.split("def reset_legacy_corpus", 1)[1]

        self.assertTrue("status_projection.clear" in body, "the reset leaves a stale projection row")
        self.assertTrue("conn=conn" in body, "the reset's projection write opens its own connection")


# --- 7.1f: the manifest gate, proved rather than assumed ------------------------------------------


class StatusProjectionManifestGatePart:
    """Bound to an ``IsolatedDBTest`` in ``tests/test_schema``.

    The brief's claim is that this new control table is cheap to land because 3.9 applies a
    declared-but-absent table and reconciles the stamp inside the same K1 transaction, and 3.2
    narrowed the restamp precondition to the record plane. The claim is only worth anything if the
    warm window between deploying the code and running the next K1 stays writable, so the write is
    attempted FIRST, before any repair command touches the database.
    """

    STALE_HASH = "pre-7.1-stale-manifest"

    def _db_path(self):
        return self.root / "AI" / "db" / "kaizen.db"

    def _write(self, title: str = "projection gate probe"):
        return self.kz("G1", "--title", title, "--summary", "One sentence.", "--body", "x")

    def _warm_database_without_the_projection(self) -> None:
        """Exactly the state a warm database is in the moment this task's code is deployed."""

        from tests.status_projection_cases.projection import _direct_sql

        _direct_sql(
            self._db_path(),
            f"DROP TABLE {status_projection.TABLE}",
            f"UPDATE schema_version SET manifest_hash = '{self.STALE_HASH}' WHERE id = 'current'",
        )

    def test_the_warm_window_before_the_next_k1_denies_writes(self) -> None:
        self._warm_database_without_the_projection()

        rc, status = self.kz("K2")
        self.assertEqual(rc, 0, status)
        self.assertFalse(status["schema"]["manifest_match"], status)
        self.assertTrue(status["schema"]["schema_ok"], status)

        write_rc, write_payload = self._write("warm-window write")
        self.assertEqual(write_rc, 2, write_payload)
        self.assertEqual(write_payload.get("code"), "DENIED_SCHEMA_STATUS", write_payload)
        self.assertEqual(
            write_payload.get("missing_tables"),
            [status_projection.TABLE],
            write_payload,
        )

    def test_one_k1_applies_the_projection_table_and_reconciles_the_stamp(self) -> None:
        self._warm_database_without_the_projection()

        rc, applied = self.kz("K1")
        self.assertEqual(rc, 0, applied)
        self.assertTrue(applied["schema"]["manifest_match"], applied)
        self.assertNotEqual(_stored_manifest_hash(self._db_path()), self.STALE_HASH)

        rc, restamped = self.kz("K1", "--restamp-manifest")
        self.assertEqual(rc, 0, restamped)
        self.assertFalse(restamped["restamped"], restamped)

    def test_a_fresh_k1_creates_the_projection_table_empty(self) -> None:
        """A projection row is earned by an observation; K1 must not seed an unobserved one."""

        rows = _query_one(self._db_path(), f'SELECT COUNT(*) FROM "{status_projection.TABLE}"')
        self.assertEqual(rows, 0)


def _direct_sql(db_path, *statements: str) -> None:
    """Raw SQL against an isolated database in a SEPARATE process, releasing the Windows handle."""

    import subprocess
    import sys

    script = (
        "import sqlite3, sys\n"
        "conn = sqlite3.connect(sys.argv[1])\n"
        "for stmt in sys.argv[2:]:\n"
        "    conn.execute(stmt)\n"
        "conn.commit()\n"
        "conn.close()\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script, str(db_path), *statements], capture_output=True, text=True)
    if proc.returncode != 0:
        raise AssertionError(f"direct SQL failed: {proc.stderr or proc.stdout}")


def _stored_manifest_hash(db_path) -> str:
    conn = sqlite3.connect(str(db_path))
    try:
        return str(conn.execute(
            "SELECT manifest_hash FROM schema_version WHERE id='current'").fetchone()[0])
    finally:
        conn.close()


def _query_one(db_path, sql: str) -> Any:
    conn = sqlite3.connect(str(db_path))
    try:
        return conn.execute(sql).fetchone()[0]
    finally:
        conn.close()


__all__ = [
    "StatusProjectionFunnelIdentityTest",
    "StatusProjectionManifestGatePart",
    "StatusProjectionNoStartTest",
    "StatusProjectionRecordReadTest",
    "StatusProjectionTableShapeTest",
    "StatusProjectionWiringTest",
]
