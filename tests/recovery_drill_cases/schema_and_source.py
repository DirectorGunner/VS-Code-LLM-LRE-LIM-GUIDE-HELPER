"""R-04 cases decided by fixture construction alone: schema state, source bytes, manifest bytes.

Five of the thirteen cases need no crash seam and no process. They are decided entirely by what is
stamped in a control database and what bytes are in the backup directory, which makes them the
cheapest half of the matrix and the half whose failure is least ambiguous.

Two of them are the load-bearing ones for D-03. "Pending migration" is the state in which the engine
refuses ordinary work -- and a restore has to be the operation that still runs, because it is the
one the refusal itself sends the operator to. "Older schema" then proves the restore is not
validated through the engine's write gate: the restored database is deliberately one that
``ensure_schema`` would refuse to write to, and the restore still succeeds.
"""

from __future__ import annotations

import json

from tests.recovery_drill_cases.support import (
    APPLIED_MARKED,
    PLAN_MARKED,
    PRESERVED_ONLY,
    Case,
    Expect,
    flip_a_byte,
    is_valid_control,
    stamp_schema_version,
)


def _assert_nothing_moved(case, plane, outcome) -> None:
    """A refusal taken before the rescue directory exists is a refusal that moved nothing.

    ``apply_restore`` claims its rescue directory only after the plan is recomputed, confirmed and
    found applicable (``apply.py:212-236``), so the absence of ``AI/db/restore-rescue`` is a
    positive proof that the refusal happened before the first byte -- stronger and cheaper than
    comparing a tree digest, because it names the exact instruction the refusal preceded.
    """
    case.assertFalse((plane.root / "AI" / "db" / "restore-rescue").exists(),
                     "a refused restore must not have claimed a rescue directory")
    case.assertEqual(case._siblings(plane.root, ".staged-"), [])
    case.assertEqual(case._siblings(plane.root, ".retired-"), [])


