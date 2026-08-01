"""Proof for plan task 5.3: the shard-side ``last_applied_inventory_revision`` watermark.

The watermark exists to bound how OFTEN task 5.4's ``reconcile_derived()`` sweep does work. Compared
against the control ``inventory_revision`` (``code_line_audit_schema.py:10``), a converged corpus
must do nothing at all. Two facts have to hold for that bound to be real, and both are tested here
rather than assumed:

- **It must reach the shard that already exists.** ``ensure_shard_schema``
  (``code_vectors/shard_schema.py:341-363``) issues only CREATE statements; there is no shard
  ``ALTER TABLE`` path anywhere in ``kaizen_components/``. ``CREATE TABLE IF NOT EXISTS`` converges
  on a warm shard because the funnel calls ``ensure_shard_schema`` on every open
  (``vector_funnel.py:110``) and again on the swap probe and reopen paths (``:471``, ``:500``), so a
  new TABLE lands on the live shard while a new COLUMN would reach fresh shards only. The
  warm-shard case is the real case, so it is the first test in this module.
- **Reopening must not reset it.** The seed is ``INSERT OR IGNORE``. Were it ``INSERT OR REPLACE``,
  every funnel open would zero the watermark, the control revision would always look ahead of it,
  and the sweep would run on every single open — which is the precise failure the watermark exists
  to prevent. That inversion is silent and passes any test that only checks the row exists.

Reachability is the second half, and plan task 6.2 moved it: the watermark is now advanced by the
typed ``vector/converge`` operation, which carries ``expect_applied_revision`` as a typed
precondition and ``advance_to`` as a typed value, and the funnel owns both statements. What must be
proved is therefore the typed path — the guarded advance, and the stale guard rolling the whole
transaction back — plus the schema CHECKs the table declares, which no typed op can even express.
Plan task 6.3 then removed the last generic read along with the ``SHARD_TABLES`` whitelist that
bounded it, so reachability is now asserted through the two typed reads that carry the watermark.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from kaizen_components import vector_funnel, vector_store
from kaizen_components.code_vectors import shard_schema
from kaizen_components.denials import KaizenDenied
from tests._fixture_isolation import (
    assert_no_violations,
    clear_violations,
    guard_path,
    shard_db_fixture,
    temp_test_root,
)
from tests.vector_atomicity_cases.support import CORPUS_ID, EPOCH, InProcessFunnel

WATERMARK_TABLE = "code_vector_maintenance_state"
WATERMARK_ROW = f"SELECT state_id, last_applied_inventory_revision, updated_at FROM {WATERMARK_TABLE}"

# The advance, kept as a constant for the direct-connection cases below. The production path emits
# its own copy of this statement inside the funnel (``vector_funnel._MUT_WATERMARK_ADVANCE_SQL``).
ADVANCE_SQL = (
    f"UPDATE {WATERMARK_TABLE} SET last_applied_inventory_revision = ?, updated_at = ? "
    "WHERE state_id = 1"
)
# The two shapes the shard CHECKs refuse. They are executed on the funnel's own connection rather
# than through a client seam because since task 6.2 no client can express them: the funnel owns every
# statement, and neither a second singleton row nor a negative revision is reachable through the
# typed surface. That is the point — but the constraint still has to be proved present.
SECOND_ROW_SQL = (
    f"INSERT INTO {WATERMARK_TABLE} (state_id, last_applied_inventory_revision, updated_at) "
    "VALUES (2, 0, ?)"
)
NEGATIVE_SQL = (
    f"UPDATE {WATERMARK_TABLE} SET last_applied_inventory_revision = -1 WHERE state_id = 1"
)


def _ddl_without_the_watermark() -> list[str]:
    """``CODE_DDL`` as it stood before this task — the shape the live shard was built from."""
    return [
        statement for statement in shard_schema.CODE_DDL
        if WATERMARK_TABLE not in statement
    ]


class WarmShardWatermarkTest(unittest.TestCase):
    """The decisive case: a shard built before this change gains the watermark on the next open."""

    def setUp(self) -> None:
        clear_violations()
        self.addCleanup(assert_no_violations)
        root = temp_test_root("kaizen-watermark-warm-")
        self.root = root.__enter__()
        self.addCleanup(root.__exit__, None, None, None)

    def _pre_change_shard(self, name: str = "code-vectors.db"):
        """Build a code shard carrying the schema the live shard already has, and hand back its path.

        This replays the PRE-CHANGE ``ensure_shard_schema`` body — the older statement list plus the
        single build-control seed it issued — rather than calling the current one, which now also
        seeds the watermark row and so requires the very table this fixture must not have. The seed
        literal is repeated here deliberately: it pins the historical shape, so this fixture keeps
        meaning "before 5.3" even as the live function moves on.
        """
        import turso

        path = guard_path(Path(self.root) / name, test_root=self.root)
        conn = turso.connect(str(path), isolation_level=None)
        try:
            for statement in (*_ddl_without_the_watermark(), *shard_schema.CODE_INDEXES):
                conn.execute(statement)
            conn.execute(
                "INSERT OR IGNORE INTO code_vector_build_control "
                "(control_id, state, updated_at) VALUES (1, 'idle', '1970-01-01T00:00:00+00:00')"
            )
        finally:
            conn.close()
        self.assertNotIn(WATERMARK_TABLE, self._objects(path))
        return path

    def _objects(self, path) -> set[str]:
        import turso

        conn = turso.connect(str(path), isolation_level=None)
        try:
            return {str(row[0]) for row in conn.execute("SELECT name FROM sqlite_master").fetchall()}
        finally:
            conn.close()

    def test_a_shard_built_before_this_change_gains_the_watermark_on_reopen(self) -> None:
        """The whole reason this is a TABLE and not a COLUMN: CREATE converges, ALTER has no path."""

        path = self._pre_change_shard()
        funnel = InProcessFunnel(self.root)
        self.addCleanup(funnel.close)
        self.assertIn(WATERMARK_TABLE, self._objects(path))
        self.assertEqual(funnel.rows(WATERMARK_ROW), [(1, 0, shard_schema.WATERMARK_EPOCH)])

    def test_the_reopen_seed_does_not_reset_an_advanced_watermark(self) -> None:
        """``INSERT OR REPLACE`` here would zero the bound on every open and hide it from a row check."""

        self._pre_change_shard()
        first = InProcessFunnel(self.root)
        first.execute(ADVANCE_SQL, (7, EPOCH))
        first.close()

        second = InProcessFunnel(self.root)
        self.addCleanup(second.close)
        self.assertEqual(second.rows(WATERMARK_ROW), [(1, 7, EPOCH)])

    def test_a_fresh_shard_seeds_at_zero_so_it_is_never_falsely_converged(self) -> None:
        """Seeding from the control revision would let a shard claim a sweep it never performed."""

        funnel = InProcessFunnel(self.root, name="fresh.db")
        self.addCleanup(funnel.close)
        self.assertEqual(funnel.rows(WATERMARK_ROW), [(1, 0, shard_schema.WATERMARK_EPOCH)])

    def test_an_evidence_shard_carries_no_code_maintenance_state(self) -> None:
        """The watermark is code-corpus lane state; ``EVIDENCE_DDL`` must stay untouched."""

        path = shard_db_fixture(self.root, "evidence")
        self.assertNotIn(WATERMARK_TABLE, self._objects(path))


class ShardWatermarkReachabilityTest(unittest.TestCase):
    """The reachability half: the typed funnel ops can read and advance the watermark."""

    def setUp(self) -> None:
        clear_violations()
        self.addCleanup(assert_no_violations)
        root = temp_test_root("kaizen-watermark-ops-")
        self.root = root.__enter__()
        self.addCleanup(root.__exit__, None, None, None)
        self.funnel = InProcessFunnel(self.root)
        self.addCleanup(self.funnel.close)

    def test_the_watermark_is_readable_through_the_typed_read_surface(self) -> None:
        """Reachability, re-expressed for the typed surface plan task 6.3 left behind.

        This used to read the row through ``vector_store.table_read(CORPUS_ID, WATERMARK_TABLE)``,
        which named the table on the CLIENT side — the caller-chosen identifier ARC-064 bars and 6.3
        removed with the endpoint. The obligation is unchanged and the claim is stronger: the
        watermark has to be reachable by a caller that names a FACT, and both typed reads that carry
        it answer from the same row.
        """
        with self.funnel.wired():
            projection = vector_store.status_projection(CORPUS_ID)
            build = vector_store.build_state(CORPUS_ID)
        self.assertEqual(projection["applied_revision"], 0)
        self.assertEqual(build["applied_revision"], 0)
        self.assertEqual(self.funnel.rows(WATERMARK_ROW), [(1, 0, shard_schema.WATERMARK_EPOCH)])

    def test_the_watermark_advances_through_a_guarded_converge_transaction(self) -> None:
        """5.4's shape, typed by 6.2: the revision the sweep started from is a precondition FIELD.

        The funnel owns both statements and runs the check inside the same BEGIN IMMEDIATE as the
        advance, so this proves the whole typed path — validation, precondition, and write.
        """
        with self.funnel.wired():
            vector_store.converge(CORPUS_ID, checked_at=EPOCH, deletes=[],
                                  expect_applied_revision=0, advance_to=42)
        self.assertEqual(self.funnel.rows(WATERMARK_ROW), [(1, 42, EPOCH)])

    def test_a_stale_guard_rolls_the_whole_advance_back(self) -> None:
        """A concurrent bump must not let a sweep stamp a watermark it did not earn."""

        with self.funnel.wired():
            with self.assertRaises(KaizenDenied) as denied:
                vector_store.converge(CORPUS_ID, checked_at=EPOCH, deletes=[],
                                      expect_applied_revision=9, advance_to=42)
        self.assertEqual(denied.exception.code, "DENIED_VECTOR_PRECONDITION")
        self.assertEqual(denied.exception.fields["precondition"], "watermark_unmoved")
        self.assertEqual(self.funnel.rows(WATERMARK_ROW), [(1, 0, shard_schema.WATERMARK_EPOCH)])

    def test_a_negative_revision_is_refused_before_the_shard_is_touched(self) -> None:
        """The typed field bound: a revision is a non-negative integer, checked before BEGIN."""

        with self.funnel.wired():
            with self.assertRaises(KaizenDenied) as denied:
                vector_store.converge(CORPUS_ID, checked_at=EPOCH, deletes=[],
                                      expect_applied_revision=0, advance_to=-1)
        self.assertEqual(denied.exception.code, "DENIED_VECTOR_MUTATION_FIELD")
        self.assertEqual(self.funnel.rows(WATERMARK_ROW),
                         [(1, 0, shard_schema.WATERMARK_EPOCH)])

    def test_the_singleton_and_non_negative_checks_are_declared_by_the_table(self) -> None:
        """A second row would make "the" watermark ambiguous; a negative one is not a revision."""

        import turso

        for sql, params in ((SECOND_ROW_SQL, (EPOCH,)), (NEGATIVE_SQL, ())):
            with self.subTest(sql=sql[:40]):
                with self.assertRaises(turso.DatabaseError):
                    self.funnel.execute(sql, params)
                self.assertEqual(self.funnel.rows(WATERMARK_ROW),
                                 [(1, 0, shard_schema.WATERMARK_EPOCH)])

    def test_no_surviving_operation_lets_a_caller_name_a_table(self) -> None:
        """The stronger successor to the old whitelist test, after plan task 6.3.

        The original asked whether the whitelist refused ``sqlite_master``; a whitelist can only be
        widened wrongly, which is why ARC-064 bars the caller-chosen identifier outright rather than
        bounding it. There is now no field to put a table name in: the request is either refused for
        an unknown operation, or the name is simply not read and the funnel runs its own statement.
        """
        with self.funnel.wired():
            retired = self.funnel.service.handle({
                "op": "vector/table-read", "protocol": vector_funnel.FUNNEL_PROTOCOL,
                "args": {"table": "sqlite_master"}})
            self.assertEqual(retired["code"], "DENIED_VECTOR_OP_UNKNOWN", retired)
            rows = vector_store.iter_shard_id_pages(CORPUS_ID, scope="line")
            self.assertEqual(list(rows), [])
        self.assertEqual(self.funnel.rows(WATERMARK_ROW), [(1, 0, shard_schema.WATERMARK_EPOCH)])
