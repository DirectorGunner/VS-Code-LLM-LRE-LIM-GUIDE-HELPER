"""Proof for plan task 5.4: ``reconcile_derived()`` is the Q11 to Q12 convergence AUTHORITY.

D-01 (``Opus5_Resolutions_for_Ultimate_Fix_Plan.md:74-143``) rejected a leased outbox on correctness
and put a bounded, idempotent, state-derived sweep in its place. What makes that sound is that every
effect class is re-derivable from durable control state at any time — so no event has to survive a
crash, an abandoned apply, or an asymmetric restore. These cases prove exactly that, one obligation
per class:

* **Orphan line ids.** Re-derivable only because task 5.1 made ``line_id`` monotonic
  (``code_line_audit_schema.py:12``): a retired id is never reissued, so "a shard ``line_id`` with no
  control row is an orphan" is sound forever. One sweep removes it and a rerun is a no-op.
* **File status.** ``code_vector_file_status.source_sha256`` versus
  ``verification_code_files.content_sha256``, and a status row whose owner is gone from control.
* **Payload without status.** Per ``(profile_key, file_id)``, the shape ``integrity.py:230-239``
  reports — a file-id-level repair would leave a violation the scanner keeps raising and the sweep
  can never clear, which would put the AUTHORITY and the scanner in permanent disagreement.
* **The interrupt fact.** ``code_vector_build_control.fenced_inventory_revision`` against the control
  revision, the leg ``integrity.py:334-336`` already reports. Repaired with **no durable event
  present**, which is asserted here rather than assumed.

Two bounds are the reason this can run on a covered corpus at all, and both are tested as bounds
rather than described:

* **Frequency** — the shard-side watermark (task 5.3). ``applied == revision`` short-circuits, and a
  converged corpus issues ZERO delete statements. The assertion is made on the statements that
  actually crossed the funnel, not on the sweep's own report of itself.
* **Payload** — 3.6's ``vector_store.iter_shard_id_pages``. The sweep folds each page into deletes
  instead of accumulating an id set, so a corpus larger than one loopback frame still converges.

The crash seams use ``tests/_crash_seams.py`` and are named for the DURABLE STATE each one leaves,
because that state is the whole input to the next sweep: control not committed; control committed
with the fast-path apply lost in transport; the funnel transaction torn mid-batch; and the deletes
landed with the watermark not yet stamped.
"""

from __future__ import annotations

import unittest
from typing import Any
from unittest import mock

from kaizen_components import vector_registry, vector_store
from kaizen_components.code_vectors import maintenance
from kaizen_components.denials import KaizenDenied
from kaizen_components.vector_funnel import FUNNEL_PROTOCOL, MUTATION_SCHEMA_VERSION
from tests._crash_seams import SimulatedCrash, transport_loss
# The isolated Q11 plane 5.2 built for the inline apply. Reused rather than duplicated: the audit-end
# sweep is the same seam from the other side, and a second copy of the fixture would drift from it.
from tests.shard_maintenance_cases.inline_apply import _InlineMaintenanceFixture
from tests._fixture_isolation import (
    assert_no_violations,
    clear_violations,
    guard_mkdir,
    guard_path,
    temp_test_root,
)
from tests.vector_atomicity_cases.support import (
    CORPUS_ID,
    EPOCH,
    FakeControlDatabase,
    InProcessFunnel,
    seed_build_control,
    seed_profile,
)

STAMP = "2026-07-31T12:00:00+00:00"
SOURCE_SHA = "f" * 64
OTHER_SHA = "e" * 64
PROFILE_SHA = "a" * 64
WATERMARK_ROW = (
    "SELECT last_applied_inventory_revision FROM code_vector_maintenance_state WHERE state_id=1"
)


def seed_status(funnel: InProcessFunnel, profile_key: int, file_id: int, sha: str) -> None:
    """One ``code_vector_file_status`` row in the shape the build lane writes."""
    funnel.execute(
        "INSERT INTO code_vector_file_status (profile_key,file_id,source_sha256,token_count,"
        "context_limit,state,last_checked) VALUES (?,?,?,4,32768,'ready',?)",
        (profile_key, file_id, sha, EPOCH),
    )


def seed_file_vector(funnel: InProcessFunnel, profile_key: int, file_id: int) -> None:
    funnel.execute(
        "INSERT INTO code_vector_file_f32 (profile_key,file_id,vector) VALUES (?,?,?)",
        (profile_key, file_id, b"\x00\x00\x00\x00"),
    )


def seed_line_vector(funnel: InProcessFunnel, profile_key: int, line_id: int) -> None:
    funnel.execute(
        "INSERT INTO code_vector_line_f32 (profile_key,line_id,vector) VALUES (?,?,?)",
        (profile_key, line_id, b"\x00\x00\x00\x00"),
    )


