"""R-04 cases that inject a failure into a running restore: interruption, validation, rollback.

This is the only group that touches the Stage-0.4 crash seams, and it is the group whose meaning
depends on a choice made one task earlier. ``tests/_crash_seams.py:185`` patches ``os.rename`` and
nothing else, so a cutover written as ``os.replace`` would sail straight through
``swap_interruption`` and every interruption drill here would pass while proving nothing. Task 2.3
chose two ``os.rename`` calls (``staging.py:151-198``) for independent reasons -- Windows refuses to
rename onto an existing name, and pyturso never releases a closed connection's file handle -- so the
seam does bite. The drills assert ``mark.tripped`` for exactly this reason: a boundary that was
never reached is not a passed drill.

Every case here must land in one of three states and no fourth: the old valid control database
still in place, the restored valid database in place, or preserved evidence from which either can
be rebuilt by hand. The rollback cases additionally assert the stop condition -- a terminal recovery
failure deletes nothing at all.
"""

from __future__ import annotations

import os
from contextlib import ExitStack, contextmanager
from pathlib import Path
from unittest import mock

from tests.recovery_drill_cases.support import (
    PLAN_MARKED,
    Case,
    Expect,
    control_stamp,
    is_valid_control,
)


class InterruptionAndRollbackDrills:
    """Cases 9, 10, 12 and 13 of the R-04 matrix."""

    def test_drill_interrupted_stage_leaves_the_old_database_and_keeps_the_torn_copy(self) -> None:
        """Case 9. The process dies partway through writing the staged copy.

        The staged file is the one artefact that is *supposed* to be incomplete when this happens,
        so the drill checks that it is both incomplete and kept: incomplete proves the interruption
        landed inside the copy rather than before it, and kept proves the restore path did not tidy
        away the evidence of how far it got. Nothing has been renamed yet, so the target must be
        untouched and still the pre-restore database.
        """

        def inspect(case, plane, outcome) -> None:
            staged = case._siblings(plane.root, ".staged-")
            case.assertEqual(len(staged), 1,
                             "the partially written staged copy is evidence and must survive")
            torn = plane.db_dir / staged[0]
            case.assertGreater((plane.backup_dir / "kaizen.db").stat().st_size,
                               torn.stat().st_size,
                               "the drill must interrupt the copy, not merely precede it")
            case.assertEqual(case._siblings(plane.root, ".retired-"), [],
                             "no cutover may have started")
            case.assertTrue((plane.root / "AI" / "db" / "restore-rescue").is_dir(),
                            "the rescue snapshot is taken before staging and must already exist")

        self.drill(Case(
            name="interrupted stage",
            expect=Expect(outcome="crash", stamp=self.AFTER_BACKUP, standing_form=PLAN_MARKED),
            during_apply=_tear_the_staged_copy,
            inspect=inspect,
        ))

    def test_drill_interrupted_swap_leaves_one_of_the_three_permitted_states(self) -> None:
        """Case 10. All three rename boundaries of the cutover, each with its own end state.

        ``before_retire`` is the state where nothing has moved. ``before_install`` is the gap
        between the two renames, the only moment at which the target position is empty -- and the
        state that would be unrecoverable if the retired original were not preserved intact.
        ``after_install`` is the restored database in place with the retired copy not yet disposed
        of. Drilling only one of the three would leave the other two unproven, and the middle one is
        the one that matters.
        """
        for phase, inspect in (
            ("before_retire", _inspect_before_retire),
            ("before_install", _inspect_between_the_renames),
            ("after_install", _inspect_after_install),
        ):
            self.drill(Case(
                name=f"interrupted swap ({phase})",
                expect=_SWAP_EXPECT[phase],
                during_apply=_interrupt_at(phase),
                inspect=inspect,
            ))

    def test_drill_failed_validation_restores_and_revalidates_the_rescue_copy(self) -> None:
        """Case 12. The installed database fails its post-swap check.

        The tear is applied between the pre-swap validation and the post-swap one, because that
        window is the only thing post-swap validation exists for: a copy corrupted earlier would be
        caught by the earlier check and would never reach the rollback this case is about. The
        rollback is then required to do more than put bytes back -- it must validate what it put
        back, which is the difference between a rollback and a second failure.
        """

        def inspect(case, plane, outcome) -> None:
            fields = outcome.denial.fields
            case.assertTrue(fields["rolled_back"])
            case.assertTrue(fields["rescue_validation"]["valid"],
                            "a rollback that does not validate what it restored is not a rollback")
            case.assertGreaterEqual(len(plane.stash["swaps"]), 2,
                                    "the rollback must stage and swap the rescue copy of its own")
            case.assertEqual(len(case._siblings(plane.root, ".failed-validation-")), 1,
                             "the database that failed validation is evidence and is preserved")

        self.drill(Case(
            name="failed validation",
            expect=Expect(outcome="refused", denial="DENIED_RESTORE_VALIDATION_FAILED",
                          stamp=self.AFTER_BACKUP, standing_form=PLAN_MARKED),
            during_apply=_tear_at_swap(limit=1),
            inspect=inspect,
        ))

    def test_drill_failed_rescue_rollback_is_terminal_and_deletes_nothing(self) -> None:
        """Case 13. Both ways the rollback itself can fail, because they take different code paths.

        *Torn* makes the restored rescue copy fail its own validation -- the ladder's last rung
        reports a bad result. *Lost* removes the rescue file after it was taken, so the rollback
        fails with an ``OSError`` while trying to read it -- the arm that catches a filesystem fault
        rather than a bad verdict. Both must end at the same stable terminal code with an empty
        ``deleted`` list, because that pair is the stop condition an operator scripts against.
        """
        for name, injection, inspect in (
            ("torn rescue copy", _tear_at_swap(limit=None), _inspect_terminal),
            ("lost rescue copy", _lose_the_rescue_copy, _inspect_lost_rescue),
        ):
            self.drill(Case(
                name=f"failed rescue rollback ({name})",
                expect=Expect(outcome="refused",
                              denial="DENIED_RESTORE_TERMINAL_RESCUE_FAILED",
                              valid_control=False, standing_form=PLAN_MARKED),
                during_apply=injection,
                inspect=inspect,
            ))


