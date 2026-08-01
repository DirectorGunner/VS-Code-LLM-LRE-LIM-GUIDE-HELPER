"""Core-lane coverage of ``prepare_vector_build``, the largest of the converted table_write bodies.

By the 3.7 conversion table this one body commits an assertion, both profile plans, the calibration
rewrite, the capacity projection, two expected-count writes, and the build-control write in a single
transaction -- and it was the only converted body with no test of any kind: ``grep -rn
prepare_vector_build tests/`` returned one docstring mention and nothing else. What is proved here is
what the batch LEAVES BEHIND, because a batch that assembles the right statements in the wrong order,
binds the wrong parameters, or loses the calibration row it is supposed to preserve is invisible to
the atomicity drills.

The control plane is ``FakeControlDatabase``; the shard is a real ``FunnelService`` over a throwaway
file. ``VECTORS_ROOT`` is redirected at the test root so the free-space probe never reaches the live
vector plane.
"""

from __future__ import annotations

import sqlite3
import unittest
from contextlib import contextmanager
from typing import Any, Iterator
from unittest import mock

from kaizen_components.vector_funnel import FUNNEL_PROTOCOL
from tests._fixture_isolation import (
    assert_no_violations,
    clear_violations,
    control_db_fixture,
    temp_test_root,
)
from tests.vector_atomicity_cases.support import (
    CORPUS_ID,
    FakeControlDatabase,
    InProcessFunnel,
    seed_build_control,
    seed_profile,
)

LINE_SHAS = ("e" * 64, "f" * 64)
REVISION = 7


class _ProjectionPlane:
    """A throwaway control database standing in for ``db.write_tx`` / ``db.read_retry``.

    Built by ``control_db_fixture`` from the engine's own DDL, so the projection's statements run
    against the real declared ``code_vector_status_projection`` table rather than an approximation.
    """

    def __init__(self, root: Any) -> None:
        self.path = control_db_fixture(root, "prepare-projection-control.db")
        self.conn = sqlite3.connect(str(self.path), isolation_level=None)

    def write_tx(self, operation: Any, **_kwargs: Any) -> Any:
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

    def close(self) -> None:
        self.conn.close()


