"""Fixture builder and the two standing R-04 proofs every recovery drill owes (plan task 2.4).

CODEX R-04 states one proof line for the whole matrix: *a valid control backup restores without a
shard; invalid shards are preserved or quarantined and become ``rebuild_required``*. Those two
clauses describe two different workspaces, so a drill that ran once could only ever carry one of
them and would leave the other vacuous. Every case here is therefore run TWICE against the same
named state:

* **leg A** -- a workspace with no shard at all. This is the leg that literally proves "a valid
  control backup restores with NO shard present", and for the cases that must refuse it proves the
  refusal is reached without a shard being involved in the decision.
* **leg B** -- the same state with one *invalid* shard: either a corrupt copy in the backup or a
  shard the backup never captured. This is the leg that proves the invalid shard is preserved or
  quarantined and is marked ``rebuild_required``.

The two legs are then required to reach the **identical control verdict**, which is the property
that actually matters and which neither leg can show alone: the control half of a restore never
depends on shard health. A shard is derived data (ARC-051); losing one costs a rebuild, and it may
never cost the record plane.

Standing proof 2 cannot always be carried in its strongest form. Two cases refuse inside
``plan_restore`` itself, so no shard disposition is ever computed and only preservation is provable.
Rather than skip the assertion there -- a skipped check is not a pass (MOO-008) -- the helper
returns the *form* it actually applied and every case declares that form by name, so a silent
degradation fails the drill.
"""

from __future__ import annotations

import json
import os
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

CORPUS = "evidence"
SHARD_NAME = "evidence.db"
CORRUPT_TAG = b"corrupt-shard-bytes"

# How standing proof 2 was carried. Declared per case so a case that quietly loses its strongest
# form fails instead of passing.
APPLIED_MARKED = "applied-marked"          # the apply ran and recorded the corpus for rebuild
PLAN_MARKED = "plan-marked"                # the apply refused; the plan still marked the corpus
PRESERVED_ONLY = "preserved-without-plan"  # plan_restore itself raised; only preservation is provable


def control_stamp(db_path: Path) -> str | None:
    """The restore probe a control database holds. Deferred import breaks the composition cycle:
    ``test_db_backup`` imports these mixins at module scope, so they may not import it back."""
    from tests.test_db_backup import _control_stamp

    return _control_stamp(db_path)


def is_valid_control(db_path: Path) -> bool:
    """Integrity-clean and carrying a readable schema stamp -- the definition of 'still usable'."""
    from tests.test_db_backup import _is_valid_control

    return _is_valid_control(db_path)


def stamp_schema_version(db_path: Path, version: int) -> None:
    """Rewrite a control database's stamped schema version without going near the engine's gate."""
    conn = sqlite3.connect(str(db_path), isolation_level=None, timeout=10.0)
    try:
        conn.execute(
            "UPDATE schema_version SET schema_version = ? WHERE id = 'current'", (version,))
    finally:
        conn.close()


def flip_a_byte(path: Path, offset: int = 4160) -> None:
    """Corrupt a file in place WITHOUT changing its length, past the first page's header.

    Appending would be caught by size alone; flipping is caught only by the content hash, which is
    the check the plan actually relies on. The default offset lands in page content rather than the
    100-byte SQLite header, so the damage is to data a reader would have trusted.
    """
    data = bytearray(path.read_bytes())
    index = min(offset, len(data) - 1)
    data[index] ^= 0xFF
    path.write_bytes(bytes(data))


@dataclass(frozen=True)
class Expect:
    """What the CONTROL half of a restore must do for one case, stated independently of any shard."""

    outcome: str                       # "restored" | "refused" | "crash"
    denial: str | None = None          # required denial code when outcome == "refused"
    stamp: str | None = None           # probe value the target must hold when the drill ends
    valid_control: bool = True         # the target must be a usable control database at the end
    standing_form: str = APPLIED_MARKED