class _SweepFixture:
    """A real ``FunnelService`` over a throwaway shard plus a throwaway control plane.

    The control plane is ``FakeControlDatabase``, whose three tables are exactly the authority the
    sweep consults: ``verification_code_inventory_state``, ``verification_code_files`` and
    ``verification_code_lines``. Rows are edited directly afterwards so each case can state the
    control fact it is about in one line.
    """

    funnel: InProcessFunnel
    control: FakeControlDatabase

    def setUp(self) -> None:  # noqa: N802 -- unittest protocol
        clear_violations()
        self.addCleanup(assert_no_violations)
        root = temp_test_root("kaizen-reconcile-derived-")
        self.root = root.__enter__()
        self.addCleanup(root.__exit__, None, None, None)
        self.funnel = InProcessFunnel(self.root)
        self.addCleanup(self.funnel.close)
        self.sent: list[dict[str, Any]] = []

    def control_plane(self, *, revision: int = 1, lines: int = 5) -> FakeControlDatabase:
        control = FakeControlDatabase(revision=revision, file_sha=SOURCE_SHA,
                                      line_shas=(SOURCE_SHA,) * lines)
        self.addCleanup(control.close)
        self.control = control
        return control

    def wired(self):
        """Route ``vector_store`` at this funnel and record every mutation it is asked to perform.

        The recording is what makes "a converged corpus issues ZERO delete statements" a proof about
        the wire rather than about the sweep's own report of itself. Since plan task 6.2 the sweep's
        writes are typed operations rather than SQL batches, so what is recorded is the typed
        request — the delete SPECS and the tail fields — not a statement list.
        """
        service = self.funnel.service
        sent = self.sent

        def request(corpus_id: str, op: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
            payload = args or {}
            if op in ("vector/converge", "vector/maintenance-apply"):
                sent.append({"op": op, **payload})
            return service.handle({"op": op, "args": payload, "protocol": FUNNEL_PROTOCOL})

        return mock.patch.object(vector_store, "request", request)

    def sweep(self, **keywords: Any) -> dict[str, Any]:
        """Run the sweep with the corpus registry and the control plane both supplied here."""
        from kaizen_components import db

        with mock.patch.object(db, "read_retry", self.control.read_retry), \
                mock.patch.object(vector_registry, "corpus_row", return_value={"corpus_id": CORPUS_ID}), \
                mock.patch.object(vector_registry, "shard_file", return_value=self.funnel.path), \
                self.wired():
            return maintenance.reconcile_derived(checked_at=STAMP, **keywords)

    # --- observations ----------------------------------------------------

    def delete_statements(self) -> list[str]:
        """Every typed delete the sweep put on the wire, as ``<kind>:<storage>``."""
        return [f"{entry['kind']}:{entry.get('storage')}"
                for request in self.sent
                for entry in (request.get("deletes") or [])]

    def line_ids(self) -> set[int]:
        return {int(row[0]) for row in self.funnel.rows("SELECT line_id FROM code_vector_line_f32")}

    def file_vector_pairs(self) -> set[tuple[int, int]]:
        return {(int(row[0]), int(row[1])) for row in
                self.funnel.rows("SELECT profile_key,file_id FROM code_vector_file_f32")}

    def status_pairs(self) -> set[tuple[int, int]]:
        return {(int(row[0]), int(row[1])) for row in
                self.funnel.rows("SELECT profile_key,file_id FROM code_vector_file_status")}

    def watermark(self) -> int:
        return int(self.funnel.value(WATERMARK_ROW))


class ReconcileDerivedLegsTest(_SweepFixture, unittest.TestCase):
    """One case per effect class D-01's inferability analysis names."""

    def test_an_orphan_line_vector_is_removed_by_one_sweep_and_a_rerun_is_a_no_op(self) -> None:
        """The obligation the monotonic allocator (5.1) exists to make sound.

        Line 3 is retired from control and its revision advances. The shard still holds its vector,
        and with ``line_id`` never reissued the set-difference is a permanent, re-derivable fact —
        no event has to have survived for the sweep to find it.
        """
        control = self.control_plane(revision=1, lines=5)
        for line_id in range(1, 6):
            seed_line_vector(self.funnel, 1, line_id)
        control.conn.execute("DELETE FROM verification_code_lines WHERE line_id=3")
        control.conn.execute("UPDATE verification_code_inventory_state SET inventory_revision=2")
        control.conn.commit()

        first = self.sweep()
        self.assertEqual(first["state"], "swept", first)
        self.assertEqual(first["orphan_line_ids"], 1, first)
        self.assertEqual(self.line_ids(), {1, 2, 4, 5})
        self.assertEqual(self.watermark(), 2, first)
        self.assertIs(first["watermark_advanced"], True, first)

        self.sent.clear()
        second = self.sweep()
        self.assertEqual(second["state"], "converged", second)
        self.assertEqual(self.delete_statements(), [], "the rerun re-issued a delete")
        self.assertEqual(self.line_ids(), {1, 2, 4, 5})

    def test_the_file_status_leg_repairs_a_source_mismatch_and_a_missing_owner(self) -> None:
        """Both halves of ``integrity.py:221-229``, repaired from state with NO durable event.

        File 1 is still in control but its content hash moved; file 9 is gone from control entirely.
        Nothing recorded either fact — the sweep re-derives both from the two authorities.
        """
        control = self.control_plane(revision=1, lines=2)
        seed_status(self.funnel, 1, 1, OTHER_SHA)
        seed_file_vector(self.funnel, 1, 1)
        seed_status(self.funnel, 1, 9, SOURCE_SHA)
        seed_file_vector(self.funnel, 1, 9)
        control.conn.execute("UPDATE verification_code_inventory_state SET inventory_revision=4")
        control.conn.commit()
        self.assertEqual(self._event_tables(), [], "a durable event table exists; the sweep must not need one")

        record = self.sweep()
        self.assertEqual(record["invalidated_file_ids"], 2, record)
        self.assertEqual(self.status_pairs(), set())
        self.assertEqual(self.file_vector_pairs(), set())
        self.assertEqual(self.watermark(), 4)

    def test_the_payload_without_status_leg_repairs_per_profile(self) -> None:
        """``integrity.py:230-239`` is per ``(profile_key, file_id)``; a file-id repair is not enough.

        File 1 carries a status row under profile 1 and a bare payload under profile 2. A repair that
        worked at file-id granularity would see "file 1 has a status row" and leave profile 2's
        orphan payload behind for the scanner to keep reporting forever.
        """
        control = self.control_plane(revision=1, lines=2)
        seed_status(self.funnel, 1, 1, SOURCE_SHA)
        seed_file_vector(self.funnel, 1, 1)
        seed_file_vector(self.funnel, 2, 1)
        control.conn.execute("UPDATE verification_code_inventory_state SET inventory_revision=2")
        control.conn.commit()

        self.sweep()
        self.assertEqual(self.file_vector_pairs(), {(1, 1)}, "the profile-2 orphan payload survived")
        self.assertEqual(self.status_pairs(), {(1, 1)}, "the healthy status row was collateral")

    def test_the_interrupt_leg_repairs_a_stale_fenced_build_with_no_durable_event(self) -> None:
        """``integrity.py:334-336``'s ``inventory_fence``, repaired by re-derivation.

        The build holds a lease fenced to revision 1 while control has moved to 3, so it is building
        against an inventory that no longer exists. A build fenced to the CURRENT revision is
        legitimately running and must survive the same sweep — that is the second half of the case.
        """
        control = self.control_plane(revision=1, lines=2)
        seed_profile(self.funnel, "file", 1, "ready", profile_sha256=PROFILE_SHA)
        seed_build_control(self.funnel, "building", key=1, revision=1)
        control.conn.execute("UPDATE verification_code_inventory_state SET inventory_revision=3")
        control.conn.commit()

        self.sweep()
        self.assertEqual(
            self.funnel.rows("SELECT state,last_error_code,lease_token "
                             "FROM code_vector_build_control WHERE control_id=1"),
            [("interrupted", "INVENTORY_CHANGED", None)],
        )

        control.conn.execute("UPDATE verification_code_inventory_state SET inventory_revision=4")
        control.conn.commit()
        seed_build_control(self.funnel, "building", key=1, revision=4)
        self.sweep()
        self.assertEqual(
            self.funnel.value("SELECT state FROM code_vector_build_control WHERE control_id=1"),
            "building",
            "a build fenced to the current revision was interrupted anyway",
        )

    def test_a_sweep_that_deletes_re_derives_the_committed_counts_it_invalidated(self) -> None:
        """Converging must not raise a fourth invariant while repairing three.

        ``committed_vector_count`` is compared against ``COUNT(*)`` of the payload
        (``integrity.py:260-264``), so deleting rows without re-deriving it turns a repaired shard
        into a K1 violation that persists until the next audit. ``expected_vector_count`` is the
        control-derived expectation the audit's profile refresh owns and must NOT move here.
        """
        control = self.control_plane(revision=1, lines=2)
        seed_profile(self.funnel, "line", 1, "active", profile_sha256=PROFILE_SHA,
                     expected=9, committed=4)
        for line_id in range(1, 5):
            seed_line_vector(self.funnel, 1, line_id)
        control.conn.execute("UPDATE verification_code_inventory_state SET inventory_revision=2")
        control.conn.commit()

        record = self.sweep()
        self.assertEqual(record["orphan_line_ids"], 2, record)
        self.assertEqual(
            self.funnel.rows("SELECT expected_vector_count,committed_vector_count "
                             "FROM code_vector_line_profiles WHERE profile_key=1"),
            [(9, 2)],
        )

    def test_a_sweep_with_nothing_to_delete_leaves_the_counts_alone(self) -> None:
        """The resync rides the deletes; a sweep that deleted nothing has nothing to re-derive."""

        control = self.control_plane(revision=1, lines=4)
        seed_profile(self.funnel, "line", 1, "active", profile_sha256=PROFILE_SHA,
                     expected=9, committed=9)
        for line_id in range(1, 5):
            seed_line_vector(self.funnel, 1, line_id)
        control.conn.execute("UPDATE verification_code_inventory_state SET inventory_revision=2")
        control.conn.commit()

        record = self.sweep()
        self.assertEqual(record["delete_statements"], 0, record)
        self.assertEqual(
            self.funnel.value("SELECT committed_vector_count FROM code_vector_line_profiles "
                              "WHERE profile_key=1"),
            9,
            "a drift this sweep did not cause is the profile refresh's to fix, not the sweep's",
        )

    def test_a_never_created_shard_is_a_clean_skip(self) -> None:
        """A fresh workspace has no vectors, so it has nothing to converge and must not be denied."""

        self.control_plane(revision=1, lines=1)
        with mock.patch.object(vector_registry, "shard_file",
                               return_value=self.funnel.path.with_name("absent.db")):
            from kaizen_components import db

            with mock.patch.object(db, "read_retry", self.control.read_retry), \
                    mock.patch.object(vector_registry, "corpus_row",
                                      return_value={"corpus_id": CORPUS_ID}), \
                    self.wired():
                record = maintenance.reconcile_derived(checked_at=STAMP)
        self.assertEqual(record["state"], "skipped", record)
        self.assertEqual(record["delete_statements"], 0, record)
        self.assertEqual(self.sent, [])

    def test_a_derived_state_fault_degrades_instead_of_raising(self) -> None:
        """ARC-066: a derived-state fault MUST NOT block an unrelated healthy record read.

        The audit-end call site runs AFTER the control commit, so a raise here would discard a
        complete record-plane audit over a vector-plane fault.
        """
        self.control_plane(revision=2, lines=1)
        from kaizen_components import db

        def denied(*_args: Any, **_keywords: Any) -> dict[str, Any]:
            raise KaizenDenied("DENIED_VECTOR_FUNNEL_UNAVAILABLE", {}, exit_code=1)

        with mock.patch.object(db, "read_retry", self.control.read_retry), \
                mock.patch.object(vector_registry, "corpus_row", return_value={"corpus_id": CORPUS_ID}), \
                mock.patch.object(vector_registry, "shard_file", return_value=self.funnel.path), \
                mock.patch.object(vector_store, "request", denied):
            record = maintenance.reconcile_derived(checked_at=STAMP)
        self.assertEqual(record["state"], "degraded", record)
        self.assertIn("DENIED_VECTOR_FUNNEL_UNAVAILABLE", str(record["degraded"]))

    def _event_tables(self) -> list[str]:
        """MOO-006 absence check: no outbox, queue, or event table backs any of these repairs."""
        return sorted(
            str(row[0]) for row in self.funnel.rows("SELECT name FROM sqlite_master WHERE type='table'")
            if any(token in str(row[0]).lower() for token in ("outbox", "event", "queue", "journal"))
        )


class ReconcileDerivedBoundTest(_SweepFixture, unittest.TestCase):
    """The two bounds, asserted as bounds."""

    def test_a_converged_corpus_issues_zero_delete_statements(self) -> None:
        """The frequency bound. ``applied == revision`` short-circuits before any leg runs."""

        control = self.control_plane(revision=3, lines=4)
        for line_id in range(1, 5):
            seed_line_vector(self.funnel, 1, line_id)
        seed_status(self.funnel, 1, 1, SOURCE_SHA)
        seed_file_vector(self.funnel, 1, 1)
        self.funnel.execute(
            "UPDATE code_vector_maintenance_state SET last_applied_inventory_revision=3,updated_at=? "
            "WHERE state_id=1", (EPOCH,),
        )
        control.conn.commit()

        record = self.sweep()
        self.assertEqual(record["state"], "converged", record)
        self.assertEqual(record["delete_statements"], 0, record)
        self.assertEqual(record["batches"], 0, record)
        self.assertEqual(self.sent, [], "a converged corpus wrote to the shard")
        self.assertEqual(self.line_ids(), {1, 2, 3, 4})

    def test_a_moved_revision_with_nothing_stale_advances_the_watermark_without_a_delete(self) -> None:
        """Adding lines moves the revision but invalidates nothing; the sweep must still converge.

        Without the watermark advance here the sweep would re-enumerate the whole corpus on every
        audit forever, which is the cost the bound exists to remove.
        """
        control = self.control_plane(revision=1, lines=3)
        for line_id in range(1, 4):
            seed_line_vector(self.funnel, 1, line_id)
        control.conn.execute(
            "INSERT INTO verification_code_lines VALUES (4,1,?,0)", (SOURCE_SHA,))
        control.conn.execute("UPDATE verification_code_inventory_state SET inventory_revision=2")
        control.conn.commit()

        record = self.sweep()
        self.assertEqual(record["state"], "swept", record)
        self.assertEqual(record["delete_statements"], 0, record)
        self.assertEqual(record["batches"], 1, "the watermark advance is still one bounded batch")
        self.assertEqual(self.delete_statements(), [])
        self.assertEqual(self.watermark(), 2)

    def test_the_sweep_pages_the_shard_rather_than_enumerating_it_in_one_frame(self) -> None:
        """The payload bound: 3.6's pager is used, and a page-sized corpus needs more than one page.

        Asserted on the ops that crossed the funnel, because "it calls the pager" is only meaningful
        if the pager actually paged.
        """
        control = self.control_plane(revision=1, lines=1)
        self.funnel.execute("BEGIN IMMEDIATE")
        for line_id in range(1, 121):
            self.funnel.execute(
                "INSERT INTO code_vector_line_f32 (profile_key,line_id,vector) VALUES (1,?,?)",
                (line_id, b"\x00\x00\x00\x00"),
            )
        self.funnel.execute("COMMIT")
        control.conn.execute("UPDATE verification_code_inventory_state SET inventory_revision=2")
        control.conn.commit()

        ops: list[str] = []
        service = self.funnel.service

        def request(corpus_id: str, op: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
            ops.append(op)
            return service.handle({"op": op, "args": args or {}, "protocol": FUNNEL_PROTOCOL})

        from kaizen_components import db
        from kaizen_components import vector_funnel

        with mock.patch.object(vector_funnel, "ID_PAGE_ROWS", 25), \
                mock.patch.object(db, "read_retry", self.control.read_retry), \
                mock.patch.object(vector_registry, "corpus_row", return_value={"corpus_id": CORPUS_ID}), \
                mock.patch.object(vector_registry, "shard_file", return_value=self.funnel.path), \
                mock.patch.object(vector_store, "request", request):
            record = maintenance.reconcile_derived(checked_at=STAMP)

        self.assertGreater(ops.count("vector/id-page"), 5, ops)
        self.assertEqual(record["orphan_line_ids"], 119, record)
        self.assertEqual(self.line_ids(), {1})


class ReconcileDerivedCrashSeamTest(_SweepFixture, unittest.TestCase):
    """Every seam D-01's crash-window table names, by the durable state it leaves behind."""

    def _stale_corpus(self) -> FakeControlDatabase:
        """Five line vectors on the shard; control has retired line 3 and moved to revision 2."""
        control = self.control_plane(revision=1, lines=5)
        for line_id in range(1, 6):
            seed_line_vector(self.funnel, 1, line_id)
        return control

    def test_a_crash_before_the_control_commit_leaves_the_sweep_a_no_op(self) -> None:
        """Window 1: the audit died before its transaction committed, so nothing changed anywhere.

        The shard is still consistent with the control the sweep reads, so the sweep must not invent
        work — and must still stamp the watermark, because the corpus genuinely IS converged at that
        revision.
        """
        self._stale_corpus()

        record = self.sweep()
        self.assertEqual(record["delete_statements"], 0, record)
        self.assertEqual(self.line_ids(), {1, 2, 3, 4, 5})
        self.assertEqual(self.watermark(), 1)

        self.sent.clear()
        self.assertEqual(self.sweep()["state"], "converged")
        self.assertEqual(self.sent, [])

    def test_a_crash_after_the_control_commit_converges_on_the_next_sweep(self) -> None:
        """Window 2: control committed and the fast-path apply was lost in transport.

        This is the window the rejected outbox existed to close. ``transport_loss`` loses the request
        before it is sent, which is exactly a process killed between the control commit and the
        shard write, and the invalidation is then carried by nothing at all.
        """
        control = self._stale_corpus()
        control.conn.execute("DELETE FROM verification_code_lines WHERE line_id=3")
        control.conn.execute("UPDATE verification_code_inventory_state SET inventory_revision=2")
        control.conn.commit()

        # The real client seam, not a stand-in: ``vector_store._send`` resolves the corpus, reads the
        # funnel token, and hands the frame to ``loopback.send_request`` -- which is the function
        # ``transport_loss`` replaces. Losing it there is a request that left the audit and never
        # reached the shard, with nothing durable recording what it carried.
        runtime = guard_mkdir(self.funnel.path.parent / "funnel-runtime", test_root=self.root)
        guard_path(runtime / "funnel.token", test_root=self.root).write_text("token", encoding="utf-8")
        with mock.patch.object(vector_registry, "corpus_row", return_value={"corpus_id": CORPUS_ID}), \
                mock.patch.object(vector_registry, "shard_file", return_value=self.funnel.path), \
                mock.patch.object(vector_registry, "funnel_runtime_dir", return_value=runtime), \
                transport_loss(boundary="q11-inline-apply", after=1) as mark:
            with self.assertRaises(ConnectionError):
                vector_store._send(CORPUS_ID, "vector/converge", {
                    "schema": MUTATION_SCHEMA_VERSION, "checked_at": STAMP,
                    "deletes": [{"kind": "line_payload", "storage": "float32", "ids": [3]}]})
        self.assertTrue(mark.tripped, "the seam was never reached, so this proves nothing")
        self.assertEqual(self.line_ids(), {1, 2, 3, 4, 5}, "the fast path must have been lost")

        record = self.sweep()
        self.assertEqual(record["orphan_line_ids"], 1, record)
        self.assertEqual(self.line_ids(), {1, 2, 4, 5})
        self.assertEqual(self.watermark(), 2)

    def test_a_crash_inside_the_funnel_transaction_rolls_back_and_the_next_sweep_converges(self) -> None:
        """Window 3: the funnel died mid-batch. Nothing partial survives and nothing is lost.

        ``SimulatedCrash`` is a ``BaseException``, so neither ``FunnelService._transaction``'s
        ``except Exception`` nor ``handle``'s absorbs it and no ``ROLLBACK`` is issued — what
        survives is whatever connection teardown leaves, which is the faithful shape of a killed
        daemon.
        """
        control = self._stale_corpus()
        control.conn.execute("DELETE FROM verification_code_lines WHERE line_id IN (3,4)")
        control.conn.execute("UPDATE verification_code_inventory_state SET inventory_revision=2")
        control.conn.commit()
        boundary = self.funnel.kill_at(boundary="funnel-delete", match="DELETE FROM CODE_VECTOR_LINE_F32")

        with self.assertRaises(SimulatedCrash):
            self.sweep()
        self.assertTrue(boundary.tripped, "the delete boundary was never reached")
        self.funnel.crash_and_reopen()
        self.assertEqual(self.line_ids(), {1, 2, 3, 4, 5}, "a partial delete survived the crash")
        self.assertEqual(self.watermark(), 0, "the watermark advanced past work that rolled back")

        record = self.sweep()
        self.assertEqual(record["orphan_line_ids"], 2, record)
        self.assertEqual(self.line_ids(), {1, 2, 5})
        self.assertEqual(self.watermark(), 2)

    def test_a_crash_before_the_watermark_update_converges_with_no_duplicate_effect(self) -> None:
        """Window 4: the deletes landed and the watermark never advanced.

        The next sweep must re-derive, find nothing left to delete, and stamp the watermark. "No
        duplicate effect" is the assertion that the second sweep issues ZERO delete statements — a
        replayed outbox would re-issue them here.
        """
        control = self._stale_corpus()
        control.conn.execute("DELETE FROM verification_code_lines WHERE line_id=3")
        control.conn.execute("UPDATE verification_code_inventory_state SET inventory_revision=2")
        control.conn.commit()

        # The exact durable state: deletes applied by a sweep that died before stamping.
        with self.wired():
            vector_store.converge(CORPUS_ID, checked_at=STAMP, deletes=[
                {"kind": "line_payload", "storage": "float32", "ids": [3]}])
        self.assertEqual(self.line_ids(), {1, 2, 4, 5})
        self.assertEqual(self.watermark(), 0)
        self.sent.clear()

        record = self.sweep()
        self.assertEqual(record["orphan_line_ids"], 0, record)
        self.assertEqual(self.delete_statements(), [], "the sweep replayed a delete already applied")
        self.assertEqual(self.line_ids(), {1, 2, 4, 5})
        self.assertEqual(self.watermark(), 2)

    def test_a_control_restored_older_than_its_shard_converges_without_a_stale_replay(self) -> None:
        """The asymmetric-restore window D-01 rejected the outbox over (plan:109).

        The shard is NEWER than the restored control: it holds vectors for lines the restored control
        never had, and its watermark claims a revision control has never reached. A restored outbox
        would replay already-applied deletions and would carry no event at all for the newer rows.
        The sweep does not replay anything — it re-derives from the control it can actually see, and
        stamps the watermark DOWN to that revision rather than keeping a convergence claim the shard
        cannot support.
        """
        control = self.control_plane(revision=1, lines=3)
        for line_id in range(1, 6):
            seed_line_vector(self.funnel, 1, line_id)
        seed_status(self.funnel, 1, 1, SOURCE_SHA)
        seed_file_vector(self.funnel, 1, 1)
        self.funnel.execute(
            "UPDATE code_vector_maintenance_state SET last_applied_inventory_revision=5,updated_at=? "
            "WHERE state_id=1", (EPOCH,),
        )

        record = self.sweep()
        self.assertEqual(record["applied_revision"], 5, record)
        self.assertEqual(record["inventory_revision"], 1, record)
        self.assertEqual(record["orphan_line_ids"], 2, record)
        self.assertEqual(self.line_ids(), {1, 2, 3}, "the restored control's own lines were deleted")
        self.assertEqual(self.status_pairs(), {(1, 1)}, "a healthy status row was deleted")
        self.assertEqual(self.watermark(), 1, "the shard kept a convergence claim it cannot support")

        self.sent.clear()
        self.assertEqual(self.sweep()["state"], "converged")
        self.assertEqual(self.delete_statements(), [])


class ReconcileDerivedActionTest(unittest.TestCase):
    """The Q12 ``maintenance`` action: dispatched, lifecycle-reporting, and allocating no new code."""

    def test_maintenance_is_a_q12_action_and_is_named_in_help(self) -> None:
        from kaizen_components.code_vectors import command

        self.assertIn("maintenance", command._ACTIONS)
        self.assertIn("maintenance", command._help()["actions"])

    def test_the_action_runs_the_sweep_inside_an_owned_funnel_lifecycle(self) -> None:
        """ARC-063: an explicit operator command MAY start a funnel and MUST prove its shutdown."""

        from types import SimpleNamespace

        from kaizen_components.code_vectors import command

        record = {"state": "converged", "delete_statements": 0}
        with mock.patch.object(maintenance, "reconcile_derived", return_value=record):
            payload = command.code_vectors(SimpleNamespace(action="maintenance"))
        self.assertEqual(payload["operation"], "Q12")
        self.assertEqual(payload["state"], "converged")
        self.assertEqual(payload["funnel_lifecycle"]["corpus_id"], "code-vectors")
        self.assertIs(payload["funnel_lifecycle"]["started"], False)

    def test_the_parser_help_string_names_the_action(self) -> None:
        """``--action`` is free-form with no ``choices=``; the help string is the published list."""

        from kaizen_components.command_dispatch.parser import build_parser

        action = next(item for item in build_parser()._actions if "--action" in item.option_strings)
        self.assertIn("maintenance", str(action.help))

    def test_no_new_cli_operation_code_was_allocated(self) -> None:
        """The 1.12 HARD STOP: a new code needs a row in the owner-only I.6 Command surface table.

        ``tests/test_cli_wiring.py`` asserts ``ALIASES`` and ``REGISTRY`` match that table
        byte-for-byte, so a maintenance ACTION is admissible where a maintenance OPERATION is not.
        This pins the distinction so a later task cannot quietly convert one into the other.
        """
        from kaizen_components.args_support import ALIASES, REGISTRY

        self.assertEqual(REGISTRY["Q12"][0], "Manage code vectors and semantic search")
        self.assertEqual(ALIASES["Q12"], ["Q12", "code-vectors"])
        self.assertEqual(
            [code for code in REGISTRY if code.startswith("Q")],
            [code for code in ALIASES if code.startswith("Q")],
        )


class ReconcileDerivedAuditPart(_InlineMaintenanceFixture):
    """The wiring, end to end: the sweep runs at audit end and the Q12 action runs it on demand.

    Mounted into ``tests/test_code_audit_cli.py`` because it drives the real Q11 CLI behind that
    module's fixed-tokenizer gate, and it inherits 5.2's isolated-plane fixture rather than standing
    up a second one. A real funnel daemon is spawned here; the audit's own ``funnel_lifecycle``
    retires it, and the class carries an unconditional teardown guard in case an assertion fails
    first.
    """

    STAMP = "2026-07-31T00:00:00+00:00"
    STALE_SHA = "9" * 64

    def _q12(self, *args: str) -> tuple[int, dict[str, object]]:
        from tests._harness import kaizen

        return kaizen(self.workspace, "Q12", *args, env=self.environment, timeout=180)

    def _runtime_dir(self):
        return self.workspace / "AI" / "runtime" / "orchestration" / "vector" / "code-vectors"

    def _stop_funnel(self) -> None:
        import time

        self._client('from kaizen_components import vector_store\n'
                     'vector_store.shutdown("code-vectors")\n')
        identity = self._runtime_dir() / "funnel.json"
        deadline = time.monotonic() + 15.0
        while identity.exists() and time.monotonic() < deadline:
            time.sleep(0.2)

    def _seed_shard(self, file_ids, line_ids):
        """A shard built with plain sqlite3 before any funnel exists.

        sqlite3 rather than pyturso for the reason ``vector_funnel.py`` records: pyturso never
        releases a closed connection's Windows file handle, so seeding through it would leave this
        process holding the shard the audit's funnel must open.
        """
        import sqlite3

        from kaizen_components.code_vectors.shard_schema import ensure_shard_schema, pack_f32

        shard = self.workspace / "AI" / "db" / "vectors" / "code-vectors.db"
        shard.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(str(shard))
        try:
            ensure_shard_schema(connection, "code")
            for file_id in file_ids:
                connection.execute(
                    "INSERT INTO code_vector_file_f32 (profile_key,file_id,vector) VALUES (1,?,?)",
                    (file_id, pack_f32([1.0, 0.0, 0.0, 0.0])),
                )
                # A source hash that agrees with no control row: the file-status leg, seeded with no
                # durable event recording that it went stale.
                connection.execute(
                    "INSERT INTO code_vector_file_status (profile_key,file_id,source_sha256,"
                    "token_count,context_limit,state,last_checked) VALUES (1,?,?,10,32768,'ready',?)",
                    (file_id, self.STALE_SHA, self.STAMP),
                )
            for line_id in line_ids:
                connection.execute(
                    "INSERT INTO code_vector_line_f32 (profile_key,line_id,vector) VALUES (1,?,?)",
                    (line_id, pack_f32([0.0, 1.0, 0.0, 0.0])),
                )
            connection.commit()
        finally:
            connection.close()
        return shard

    def _shard_rows(self, shard, sql):
        import sqlite3

        connection = sqlite3.connect(str(shard))
        try:
            return connection.execute(sql).fetchall()
        finally:
            connection.close()

    def test_the_audit_end_sweep_converges_and_the_q12_action_then_does_nothing(self) -> None:
        """Both surfaces the plan names, on one corpus: audit end, then an explicit maintenance run."""

        self._plane(("main.py", "kept = 1\n"), ("doomed.py", "gone = 1\n"))
        self.addCleanup(self._stop_funnel)
        rc, first = self._q11("--action", "audit")
        self.assertEqual(rc, 0, first)

        file_ids = [int(row[0]) for row in self._control("SELECT file_id FROM verification_code_files")]
        line_ids = [int(row[0]) for row in self._control("SELECT line_id FROM verification_code_lines")]
        # A vector for a line id control never issued: the orphan leg, sound only because task 5.1
        # made `line_id` monotonic, so this id can never come back as different content.
        orphan = max(line_ids) + 500
        shard = self._seed_shard(file_ids, [*line_ids, orphan])

        (self.workspace / "doomed.py").unlink()
        rc, payload = self._q11("--action", "audit")
        self.assertEqual(rc, 0, payload)
        reconcile = payload["shard_maintenance"]["reconcile"]
        self.assertEqual(reconcile["state"], "swept", reconcile)
        self.assertGreaterEqual(reconcile["orphan_line_ids"], 1, reconcile)
        # The deleted file's status row is already gone: the inline fast path removed it before the
        # sweep ran. What is left for the AUTHORITY is every surviving file, each carrying a source
        # hash that agrees with no control row and that nothing recorded as having gone stale.
        surviving = len(self._control("SELECT file_id FROM verification_code_files"))
        self.assertEqual(reconcile["invalidated_file_ids"], surviving, reconcile)
        self.assertIs(reconcile["watermark_advanced"], True, reconcile)

        revision = int(self._control(
            "SELECT inventory_revision FROM verification_code_inventory_state")[0][0])
        self.assertEqual(
            self._shard_rows(shard, "SELECT last_applied_inventory_revision "
                                    "FROM code_vector_maintenance_state"),
            [(revision,)],
        )
        self.assertNotIn(
            (orphan,), self._shard_rows(shard, "SELECT line_id FROM code_vector_line_f32"))
        self.assertEqual(self._shard_rows(shard, "SELECT file_id FROM code_vector_file_status"), [])
        self.assertEqual(self._shard_rows(shard, "SELECT file_id FROM code_vector_file_f32"), [])

        rc, action = self._q12("--action", "maintenance")
        self.assertEqual(rc, 0, action)
        self.assertEqual(action["operation"], "Q12")
        self.assertEqual(action["state"], "converged", action)
        self.assertEqual(action["delete_statements"], 0, action)
        self.assertEqual(action["batches"], 0, action)
        # ARC-063's duty on an explicit operator command: whatever it started, it proved gone.
        lifecycle = action["funnel_lifecycle"]
        self.assertEqual(lifecycle["corpus_id"], "code-vectors")
        if lifecycle["started"]:
            self.assertEqual(lifecycle["shutdown"], "authenticated", lifecycle)
            self.assertIs(lifecycle["verified"], True, lifecycle)

    def test_maintenance_help_is_published_through_the_real_cli(self) -> None:
        """The action reaches dispatch through the published contract, not only through Python."""

        self._plane(("main.py", "kept = 1\n"))
        rc, payload = self._q12("--action", "help")
        self.assertEqual(rc, 0, payload)
        self.assertIn("maintenance", payload["actions"], payload["actions"])


__all__ = [
    "ReconcileDerivedActionTest",
    "ReconcileDerivedAuditPart",
    "ReconcileDerivedBoundTest",
    "ReconcileDerivedCrashSeamTest",
    "ReconcileDerivedLegsTest",
]
