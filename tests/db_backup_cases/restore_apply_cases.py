"""Restore apply, recovery-drill, and integrity cases for database backups."""

from __future__ import annotations

import gc
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from tests._crash_seams import SimulatedCrash, swap_interruption
from tests._harness import IsolatedDBTest, kaizen, run
from tests.db_backup_cases.backup_manifest_cases import _hold_funnel_lock
from tests.db_backup_cases.restore_cases import _RestorePlanMixin
from tests.recovery_drill_cases.interruption_and_rollback import InterruptionAndRollbackDrills
from tests.recovery_drill_cases.schema_and_source import SchemaAndSourceDrills
from tests.recovery_drill_cases.shards_and_process import ShardAndProcessDrills
from tests.recovery_drill_cases.support import RecoveryDrillSupport


_RESTORE_PROBE = "restore_probe"


def _immutable(db_path: Path) -> sqlite3.Connection:
    """Open read-only WITHOUT creating a sidecar, so an assertion cannot manufacture its own fixture."""
    return sqlite3.connect(f"{db_path.absolute().as_uri()}?mode=ro&immutable=1", uri=True)


def _control_stamp(db_path: Path) -> str | None:
    """The restore probe a control database currently holds, or ``None`` when it holds none."""
    if not db_path.is_file():
        return None
    try:
        conn = _immutable(db_path)
    except sqlite3.Error:
        return None
    try:
        row = conn.execute(
            "SELECT value FROM db_settings WHERE key = ?", (_RESTORE_PROBE,)).fetchone()
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    return row[0] if row else None


def _is_valid_control(db_path: Path) -> bool:
    """Integrity-clean and carrying a readable schema stamp: the definition of 'still usable'."""
    if not db_path.is_file():
        return False
    try:
        conn = _immutable(db_path)
    except sqlite3.Error:
        return False
    try:
        verdict = conn.execute("PRAGMA integrity_check").fetchone()
        stamp = conn.execute(
            "SELECT schema_version FROM schema_version WHERE id = 'current'").fetchone()
    except sqlite3.Error:
        return False
    finally:
        conn.close()
    return bool(verdict and str(verdict[0]).lower() == "ok" and stamp)


class _RestoreApplyMixin(_RestorePlanMixin):
    """A backed-up plane whose live control database has since MOVED ON, plus an in-process apply.

    Every apply proof turns on one question -- which database sits in the target position -- so the
    fixture writes a distinguishable value into ``db_settings`` before the backup and a different one
    after it. ``in-backup`` proves the restore landed, ``after-backup`` proves the rescue rolled it
    back, and anything else is a third state neither outcome permits.
    """

    IN_BACKUP = "in-backup"
    AFTER_BACKUP = "after-backup"

    def _stamp(self, db_path: Path, value: str) -> None:
        conn = sqlite3.connect(str(db_path), isolation_level=None, timeout=10.0)
        try:
            conn.execute(
                "INSERT OR REPLACE INTO db_settings(key,value,updated_at) VALUES (?,?,?)",
                (_RESTORE_PROBE, value, "2026-07-30T00:00:00+00:00"),
            )
        finally:
            conn.close()
        gc.collect()

    def _moved_on_plane(self, seed=None) -> tuple[Path, str, dict]:
        root = self._plane()
        if seed is not None:
            seed(root)
        db_path = root / "AI" / "db" / "kaizen.db"
        self._stamp(db_path, self.IN_BACKUP)
        rc, payload = kaizen(root, "K3")
        self.assertEqual(rc, 0, f"K3 must succeed before an apply can be proven: {payload}")
        self._stamp(db_path, self.AFTER_BACKUP)
        self.assertEqual(_control_stamp(db_path), self.AFTER_BACKUP,
                         "the fixture requires a live database that has moved on since the backup")
        return root, Path(payload["backup_dir"]).name, payload

    def _apply(self, root: Path, raw, confirm: str, *,
               accept_missing_rescue: bool = False) -> dict:
        from kaizen_components.db_recovery import apply

        return apply.apply_restore(raw, targets=self._targets(root), confirm_plan=confirm,
                                   accept_missing_rescue=accept_missing_rescue)

    def _denied_apply(self, root: Path, raw, confirm: str):
        from kaizen_components.denials import KaizenDenied

        with self.assertRaises(KaizenDenied) as caught:
            self._apply(root, raw, confirm)
        return caught.exception

    def _confirmed(self, root: Path, name: str) -> str:
        plan = self._plan(root, name)
        self.assertTrue(plan["applicable"], plan["blockers"])
        return plan["plan_sha256"]

    def _staging(self):
        from kaizen_components.db_recovery import staging

        return staging

    def _db_dir(self, root: Path) -> Path:
        return root / "AI" / "db"

    def _siblings(self, root: Path, fragment: str) -> list[str]:
        return sorted(p.name for p in self._db_dir(root).iterdir() if fragment in p.name)

    def _digests(self, root: Path) -> dict[str, str]:
        """Every byte of the data plane. Scoped to ``AI/db`` because that is where every artefact an
        apply can create lives -- the staged copy, the retired original, the rescue directory and
        the target itself -- and because a fixture's own lock holder keeps a file open elsewhere."""
        return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(self._db_dir(root).rglob("*")) if p.is_file()}


