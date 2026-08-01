"""Rooted-path confinement and reparse refusal on both untrusted inputs (plan task 2.4a).

A restore takes two path inputs, and only the obvious one looks like input. The operator names a
backup directory, and the *backed-up control database* names where every shard belongs. The second
is data read out of a file the restore is about to trust, which makes it exactly as untrusted as the
first, and it is the one a reader is likely to forget.

Both are confined the same way: resolve, refuse anything that does not land strictly beneath its
root, and refuse a link or junction at any component along the way. The reparse rule is not
redundant with the containment rule even when the link points *inside* the root. A junction can be
re-aimed between the moment a plan is confirmed and the moment it is applied, and the plan would
still hash the same while naming different bytes -- so the tests below deliberately aim their link
at a legitimate directory inside the backup root, where a containment-only check would pass.
"""

from __future__ import annotations

import os

from tests._fixture_isolation import make_link
from tests.db_recovery.fixture import RestoreFixtureMixin, STAMP


class RestorePlanPathRefusalPart(RestoreFixtureMixin):
    """Every path a restore is handed is confined before anything is opened."""

    def test_a_relative_escape_above_the_backup_root_is_refused(self) -> None:
        self.backup()
        for raw in (os.path.join(os.pardir, STAMP),
                    os.path.join(os.pardir, os.pardir, os.pardir, STAMP),
                    os.path.join(STAMP, os.pardir, os.pardir, "vectors")):
            with self.subTest(raw=raw):
                self.assertEqual(self.denied(raw).code, "DENIED_RESTORE_PATH_ESCAPE")

    def test_an_absolute_path_outside_the_backup_root_is_refused(self) -> None:
        self.backup()
        for raw in (self.root / "AI" / "db", self.root, self.root.parent):
            with self.subTest(raw=str(raw)):
                denial = self.denied(str(raw))
                self.assertEqual(denial.code, "DENIED_RESTORE_PATH_ESCAPE", denial.fields)

    def test_the_backup_root_itself_is_not_a_backup(self) -> None:
        """Naming the root would restore from a directory holding every backup at once."""
        self.backup()
        for raw in (str(self.backups), str(self.backups) + os.sep, os.curdir):
            with self.subTest(raw=raw):
                denial = self.denied(raw)
                self.assertEqual(denial.code, "DENIED_RESTORE_PATH_ESCAPE", denial.fields)
                self.assertIn("not the root itself", denial.fields["required_action"])

    def test_a_missing_or_blank_argument_is_refused_rather_than_defaulted(self) -> None:
        """No default backup exists. Guessing one is how a restore hits the wrong database."""
        self.backup()
        for raw in (None, "", "   ", "\t\n"):
            with self.subTest(raw=repr(raw)):
                self.assertEqual(self.denied(raw).code, "DENIED_RESTORE_PATH_REQUIRED")

    def test_a_backup_directory_that_does_not_exist_is_refused(self) -> None:
        self.backup()
        denial = self.denied("20200101T000000Z")
        self.assertEqual(denial.code, "DENIED_RESTORE_BACKUP_NOT_FOUND", denial.fields)

    def test_a_file_inside_the_backup_root_is_not_a_backup_directory(self) -> None:
        self.backup()
        stray = self.backups / "notes.txt"
        stray.write_text("not a backup\n", encoding="utf-8")
        denial = self.denied("notes.txt")
        self.assertEqual(denial.code, "DENIED_RESTORE_BACKUP_NOT_FOUND", denial.fields)

    def test_a_link_inside_the_backup_root_is_refused_even_when_it_aims_inside(self) -> None:
        """Containment alone would admit this. The refusal is about re-aimability, not escape."""
        backup_dir = self.backup()
        link = self.backups / "latest"
        if not make_link(link, backup_dir):
            self.skipTest("this platform cannot create a directory link without privilege")
        self.assertTrue(self.plan(STAMP)["applicable"],
                        "the real directory must still plan, or the fixture proves nothing")
        denial = self.denied("latest")
        self.assertEqual(denial.code, "DENIED_RESTORE_PATH_REPARSE", denial.fields)
        self.assertEqual(os.path.normcase(denial.fields["path"]),
                         os.path.normcase(str(link)))

    def test_a_link_at_an_intermediate_component_is_refused(self) -> None:
        """The whole chain from the root down is walked, not only the final component."""
        backup_dir = self.backup()
        nested = backup_dir / "inner"
        nested.mkdir()
        link = self.backups / "aliased"
        if not make_link(link, backup_dir):
            self.skipTest("this platform cannot create a directory link without privilege")
        denial = self.denied(os.path.join("aliased", "inner"))
        self.assertEqual(denial.code, "DENIED_RESTORE_PATH_REPARSE", denial.fields)
        self.assertEqual(os.path.normcase(denial.fields["path"]), os.path.normcase(str(link)),
                         "the refusal must name the link component, not the leaf")

    def test_a_registered_shard_path_that_escapes_the_vector_root_is_quarantined(self) -> None:
        """The backed-up control database is data, so the shard paths it stores are untrusted input.

        Quarantine rather than a raised denial: one corpus pointing somewhere it may not is a fact
        about that corpus, and a plan that refused outright would take the whole control database
        down with it -- which is usually the thing the operator is trying to rescue.
        """
        escapes = [
            ("above the vector root", os.path.join("AI", "db", "kaizen.db")),
            ("the vector root itself", os.path.join("AI", "db", "vectors")),
            ("traversal out and back", os.path.join("AI", "db", "vectors", os.pardir, "escaped.db")),
            ("absolute and elsewhere", str(self.root.parent / "elsewhere.db")),
        ]
        for index, (label, shard_path) in enumerate(escapes):
            with self.subTest(shard_path=label):
                control = self.control_db(f"AI/db/source-{index}.db")
                self.set_shard_path(control, "evidence", shard_path)
                backup_dir = self.backup(stamp=f"2026010{index}T000000Z", control=control)
                plan = self.plan(backup_dir.name)
                record = self.disposition(plan, "evidence")
                self.assertEqual(record["disposition"], "quarantine", record)
                self.assertTrue(record["rebuild_required"], record)
                self.assertIsNone(record["target"], record)
                self.assertIn("DENIED_RESTORE_SHARD_PATH_ESCAPE", self.blocker_codes(plan))
                self.assertFalse(plan["applicable"])
                self.assertEqual(plan["operations"], [],
                                 "an inapplicable plan proposes no operations")

    def test_a_registered_shard_path_inside_the_vector_root_is_accepted(self) -> None:
        """The confinement rule has to admit the legitimate case, or it is refusing everything."""
        control = self.control_db()
        self.set_shard_path(control, "evidence", os.path.join("AI", "db", "vectors", "nested", "e.db"))
        backup_dir = self.backup(control=control)
        plan = self.plan(backup_dir.name)
        record = self.disposition(plan, "evidence")
        self.assertEqual(record["target"], "AI/db/vectors/nested/e.db")
        self.assertNotIn("DENIED_RESTORE_SHARD_PATH_ESCAPE", self.blocker_codes(plan))
        self.assertTrue(plan["applicable"], plan["blockers"])
