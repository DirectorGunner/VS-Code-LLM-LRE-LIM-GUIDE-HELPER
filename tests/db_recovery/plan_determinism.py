"""``plan_sha256`` is canonical, alias-proof, and moves on any changed input (plan task 2.4a).

The apply phase demands this hash back unchanged before it touches a byte, so the hash is the whole
of the operator's authorization. Three properties have to hold for that to mean anything, and each
one fails in a different, quiet way.

It must ignore how the plan happens to be written down, or a confirmation would expire whenever a
serializer changed. It must collapse every spelling of one backup directory to one value, or an
operator could confirm a plan for ``backups/x`` and apply one for ``BACKUPS\\X\\.\\`` while the
engine believed they were different plans -- or, worse, believed they were the same when a junction
had been re-aimed between the two. And it must move for *any* change to what was verified, or a
confirmed plan could be applied against bytes nobody confirmed.
"""

from __future__ import annotations

import os
from pathlib import Path

from tests.db_recovery.fixture import (
    CONTROL_NAME,
    RestoreFixtureMixin,
    STAMP,
    separator_variants,
    shuffled_deep,
)


class RestorePlanDeterminismPart(RestoreFixtureMixin):
    """Canonicality, path aliasing, and sensitivity to changed inputs."""

    def test_the_plan_hash_ignores_key_order_at_every_depth(self) -> None:
        from kaizen_components.db_recovery import planning

        self.backup()
        plan = self.plan(STAMP)
        reordered = shuffled_deep(plan)

        self.assertNotEqual(list(plan), list(reordered), "the fixture must actually reorder keys")
        self.assertNotEqual(
            list(plan["control"]), list(reordered["control"]),
            "the fixture must reorder nested mappings too, or this proves only the top level",
        )
        self.assertEqual(plan, reordered, "reordering keys must not change any value")
        self.assertEqual(planning.plan_sha256(reordered), plan["plan_sha256"])

    def test_reordering_the_manifest_bytes_changes_only_the_evidence_hashes(self) -> None:
        """A manifest rewritten with the same content in a different layout plans the same restore.

        Two hashes are expected to move and are the reason this is not a contradiction of the
        slow-lane refusal test: ``manifest_sha256`` records the exact bytes admitted, and
        ``plan_sha256`` covers it. Everything the plan would *do* is derived from content, so nothing
        else may move. If a path, a disposition, or an operation shifted with layout, a confirmed
        plan would not describe the same work after a harmless re-serialization.
        """
        backup_dir = self.backup()
        first = self.plan(STAMP)
        original = self.reread_manifest(backup_dir)

        self.write_manifest(backup_dir, shuffled_deep(original))
        self.assertEqual(self.reread_manifest(backup_dir), original,
                         "the fixture must change layout only, never content")

        second = self.plan(STAMP)
        self.assertTrue(second["applicable"], second["blockers"])
        self.assertNotEqual(second["manifest_sha256"], first["manifest_sha256"])
        self.assertNotEqual(second["plan_sha256"], first["plan_sha256"])
        moved = {key for key in first if first[key] != second[key]}
        self.assertEqual(moved, {"manifest_sha256", "plan_sha256"},
                         "manifest layout may not change what the plan proposes")

    def _aliases(self, backup_dir: Path) -> list[str]:
        absolute = str(backup_dir)
        return [
            STAMP,
            os.path.join(".", STAMP),
            os.path.join(STAMP, os.pardir, STAMP),
            absolute,
            absolute + os.sep,
            os.path.join(absolute, os.curdir),
            *separator_variants(absolute),
        ]

    def test_every_alias_of_one_backup_directory_yields_one_plan(self) -> None:
        backup_dir = self.backup()
        plans = {alias: self.plan(alias) for alias in self._aliases(backup_dir)}
        hashes = {alias: plan["plan_sha256"] for alias, plan in plans.items()}
        self.assertEqual(len(set(hashes.values())), 1,
                         f"one backup directory must produce exactly one plan hash: {hashes}")
        self.assertEqual({plan["backup_dir"] for plan in plans.values()},
                         {f"AI/db/backups/{STAMP}"},
                         "the plan must record one canonical spelling of the directory")

    def test_the_resolver_itself_collapses_every_alias_to_one_canonical_path(self) -> None:
        """Asserted at the resolver as well as end to end, because the two are not the same claim.

        ``backup_root.rooted`` re-canonicalizes when it renders the plan, so a resolver that returned
        an uncanonical path would still produce an identical ``plan_sha256`` -- measured, not assumed.
        The end-to-end assertion above therefore cannot see a break here, and this one can. The
        resolver's own guarantee is separately load-bearing: task 2.3's apply opens, stages beside,
        and renames onto the paths it hands back, and the plan is confirmed by hash before it does.
        """
        from kaizen_components.db_recovery.backup_root import resolve_backup_dir

        backup_dir = self.backup()
        resolved = {str(resolve_backup_dir(self.backups, alias))
                    for alias in self._aliases(backup_dir)}
        self.assertEqual(resolved, {os.path.realpath(backup_dir)},
                         f"the resolver must return exactly one spelling: {sorted(resolved)}")

    def test_planning_twice_reproduces_the_plan_and_creates_nothing(self) -> None:
        """A hash is only a confirmation if re-deriving it is a pure read that yields the same value."""
        self.backup()
        before = self.tree()
        first = self.plan(STAMP)
        second = self.plan(STAMP)
        self.assertEqual(first, second, "planning twice must produce the identical plan")
        self.assertEqual(self.tree(), before, "planning must create, delete, or rename nothing")
        self.assert_no_process_artefacts()

    def test_any_changed_backup_byte_moves_the_plan_hash(self) -> None:
        shard = self.shard_db("AI/db/vectors/evidence.db")
        backup_dir = self.backup(shards=[("evidence", shard)])
        baseline = self.plan(STAMP)["plan_sha256"]
        self.assertEqual(len(baseline), 64)

        for name in (CONTROL_NAME, "evidence.db"):
            with self.subTest(changed=name):
                target = backup_dir / name
                original = target.read_bytes()
                self.addCleanup(target.write_bytes, original)
                self.append_bytes(target, b"\x00")
                self.assertNotEqual(
                    self.plan(STAMP)["plan_sha256"], baseline,
                    f"a changed byte in {name} must not reproduce an already-confirmed hash",
                )
                target.write_bytes(original)

        self.assertEqual(self.plan(STAMP)["plan_sha256"], baseline,
                         "restoring the bytes must restore the hash; nothing else may have shifted")

    def test_a_manifest_content_change_moves_the_plan_hash(self) -> None:
        """Content, not only the databases: the manifest is an input the plan is confirmed against."""
        backup_dir = self.backup()
        baseline = self.plan(STAMP)["plan_sha256"]
        manifest = self.reread_manifest(backup_dir)
        manifest["control"]["classification"] = "malformed-recovered"
        self.write_manifest(backup_dir, manifest)
        plan = self.plan(STAMP)
        self.assertEqual(plan["control"]["classification"], "malformed-recovered")
        self.assertNotEqual(plan["plan_sha256"], baseline)

    def test_a_second_backup_of_identical_bytes_is_a_different_plan(self) -> None:
        """Same content, different directory: the plan names *which* backup, not merely what is in it."""
        control = self.control_db()
        first = self.backup(stamp=STAMP, control=control)
        second = self.backup(stamp="20260102T000000Z", control=control)
        self.assertEqual(
            (first / CONTROL_NAME).read_bytes(), (second / CONTROL_NAME).read_bytes(),
            "the fixture must stage byte-identical copies for this to prove anything",
        )
        self.assertNotEqual(self.plan(STAMP)["plan_sha256"],
                            self.plan("20260102T000000Z")["plan_sha256"])

    def test_the_plan_records_the_engine_it_was_planned_by(self) -> None:
        """A restore is only compatible with respect to some engine, so the plan names that engine."""
        from kaizen_components.db_schema import MIGRATION_ID, SCHEMA_VERSION

        self.backup()
        plan = self.plan(STAMP)
        self.assertEqual(plan["engine"],
                         {"schema_version": SCHEMA_VERSION, "migration_id": MIGRATION_ID})
        self.assertEqual(plan["target_db"], "AI/db/kaizen.db")
        self.assertEqual(Path(plan["backup_dir"]).as_posix(), f"AI/db/backups/{STAMP}")