class RestoreApplyConfirmationCases(unittest.TestCase, _RestoreApplyMixin):
    """Apply happens only against a plan hash recomputed here and matching exactly (plan task 2.3)."""

    def test_apply_requires_the_exact_recomputed_plan_hash(self) -> None:
        root, name, _ = self._moved_on_plane()
        self._confirmed(root, name)
        before = self._digests(root)
        denial = self._denied_apply(root, name, "0" * 64)
        self.assertEqual(denial.code, "DENIED_RESTORE_PLAN_STALE", denial.fields)
        self.assertEqual(self._denied_apply(root, name, "").code, "DENIED_RESTORE_CONFIRM_REQUIRED")
        self.assertEqual(self._digests(root), before,
                         "a refused apply must not create, delete, or rewrite a single file")
        self.assertEqual(_control_stamp(root / "AI" / "db" / "kaizen.db"), self.AFTER_BACKUP)

    def test_a_plan_that_is_no_longer_applicable_is_refused_even_with_its_own_hash(self) -> None:
        root, name, _ = self._moved_on_plane()
        runtime = root / "AI" / "runtime" / "orchestration" / "vector" / "evidence"
        release = _hold_funnel_lock(self, runtime, root / "release-funnel-lock")
        self.addCleanup(release)
        blocked = self._plan(root, name)
        self.assertFalse(blocked["applicable"])
        before = self._digests(root)
        denial = self._denied_apply(root, name, blocked["plan_sha256"])
        self.assertEqual(denial.code, "DENIED_RESTORE_NOT_APPLICABLE", denial.fields)
        self.assertIn("DENIED_RESTORE_FUNNEL_LIVE",
                      [item["code"] for item in denial.fields["blockers"]])
        self.assertEqual(self._digests(root), before)

    def test_confirmed_apply_installs_the_backup_and_clears_only_that_database_sidecars(self) -> None:
        root, name, _ = self._moved_on_plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        decoy = self._db_dir(root) / "fleet.db-wal"
        decoy.write_bytes(b"another database's log")
        result = self._apply(root, name, self._confirmed(root, name))

        self.assertTrue(result["restored"])
        self.assertEqual(_control_stamp(db_path), self.IN_BACKUP,
                         "the backup's content must be what sits in the target position")
        self.assertTrue(_is_valid_control(db_path))
        for suffix in ("-wal", "-shm", "-journal"):
            self.assertFalse(db_path.with_name(db_path.name + suffix).exists(),
                             f"the replaced database's {suffix} must be gone")
        self.assertTrue(decoy.is_file(), "only the replaced database's own sidecars may be touched")
        self.assertEqual(decoy.read_bytes(), b"another database's log")
        self.assertEqual(self._siblings(root, ".staged-"), [])
        self.assertEqual(self._siblings(root, ".retired-"), [])
        self.assertTrue(Path(root / result["rescue"]["path"]).is_file())

    def test_the_rescue_snapshot_is_taken_fresh_from_the_live_database(self) -> None:
        root, name, _ = self._moved_on_plane()
        result = self._apply(root, name, self._confirmed(root, name))
        rescue = root / result["rescue"]["path"]
        self.assertTrue(result["rescue"]["available"])
        self.assertEqual(_control_stamp(rescue), self.AFTER_BACKUP,
                         "a rescue taken from the backup instead of the live database rescues nothing")
        self.assertTrue(_is_valid_control(rescue))
        self.assertEqual(result["rescue"]["integrity"], "ok")


