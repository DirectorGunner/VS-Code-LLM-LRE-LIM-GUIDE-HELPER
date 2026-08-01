"""R-04 cases decided by what else is on the plane: shards, live owners, and stale companions.

These five cases share no crash seam. What they share is that the fault lives *outside* the control
snapshot -- a shard the backup could not capture or could not verify, a process that still owns what
the restore would replace, or an unhashed companion file that changes what SQLite opens. Each is a
different answer to the same question: what may a restore refuse to guess about?

The liveness cases deliberately assert the fail-safe direction. ``process_absence`` treats anything
it cannot read, open, or explain as live (``process_absence.py:10-12``), because a refused restore
costs a re-run while a restore taken out from under a live owner costs the database.
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from contextlib import contextmanager

from tests.recovery_drill_cases.support import (
    APPLIED_MARKED,
    PLAN_MARKED,
    Case,
    Expect,
    control_stamp,
    is_valid_control,
)

# Commit and die without closing, so SQLite never checkpoints and the -wal survives on disk holding
# the newest committed frame. Mirrors the ``_LEAVE_WAL`` probe this module's K3 tests already use;
# restated with a settable key so the drill can prove WHICH value the rescue snapshot folded in.
_LEAVE_WAL_VALUE = (
    "import os, sqlite3, sys\n"
    "conn = sqlite3.connect(sys.argv[1], isolation_level=None)\n"
    "conn.execute('PRAGMA journal_mode=WAL')\n"
    "conn.execute('INSERT OR REPLACE INTO db_settings(key,value,updated_at)"
    " VALUES (?, ?, ?)', (sys.argv[2], sys.argv[3], '2026-07-30T00:00:00+00:00'))\n"
    "os._exit(0)\n"
)


def _shard_probe(shard) -> str | None:
    """The seeded value a drill shard holds, read without creating a sidecar beside it."""
    if not shard.is_file():
        return None
    conn = sqlite3.connect(f"{shard.absolute().as_uri()}?mode=ro&immutable=1", uri=True)
    try:
        row = conn.execute("SELECT value FROM probe").fetchone()
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    return row[0] if row else None


class ShardAndProcessDrills:
    """Cases 5-8 and 11 of the R-04 matrix: shard defects, live owners, stale sidecars."""

    def test_drill_missing_shard_rebuilds_and_never_touches_the_workspace_copy(self) -> None:
        """Case 5. The backup holds no copy of a shard the workspace has.

        This is the state K3 records in ``shards_omitted`` when a funnel owned the shard at backup
        time (``backup_snapshot.snapshot_shards``): the control database is complete, one corpus's
        derived data is not. The restore must go through, mark that corpus for rebuild, and leave
        the workspace's own copy exactly where it is -- overwriting it with nothing would turn a
        rebuild into a data loss.
        """

        def inspect(case, plane, outcome) -> None:
            if not plane.has_shard:
                return
            disposition = outcome.disposition()
            case.assertEqual(disposition["disposition"], "rebuild", disposition)
            case.assertIn("no copy", disposition["reason"])
            case.assertEqual(outcome.shard_record()["outcome"], "marked")
            case.assertEqual(_shard_probe(plane.shard), "never-backed-up",
                             "a corpus marked for rebuild must not have its shard rewritten")

        self.drill(Case(
            name="missing shard",
            expect=Expect(outcome="restored", stamp=self.IN_BACKUP,
                          standing_form=APPLIED_MARKED),
            shard_mode="missing",
            inspect=inspect,
        ))

    def test_drill_corrupt_shard_quarantines_without_failing_the_control_restore(self) -> None:
        """Case 6. The backup's copy of a shard no longer verifies.

        Shard content is derived (ARC-051), so the asymmetry is the whole point: the control
        database restores, the corpus is marked, and the unusable copy stays in the backup as
        evidence rather than being installed, renamed, or deleted.
        """

        def inspect(case, plane, outcome) -> None:
            if not plane.has_shard:
                return
            disposition = outcome.disposition()
            case.assertEqual(disposition["disposition"], "quarantine", disposition)
            case.assertTrue(disposition["reason"], "a quarantine must say why")
            case.assertEqual(outcome.shard_record()["outcome"], "marked")
            case.assertEqual(_shard_probe(plane.shard), self.IN_BACKUP,
                             "a shard that was never installed must not have been rewritten")
            case.assertEqual(outcome.result["rebuild_required"], ["evidence"])

        self.drill(Case(
            name="corrupt shard",
            expect=Expect(outcome="restored", stamp=self.IN_BACKUP,
                          standing_form=APPLIED_MARKED),
            inspect=inspect,
        ))

    def test_drill_live_engine_blocks_the_restore_before_anything_moves(self) -> None:
        """Case 7. The supervisor pidfile names a live process, so the control database has an owner.

        The pidfile is read as a published identity plus a live pid (``process_absence.py:74-89``),
        never a pid alone, which is why the fixture writes the JSON shape the daemon publishes
        rather than a bare number.
        """

        def publish_a_live_engine(case, plane) -> None:
            plane.pidfile.parent.mkdir(parents=True, exist_ok=True)
            plane.pidfile.write_text(json.dumps({"pid": os.getpid()}), encoding="utf-8")

        def inspect(case, plane, outcome) -> None:
            blocker = next(item for item in outcome.plan["blockers"]
                           if item["code"] == "DENIED_RESTORE_ENGINE_LIVE")
            case.assertEqual(blocker["subject"], "supervisor")
            case.assertTrue(outcome.plan["process_absence"]["engine"]["live"])
            case.assertEqual(outcome.plan["operations"], [],
                             "a blocked plan proposes no work at all")
            case.assertFalse((plane.root / "AI" / "db" / "restore-rescue").exists())

        self.drill(Case(
            name="live engine",
            expect=Expect(outcome="refused", denial="DENIED_RESTORE_NOT_APPLICABLE",
                          stamp=self.AFTER_BACKUP, standing_form=PLAN_MARKED),
            after_backup=publish_a_live_engine,
            inspect=inspect,
        ))

    def test_drill_live_or_ambiguous_funnel_blocks_the_restore(self) -> None:
        """Case 8. Both funnel shapes, because they are proven by two different signals.

        *Live* is the lifetime lock held from another process -- the one signal a starting funnel
        cannot race past, and the same primitive ``vector_funnel`` itself loses to. *Ambiguous* is a
        published ``funnel.json`` naming a pid that is alive but is not in fact a funnel: the
        identity may be stale, the engine cannot tell, and it refuses anyway. Both must block, and
        the second is the one that shows the predicate fails safe rather than fails open.
        """
        self.drill(Case(
            name="live funnel (lifetime lock held)",
            expect=Expect(outcome="refused", denial="DENIED_RESTORE_NOT_APPLICABLE",
                          stamp=self.AFTER_BACKUP, standing_form=PLAN_MARKED),
            after_backup=_hold_the_lifetime_lock,
            inspect=_inspect_funnel_block("the funnel lifetime lock is held"),
        ))
        self.drill(Case(
            name="ambiguous funnel (published identity, unverifiable owner)",
            expect=Expect(outcome="refused", denial="DENIED_RESTORE_NOT_APPLICABLE",
                          stamp=self.AFTER_BACKUP, standing_form=PLAN_MARKED),
            after_backup=_publish_a_funnel_identity,
            inspect=_inspect_funnel_block("a published funnel identity names a live process"),
        ))

    def test_drill_stale_sidecars_block_in_the_backup_and_are_folded_at_the_target(self) -> None:
        """Case 11. Four sidecar positions, which have four different correct answers.

        A companion file inside the BACKUP is unhashed by construction, so it can change what SQLite
        opens without changing anything the manifest verified: the plan refuses. A live write-ahead
        log beside the TARGET is normal and expected: it is folded into the database it belongs to
        and then cleared, so no log survives the swap paired with bytes it was never written for.

        The last two are a leftover *rollback journal* beside the target, which is neither, and they
        differ only in whether anything else has the database open. A hot journal must be rolled back
        before a single page can be read, a rollback is a write, and so every ``mode=ro`` open of the
        database fails with "attempt to write a readonly database" -- which is exactly how the rescue
        snapshot opens its source. Unheld, the restore lets SQLite perform its own rollback first and
        the rescue copy is taken normally. Held by another process, no rollback copy can be produced
        at all, and the restore refuses rather than replacing a live database it cannot undo.

        Task 2.4 measured and pinned a third answer that no longer holds: the restore used to run to
        completion with NO rollback source, reporting that only in ``rescue.available``. Task 2.7
        replaced it, and these two sub-drills are what that decision now rests on.
        """
        self.drill(Case(
            name="stale sidecar inside the backup",
            expect=Expect(outcome="refused", denial="DENIED_RESTORE_NOT_APPLICABLE",
                          stamp=self.AFTER_BACKUP, standing_form=PLAN_MARKED),
            after_backup=_plant_a_sidecar_in_the_backup,
            inspect=_inspect_backup_sidecar,
        ))
        self.drill(Case(
            name="stale write-ahead log beside the target",
            expect=Expect(outcome="restored", stamp=self.IN_BACKUP,
                          standing_form=APPLIED_MARKED),
            after_backup=_leave_an_uncheckpointed_log,
            inspect=_inspect_target_sidecars,
        ))
        self.drill(Case(
            name="stale rollback journal beside the target",
            expect=Expect(outcome="restored", stamp=self.IN_BACKUP,
                          standing_form=APPLIED_MARKED),
            after_backup=_leave_a_stale_rollback_journal,
            inspect=_inspect_recovered_target,
        ))
        self.drill(Case(
            name="stale rollback journal beside a target another process holds",
            expect=Expect(outcome="refused", denial="DENIED_RESTORE_NO_RESCUE",
                          stamp=self.AFTER_BACKUP, standing_form=PLAN_MARKED),
            during_apply=_hold_the_target_under_a_stale_journal,
            inspect=_inspect_unrescuable_target,
        ))


def _hold_the_lifetime_lock(case, plane) -> None:
    from tests.test_db_backup import _hold_funnel_lock

    _hold_funnel_lock(case, plane.runtime_dir(), plane.root / "release-funnel-lock")


def _publish_a_funnel_identity(case, plane) -> None:
    runtime = plane.runtime_dir()
    runtime.mkdir(parents=True, exist_ok=True)
    (runtime / "funnel.json").write_text(json.dumps({"pid": os.getpid()}), encoding="utf-8")


def _inspect_funnel_block(expected_reason: str):
    def inspect(case, plane, outcome) -> None:
        blocker = next(item for item in outcome.plan["blockers"]
                       if item["code"] == "DENIED_RESTORE_FUNNEL_LIVE")
        case.assertEqual(blocker["subject"], "evidence")
        funnel = next(item for item in outcome.plan["process_absence"]["funnels"]
                      if item["corpus_id"] == "evidence")
        case.assertTrue(funnel["live"])
        case.assertIn(expected_reason, funnel["reason"])
        case.assertFalse(outcome.plan["process_absence"]["clear"])
        case.assertFalse((plane.root / "AI" / "db" / "restore-rescue").exists())
    return inspect


def _plant_a_sidecar_in_the_backup(case, plane) -> None:
    (plane.backup_dir / "kaizen.db-wal").write_bytes(b"an unhashed log beside a verified snapshot")


def _inspect_backup_sidecar(case, plane, outcome) -> None:
    blocker = next(item for item in outcome.plan["blockers"]
                   if item["code"] == "DENIED_RESTORE_STALE_SIDECAR")
    case.assertEqual(blocker["subject"], "kaizen.db-wal")
    case.assertTrue((plane.backup_dir / "kaizen.db-wal").is_file(),
                    "the refusing plan is a pure read and removes nothing")
    case.assertFalse((plane.root / "AI" / "db" / "restore-rescue").exists())


def _leave_an_uncheckpointed_log(case, plane) -> None:
    """Commit a value that lives ONLY in the -wal, then die without closing the connection."""
    from tests.test_db_backup import _RESTORE_PROBE

    proc = subprocess.run(
        [sys.executable, "-c", _LEAVE_WAL_VALUE, str(plane.db), _RESTORE_PROBE, "wal-only"],
        capture_output=True, text=True,
    )
    case.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
    case.assertTrue(plane.db.with_name(plane.db.name + "-wal").is_file(),
                    "the fixture requires a surviving write-ahead log")
    decoy = plane.db_dir / "fleet.db-wal"
    decoy.write_bytes(b"another database's log")
    plane.stash["decoy"] = decoy


def _assert_no_sidecar_survives(case, plane) -> None:
    for suffix in ("-wal", "-shm", "-journal"):
        case.assertFalse(plane.db.with_name(plane.db.name + suffix).exists(),
                         f"no {suffix} of the replaced database may outlive the swap")


def _inspect_target_sidecars(case, plane, outcome) -> None:
    rescue = plane.root / outcome.result["rescue"]["path"]
    case.assertEqual(control_stamp(rescue), "wal-only",
                     "the rescue snapshot must fold in the log, or it rescues stale bytes")
    _assert_no_sidecar_survives(case, plane)
    case.assertEqual(plane.stash["decoy"].read_bytes(), b"another database's log",
                     "only the replaced database's own sidecars may be touched")
    sidecars = outcome.result["control"]["sidecars"]
    case.assertEqual(sidecars["preserved"], [], "a foldable log is cleared, not moved aside")
    case.assertEqual(sidecars["checkpoint"], "ok",
                     "the log must be folded in BEFORE it is deleted, never merely deleted")


def _leave_a_stale_rollback_journal(case, plane) -> None:
    """Plant the one companion SQLite treats as a hot journal it must roll back before reading."""
    journal = plane.db.with_name(plane.db.name + "-journal")
    journal.write_bytes(b"a rollback journal nobody rolled back")
    plane.stash["journal"] = journal


@contextmanager
def _hold_the_target_under_a_stale_journal(case, plane):
    """Give the target a hot journal that CANNOT be rolled back, because someone else holds it.

    Order is the whole fixture. The holder opens the database first and takes its read transaction;
    only then is the journal planted. Planting first would be a fixture that disproves itself -- the
    holder's own read-write connection would perform the rollback on the way in, and the drill would
    then measure a database with no journal at all.
    """
    from tests.test_db_backup import _start_read_transaction_holder

    holder, stop = _start_read_transaction_holder(plane.db)
    try:
        _leave_a_stale_rollback_journal(case, plane)
        plane.stash["journal_bytes"] = plane.stash["journal"].read_bytes()
        yield holder
    finally:
        stop()


def _inspect_recovered_target(case, plane, outcome) -> None:
    """The journal was rolled back by SQLite before the snapshot, so a real rollback source exists."""
    rescue = outcome.result["rescue"]
    case.assertTrue(rescue["available"],
                    "a hot journal nobody holds must not cost the restore its rollback source")
    case.assertEqual(rescue["journal_recovery"], "recovered",
                     "the rescue must say the journal was rolled back, or a recovered database is "
                     "indistinguishable from one that was clean all along")
    case.assertEqual(rescue["classification"], "readable")
    case.assertEqual(control_stamp(plane.root / rescue["path"]), case.AFTER_BACKUP,
                     "the rescue copy must hold the PRE-restore database, or it is not a rollback "
                     "source at all")
    case.assertFalse(outcome.result["rescue_accepted_absent"],
                     "nothing was accepted here; the rescue was taken")
    case.assertTrue(outcome.result["restored"])
    _assert_no_sidecar_survives(case, plane)


def _inspect_unrescuable_target(case, plane, outcome) -> None:
    """No rollback copy could be produced, so the live database was not replaced and nothing moved."""
    fields = outcome.denial.fields
    case.assertFalse(fields["rescue"]["available"])
    case.assertEqual(fields["rescue"]["journal_recovery"], "held",
                     "the refusal must name WHY no rescue could be taken, not merely that none was")
    case.assertIn("--accept-missing-rescue", fields["required_action"],
                  "a refusal an operator cannot get past is a deadlock, not a safeguard")
    case.assertEqual(plane.stash["journal"].read_bytes(), plane.stash["journal_bytes"],
                     "a rollback journal belonging to a database this process could not open is "
                     "the only route back to a consistent state; it may never be touched")
    case.assertEqual(case._siblings(plane.root, ".staged-"), [], "nothing may have been staged")
    case.assertEqual(case._siblings(plane.root, ".retired-"), [], "no cutover may have started")
    case.assertIsNone(fields["rescue"]["path"])
    for artefact in (plane.root / fields["rescue_dir"]).iterdir():
        case.assertFalse(is_valid_control(artefact),
                         f"{artefact.name} is a usable rescue copy, so the refusal was unnecessary")


__all__ = ["ShardAndProcessDrills"]