class SchemaAndSourceDrills:
    """Cases 1-5 of the R-04 matrix: pending migration, older, newer, corrupt source, manifest."""

    def test_drill_pending_migration_restores_from_inside_the_write_gate_deadlock(self) -> None:
        """Case 1. The workspace has a forward migration pending, so the engine refuses to work.

        This is the D-03 state read from the target's side rather than the backup's: the live
        control database is stamped BEHIND the engine, ``K1`` refuses with
        ``DENIED_SCHEMA_FORWARD_REQUIRED`` and its own ``required_action`` tells the operator to
        back up and migrate. A restore has to remain available from inside that state, because a
        workspace that can neither work nor recover has no exit.
        """

        def strand_the_engine(case, plane) -> None:
            from tests._harness import kaizen

            stamp_schema_version(plane.db, 0)
            rc, payload = kaizen(plane.root, "K1", "--integrity")
            case.assertEqual(rc, 2, f"the fixture requires a stranded engine, got {payload}")
            case.assertEqual(payload.get("code"), "DENIED_SCHEMA_FORWARD_REQUIRED", payload)

        def inspect(case, plane, outcome) -> None:
            case.assertEqual(outcome.plan["schema"]["classification"], "current",
                             "the BACKUP is current; only the target is behind")
            case.assertTrue(outcome.result["restored"])

        self.drill(Case(
            name="pending migration",
            expect=Expect(outcome="restored", stamp=self.IN_BACKUP,
                          standing_form=APPLIED_MARKED),
            after_backup=strand_the_engine,
            inspect=inspect,
        ))

    def test_drill_older_schema_restores_and_is_validated_without_the_write_gate(self) -> None:
        """Case 2a. A backup stamped behind the engine restores byte for byte and validates.

        ``classify_schema`` calls this ``older_compatible`` and deliberately does not make it a
        blocker (``verification.py:169-217``). The drill's point is the step after: the installed
        database is one ``ensure_schema`` would refuse (``schema_lifecycle.py:438-447``), so a
        post-swap validation routed through the engine's gate would refuse a restore that had just
        succeeded and roll back a perfectly good database. It must not, and this proves it does not.
        """

        def age_the_backup(case, plane) -> None:
            stamp_schema_version(plane.db, 0)

        def inspect(case, plane, outcome) -> None:
            case.assertEqual(outcome.plan["schema"]["classification"], "older_compatible")
            case.assertTrue(outcome.plan["applicable"], outcome.plan["blockers"])
            validation = outcome.result["control"]["validation"]
            case.assertTrue(validation["valid"], validation)
            case.assertEqual(validation["schema"]["classification"], "older_compatible")
            case.assertEqual(validation["schema"]["schema_version"], 0,
                             "the restore must install the backup's bytes, not migrate them")

        self.drill(Case(
            name="older schema",
            expect=Expect(outcome="restored", stamp=self.IN_BACKUP,
                          standing_form=APPLIED_MARKED),
            before_backup=age_the_backup,
            inspect=inspect,
        ))

    def test_drill_newer_schema_is_refused_before_the_plan_is_even_assembled(self) -> None:
        """Case 2b. A backup from a newer engine is refused outright; downgrading is never silent.

        The refusal is raised inside ``classify_schema`` while the plan is still being assembled
        (``verification.py:198-207``), so it reaches the operator as a denial rather than as an
        inapplicable plan. Standing proof 2 therefore degrades to preservation alone -- no
        disposition is ever computed -- and the case declares that form rather than skipping it.
        """

        def advance_the_backup(case, plane) -> None:
            stamp_schema_version(plane.db, 2)

        def inspect(case, plane, outcome) -> None:
            case.assertIsNone(outcome.plan, "no plan may be produced for a newer-than-engine backup")
            case.assertEqual(outcome.plan_denial.code, "DENIED_RESTORE_SCHEMA_NEWER")
            case.assertEqual(outcome.denial.fields["backup_schema_version"], 2)
            case.assertEqual(outcome.denial.fields["engine_schema_version"], 1)
            _assert_nothing_moved(case, plane, outcome)

        self.drill(Case(
            name="newer schema",
            expect=Expect(outcome="refused", denial="DENIED_RESTORE_SCHEMA_NEWER",
                          stamp=self.AFTER_BACKUP, standing_form=PRESERVED_ONLY),
            before_backup=advance_the_backup,
            inspect=inspect,
        ))

    def test_drill_corrupt_source_blocks_the_plan_and_preserves_the_evidence(self) -> None:
        """Case 3. The backed-up control snapshot no longer hashes to what the manifest recorded.

        The flip is made inside the file rather than appended, so the length is unchanged and only
        the content hash can catch it -- which is the check the plan actually relies on. The corrupt
        snapshot is left exactly where it is: a backup is evidence, and a restore that renamed or
        rewrote the artefact would destroy what a later forensic pass needs.
        """

        def corrupt_the_snapshot(case, plane) -> None:
            snapshot = plane.backup_dir / "kaizen.db"
            case.assertTrue(snapshot.is_file(), "the fixture needs a backed-up control snapshot")
            plane.stash["before"] = snapshot.read_bytes()
            flip_a_byte(snapshot)

        def inspect(case, plane, outcome) -> None:
            snapshot = plane.backup_dir / "kaizen.db"
            case.assertFalse(outcome.plan["applicable"])
            case.assertIn("DENIED_RESTORE_CONTROL_UNVERIFIED",
                          [item["code"] for item in outcome.plan["blockers"]])
            case.assertFalse(outcome.plan["control"]["verified"])
            case.assertNotEqual(outcome.plan["control"]["actual_sha256"],
                                outcome.plan["control"]["sha256"])
            case.assertEqual(len(snapshot.read_bytes()), len(plane.stash["before"]))
            case.assertNotEqual(snapshot.read_bytes(), plane.stash["before"])
            _assert_nothing_moved(case, plane, outcome)

        self.drill(Case(
            name="corrupt source",
            expect=Expect(outcome="refused", denial="DENIED_RESTORE_NOT_APPLICABLE",
                          stamp=self.AFTER_BACKUP, standing_form=PLAN_MARKED),
            after_backup=corrupt_the_snapshot,
            inspect=inspect,
        ))

    def test_drill_tampered_manifest_is_refused_whether_or_not_it_was_re_signed(self) -> None:
        """Case 4. Both tampers, because the cheap one alone would prove the wrong thing.

        Editing the manifest and leaving the detached hash behind is caught by ``load_manifest``
        (``verification.py:74-84``). But anyone who can rewrite the manifest can also recompute that
        hash, and then the backup is internally consistent and lying. The second drill re-signs the
        tamper, and it is caught only because every listed file is re-hashed rather than believed --
        which is the property worth having and the one a single drill would have left untested.
        """
        self.drill(Case(
            name="tampered manifest (detached hash left behind)",
            expect=Expect(outcome="refused", denial="DENIED_RESTORE_MANIFEST_TAMPERED",
                          stamp=self.AFTER_BACKUP, standing_form=PRESERVED_ONLY),
            after_backup=_tamper_without_resigning,
            inspect=_inspect_unsigned_tamper,
        ))
        self.drill(Case(
            name="tampered manifest (re-signed)",
            expect=Expect(outcome="refused", denial="DENIED_RESTORE_NOT_APPLICABLE",
                          stamp=self.AFTER_BACKUP, standing_form=PLAN_MARKED),
            after_backup=_tamper_and_resign,
            inspect=_inspect_resigned_tamper,
        ))