class RestoreApplyRescueGateCases(unittest.TestCase, _RestoreApplyMixin):
    """A restore that could take no rollback copy is one-way, so it is refused (plan task 2.7).

    The plan cannot decide this. It is assembled without opening the target at all -- being
    unreadable is the usual reason a restore is happening -- so whether a rescue copy can be taken
    is not knowable until it is attempted, which is after the operator has already confirmed the
    plan hash. The gate therefore lives in apply, and the only thing that opens it is a second
    argument the operator has to type.

    Every way a rescue can fail reduces here to the one fact apply acts on, so the fixture injects
    that fact directly rather than one cause of it. The causes are drilled where they belong: the
    R-04 matrix runs the real hot-journal-held workspace end to end.
    """

    def _no_rescue(self):
        from kaizen_components.db_recovery import apply as apply_module
        from kaizen_components.db_recovery.rescue import Rescue

        unavailable = Rescue(
            available=False, path=None, sha256=None, integrity="unreadable",
            classification="failed", journal_recovery="held",
            reason="the rescue snapshot could not be taken: DENIED_DB_SNAPSHOT_FAILED",
        )
        return mock.patch.object(apply_module.rescue_support, "take_rescue",
                                 lambda target_db, rescue_dir: unavailable)

    def test_an_apply_that_could_take_no_rescue_copy_is_refused_and_moves_nothing(self) -> None:
        root, name, _ = self._moved_on_plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        confirm = self._confirmed(root, name)
        before = self._digests(root)
        with self._no_rescue():
            denial = self._denied_apply(root, name, confirm)
        self.assertEqual(denial.code, "DENIED_RESTORE_NO_RESCUE", denial.fields)
        self.assertFalse(denial.fields["rescue"]["available"])
        self.assertEqual(denial.fields["rescue"]["journal_recovery"], "held",
                         "the refusal must name why no rescue exists, not merely that none does")
        self.assertIn("--accept-missing-rescue", denial.fields["required_action"],
                      "a refusal an operator cannot get past is a deadlock, not a safeguard")
        self.assertEqual(_control_stamp(db_path), self.AFTER_BACKUP,
                         "the live control database must still be the one that was there")
        self.assertTrue(_is_valid_control(db_path))
        self.assertEqual(self._digests(root), before,
                         "a refused apply must not create, delete, or rewrite a single file")

    def test_explicit_acceptance_is_what_opens_the_gate_and_is_recorded_as_taken(self) -> None:
        root, name, _ = self._moved_on_plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        confirm = self._confirmed(root, name)
        with self._no_rescue():
            result = self._apply(root, name, confirm, accept_missing_rescue=True)
        self.assertTrue(result["restored"])
        self.assertTrue(result["rescue_accepted_absent"],
                        "an accepted one-way restore must say so in its own durable record")
        self.assertFalse(result["rescue"]["available"])
        self.assertEqual(_control_stamp(db_path), self.IN_BACKUP)
        self.assertTrue(_is_valid_control(db_path))

    def test_an_absent_target_is_not_gated_because_there_is_nothing_to_roll_back_to(self) -> None:
        """The exemption, stated as a test so it cannot be widened by accident.

        The gate protects a LIVE control database from a one-way replacement. Where there is no
        database at the target there is nothing to lose and nothing an operator would be accepting,
        so requiring the acceptance argument there would be a refusal with no risk behind it.
        """
        root, name, _ = self._moved_on_plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        confirm = self._confirmed(root, name)
        db_path.unlink()
        result = self._apply(root, name, confirm)
        self.assertTrue(result["restored"])
        self.assertFalse(result["rescue"]["available"])
        self.assertEqual(result["rescue"]["classification"], "absent")
        self.assertFalse(result["rescue_accepted_absent"],
                         "nothing was accepted: there was no live database to lose")
        self.assertEqual(_control_stamp(db_path), self.IN_BACKUP)
        self.assertTrue(_is_valid_control(db_path))