_SWAP_EXPECT = {
    "before_retire": Expect(outcome="crash", stamp=None, standing_form=PLAN_MARKED),
    # The target position is deliberately empty at this boundary, so there is no control database
    # to validate and asking for one would fail the drill for the reason it exists to reproduce.
    "before_install": Expect(outcome="crash", valid_control=False, standing_form=PLAN_MARKED),
    "after_install": Expect(outcome="crash", stamp=None, standing_form=PLAN_MARKED),
}


def _tear_the_staged_copy(case, plane):
    """Write a truncated staged copy, then die -- the faithful shape of a killed mid-copy process."""
    from kaizen_components.db_recovery import staging
    from tests._crash_seams import SimulatedCrash

    def torn(source, destination):
        data = Path(source).read_bytes()
        with open(destination, "wb") as handle:
            handle.write(data[: max(len(data) // 3, 1)])
            handle.flush()
            os.fsync(handle.fileno())
        raise SimulatedCrash("stage", 1)

    return mock.patch.object(staging, "copy_flushed", torn)


def _interrupt_at(phase: str):
    @contextmanager
    def injection(case, plane):
        from tests._crash_seams import swap_interruption

        with swap_interruption(boundary="control-swap", scope=plane.db_dir, phase=phase) as mark:
            plane.stash["mark"] = mark
            yield mark

    return injection


def _assert_boundary_was_reached(case, plane) -> None:
    case.assertTrue(plane.stash["mark"].tripped,
                    "the drill proves nothing unless it reached its boundary; if the cutover ever "
                    "moves to os.replace this assertion is the only thing that will say so")


def _inspect_before_retire(case, plane, outcome) -> None:
    _assert_boundary_was_reached(case, plane)
    case.assertEqual(control_stamp(plane.db), case.AFTER_BACKUP)
    case.assertTrue(is_valid_control(plane.db))
    case.assertEqual(len(case._siblings(plane.root, ".staged-")), 1,
                     "the staged replacement is evidence and must survive an interruption")
    case.assertEqual(case._siblings(plane.root, ".retired-"), [])


def _inspect_between_the_renames(case, plane, outcome) -> None:
    _assert_boundary_was_reached(case, plane)
    case.assertFalse(plane.db.exists(), "the drill requires the gap between the two renames")
    retired = case._siblings(plane.root, ".retired-")
    case.assertEqual(len(retired), 1)
    preserved = plane.db_dir / retired[0]
    case.assertTrue(is_valid_control(preserved),
                    "the retired original is the only copy of the pre-restore state at this moment")
    case.assertEqual(control_stamp(preserved), case.AFTER_BACKUP)
    case.assertEqual(len(case._siblings(plane.root, ".staged-")), 1)


def _inspect_after_install(case, plane, outcome) -> None:
    _assert_boundary_was_reached(case, plane)
    case.assertTrue(is_valid_control(plane.db))
    case.assertEqual(control_stamp(plane.db), case.IN_BACKUP)
    for suffix in ("-wal", "-shm", "-journal"):
        case.assertFalse(plane.db.with_name(plane.db.name + suffix).exists(),
                         "no sidecar of the replaced database may outlive the swap boundary")
    case.assertEqual(len(case._siblings(plane.root, ".retired-")), 1,
                     "the retired original is not disposed of until validation has passed")


def _tear_at_swap(limit: int | None):
    """Corrupt the staged bytes in the window between the pre-swap check and the post-swap one."""

    @contextmanager
    def injection(case, plane):
        from kaizen_components.db_recovery import staging

        real = staging.swap_into_place
        seen: list[Path] = []
        plane.stash["swaps"] = seen

        def tearing(staged, target):
            seen.append(Path(staged))
            if limit is None or len(seen) <= limit:
                with open(staged, "ab") as handle:
                    handle.write(b"torn-tail")
            return real(staged, target)

        with mock.patch.object(staging, "swap_into_place", tearing):
            yield seen

    return injection


@contextmanager
def _lose_the_rescue_copy(case, plane):
    """Take a real rescue snapshot, then lose the file -- a fault the rollback meets as an OSError."""
    from kaizen_components.db_recovery import rescue as rescue_support

    real_take = rescue_support.take_rescue

    def vanishing(target_db, rescue_dir):
        snapshot = real_take(target_db, rescue_dir)
        if snapshot.path is not None and Path(snapshot.path).is_file():
            os.remove(snapshot.path)
            plane.stash["lost"] = Path(snapshot.path)
        return snapshot

    with ExitStack() as stack:
        stack.enter_context(mock.patch.object(rescue_support, "take_rescue", vanishing))
        stack.enter_context(_tear_at_swap(limit=1)(case, plane))
        yield


def _assert_terminal_contract(case, plane, outcome) -> None:
    fields = outcome.denial.fields
    case.assertEqual(fields["deleted"], [], "a terminal rollback failure deletes nothing at all")
    case.assertTrue(fields["preserved"], "a terminal failure must name the artefacts it left")
    for relative in fields["preserved"]:
        case.assertTrue((plane.root / relative).exists(),
                        f"terminal rollback failure may delete no evidence, but {relative} is gone")
    case.assertIn("stop automated recovery here", fields["required_action"])
    case.assertEqual(len(case._siblings(plane.root, ".failed-validation-")), 1,
                     "the database that failed validation is preserved, never overwritten")


def _inspect_terminal(case, plane, outcome) -> None:
    _assert_terminal_contract(case, plane, outcome)
    case.assertIn("failed validation", outcome.denial.fields["reason"])
    case.assertEqual(len(case._siblings(plane.root, ".retired-")), 1)


def _inspect_lost_rescue(case, plane, outcome) -> None:
    _assert_terminal_contract(case, plane, outcome)
    case.assertIn("restoring the rescue copy failed with FileNotFoundError",
                  outcome.denial.fields["reason"])
    case.assertTrue(outcome.denial.fields["rescue"]["available"],
                    "the snapshot was taken; it was the FILE that was lost afterwards")
    case.assertFalse(plane.stash["lost"].exists())
    case.assertFalse(plane.db.exists(),
                     "the failed database was moved aside and nothing was put back in its place")