def _manifest_paths(plane):
    manifest = plane.backup_dir / "backup-manifest.json"
    return manifest, manifest.with_name(manifest.name + ".sha256")


def _tamper_without_resigning(case, plane) -> None:
    manifest, detached = _manifest_paths(plane)
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    payload["source_commit"] = "tampered"
    plane.stash["recorded"] = detached.read_text(encoding="utf-8").strip()
    manifest.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8")


def _inspect_unsigned_tamper(case, plane, outcome) -> None:
    case.assertIsNone(outcome.plan, "a manifest that fails its own hash may not produce a plan")
    case.assertEqual(outcome.plan_denial.code, "DENIED_RESTORE_MANIFEST_TAMPERED")
    case.assertEqual(outcome.denial.fields["recorded_sha256"], plane.stash["recorded"])
    case.assertNotEqual(outcome.denial.fields["actual_sha256"], plane.stash["recorded"])
    _assert_nothing_moved(case, plane, outcome)


def _tamper_and_resign(case, plane) -> None:
    """Rewrite the control entry's recorded hash and re-sign, so only re-hashing can catch it."""
    from kaizen_components.hashing import file_sha256

    manifest, detached = _manifest_paths(plane)
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    for entry in payload["files"]:
        if entry.get("role") == "control":
            plane.stash["claimed"] = entry["sha256"] = "0" * 64
    payload["control"]["sha256"] = "0" * 64
    manifest.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8")
    detached.write_text(file_sha256(manifest) + "\n", encoding="utf-8")


def _inspect_resigned_tamper(case, plane, outcome) -> None:
    case.assertIsNotNone(outcome.plan, "a re-signed manifest is admitted, then disbelieved")
    case.assertEqual(outcome.plan["control"]["sha256"], "0" * 64)
    case.assertNotEqual(outcome.plan["control"]["actual_sha256"], "0" * 64)
    case.assertFalse(outcome.plan["control"]["verified"])
    case.assertIn("DENIED_RESTORE_CONTROL_UNVERIFIED",
                  [item["code"] for item in outcome.plan["blockers"]])
    case.assertTrue(is_valid_control(plane.backup_dir / "kaizen.db"),
                    "the snapshot itself is sound; only the manifest lied about it")
    _assert_nothing_moved(case, plane, outcome)