class RestoreApplyInterruptionCases(unittest.TestCase, _RestoreApplyMixin):
    """Interruption before and after every stage and swap boundary (CODEX R-03 proof line).

    Every case must leave one of exactly three states: the old valid control database, the restored
    valid database, or preserved evidence from which one of the two can be recovered by hand.
    """

    def test_interruption_before_the_staged_copy_exists_leaves_the_old_control_database(self) -> None:
        root, name, _ = self._moved_on_plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        staging = self._staging()
        with mock.patch.object(staging, "copy_flushed",
                               side_effect=SimulatedCrash("stage", 1)):
            with self.assertRaises(SimulatedCrash):
                self._apply(root, name, self._confirmed(root, name))
        self.assertEqual(_control_stamp(db_path), self.AFTER_BACKUP)
        self.assertTrue(_is_valid_control(db_path))
        self.assertEqual(self._siblings(root, ".staged-"), [])
        self.assertEqual(self._siblings(root, ".retired-"), [])

    def test_interruption_before_the_retire_rename_leaves_the_old_control_database(self) -> None:
        root, name, _ = self._moved_on_plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        with swap_interruption(boundary="control-swap", scope=self._db_dir(root),
                               phase="before_retire") as mark:
            with self.assertRaises(SimulatedCrash):
                self._apply(root, name, self._confirmed(root, name))
        self.assertTrue(mark.tripped, "the drill proves nothing unless it reached its boundary")
        self.assertEqual(_control_stamp(db_path), self.AFTER_BACKUP)
        self.assertTrue(_is_valid_control(db_path))
        self.assertEqual(len(self._siblings(root, ".staged-")), 1,
                         "the staged replacement is evidence and must survive an interruption")

    def test_interruption_between_the_two_renames_preserves_the_old_database_as_evidence(self) -> None:
        root, name, _ = self._moved_on_plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        with swap_interruption(boundary="control-swap", scope=self._db_dir(root),
                               phase="before_install") as mark:
            with self.assertRaises(SimulatedCrash):
                self._apply(root, name, self._confirmed(root, name))
        self.assertTrue(mark.tripped)
        self.assertFalse(db_path.exists(), "the drill requires the gap between the two renames")
        retired = self._siblings(root, ".retired-")
        self.assertEqual(len(retired), 1)
        preserved = self._db_dir(root) / retired[0]
        self.assertTrue(_is_valid_control(preserved),
                        "the retired original must still be a usable control database")
        self.assertEqual(_control_stamp(preserved), self.AFTER_BACKUP)
        self.assertEqual(len(self._siblings(root, ".staged-")), 1)

    def test_interruption_after_the_install_rename_leaves_the_restored_database(self) -> None:
        root, name, _ = self._moved_on_plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        with swap_interruption(boundary="control-swap", scope=self._db_dir(root),
                               phase="after_install") as mark:
            with self.assertRaises(SimulatedCrash):
                self._apply(root, name, self._confirmed(root, name))
        self.assertTrue(mark.tripped)
        self.assertTrue(_is_valid_control(db_path))
        self.assertEqual(_control_stamp(db_path), self.IN_BACKUP)
        for suffix in ("-wal", "-shm"):
            self.assertFalse(db_path.with_name(db_path.name + suffix).exists(),
                             "no sidecar of the replaced database may outlive the swap boundary")
        self.assertEqual(len(self._siblings(root, ".retired-")), 1)

    def test_a_failed_swap_is_attempted_once_and_never_retried(self) -> None:
        root, name, _ = self._moved_on_plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        real_rename = os.rename
        calls: list[tuple[str, str]] = []

        def flaky(src, dst, **kwargs):
            calls.append((str(src), str(dst)))
            if len(calls) == 2:
                # A message db_retry.is_retryable WOULD match, so a swap inside with_retry would
                # loop on it. The swap must live outside every retry wrapper (STOP condition).
                raise OSError(13, "the process cannot access the file because it is locked")
            return real_rename(src, dst, **kwargs)

        with mock.patch("os.rename", flaky):
            denial = self._denied_apply(root, name, self._confirmed(root, name))
        self.assertEqual(denial.code, "DENIED_RESTORE_SWAP_FAILED", denial.fields)
        self.assertEqual(len(calls), 3,
                         f"retire, one failed install, one rename-back -- no retry: {calls}")
        self.assertTrue(_is_valid_control(db_path))
        self.assertEqual(_control_stamp(db_path), self.AFTER_BACKUP)
        self.assertIn("lock", json.dumps(denial.fields).lower())