@dataclass
class Plane:
    """One throwaway workspace: a real K1 plane, a real K3 backup, and the case's own damage."""

    root: Path
    backup_name: str = ""
    has_shard: bool = False
    shard_mode: str = "corrupt"
    stash: dict[str, Any] = field(default_factory=dict)

    @property
    def db(self) -> Path:
        return self.root / "AI" / "db" / "kaizen.db"

    @property
    def db_dir(self) -> Path:
        return self.root / "AI" / "db"

    @property
    def backup_dir(self) -> Path:
        return self.root / "AI" / "db" / "backups" / self.backup_name

    @property
    def vectors(self) -> Path:
        return self.root / "AI" / "db" / "vectors"

    @property
    def shard(self) -> Path:
        return self.vectors / SHARD_NAME

    @property
    def backup_shard(self) -> Path:
        return self.backup_dir / SHARD_NAME

    def runtime_dir(self, corpus_id: str = CORPUS) -> Path:
        return self.root / "AI" / "runtime" / "orchestration" / "vector" / corpus_id

    @property
    def pidfile(self) -> Path:
        return self.root / "AI" / "runtime" / "orchestration" / "runtime" / "supervisor.pid"

    def shard_files(self) -> list[str]:
        return sorted(path.name for path in self.vectors.glob("*.db")) if self.vectors.is_dir() else []


@dataclass
class Outcome:
    """Everything one leg observed: the plan (or its refusal) and the apply (or its refusal)."""

    plan: dict[str, Any] | None = None
    plan_denial: Any = None
    result: dict[str, Any] | None = None
    denial: Any = None
    crash: BaseException | None = None

    def signature(self) -> tuple[str, str | None]:
        """The control verdict, reduced to what both legs must agree on."""
        if self.crash is not None:
            return ("crash", getattr(self.crash, "boundary", type(self.crash).__name__))
        if self.denial is not None:
            return ("refused", self.denial.code)
        if self.result is not None:
            return ("restored", None)
        return ("none", None)

    def disposition(self, corpus_id: str = CORPUS) -> dict[str, Any] | None:
        if self.plan is None:
            return None
        return next((item for item in self.plan["shards"]
                     if item["corpus_id"] == corpus_id), None)

    def shard_record(self, corpus_id: str = CORPUS) -> dict[str, Any] | None:
        if self.result is None:
            return None
        return next((item for item in self.result["shards"]
                     if item["corpus_id"] == corpus_id), None)


@dataclass
class Case:
    """One R-04 case as data: how to build its state, what it must do, and what else to check."""

    name: str
    expect: Expect
    before_backup: Callable[[Any, Plane], None] | None = None
    after_backup: Callable[[Any, Plane], None] | None = None
    during_apply: Callable[[Any, Plane], Any] | None = None
    inspect: Callable[[Any, Plane, Outcome], None] | None = None
    shard_mode: str = "corrupt"
    legs: tuple[bool, ...] = (False, True)
    notes: list[str] = field(default_factory=list)