class PrepareVectorBuildTest(unittest.TestCase):
    """One pass over ``prepare_vector_build``: what it commits, what it refuses, what it resumes."""

    def setUp(self) -> None:
        from kaizen_components import vector_store

        clear_violations()
        self.addCleanup(assert_no_violations)
        root = temp_test_root("kaizen-vector-prepare-")
        self.root = root.__enter__()
        self.addCleanup(root.__exit__, None, None, None)
        self.funnel = InProcessFunnel(self.root)
        self.addCleanup(self.funnel.close)
        self.control = FakeControlDatabase(revision=REVISION, line_shas=LINE_SHAS)
        self.addCleanup(self.control.close)
        # No funnel is PUBLISHED for this fixture -- ``vector_store.request`` is rebound directly,
        # and nothing writes a runtime identity under the test root. Left unpatched,
        # ``funnel_is_live`` resolves the corpus row through ``db.fetch_one``, which reaches the
        # live control database whenever ``KAIZEN_REPO_ROOT`` is unset. Pinned to the fixture's own
        # truth here; ``_no_start_plane`` raises it for the one case that needs a live funnel.
        live = mock.patch.object(vector_store, "funnel_is_live", return_value=False)
        live.start()
        self.addCleanup(live.stop)

    # --- harness ---------------------------------------------------------

    def _prepare(self, *, before_write: Any = None, **kwargs: Any) -> dict[str, object]:
        """Run the real ``prepare_vector_build`` against the throwaway shard and control plane.

        ``before_write`` runs once, immediately before the typed ``vector/build-prepare`` mutation
        reaches the funnel, which is how the in-transaction precondition is reached
        deterministically: it models another operation moving the build control between this
        caller's read and its commit.
        """
        from kaizen_components import vector_registry, vector_store
        from kaizen_components.code_vectors import profiles

        fired: list[bool] = []

        def request(corpus_id: str, op: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
            if before_write is not None and op == "vector/build-prepare" and not fired:
                fired.append(True)
                before_write()
            return self.funnel.service.handle({"op": op, "args": args or {}, "protocol": FUNNEL_PROTOCOL})

        with mock.patch.object(vector_registry, "VECTORS_ROOT", self.root), \
                mock.patch.object(profiles, "read_retry", self.control.read_retry), \
                mock.patch.object(vector_store, "request", request):
            return profiles.prepare_vector_build(**kwargs)

    def _profile_row(self, scope: str) -> tuple[Any, ...] | None:
        rows = self.funnel.rows(
            f"SELECT profile_key,profile_id,state,expected_vector_count,committed_vector_count "
            f"FROM code_vector_{scope}_profiles"
        )
        return rows[0] if rows else None

    def _control_row(self) -> tuple[Any, ...] | None:
        rows = self.funnel.rows(
            "SELECT state,file_profile_key,line_profile_key,fenced_inventory_revision,lease_token "
            "FROM code_vector_build_control WHERE control_id=1"
        )
        return rows[0] if rows else None

    # --- the committed batch ---------------------------------------------

    def test_it_commits_both_profiles_the_calibration_the_projection_and_the_lease(self) -> None:
        """One transaction leaves every part of the prepared build behind, or none of it."""

        from kaizen_components.code_vectors.capacity import DEFAULT_LAYOUT
        from kaizen_components.code_vectors.profiles import _profile_spec

        prepared = self._prepare()

        self.assertEqual(prepared["status"], "OK")
        self.assertEqual(prepared["fenced_inventory_revision"], REVISION)
        self.assertTrue(prepared["lease_token"])

        for scope, expected in (("file", 1), ("line", len(LINE_SHAS))):
            with self.subTest(scope=scope):
                row = self._profile_row(scope)
                self.assertIsNotNone(row, f"{scope} profile was not created")
                key, profile_id, state, expected_count, committed = row
                self.assertEqual(key, 1)
                self.assertEqual(
                    profile_id,
                    _profile_spec(scope, prepared[f"{scope}_profile"]["generator_revision"])["profile_id"],
                )
                self.assertEqual(state, "building")
                self.assertEqual(expected_count, expected, "expected_vector_count is whole-corpus")
                self.assertEqual(committed, 0)

        calibration = self.funnel.rows(
            "SELECT storage_layout_id,baseline_sample_vector_count,local_sample_vector_count,"
            "calibration_version FROM code_vector_storage_calibration"
        )
        self.assertEqual(len(calibration), 1)
        self.assertEqual(calibration[0][0], DEFAULT_LAYOUT)
        self.assertEqual(calibration[0][2], 0, "no local sample has been taken yet")

        projection = self.funnel.rows(
            "SELECT projection_sha256,eligible_vector_count,state FROM code_vector_capacity_projection"
        )
        self.assertEqual(len(projection), 1)
        capacity = prepared["capacity"]
        self.assertEqual(projection[0][0], capacity["projection_sha256"])
        self.assertEqual(projection[0][1], 1 + len(LINE_SHAS))
        self.assertEqual(projection[0][2], capacity["state"])

        self.assertEqual(
            self._control_row(),
            ("building", 1, 1, REVISION, prepared["lease_token"]),
        )

    def test_the_calibration_rewrite_preserves_a_local_sample_it_did_not_take(self) -> None:
        """The row is rewritten from the values the same transaction is about to leave behind."""

        from kaizen_components.code_vectors.capacity import DEFAULT_LAYOUT

        self.funnel.execute(
            "INSERT OR REPLACE INTO code_vector_storage_calibration "
            "(storage_layout_id,storage_type,dimensions,raw_bytes_per_vector,"
            "baseline_sample_vector_count,baseline_allocated_page_bytes,baseline_peak_transient_bytes,"
            "local_sample_vector_count,local_allocated_page_bytes,local_peak_transient_bytes,"
            "calibration_version,last_checked) VALUES (?,'float32',4096,1,1,1,1,?,?,?,1,'x')",
            (DEFAULT_LAYOUT, 25, 4096, 512),
        )
        self._prepare()
        self.assertEqual(
            self.funnel.rows(
                "SELECT local_sample_vector_count,local_allocated_page_bytes,"
                "local_peak_transient_bytes FROM code_vector_storage_calibration"),
            [(25, 4096, 512)],
        )

    # --- the refusals -----------------------------------------------------

    def test_a_live_lease_this_caller_does_not_hold_is_refused_before_anything_is_written(self) -> None:
        from kaizen_components.denials import KaizenDenied

        seed_profile(self.funnel, "file", 4, "building", profile_sha256="a" * 64)
        seed_profile(self.funnel, "line", 4, "building", profile_sha256="b" * 64)
        seed_build_control(self.funnel, "building", key=4, revision=REVISION)

        with self.assertRaises(KaizenDenied) as raised:
            self._prepare()
        self.assertEqual(raised.exception.code, "DENIED_Q12_BUILD_LEASE_ACTIVE")
        self.assertEqual(self._control_row(), ("building", 4, 4, REVISION, "lease"))
        self.assertEqual(
            self.funnel.value("SELECT COUNT(*) FROM code_vector_capacity_projection"), 0)

    def test_a_build_control_that_moved_under_the_read_rolls_the_whole_batch_back(self) -> None:
        """The leading assertion is what makes the read safe; a lost race writes NOTHING."""

        from kaizen_components.denials import KaizenDenied

        def move_the_control() -> None:
            self.funnel.execute(
                "UPDATE code_vector_build_control SET state='interrupted',"
                "last_error_code='MOVED_UNDER_THE_READ' WHERE control_id=1")

        with self.assertRaises(KaizenDenied) as raised:
            self._prepare(before_write=move_the_control)
        self.assertEqual(raised.exception.code, "DENIED_Q12_VECTOR_STATE_CHANGED")
        self.assertIsNone(self._profile_row("file"), "a rolled-back batch left a profile behind")
        self.assertIsNone(self._profile_row("line"), "a rolled-back batch left a profile behind")
        self.assertEqual(
            self.funnel.value("SELECT COUNT(*) FROM code_vector_capacity_projection"), 0)
        self.assertEqual(
            self.funnel.value("SELECT COUNT(*) FROM code_vector_storage_calibration"), 0)
        self.assertEqual(self._control_row()[0], "interrupted")

    def test_an_invalid_model_revision_is_refused_before_the_shard_is_reached(self) -> None:
        from kaizen_components.denials import KaizenDenied

        with self.assertRaises(KaizenDenied) as raised:
            self._prepare(revision="not-a-snapshot")
        self.assertEqual(raised.exception.code, "DENIED_Q12_MODEL_REVISION")
        self.assertIsNone(self._profile_row("file"))

    # --- resume -----------------------------------------------------------

    def test_the_same_build_resumes_on_its_own_lease_token_without_minting_a_new_one(self) -> None:
        """A resumed run keeps the live lease; the profiles it re-plans are pinned by assertion."""

        first = self._prepare()
        token = str(first["lease_token"])
        again = self._prepare(existing_lease_token=token)
        self.assertEqual(again["lease_token"], token)
        self.assertEqual(self._control_row(), ("building", 1, 1, REVISION, token))
        self.assertEqual(
            self.funnel.value("SELECT COUNT(*) FROM code_vector_file_profiles"), 1,
            "a resume created a second profile instead of re-planning the first",
        )

    def test_the_corpus_it_speaks_to_is_the_code_vectors_shard(self) -> None:
        """Pins the corpus id the batch is addressed to, which no other assertion here would catch."""

        seen: list[str] = []
        from kaizen_components import vector_registry, vector_store
        from kaizen_components.code_vectors import profiles

        def request(corpus_id: str, op: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
            seen.append(corpus_id)
            return self.funnel.service.handle({"op": op, "args": args or {}, "protocol": FUNNEL_PROTOCOL})

        with mock.patch.object(vector_registry, "VECTORS_ROOT", self.root), \
                mock.patch.object(profiles, "read_retry", self.control.read_retry), \
                mock.patch.object(vector_store, "request", request):
            profiles.prepare_vector_build()
        self.assertEqual(set(seen), {CORPUS_ID})

    # --- the no-start status projection (task 7.1) ------------------------

    @contextmanager
    def _no_start_plane(self) -> Iterator[_ProjectionPlane]:
        """A live funnel and a throwaway control plane, so ``project`` runs for real.

        Everything the projection touches is redirected at this test's own files: the shard read is
        the in-process funnel ``_prepare`` already wires, and the control write lands in a database
        ``control_db_fixture`` built from the engine's own DDL.
        """

        from kaizen_components import vector_registry, vector_store
        from kaizen_components.code_vectors import status_projection

        plane = _ProjectionPlane(self.root)
        self.addCleanup(plane.close)
        with mock.patch.object(status_projection, "write_tx", plane.write_tx), \
                mock.patch.object(status_projection, "read_retry", plane.read_retry), \
                mock.patch.object(vector_store, "funnel_is_live", return_value=True), \
                mock.patch.object(vector_registry, "corpus_row",
                                  return_value={"corpus_id": CORPUS_ID, "corpus_type": "code"}), \
                mock.patch.object(vector_registry, "shard_file", return_value=self.funnel.path):
            yield plane

    def test_the_leased_build_it_commits_is_visible_to_the_no_start_status_read(self) -> None:
        """The lease is taken HERE, and a status read that starts no funnel must be able to see it.

        ``vector_update`` projects only after generation finishes (``generation.py:600``), and two of
        its denials -- ``DENIED_Q12_SCOPE_EMPTY`` and ``DENIED_Q12_CAPACITY_APPROVAL_REQUIRED`` --
        raise between this commit and that call. A build holding a lease is exactly the state ARC-063
        makes the projection for, so this transition owns its own projection rather than borrowing
        the caller's.
        """

        from kaizen_components.code_vectors import status_projection

        with self._no_start_plane():
            prepared = self._prepare()
            payload = status_projection.read(CORPUS_ID)

        self.assertTrue(payload["evaluated"], payload)
        self.assertEqual(payload["source"], "build")
        self.assertEqual(payload["build"]["state"], "building")
        self.assertTrue(payload["build"]["is_building"], payload)
        self.assertEqual(payload["build"]["fenced_inventory_revision"], REVISION)
        self.assertIsNotNone(payload["build"]["lease_expires_at"], payload)
        # The lease TOKEN is a credential and stays out of the row; its expiry is the operator fact.
        self.assertNotIn(str(prepared["lease_token"]), str(payload))

    def test_a_refused_prepare_projects_nothing_over_the_state_it_did_not_write(self) -> None:
        """A denial rolls the batch back, so there is no committed transition to record."""

        from kaizen_components.code_vectors import status_projection
        from kaizen_components.denials import KaizenDenied

        seed_profile(self.funnel, "file", 4, "building", profile_sha256="a" * 64)
        seed_profile(self.funnel, "line", 4, "building", profile_sha256="b" * 64)
        seed_build_control(self.funnel, "building", key=4, revision=REVISION)

        with self._no_start_plane():
            with self.assertRaises(KaizenDenied) as raised:
                self._prepare()
            payload = status_projection.read(CORPUS_ID)

        self.assertEqual(raised.exception.code, "DENIED_Q12_BUILD_LEASE_ACTIVE")
        self.assertFalse(payload["evaluated"], payload)
        self.assertEqual(payload["reason"], "no-projection-row")