class RestoreApplyRollbackCases(unittest.TestCase, _RestoreApplyMixin):
    """Validation failure rolls back to the rescue; rescue failure preserves everything."""

    def _tear_at_the_swap(self, limit: int | None):
        """Tear the staged bytes in the window between the pre-swap check and the post-swap one.

        Post-swap validation exists for exactly what can change AFTER a staged copy was proven good,
        so a drill that corrupted the copy earlier would be caught by the earlier check and would
        never reach the rollback it is meant to exercise. ``limit=None`` tears every swap, which is
        what makes the rescue copy fail too.
        """
        staging = self._staging()
        real = staging.swap_into_place
        seen: list[Path] = []

        def tearing(staged, target):
            seen.append(Path(staged))
            if limit is None or len(seen) <= limit:
                with open(staged, "ab") as handle:
                    handle.write(b"torn-tail")
            return real(staged, target)

        return mock.patch.object(staging, "swap_into_place", tearing), seen

    def test_validation_failure_restores_and_validates_the_rescue_copy(self) -> None:
        root, name, _ = self._moved_on_plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        patch, seen = self._tear_at_the_swap(limit=1)
        with patch:
            denial = self._denied_apply(root, name, self._confirmed(root, name))
        self.assertEqual(denial.code, "DENIED_RESTORE_VALIDATION_FAILED", denial.fields)
        self.assertTrue(denial.fields["rolled_back"])
        self.assertGreaterEqual(len(seen), 2, "the rollback must stage the rescue copy of its own")
        self.assertTrue(_is_valid_control(db_path))
        self.assertEqual(_control_stamp(db_path), self.AFTER_BACKUP,
                         "a failed restore must put the pre-restore database back")
        self.assertEqual(len(self._siblings(root, ".failed-validation-")), 1,
                         "the database that failed validation is evidence and is preserved")

    def test_rescue_failure_preserves_every_artefact_and_returns_a_stable_terminal_code(self) -> None:
        root, name, _ = self._moved_on_plane()
        patch, _ = self._tear_at_the_swap(limit=None)
        with patch:
            denial = self._denied_apply(root, name, self._confirmed(root, name))
        self.assertEqual(denial.code, "DENIED_RESTORE_TERMINAL_RESCUE_FAILED", denial.fields)
        self.assertEqual(denial.fields["deleted"], [])
        preserved = denial.fields["preserved"]
        self.assertTrue(preserved)
        for relative in preserved:
            self.assertTrue((root / relative).exists(),
                            f"terminal rollback failure may delete no evidence, but {relative} is gone")
        self.assertEqual(len(self._siblings(root, ".retired-")), 1)
        self.assertEqual(len(self._siblings(root, ".failed-validation-")), 1)


class RestoreApplyShardCases(unittest.TestCase, _RestoreApplyMixin):
    """A shard is derived data: it is quarantined and marked, never a control-restore failure (R6)."""

    def test_verified_shard_is_installed_alongside_the_control_restore(self) -> None:
        root, name, _ = self._moved_on_plane(
            seed=lambda plane: self._seed_shard(plane, "evidence.db", "in-backup"),
        )
        shard = root / "AI" / "db" / "vectors" / "evidence.db"
        conn = sqlite3.connect(str(shard), isolation_level=None)
        try:
            conn.execute("UPDATE probe SET value = 'after-backup'")
        finally:
            conn.close()
        gc.collect()
        result = self._apply(root, name, self._confirmed(root, name))
        self.assertTrue(result["restored"])
        entry = next(item for item in result["shards"] if item["corpus_id"] == "evidence")
        self.assertEqual(entry["outcome"], "restored")
        conn = _immutable(shard)
        try:
            self.assertEqual(conn.execute("SELECT value FROM probe").fetchone()[0], "in-backup")
        finally:
            conn.close()
        self.assertEqual(result["rebuild_required"], [])

    def test_shard_defect_quarantines_and_marks_rebuild_required_without_failing_the_restore(self) -> None:
        root, name, _ = self._moved_on_plane(
            seed=lambda plane: self._seed_shard(plane, "evidence.db", "in-backup"),
        )
        db_path = root / "AI" / "db" / "kaizen.db"
        copy = root / "AI" / "db" / "backups" / name / "evidence.db"
        with copy.open("ab") as handle:
            handle.write(b"corrupt")
        result = self._apply(root, name, self._confirmed(root, name))

        self.assertTrue(result["restored"], "a shard defect must never fail the control restore")
        self.assertEqual(_control_stamp(db_path), self.IN_BACKUP)
        self.assertEqual(result["rebuild_required"], ["evidence"])
        entry = next(item for item in result["shards"] if item["corpus_id"] == "evidence")
        self.assertEqual(entry["disposition"], "quarantine")
        self.assertTrue(entry["rebuild_required"])
        self.assertEqual(copy.read_bytes()[-7:], b"corrupt",
                         "a backup is evidence: a quarantined copy stays exactly where it is")

    def test_an_unexpected_shard_fault_is_contained_and_never_fails_the_control_restore(self) -> None:
        """Containment may not depend on having anticipated the exception type.

        The control database is already restored and validated by the time a shard is touched, so a
        fault class nobody enumerated must still end as a quarantine rather than as a failed apply.
        """
        root, name, _ = self._moved_on_plane(
            seed=lambda plane: self._seed_shard(plane, "evidence.db", "in-backup"),
        )
        db_path = root / "AI" / "db" / "kaizen.db"
        shard = root / "AI" / "db" / "vectors" / "evidence.db"
        staging = self._staging()
        real = staging.stage_sibling
        calls: list[Path] = []

        def failing(source, target, **kwargs):
            calls.append(Path(target))
            if len(calls) > 1:  # the control database stages first; the shard is next
                raise RuntimeError("an unforeseen shard fault")
            return real(source, target, **kwargs)

        with mock.patch.object(staging, "stage_sibling", failing):
            result = self._apply(root, name, self._confirmed(root, name))
        self.assertTrue(result["restored"])
        self.assertEqual(_control_stamp(db_path), self.IN_BACKUP)
        self.assertEqual(result["rebuild_required"], ["evidence"])
        entry = next(item for item in result["shards"] if item["corpus_id"] == "evidence")
        self.assertEqual(entry["outcome"], "quarantined")
        self.assertFalse(shard.exists(), "the unusable shard is moved aside, not left in place")
        self.assertTrue(entry["quarantined"], entry)
        self.assertTrue((root / entry["quarantined"]).is_file())