class RecoveryDrillSupport:
    """Plane construction and the two standing proofs. Mixed into a ``_RestoreApplyMixin`` case."""

    def build_plane(self, case: Case, *, with_shard: bool) -> Plane:
        """K1, optional pre-backup damage, K3, the moved-on stamp, then the case's own damage."""
        from tests._fixture_isolation import guard_path
        from tests._harness import kaizen

        plane = Plane(root=Path(os.path.realpath(self._plane())),
                      has_shard=with_shard, shard_mode=case.shard_mode)
        if with_shard and case.shard_mode == "corrupt":
            guard_path(plane.shard, test_root=plane.root)
            self._seed_shard(plane.root, SHARD_NAME, self.IN_BACKUP)
        if case.before_backup is not None:
            case.before_backup(self, plane)
        self._stamp(plane.db, self.IN_BACKUP)
        rc, payload = kaizen(plane.root, "K3")
        self.assertEqual(rc, 0, f"{case.name}: K3 must succeed before a drill can run: {payload}")
        plane.backup_name = Path(payload["backup_dir"]).name
        self._stamp(plane.db, self.AFTER_BACKUP)
        if with_shard:
            self._invalidate_shard(case, plane)
        if case.after_backup is not None:
            case.after_backup(self, plane)
        return plane

    def _invalidate_shard(self, case: Case, plane: Plane) -> None:
        """Produce the case's invalid shard, in whichever of the two shapes R-04 names.

        ``corrupt`` is a shard the backup DID capture whose copy no longer verifies. ``missing`` is
        a shard the backup never captured while the workspace has one -- the state K3 records as
        ``shards_omitted`` when a funnel owns the shard at backup time. Both are 'invalid' in R-04's
        sense: neither can be installed, and both must end as ``rebuild_required``.
        """
        from tests._fixture_isolation import guard_path

        if case.shard_mode == "corrupt":
            self.assertTrue(plane.backup_shard.is_file(),
                            f"{case.name}: the fixture needs a backed-up shard to corrupt")
            guard_path(plane.backup_shard, test_root=plane.root)
            with plane.backup_shard.open("ab") as handle:
                handle.write(CORRUPT_TAG)
            return
        if case.shard_mode == "missing":
            self.assertFalse(plane.backup_shard.exists(),
                             f"{case.name}: a 'missing shard' fixture must not have been backed up")
            guard_path(plane.shard, test_root=plane.root)
            self._seed_shard(plane.root, SHARD_NAME, "never-backed-up")
            return
        raise AssertionError(f"unknown shard mode {case.shard_mode!r}")

    def run_leg(self, case: Case, plane: Plane) -> Outcome:
        """Plan, then apply under the case's injection, recording refusals rather than raising."""
        from kaizen_components.denials import KaizenDenied

        outcome = Outcome()
        try:
            outcome.plan = self._plan(plane.root, plane.backup_name)
        except KaizenDenied as denial:
            outcome.plan_denial = denial
        # A plan that raised leaves nothing to confirm, so apply is driven with a syntactically
        # valid but wrong hash: it must still fail on the SAME fault, never on the confirmation.
        confirm = outcome.plan["plan_sha256"] if outcome.plan is not None else "0" * 64
        injection = case.during_apply(self, plane) if case.during_apply is not None else None
        try:
            if injection is None:
                outcome.result = self._apply(plane.root, plane.backup_name, confirm)
            else:
                with injection:
                    outcome.result = self._apply(plane.root, plane.backup_name, confirm)
        except KaizenDenied as denial:
            outcome.denial = denial
        except BaseException as crash:  # noqa: BLE001 -- crash markers are BaseException by design
            if type(crash).__name__ != "SimulatedCrash":
                raise
            outcome.crash = crash
        return outcome

    def drill(self, case: Case) -> tuple[Outcome, Outcome]:
        """Run one R-04 case on both legs and carry both standing proofs. Returns (leg A, leg B)."""
        from tests._fixture_isolation import assert_no_violations, clear_violations

        clear_violations()
        legs: dict[bool, tuple[Plane, Outcome]] = {}
        for with_shard in case.legs:
            plane = self.build_plane(case, with_shard=with_shard)
            outcome = self.run_leg(case, plane)
            self.assert_control_verdict(case, plane, outcome)
            if with_shard:
                self.assert_invalid_shard_is_preserved_and_marked(case, plane, outcome)
            else:
                self.assert_restores_with_no_shard_present(case, plane, outcome)
            if case.inspect is not None:
                case.inspect(self, plane, outcome)
            legs[with_shard] = (plane, outcome)
        if set(case.legs) == {False, True}:
            self.assertEqual(
                legs[False][1].signature(), legs[True][1].signature(),
                f"{case.name}: the control verdict changed when a shard was present, so the record "
                f"plane's fate depends on derived data (ARC-051)",
            )
        assert_no_violations()
        return legs[False][1], legs.get(True, legs[False])[1]

    def assert_control_verdict(self, case: Case, plane: Plane, outcome: Outcome) -> None:
        """The control half did exactly what the case named, and the target is in a known state."""
        expect = case.expect
        kind, code = outcome.signature()
        detail = self._detail(outcome)
        self.assertEqual(kind, expect.outcome, f"{case.name}: {detail}")
        if expect.outcome == "refused":
            self.assertEqual(code, expect.denial, f"{case.name}: {detail}")
        if expect.stamp is not None:
            self.assertEqual(control_stamp(plane.db), expect.stamp,
                             f"{case.name}: the wrong database sits in the target position")
        if expect.valid_control:
            self.assertTrue(is_valid_control(plane.db),
                            f"{case.name}: the target is not a usable control database")

    def assert_restores_with_no_shard_present(self, case: Case, plane: Plane,
                                              outcome: Outcome) -> None:
        """Standing proof 1: the control verdict is reached in a workspace holding no shard at all."""
        self.assertEqual(plane.shard_files(), [],
                         f"{case.name}: leg A must have no shard, or it proves the wrong thing")
        if outcome.plan is not None:
            # Written as a set difference rather than an equality because a backup whose control
            # snapshot failed verification yields NO dispositions at all -- its corpus registry was
            # never readable -- and an empty disposition list is still "nothing to restore".
            dispositions = {item["disposition"] for item in outcome.plan["shards"]}
            self.assertFalse(dispositions - {"omit"},
                             f"{case.name}: a shard-free workspace has nothing to restore or rebuild")
            self.assertEqual([item["corpus_id"] for item in outcome.plan["shards"]
                              if item["rebuild_required"]], [])
            self.assertNotIn("DENIED_RESTORE_SHARD_PATH_ESCAPE",
                             [item["code"] for item in outcome.plan["blockers"]],
                             f"{case.name}: no shard may contribute to the control verdict here")
        if outcome.result is not None:
            self.assertTrue(outcome.result["restored"])
            self.assertEqual(outcome.result["rebuild_required"], [],
                             f"{case.name}: nothing may be marked for rebuild when nothing exists")
            self.assertEqual({item["outcome"] for item in outcome.result["shards"]}, {"skipped"})
        self.assertEqual(plane.shard_files(), [],
                         f"{case.name}: a restore must not conjure a shard that was never there")

    def assert_invalid_shard_is_preserved_and_marked(self, case: Case, plane: Plane,
                                                     outcome: Outcome) -> str:
        """Standing proof 2: the invalid shard survives and its corpus is marked for rebuild."""
        form = PRESERVED_ONLY
        if case.shard_mode == "corrupt":
            self.assertTrue(plane.backup_shard.is_file(),
                            f"{case.name}: a backup is evidence and its shard copy is never removed")
            self.assertEqual(plane.backup_shard.read_bytes()[-len(CORRUPT_TAG):], CORRUPT_TAG,
                             f"{case.name}: the corrupt backup copy was rewritten instead of kept")
        disposition = outcome.disposition()
        if disposition is not None:
            self.assertIn(disposition["disposition"], ("quarantine", "rebuild"),
                          f"{case.name}: an unusable shard may never be planned for installation")
            self.assertTrue(disposition["rebuild_required"],
                            f"{case.name}: an unusable shard must be marked rebuild_required")
            form = PLAN_MARKED
        record = outcome.shard_record()
        if record is not None:
            self.assertIn(CORPUS, outcome.result["rebuild_required"],
                          f"{case.name}: the applied result must name the corpus to rebuild")
            self.assertTrue(record["rebuild_required"], record)
            self.assertIn(record["outcome"], ("marked", "quarantined"), record)
            form = APPLIED_MARKED
        quarantined = record.get("quarantined") if record else None
        self.assertTrue(
            plane.shard.is_file() or (quarantined and (plane.root / quarantined).exists()),
            f"{case.name}: the workspace shard was neither preserved nor quarantined -- it is gone",
        )
        self.assertEqual(form, case.expect.standing_form,
                         f"{case.name}: standing proof 2 was carried as {form!r}, and the case "
                         f"declares {case.expect.standing_form!r}; a weaker form is not a pass")
        return form

    def _detail(self, outcome: Outcome) -> str:
        """A readable failure line naming whichever of the four observations actually happened."""
        if outcome.crash is not None:
            return f"crash={outcome.crash!r}"
        if outcome.denial is not None:
            return f"denial={outcome.denial.code} fields={json.dumps(outcome.denial.fields)[:400]}"
        if outcome.plan_denial is not None:
            return f"plan_denial={outcome.plan_denial.code}"
        if outcome.result is not None:
            return f"result restored={outcome.result['restored']}"
        return "no observation was recorded"
