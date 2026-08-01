"""Nothing is believed that can be recomputed, and no schema is opened that cannot be (task 2.4a).

Three gates in series, each of which fails silently if it is quietly removed. The manifest is
admitted only after its detached hash recomputes -- the ARC-057 rule the backup writer already
follows -- so a manifest edited after the fact is evidence of tampering rather than a description of
a backup. Every file the manifest names is re-hashed and separately asked whether SQLite still
considers it sound, rather than believed, so a snapshot that rotted on disk -- or one that was
already malformed when it was backed up, which is the usual reason a backup is being taken -- is
caught by the plan instead of by the database that receives it. And the schema stamp is
read out of the backed-up control database rather than lifted from the manifest's own ``schema``
block, because a disagreement between the two is itself a finding.

The classification is deliberately not binary, and the asymmetry is the point. A *newer* schema is
refused outright and raises, because restoring it would silently downgrade a database this engine
cannot represent. A schema that is merely older, or whose DDL manifest has drifted, is restorable:
both are repaired by an explicitly gated act afterwards, and refusing the rescue over either would
recreate exactly the deadlock -- the engine directing an operator to a recovery its own gate forbids
-- that task 2.1 existed to remove.
"""

from __future__ import annotations

import json

from tests.db_recovery.fixture import CONTROL_NAME, DETACHED_NAME, MANIFEST_NAME, RestoreFixtureMixin, STAMP