class K4RestoreCommandSurfaceCases(unittest.TestCase, _RestoreApplyMixin):
    """``K4`` reaches the restore engine from argv, and apply refuses without the hash (plan task 2.6).

    Every other restore proof in this file calls ``planning`` and ``apply`` directly, which leaves the
    one path an operator actually uses unproven: that the operation code parses, that the workspace it
    plans over is the one ``KAIZEN_REPO_ROOT`` names, and that the ``plan_sha256`` one action prints is
    the value the other action demands back. These run the real CLI as a subprocess for that reason.
    """

    def _bare_root(self) -> Path:
        """A workspace with no database, for the cases that must answer before one is opened."""
        root = Path(tempfile.mkdtemp(prefix="kaizen-k4-"))
        self.addCleanup(shutil.rmtree, root)
        return root

    def test_help_documents_the_restore_flags(self) -> None:
        proc = run(self._bare_root(), "K4", "--help")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        # Collapsed because argparse hard-wraps help text at the terminal width, so a fragment that
        # is one phrase in the source is not one line on screen.
        rendered = " ".join(proc.stdout.split())
        for fragment in ("--backup-dir", "--confirm-plan", "K4: plan|apply"):
            self.assertIn(fragment, rendered, fragment)

    def test_plan_emits_an_applicable_plan_with_its_confirmation_hash(self) -> None:
        root, name, _ = self._moved_on_plane()
        before = self._digests(root)
        rc, plan = kaizen(root, "K4", "--action", "plan", "--backup-dir", name)
        self.assertEqual(rc, 0, plan)
        self.assertEqual(plan.get("status"), "OK", plan)
        self.assertEqual((plan.get("operation"), plan.get("action")), ("db-restore", "plan"), plan)
        self.assertEqual(plan["backup_dir"], f"AI/db/backups/{name}", plan)
        self.assertTrue(plan["applicable"], plan["blockers"])
        self.assertRegex(plan["plan_sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(self._digests(root), before, "planning is a read; it may change nothing")

    def test_apply_is_refused_without_a_confirmation_and_with_a_wrong_one(self) -> None:
        """Both refusals, asserted through argv: neither prompts, and neither moves a byte."""
        root, name, _ = self._moved_on_plane()
        rc, plan = kaizen(root, "K4", "--action", "plan", "--backup-dir", name)
        self.assertEqual(rc, 0, plan)
        before = self._digests(root)
        cases = {
            "DENIED_RESTORE_CONFIRM_REQUIRED": ("--action", "apply", "--backup-dir", name),
            "DENIED_RESTORE_PLAN_STALE": (
                "--action", "apply", "--backup-dir", name, "--confirm-plan", "0" * 64),
        }
        for expected, argv in cases.items():
            with self.subTest(denial=expected):
                rc, payload = kaizen(root, "K4", *argv)
                self.assertEqual(rc, 2, payload)
                self.assertEqual(payload.get("status"), "DENIED", payload)
                self.assertEqual(payload.get("code"), expected, payload)
        self.assertEqual(self._digests(root), before, "a refused apply may not touch a single byte")
        self.assertEqual(_control_stamp(root / "AI" / "db" / "kaizen.db"), self.AFTER_BACKUP)

    def test_apply_installs_the_backup_when_the_planned_hash_is_confirmed(self) -> None:
        root, name, _ = self._moved_on_plane()
        rc, plan = kaizen(root, "K4", "--action", "plan", "--backup-dir", name)
        self.assertEqual(rc, 0, plan)
        rc, result = kaizen(root, "K4", "--action", "apply", "--backup-dir", name,
                            "--confirm-plan", plan["plan_sha256"])
        self.assertEqual(rc, 0, result)
        self.assertTrue(result["restored"], result)
        self.assertEqual(result["plan_sha256"], plan["plan_sha256"], result)
        self.assertEqual(_control_stamp(root / "AI" / "db" / "kaizen.db"), self.IN_BACKUP,
                         "the confirmed hash must reach apply, not merely parse")

    def test_an_unrecognized_action_is_refused_before_any_root_is_read(self) -> None:
        rc, payload = kaizen(self._bare_root(), "K4", "--action", "restore")
        self.assertEqual(rc, 2, payload)
        self.assertEqual(payload.get("code"), "DENIED_USAGE", payload)


class RestoreRecoveryDrillSchemaAndSourceCases(
        unittest.TestCase, _RestoreApplyMixin, RecoveryDrillSupport, SchemaAndSourceDrills):
    """R-04 recovery drill, cases 1-5: pending migration, older/newer schema, source, manifest.

    Composed from ``tests/recovery_drill_cases/`` rather than written here because the matrix is
    long enough to bury the K3/K4 regressions it sits beside, and because a subpackage is invisible
    to ``lane_manifest.root_test_modules`` (``lane_manifest.py:186-188``) -- so the matrix grows
    without a shared-registry edit and without a new root module that would break every concurrent
    lane run. AUTHORED FOR THE OWNER-RUN ``slow`` LANE (D-07); see ``tests/recovery_drill_cases``.
    """


class RestoreRecoveryDrillShardAndProcessCases(
        unittest.TestCase, _RestoreApplyMixin, RecoveryDrillSupport, ShardAndProcessDrills):
    """R-04 recovery drill, cases 5-8 and 11: shard defects, live owners, stale sidecars.

    AUTHORED FOR THE OWNER-RUN ``slow`` LANE (D-07).
    """


class RestoreRecoveryDrillInterruptionAndRollbackCases(
        unittest.TestCase, _RestoreApplyMixin, RecoveryDrillSupport, InterruptionAndRollbackDrills):
    """R-04 recovery drill, cases 9, 10, 12 and 13: interruption, validation, terminal rollback.

    AUTHORED FOR THE OWNER-RUN ``slow`` LANE (D-07).
    """


class DatabaseIntegrityCases(IsolatedDBTest):
    def test_evidence_chunk_orphan_is_reported_by_integrity_scan(self) -> None:
        # chunk_embeddings moved to the evidence corpus shard (ARC-053); the control-side scan now
        # proves the same class of fault on the evidence_chunks -> evidence_documents relation.
        db_path = str(self.k1_payload["schema"]["db_path"])
        conn = sqlite3.connect(db_path)
        try:
            conn.execute(
                "INSERT INTO evidence_chunks(id,created_at,document_id,chunk_index,text,chunker,content_hash) VALUES (?,?,?,?,?,?,?)",
                ("orphan-chunk", "2026-07-16T00:00:00+00:00", "missing-document", 0, "text", "recursive", "chunk-hash"),
            )
            conn.commit()
        finally:
            conn.close()
        del conn
        gc.collect()
        rc, result = self.kz("K1", "--integrity")
        self.assertEqual(rc, 0, result)
        integrity = result["integrity"]
        self.assertFalse(integrity["ok"])
        orphan = next(row for row in integrity["orphaned_relationships"] if row["child"] == "evidence_chunks.document_id")
        self.assertEqual(orphan["parent"], "evidence_documents.id")
        self.assertEqual(orphan["orphans"], 1)
