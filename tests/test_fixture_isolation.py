"""Fixture isolation guard, throwaway fixture factories, and crash-boundary seams (plan task 0.4).

Proof obligations, one test class each: every live data-plane anchor is refused; the refusal lands
BEFORE any open, create, or mkdir; a reparse point and an out-of-root path are refused; the refusal
survives an ``except Exception``; the factories build only under a temp test root and spawn nothing;
and each named crash boundary trips deterministically at the boundary it names.

The real ``AI/db/kaizen.db`` is never passed to a writing entry point here — a guard bug would then
destroy the live control database. Real anchors are proven through the pure-validation entry point,
and the open/create ordering is proven against a synthetic live plane built under the temp root.
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests import _fixture_isolation as fixture_isolation  # noqa: E402
from tests._crash_seams import (  # noqa: E402
    SimulatedCrash,
    kill_between_statements,
    swap_interruption,
    transport_loss,
)
from tests._fixture_isolation import (  # noqa: E402
    ENGINE_ROOT,
    LiveArtifactViolation,
    assert_no_violations,
    clear_violations,
    control_db_fixture,
    guard_mkdir,
    guard_open,
    guard_path,
    live_anchors,
    make_link,
    shard_db_fixture,
    temp_test_root,
    violations,
)

# Plan task 9.1. The consolidated fault-injection matrix is mounted here because this module already
# owns the seams every fault injection in the repository enters through, and because `core` has to
# run the matrix's binding assertions on every push -- a coverage map checked only on demand is a
# coverage map that is wrong by the time anyone reads it. The rows themselves live in
# `tests/fault_matrix_cases/matrix.py`; render them with `python -m tests.fault_matrix_cases.matrix`.
from tests.fault_matrix_cases.binding import (  # noqa: E402
    FaultMatrixForwardBindingTest,
    FaultMatrixReverseBindingTest,
    FaultMatrixShapeTest,
)

_SETTING = "INSERT OR REPLACE INTO db_settings (key, value, updated_at) VALUES ('%s', '%s', '2026-07-30T00:00:00+00:00')"


class _GuardCase(unittest.TestCase):
    """Common temp test root plus a clean violation ledger per test."""

    def setUp(self) -> None:
        clear_violations()
        self.addCleanup(clear_violations)
        manager = temp_test_root()
        self.root = manager.__enter__()
        self.addCleanup(manager.__exit__, None, None, None)


class LivePlaneRefusalTest(_GuardCase):
    def test_live_control_database_is_refused(self) -> None:
        with self.assertRaises(LiveArtifactViolation) as caught:
            guard_path(ENGINE_ROOT / "AI" / "db" / "kaizen.db", test_root=self.root)
        self.assertEqual(caught.exception.reason, "live-plane")

    def test_live_vector_shard_root_is_refused(self) -> None:
        for candidate in (
            ENGINE_ROOT / "AI" / "db" / "vectors",
            ENGINE_ROOT / "AI" / "db" / "vectors" / "code-vectors.db",
            ENGINE_ROOT / "AI" / "db" / "vectors" / "nested" / "new.db",
        ):
            with self.subTest(candidate=candidate), self.assertRaises(LiveArtifactViolation) as caught:
                guard_path(candidate, test_root=self.root)
            self.assertEqual(caught.exception.reason, "live-plane")

    def test_live_runtime_roots_are_refused(self) -> None:
        for candidate in (
            ENGINE_ROOT / "AI" / "work" / "kaizen-runtime" / "tmp" / "probe",
            ENGINE_ROOT / "AI" / "work" / "orchestration" / "vector" / "evidence" / "funnel.pid",
            ENGINE_ROOT / "AI" / "work" / "orchestration" / "runtime" / "anything",
        ):
            with self.subTest(candidate=candidate), self.assertRaises(LiveArtifactViolation) as caught:
                guard_path(candidate, test_root=self.root)
            self.assertEqual(caught.exception.reason, "live-plane")

    def test_anchor_set_follows_the_engine_tree_not_the_environment(self) -> None:
        # kaizen_components/paths.py:17-18 rebinds REPO_ROOT from KAIZEN_REPO_ROOT; the guard must not.
        with mock.patch.dict(os.environ, {"KAIZEN_REPO_ROOT": str(self.root)}):
            anchors = live_anchors()
        self.assertIn(ENGINE_ROOT / "AI" / "db" / "kaizen.db", anchors)
        self.assertIn(ENGINE_ROOT / "AI" / "db" / "vectors", anchors)
        self.assertIn(ENGINE_ROOT / "AI" / "work" / "kaizen-runtime", anchors)
        self.assertIn(ENGINE_ROOT / "AI" / "work" / "orchestration", anchors)

    def test_live_fleet_export_and_manifest_artefacts_are_refused(self) -> None:
        """The live plane is wider than plan task 0.4 named: fleet.db, exports/ and manifests/ are live too.

        ``paths.py:26,31,32`` derive all three from the same ``AI/db`` root as ``kaizen.db``. A fixture
        aimed at one of them was refused only incidentally, as ``outside-test-root``, which says nothing
        once a test declares a root that happens to contain it.
        """
        for candidate in (
            ENGINE_ROOT / "AI" / "db" / "fleet.db",
            ENGINE_ROOT / "AI" / "db" / "exports" / "20260101T000000Z" / "kaizen.db",
            ENGINE_ROOT / "AI" / "db" / "manifests" / "manifest.json",
        ):
            with self.subTest(candidate=candidate), self.assertRaises(LiveArtifactViolation) as caught:
                guard_path(candidate, test_root=self.root)
            self.assertEqual(caught.exception.reason, "live-plane")

    def test_synthetic_and_real_anchors_come_from_one_function(self) -> None:
        synthetic = live_anchors(self.root)
        real = live_anchors()
        self.assertEqual(
            [path.relative_to(self.root) for path in synthetic],
            [path.relative_to(ENGINE_ROOT) for path in real],
        )


class RefusalPrecedesFileCreationTest(_GuardCase):
    """CODEX G-04 proof: a deliberate attempt on each live path fails before opening or creating."""

    def setUp(self) -> None:
        super().setUp()
        self.plane = self.root / "synthetic-live-plane"
        (self.plane / "AI" / "db" / "vectors").mkdir(parents=True)
        (self.plane / "AI" / "work" / "kaizen-runtime").mkdir(parents=True)
        (self.plane / "AI" / "work" / "orchestration" / "vector").mkdir(parents=True)
        self.control = self.plane / "AI" / "db" / "kaizen.db"
        self.control.write_bytes(b"live control bytes")

    def _refuse(self, call) -> None:
        with self.assertRaises(LiveArtifactViolation) as caught:
            call()
        self.assertEqual(caught.exception.reason, "live-plane")

    def test_truncating_open_of_the_control_database_never_reaches_open(self) -> None:
        self._refuse(lambda: guard_open(
            self.control, "wb", test_root=self.plane, live_plane_root=self.plane,
        ))
        self.assertEqual(self.control.read_bytes(), b"live control bytes")

    def test_creating_a_shard_under_the_vectors_root_never_reaches_create(self) -> None:
        target = self.plane / "AI" / "db" / "vectors" / "probe.db"
        self._refuse(lambda: guard_open(target, "xb", test_root=self.plane, live_plane_root=self.plane))
        self.assertFalse(target.exists())

    def test_creating_a_runtime_artefact_never_reaches_create(self) -> None:
        for target in (
            self.plane / "AI" / "work" / "kaizen-runtime" / "probe.json",
            self.plane / "AI" / "work" / "orchestration" / "vector" / "evidence" / "funnel.pid",
        ):
            with self.subTest(target=target):
                self._refuse(lambda: guard_open(
                    target, "w", test_root=self.plane, live_plane_root=self.plane,
                ))
                self.assertFalse(target.exists())

    def test_mkdir_under_a_live_root_never_reaches_mkdir(self) -> None:
        target = self.plane / "AI" / "db" / "vectors" / "new-corpus"
        self._refuse(lambda: guard_mkdir(target, test_root=self.plane, live_plane_root=self.plane))
        self.assertFalse(target.exists())

    def test_a_benign_path_under_the_test_root_still_opens(self) -> None:
        target = self.plane / "AI" / "work" / "scratch" / "ok.txt"
        guard_mkdir(target.parent, test_root=self.plane, live_plane_root=self.plane, parents=True)
        with guard_open(target, "w", test_root=self.plane, live_plane_root=self.plane) as handle:
            handle.write("fine")
        self.assertEqual(target.read_text(encoding="utf-8"), "fine")
        assert_no_violations()


class OutOfRootRefusalTest(_GuardCase):
    def test_absolute_path_outside_the_declared_root_is_refused(self) -> None:
        with self.assertRaises(LiveArtifactViolation) as caught:
            guard_path(ENGINE_ROOT / "kaizen.py", test_root=self.root)
        self.assertEqual(caught.exception.reason, "outside-test-root")

    def test_parent_traversal_out_of_the_declared_root_is_refused(self) -> None:
        with self.assertRaises(LiveArtifactViolation) as caught:
            guard_path(self.root / "sub" / ".." / ".." / "escape.txt", test_root=self.root)
        self.assertEqual(caught.exception.reason, "outside-test-root")

    def test_sibling_of_the_declared_root_is_refused(self) -> None:
        with self.assertRaises(LiveArtifactViolation) as caught:
            guard_path(self.root.parent / f"{self.root.name}-sibling", test_root=self.root)
        self.assertEqual(caught.exception.reason, "outside-test-root")

    def test_the_declared_root_itself_and_its_descendants_are_allowed(self) -> None:
        self.assertEqual(guard_path(self.root, test_root=self.root), Path(os.path.abspath(self.root)))
        deep = self.root / "a" / "b" / "c.txt"
        self.assertEqual(guard_path(deep, test_root=self.root), Path(os.path.abspath(deep)))

    def test_a_live_test_root_is_itself_refused(self) -> None:
        with self.assertRaises(LiveArtifactViolation) as caught:
            guard_path(ENGINE_ROOT / "AI" / "db" / "x", test_root=ENGINE_ROOT / "AI" / "db")
        self.assertEqual(caught.exception.reason, "live-plane")


class ReparsePointRefusalTest(_GuardCase):
    def setUp(self) -> None:
        super().setUp()
        self.target = self.root / "physical"
        self.target.mkdir()
        self.link = self.root / "link"
        if not make_link(self.link, self.target):
            self.skipTest("this filesystem cannot create a directory link or junction")

    def test_the_link_itself_is_refused(self) -> None:
        with self.assertRaises(LiveArtifactViolation) as caught:
            guard_path(self.link, test_root=self.root)
        self.assertEqual(caught.exception.reason, "reparse-point")

    def test_a_path_traversing_the_link_is_refused(self) -> None:
        with self.assertRaises(LiveArtifactViolation) as caught:
            guard_open(self.link / "through.txt", "w", test_root=self.root)
        self.assertEqual(caught.exception.reason, "reparse-point")
        self.assertFalse((self.target / "through.txt").exists())

    def test_a_link_out_of_the_test_root_is_refused(self) -> None:
        # The link target is a second throwaway root, never the live tree: a test that junctions
        # into AI/work is one rmtree-behaviour change away from deleting it.
        with temp_test_root(prefix="kaizen-link-target-") as elsewhere:
            escape = self.root / "escape"
            if not make_link(escape, elsewhere):
                self.skipTest("this filesystem cannot create a directory link or junction")
            with self.assertRaises(LiveArtifactViolation) as caught:
                guard_path(escape / "anything", test_root=self.root)
            self.assertEqual(caught.exception.reason, "reparse-point")

    def test_a_linked_test_root_is_refused(self) -> None:
        with self.assertRaises(LiveArtifactViolation) as caught:
            guard_path(self.link / "child", test_root=self.link)
        self.assertEqual(caught.exception.reason, "reparse-point")


class RefusalIsDetectableTest(_GuardCase):
    def test_an_except_exception_handler_cannot_swallow_the_refusal(self) -> None:
        def swallowing_caller() -> str:
            try:
                guard_path(ENGINE_ROOT / "AI" / "db" / "kaizen.db", test_root=self.root)
            except Exception:  # noqa: BLE001 -- the point of the test
                return "swallowed"
            return "allowed"

        with self.assertRaises(LiveArtifactViolation):
            swallowing_caller()
        self.assertFalse(issubclass(LiveArtifactViolation, Exception))

    def test_every_refusal_is_recorded_even_when_caught(self) -> None:
        try:
            guard_path(ENGINE_ROOT / "AI" / "db" / "kaizen.db", test_root=self.root)
        except LiveArtifactViolation:
            pass
        recorded = violations()
        self.assertEqual(len(recorded), 1)
        self.assertIn("live-plane", recorded[0])
        with self.assertRaises(AssertionError):
            assert_no_violations()


class RefusedTempRootTest(_GuardCase):
    """A refused throwaway root must be removed, not left on disk (R8-2)."""

    def test_a_refused_temp_root_is_removed_before_the_refusal_propagates(self) -> None:
        """``mkdtemp`` runs before the refusal, so the refusal owes the directory it already created.

        The refusal is real whenever the platform temp dir sits inside a live anchor -- which is the
        default outside the canonical runner, because ``paths.ensure_runtime_dirs`` points TEMP at
        ``AI/work/kaizen-runtime/tmp`` (``paths.py:56-64``). The anchor set is redirected here rather
        than the temp dir so no directory is ever created inside the real runtime root.
        """
        created: list[str] = []
        real_mkdtemp = tempfile.mkdtemp

        def recording(*args: object, **kwargs: object) -> str:
            path = real_mkdtemp(*args, **kwargs)  # type: ignore[arg-type]
            created.append(path)
            return path

        anchor = Path(os.path.realpath(tempfile.gettempdir()))
        with mock.patch.object(fixture_isolation.tempfile, "mkdtemp", recording), \
                mock.patch.object(fixture_isolation, "live_anchors", return_value=(anchor,)):
            with self.assertRaises(LiveArtifactViolation) as caught:
                with temp_test_root(prefix="kaizen-refused-root-"):
                    self.fail("a refused test root must never be yielded")
        self.assertEqual(caught.exception.reason, "live-plane")
        self.assertEqual(len(created), 1)
        self.assertFalse(os.path.lexists(created[0]), f"refused test root leaked: {created[0]}")


class FixtureFactoryTest(_GuardCase):
    def test_control_fixture_is_a_real_stamped_control_database_outside_the_live_plane(self) -> None:
        path = control_db_fixture(self.root)
        self.assertTrue(path.is_file())
        self.assertEqual(os.path.commonpath((str(self.root), str(path))), str(self.root))
        self.assertNotEqual(
            os.path.commonpath((str(ENGINE_ROOT / "AI" / "db"), str(path))),
            str(ENGINE_ROOT / "AI" / "db"),
        )
        conn = sqlite3.connect(str(path))
        try:
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            stamped = conn.execute(
                "SELECT schema_version, manifest_hash FROM schema_version WHERE id = 'current'"
            ).fetchone()
            self.assertIsNotNone(stamped)
            self.assertGreaterEqual(int(stamped[0]), 1)
            self.assertTrue(stamped[1])
            corpora = {row[0] for row in conn.execute("SELECT corpus_id FROM vector_corpora").fetchall()}
            self.assertEqual(corpora, {"code-vectors", "evidence"})
        finally:
            conn.close()

    def test_shard_fixtures_carry_the_engine_shard_schema(self) -> None:
        for corpus_type, table in (("evidence", "chunk_embeddings"), ("code", "code_vector_build_control")):
            with self.subTest(corpus_type=corpus_type):
                path = shard_db_fixture(self.root, corpus_type)
                self.assertTrue(path.is_file())
                self.assertEqual(os.path.commonpath((str(self.root), str(path))), str(self.root))
                import turso

                conn = turso.connect(str(path), isolation_level=None)
                try:
                    names = {
                        str(row[0])
                        for row in conn.execute("SELECT name FROM sqlite_master").fetchall()
                    }
                    self.assertIn(table, names)
                finally:
                    conn.close()

    def test_factories_refuse_a_live_destination(self) -> None:
        for factory in (
            lambda: control_db_fixture(ENGINE_ROOT / "AI" / "db"),
            lambda: shard_db_fixture(ENGINE_ROOT / "AI" / "db" / "vectors", "evidence"),
        ):
            with self.subTest(factory=factory), self.assertRaises(LiveArtifactViolation) as caught:
                factory()
            self.assertEqual(caught.exception.reason, "live-plane")

    def test_building_fixtures_starts_no_process(self) -> None:
        with mock.patch.object(subprocess, "Popen", side_effect=AssertionError("fixture spawned a process")):
            control_db_fixture(self.root)
            shard_db_fixture(self.root, "evidence")
        stragglers = [
            str(path)
            for path in self.root.rglob("*")
            if path.name in {"funnel.pid", "control.addr", "control.sock", "funnel.token"}
        ]
        self.assertEqual(stragglers, [])


class CrashSeamTest(_GuardCase):
    def test_kill_between_statements_stops_at_the_named_statement(self) -> None:
        path = control_db_fixture(self.root)
        conn = sqlite3.connect(str(path), isolation_level=None)
        self.addCleanup(conn.close)
        killer = kill_between_statements(conn, boundary="settings-write", after=2, match="INSERT")
        killer.execute(_SETTING % ('a', '1'))
        with self.assertRaises(SimulatedCrash) as caught:
            killer.execute(_SETTING % ('b', '2'))
        self.assertEqual(caught.exception.boundary, "settings-write")
        self.assertEqual(caught.exception.ordinal, 2)
        rows = {row[0] for row in conn.execute("SELECT key FROM db_settings").fetchall()}
        self.assertIn("a", rows)
        self.assertNotIn("b", rows)

    def test_kill_between_statements_escapes_the_write_transaction_retry(self) -> None:
        from kaizen_components.db_retry import with_retry

        path = control_db_fixture(self.root)
        opened: list = []

        def connect():
            conn = sqlite3.connect(str(path), isolation_level=None)
            opened.append(conn)
            return kill_between_statements(conn, boundary="mid-tx", after=2, match="INSERT")

        def operation(conn, _attempt):
            conn.execute(_SETTING % ('first', '1'))
            conn.execute(_SETTING % ('second', '2'))

        with self.assertRaises(SimulatedCrash):
            with_retry(connect, operation)
        self.assertEqual(len(opened), 1, "a crash must not be retried as a transient fault")
        conn = sqlite3.connect(str(path))
        self.addCleanup(conn.close)
        rows = {row[0] for row in conn.execute("SELECT key FROM db_settings").fetchall()}
        self.assertNotIn("first", rows)
        self.assertNotIn("second", rows)

    def test_transport_loss_trips_at_the_named_request(self) -> None:
        from kaizen_components.orchestration import loopback

        calls: list[dict] = []
        with mock.patch.object(loopback, "send_request", lambda *a, **k: calls.append(k) or {"status": "OK"}):
            with transport_loss(boundary="funnel-reply", after=2) as boundary:
                self.assertEqual(loopback.send_request(Path("."), Path("."), {}), {"status": "OK"})
                with self.assertRaises(ConnectionError) as caught:
                    loopback.send_request(Path("."), Path("."), {})
        self.assertIn("funnel-reply", str(caught.exception))
        self.assertTrue(boundary.tripped)
        self.assertEqual(boundary.arrivals, 2)
        self.assertEqual(len(calls), 1)

    def test_swap_interruption_leaves_the_documented_intermediate_state(self) -> None:
        shard = self.root / "shard.db"
        replacement = self.root / "replacement.db"
        shard.write_bytes(b"old")
        replacement.write_bytes(b"new")
        retired = self.root / "shard.db.retired"
        with self.assertRaises(SimulatedCrash) as caught:
            with swap_interruption(boundary="shard-swap", scope=self.root, phase="before_install"):
                os.rename(shard, retired)
                os.rename(replacement, shard)
        self.assertEqual(caught.exception.boundary, "shard-swap")
        self.assertFalse(shard.exists())
        self.assertEqual(retired.read_bytes(), b"old")
        self.assertEqual(replacement.read_bytes(), b"new")

    def test_swap_interruption_ignores_renames_outside_its_scope(self) -> None:
        inner = self.root / "scoped"
        inner.mkdir()
        outside = self.root / "outside.txt"
        outside.write_bytes(b"x")
        with swap_interruption(boundary="scoped-swap", scope=inner, phase="before_retire") as boundary:
            os.rename(outside, self.root / "outside-moved.txt")
            self.assertFalse(boundary.tripped)
            self.assertEqual(boundary.arrivals, 0)


if __name__ == "__main__":
    unittest.main()