class RestorePlanHashAndSchemaRefusalPart(RestoreFixtureMixin):
    """Manifest gate, per-file content gate, and schema-compatibility classification."""

    # -- the manifest gate ---------------------------------------------------------------------

    def test_a_directory_with_no_manifest_is_not_a_backup(self) -> None:
        (self.backups / STAMP).mkdir()
        denial = self.denied(STAMP)
        self.assertEqual(denial.code, "DENIED_RESTORE_MANIFEST_MISSING", denial.fields)

    def test_a_manifest_with_no_detached_hash_is_refused(self) -> None:
        """An unhashed manifest cannot be distinguished from an edited one, so it is not trusted."""
        backup_dir = self.backup()
        (backup_dir / DETACHED_NAME).unlink()
        self.assertEqual(self.denied(STAMP).code, "DENIED_RESTORE_MANIFEST_UNHASHED")

    def test_a_manifest_edited_after_it_was_hashed_is_refused(self) -> None:
        backup_dir = self.backup()
        manifest = self.reread_manifest(backup_dir)
        manifest["files"][0]["sha256"] = "0" * 64
        self.write_manifest(backup_dir, manifest, detach=False)
        denial = self.denied(STAMP)
        self.assertEqual(denial.code, "DENIED_RESTORE_MANIFEST_TAMPERED", denial.fields)
        self.assertNotEqual(denial.fields["recorded_sha256"], denial.fields["actual_sha256"])

    def test_a_manifest_that_does_not_parse_is_refused_even_when_its_hash_matches(self) -> None:
        """A matching hash proves the bytes are intact, never that they mean anything."""
        backup_dir = self.backup()
        self.write_manifest_bytes(backup_dir, b"{not json at all")
        denial = self.denied(STAMP)
        self.assertEqual(denial.code, "DENIED_RESTORE_MANIFEST_MALFORMED", denial.fields)

    def test_a_manifest_of_an_unsupported_version_is_refused(self) -> None:
        """v1 recorded absolute machine paths and no detached hash, so it cannot be verified at all."""
        cases = [
            ("v1", {"version": 1, "files": []}),
            ("v3", {"version": 3, "files": []}),
            ("version absent", {"files": []}),
            ("not an object", [1, 2, 3]),
        ]
        for index, (label, payload) in enumerate(cases):
            with self.subTest(manifest=label):
                backup_dir = self.backups / f"2026020{index}T000000Z"
                backup_dir.mkdir()
                self.write_manifest_bytes(
                    backup_dir, (json.dumps(payload, indent=2) + "\n").encode("utf-8"))
                denial = self.denied(backup_dir.name)
                self.assertEqual(denial.code, "DENIED_RESTORE_MANIFEST_VERSION", denial.fields)

    def test_a_manifest_that_names_no_control_database_is_refused(self) -> None:
        """Every shard is derived data (ARC-051). Without the control database there is no restore."""
        backup_dir = self.backup()
        manifest = self.reread_manifest(backup_dir)
        manifest["files"] = [item for item in manifest["files"] if item.get("role") != "control"]
        self.write_manifest(backup_dir, manifest)
        denial = self.denied(STAMP)
        self.assertEqual(denial.code, "DENIED_RESTORE_MANIFEST_MALFORMED", denial.fields)
        self.assertIn("no control database", denial.fields["reason"])

    # -- the per-file content gate -------------------------------------------------------------

    def test_a_control_snapshot_whose_bytes_changed_blocks_the_plan(self) -> None:
        backup_dir = self.backup()
        clean = self.plan(STAMP)["plan_sha256"]
        self.append_bytes(backup_dir / CONTROL_NAME)

        plan = self.plan(STAMP)
        self.assertFalse(plan["applicable"])
        self.assertIn("DENIED_RESTORE_CONTROL_UNVERIFIED", self.blocker_codes(plan))
        self.assertFalse(plan["control"]["verified"])
        self.assertNotEqual(plan["control"]["actual_sha256"], plan["control"]["sha256"])
        self.assertEqual(plan["operations"], [], "an inapplicable plan proposes no operations")
        self.assertNotEqual(plan["plan_sha256"], clean,
                            "tampering must not be able to reproduce an already-confirmed hash")

    def test_a_control_snapshot_the_manifest_names_but_the_backup_lacks_blocks_the_plan(self) -> None:
        backup_dir = self.backup()
        (backup_dir / CONTROL_NAME).unlink()
        plan = self.plan(STAMP)
        self.assertFalse(plan["applicable"])
        self.assertIn("DENIED_RESTORE_CONTROL_UNVERIFIED", self.blocker_codes(plan))
        self.assertEqual(plan["control"]["integrity"], "missing")
        self.assertEqual(plan["shards"], [],
                         "an unverified control database registers no corpora to dispose of")

    def test_a_control_snapshot_that_hashes_correctly_but_is_damaged_blocks_the_plan(self) -> None:
        """The bytes are exactly the bytes the manifest hashed, and they are still not a database.

        This is the only state the integrity gate exists for, and it is reachable rather than
        contrived: K3 is required to back up a malformed control database -- being malformed is the
        usual reason a backup is being taken -- and the manifest then records that file's true hash.
        So the content gate passes, the schema stamp still reads and classifies ``current``, and the
        single blocker on the plan is the one ``PRAGMA integrity_check`` raised. Delete the integrity
        branch of ``verify_entry`` and this backup plans as applicable.
        """
        control = self.control_db()
        verdict = self.damage_database(control)
        backup_dir = self.backup(control=control)

        plan = self.plan(STAMP)
        self.assertFalse(plan["applicable"])
        self.assertEqual(self.blocker_codes(plan), ["DENIED_RESTORE_CONTROL_UNVERIFIED"],
                         "the integrity check must be the only thing refusing this backup")
        self.assertEqual(plan["blockers"][0]["detail"], "SQLite integrity_check did not return ok")
        self.assertFalse(plan["control"]["verified"])
        self.assertEqual(plan["control"]["actual_sha256"], plan["control"]["sha256"],
                         "the content gate passed: the file was corrupted before it was hashed")
        self.assertEqual(plan["control"]["integrity"], verdict)
        self.assertNotIn(plan["control"]["integrity"], ("ok", "missing"))
        self.assertEqual(plan["schema"]["classification"], "current",
                         "the schema gate passed too, so nothing else accounts for the refusal")
        self.assertEqual(plan["operations"], [], "an inapplicable plan proposes no operations")
        self.assertTrue((backup_dir / CONTROL_NAME).is_file(),
                        "a backup is evidence; a refusal preserves the artefact in place")

    def test_a_damaged_database_is_invalid_even_when_its_hash_is_the_expected_one(self) -> None:
        """The same gate on the apply side, where the answer decides whether a cutover is kept.

        ``validate_database`` is asked one question after a restore installs bytes: is this usable
        right now? A hash match answers only that the right bytes arrived. The integrity check is
        what makes the answer no, and it must come back before the schema is classified -- a schema
        read out of a malformed file is not a fact about the schema.
        """
        from kaizen_components.db_recovery.verification import validate_database

        control = self.control_db()
        verdict = self.damage_database(control)
        result = validate_database(control, expected_sha256=self.entry(control)["sha256"],
                                   control=True)
        self.assertFalse(result["valid"])
        self.assertTrue(result["sha256_match"], "the installed bytes are the verified bytes")
        self.assertEqual(result["integrity"], verdict)
        self.assertEqual(result["reason"], "SQLite integrity_check did not return ok")
        self.assertNotIn("schema", result, "integrity answers before the schema is classified")

    def test_a_verified_shard_restores_and_a_changed_one_quarantines(self) -> None:
        """A shard defect is never a control-restore failure: it quarantines and marks for rebuild."""
        shard = self.shard_db("AI/db/vectors/evidence.db")
        backup_dir = self.backup(shards=[("evidence", shard)])

        plan = self.plan(STAMP)
        record = self.disposition(plan, "evidence")
        self.assertEqual(record["disposition"], "restore", record)
        self.assertEqual(record["integrity"], "ok", record)
        self.assertFalse(record["rebuild_required"])
        self.assertIn("replace-shard", [item["op"] for item in plan["operations"]])

        self.append_bytes(backup_dir / "evidence.db")
        plan = self.plan(STAMP)
        record = self.disposition(plan, "evidence")
        self.assertEqual(record["disposition"], "quarantine", record)
        self.assertTrue(record["rebuild_required"], record)
        self.assertIn("hash", record["reason"])
        self.assertTrue(plan["applicable"], plan["blockers"])
        operations = [item["op"] for item in plan["operations"]]
        self.assertNotIn("replace-shard", operations,
                         "an unverified shard copy must never be installed")
        self.assertIn("mark-rebuild", operations)
        self.assertTrue((backup_dir / "evidence.db").is_file(),
                        "a backup is evidence; quarantine preserves the artefact in place")

    # -- schema compatibility ------------------------------------------------------------------

    def test_a_freshly_stamped_control_schema_classifies_as_current(self) -> None:
        """The baseline the other classifications are read against, on a real engine-built stamp."""
        from kaizen_components.db_schema import MIGRATION_ID, SCHEMA_VERSION

        self.backup()
        schema = self.plan(STAMP)["schema"]
        self.assertEqual(schema["classification"], "current", schema)
        self.assertEqual(schema["schema_version"], SCHEMA_VERSION)
        self.assertEqual(schema["migration_id"], MIGRATION_ID)
        self.assertTrue(schema["manifest_match"], schema)
        self.assertEqual(schema["stored_manifest_hash"], schema["expected_manifest_hash"])

    def test_a_newer_than_engine_control_schema_is_refused_outright(self) -> None:
        """Refused, not blocked: restoring it would downgrade data this engine cannot represent."""
        from kaizen_components.db_schema import SCHEMA_VERSION

        control = self.control_db()
        self.restamp(control, schema_version=SCHEMA_VERSION + 1)
        self.backup(control=control)
        denial = self.denied(STAMP)
        self.assertEqual(denial.code, "DENIED_RESTORE_SCHEMA_NEWER", denial.fields)
        self.assertEqual(denial.fields["backup_schema_version"], SCHEMA_VERSION + 1)
        self.assertEqual(denial.fields["engine_schema_version"], SCHEMA_VERSION)
        self.assertIn("upgrade the engine", denial.fields["required_action"])

    def test_an_older_control_schema_is_compatible_and_still_applicable(self) -> None:
        """It restores byte for byte; moving it forward is a separately gated act afterwards."""
        from kaizen_components.db_schema import SCHEMA_VERSION

        control = self.control_db()
        self.restamp(control, schema_version=SCHEMA_VERSION - 1, migration_id="older-baseline")
        self.backup(control=control)
        plan = self.plan(STAMP)
        self.assertEqual(plan["schema"]["classification"], "older_compatible", plan["schema"])
        self.assertEqual(plan["schema"]["schema_version"], SCHEMA_VERSION - 1)
        self.assertTrue(plan["applicable"], plan["blockers"])
        self.assertNotEqual(plan["operations"], [])

    def test_a_drifted_ddl_manifest_is_classified_but_does_not_block_the_rescue(self) -> None:
        """Repaired by ``K1 --restamp-manifest`` after the restore, never by refusing the restore."""
        control = self.control_db()
        self.restamp(control, manifest_hash="drifted-away-from-the-ddl")
        self.backup(control=control)
        plan = self.plan(STAMP)
        self.assertEqual(plan["schema"]["classification"], "drifted", plan["schema"])
        self.assertFalse(plan["schema"]["manifest_match"])
        self.assertEqual(plan["schema"]["stored_manifest_hash"], "drifted-away-from-the-ddl")
        self.assertTrue(plan["applicable"], plan["blockers"])

    def test_an_unrecognised_migration_id_at_the_current_version_blocks_the_plan(self) -> None:
        """Same version number, different history: the bytes are not what this engine expects."""
        control = self.control_db()
        self.restamp(control, migration_id="some-other-v1")
        self.backup(control=control)
        plan = self.plan(STAMP)
        self.assertEqual(plan["schema"]["classification"], "incompatible_migration", plan["schema"])
        self.assertIn("DENIED_RESTORE_SCHEMA_INCOMPATIBLE", self.blocker_codes(plan))
        self.assertFalse(plan["applicable"])
        self.assertEqual(plan["operations"], [])

    def test_a_stamp_this_engine_cannot_read_classifies_unreadable_and_blocks(self) -> None:
        """No row, and a version that is not a number, are the same fact: nothing to compare."""
        cases = [
            ("no current row", lambda db: self._drop_stamp(db)),
            ("version is not an integer", lambda db: self.restamp(db, schema_version="two")),
        ]
        for index, (label, mutate) in enumerate(cases):
            with self.subTest(stamp=label):
                control = self.control_db(f"AI/db/unreadable-{index}.db")
                mutate(control)
                backup_dir = self.backup(stamp=f"2026030{index}T000000Z", control=control)
                plan = self.plan(backup_dir.name)
                self.assertEqual(plan["schema"]["classification"], "unreadable", plan["schema"])
                self.assertIn("DENIED_RESTORE_SCHEMA_INCOMPATIBLE", self.blocker_codes(plan))
                self.assertFalse(plan["applicable"])

    def _drop_stamp(self, database) -> None:
        import sqlite3

        conn = sqlite3.connect(str(database), timeout=5.0, isolation_level=None)
        try:
            conn.execute("DELETE FROM schema_version WHERE id = 'current'")
        finally:
            conn.close()

    def test_the_manifest_gate_runs_before_anything_is_opened(self) -> None:
        """Ordering is a property: an unhashed manifest must be refused without reading a database.

        Proven by removing the databases the manifest names and keeping the manifest fault. If the
        content gate ran first the refusal would name a missing file; because the manifest gate runs
        first, the refusal is still about the manifest.
        """
        backup_dir = self.backup()
        (backup_dir / CONTROL_NAME).unlink()
        (backup_dir / DETACHED_NAME).unlink()
        self.assertEqual(self.denied(STAMP).code, "DENIED_RESTORE_MANIFEST_UNHASHED")
        self.assertTrue((backup_dir / MANIFEST_NAME).is_file())
