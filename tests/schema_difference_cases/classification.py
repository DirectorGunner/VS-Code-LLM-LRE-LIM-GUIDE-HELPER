"""The four schema-difference classes and what each one is allowed to do (ARC-067, plan task 3.9).

Schema drift has four classes with separate behavior. Missing declared objects require K1, divergent
shape and classification failure deny writes, unexpected objects remain warnings, and identity-only
drift does not masquerade as shape failure. Every write transaction must classify live objects even
when the stored manifest identity already matches.
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys

from tests._harness import REPO_ROOT
from kaizen_components.database_lifecycle import schema_difference
from kaizen_components.db_schema import DDL


def direct_sql(db_path, *statements: str) -> None:
    """Execute raw SQL against an isolated database in a SEPARATE process.

    A separate process exits deterministically, releasing the Windows file handle before the next CLI
    subprocess opens the same database. Mirrors ``tests/test_schema._direct_sql``, which cannot be
    imported here without a cycle back into the module that mounts these cases.
    """

    script = (
        "import sqlite3, sys\n"
        "conn = sqlite3.connect(sys.argv[1])\n"
        "for stmt in sys.argv[2:]:\n"
        "    conn.execute(stmt)\n"
        "conn.commit()\n"
        "conn.close()\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script, str(db_path), *statements], capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise AssertionError(f"direct SQL failed: {proc.stderr or proc.stdout}")


def stored_manifest_hash(db_path) -> str:
    conn = sqlite3.connect(str(db_path))
    try:
        return str(conn.execute("SELECT manifest_hash FROM schema_version WHERE id='current'").fetchone()[0])
    finally:
        conn.close()


def classify_file(db_path) -> schema_difference.SchemaDifference:
    conn = sqlite3.connect(str(db_path))
    try:
        return schema_difference.classify(conn)
    finally:
        conn.close()


#: A declared table with no undeclared shape of its own, dropped whole to make the engine re-create it.
MISSING_TABLE = "goals"
#: Nullable, not additive, not indexed: an ``ALTER TABLE ADD COLUMN`` can actually put this one back.
MISSING_COLUMN = ("agent_runs", "host")

STALE_HASH = "pre-3.9-stale-manifest"


def divergent_goals_ddl() -> str:
    """``goals`` re-created with one column of another type, and nothing else changed.

    Built from the engine's own CREATE statement so the fixture cannot drift away from the declared
    shape by accident: exactly one axis moves, ``summary`` TEXT -> INTEGER.
    """

    declared = next(stmt for stmt in DDL if "CREATE TABLE IF NOT EXISTS goals" in stmt)
    return declared.replace("summary TEXT NOT NULL", "summary INTEGER NOT NULL").replace(
        "content_hash TEXT NOT NULL", "content_hash TEXT NOT NULL,\n is_test INTEGER NOT NULL DEFAULT 0",
    )


class SchemaDifferencePart:
    """Bound to an ``IsolatedDBTest`` in ``tests/test_schema``."""

    def _db_path(self):
        return self.root / "AI" / "db" / "kaizen.db"

    def _write(self, title: str = "difference probe"):
        return self.kz("G1", "--title", title, "--summary", "One sentence.", "--body", "x")

    # --- the classifier itself (3.9a) ---------------------------------------------------------

    def test_a_fresh_database_carries_no_difference_of_any_class(self):
        """The declared side is materialised from the DDL, so a fresh K1 database must match it exactly.

        This is the classifier's own calibration: if the in-memory materialisation disagreed with a
        database the same DDL just created, every other verdict in this file would be noise.
        """

        difference = classify_file(self._db_path())
        self.assertEqual(difference.missing_tables, (), difference)
        self.assertEqual(difference.missing_views, (), difference)
        self.assertEqual(difference.missing_columns, (), difference)
        self.assertEqual(difference.unexpected_tables, (), difference)
        self.assertEqual(difference.unexpected_columns, (), difference)
        self.assertEqual(difference.divergent, (), difference)
        self.assertTrue(difference.aligned, difference)
        self.assertTrue(difference.reconcilable, difference)
        self.assertFalse(difference.blocking, difference)
        self.assertEqual(difference.classes, (), difference)

    def test_undeclared_objects_classify_as_unexpected_and_never_block(self):
        direct_sql(
            self._db_path(),
            "CREATE TABLE leftover_operator_table (id TEXT PRIMARY KEY)",
            "ALTER TABLE goals ADD COLUMN operator_note TEXT",
        )
        difference = classify_file(self._db_path())
        self.assertIn("leftover_operator_table", difference.unexpected_tables, difference)
        self.assertIn(("goals", "operator_note"), difference.unexpected_columns, difference)
        self.assertEqual(difference.classes, ("unexpected",), difference)
        # ARC-067 scopes the reconcile precondition to DECLARED objects, so an extra table does not
        # withhold the stamp -- it is reported, and the engine keeps working.
        self.assertFalse(difference.blocking, difference)
        self.assertTrue(difference.reconcilable, difference)

    def test_a_declared_column_of_another_type_classifies_as_divergent(self):
        direct_sql(self._db_path(), "DROP TABLE goals", divergent_goals_ddl())
        difference = classify_file(self._db_path())
        self.assertEqual([(item.table, item.column) for item in difference.divergent],
                         [("goals", "summary")], difference)
        self.assertEqual(difference.divergent[0].declared.type, "TEXT", difference)
        self.assertEqual(difference.divergent[0].observed.type, "INTEGER", difference)
        self.assertTrue(difference.blocking, difference)
        self.assertFalse(difference.reconcilable, difference)
        # The reported CLASS, not just the enforcement. Enforcement keys on `blocking`, asserted above,
        # so this line looks redundant -- it is not. Operator procedure stops on the classification
        # string ("any classification other than expected_additive stops"), so a divergence that
        # enforced correctly while reporting the wrong class would pass every gate here and still
        # mislead the operator reading it. The other three classes are pinned at :110 and :121.
        self.assertEqual(difference.classes, ("divergent",), difference)

    def test_a_missing_declared_column_is_applied_and_restores_reconcilable(self):
        table, column = MISSING_COLUMN
        direct_sql(self._db_path(), f"ALTER TABLE {table} DROP COLUMN {column}")
        before = classify_file(self._db_path())
        self.assertIn(MISSING_COLUMN, before.missing_columns, before)
        self.assertFalse(before.reconcilable, before)
        conn = sqlite3.connect(str(self._db_path()))
        try:
            applied = schema_difference.apply_missing_columns(conn, before)
            conn.commit()
        finally:
            conn.close()
        self.assertEqual(applied, (f"{table}.{column}",))
        self.assertTrue(classify_file(self._db_path()).reconcilable)

    # --- K1 applies and restamps in one transaction (3.9b) --------------------------------------

    def test_a_missing_declared_table_applies_and_restamps_in_a_single_k1(self):
        """One K1 re-creates the table AND reconciles the stamp; no manual restamp, no denied write."""

        direct_sql(
            self._db_path(),
            f"DROP TABLE {MISSING_TABLE}",
            f"UPDATE schema_version SET manifest_hash = '{STALE_HASH}' WHERE id = 'current'",
        )
        rc, applied = self.kz("K1")
        self.assertEqual(rc, 0, applied)
        self.assertTrue(applied["schema"]["manifest_match"], applied)
        self.assertNotEqual(stored_manifest_hash(self._db_path()), STALE_HASH)
        self.assertTrue(classify_file(self._db_path()).aligned)
        write_rc, write_payload = self._write()
        self.assertEqual(write_rc, 0, write_payload)

    def test_the_apply_and_the_restamp_roll_back_together(self):
        """The apply and the restamp are one unit: a fault between them leaves neither.

        Injected out of process against the isolated plane, because the atomicity claim is about the
        real ``with_retry`` BEGIN IMMEDIATE/COMMIT and cannot be observed from the returned payload.
        """

        direct_sql(
            self._db_path(),
            f"DROP TABLE {MISSING_TABLE}",
            f"UPDATE schema_version SET manifest_hash = '{STALE_HASH}' WHERE id = 'current'",
        )
        script = (
            "import sys\n"
            "from kaizen_components import db\n"
            "from kaizen_components.database_lifecycle import schema_difference\n"
            "def seam(conn, difference):\n"
            "    raise RuntimeError('injected fault after the DDL apply')\n"
            "schema_difference.apply_missing_columns = seam\n"
            "try:\n"
            "    db.initialize()\n"
            "except RuntimeError:\n"
            "    sys.exit(7)\n"
            "sys.exit(0)\n"
        )
        env = dict(os.environ)
        env["KAIZEN_REPO_ROOT"] = str(self.root)
        proc = subprocess.run(
            [sys.executable, "-c", script], capture_output=True, text=True,
            cwd=str(REPO_ROOT), env=env,
        )
        self.assertEqual(proc.returncode, 7, proc.stderr)
        self.assertEqual(stored_manifest_hash(self._db_path()), STALE_HASH)
        self.assertIn(MISSING_TABLE, classify_file(self._db_path()).missing_tables)

    # --- the write gate reclassifies (3.9c) -----------------------------------------------------

    def test_identity_only_drift_denies_no_write_and_reconciles_at_the_next_k1(self):
        """Stage 4.1's live proof: the write is attempted BEFORE any manual command and must succeed."""

        direct_sql(
            self._db_path(),
            f"UPDATE schema_version SET manifest_hash = '{STALE_HASH}' WHERE id = 'current'",
        )
        rc, status = self.kz("K2")
        self.assertEqual(rc, 0, status)
        self.assertFalse(status["schema"]["manifest_match"], status)
        self.assertTrue(status["schema"]["schema_ok"], status)
        write_rc, write_payload = self._write("identity-only write")
        self.assertEqual(write_rc, 0, write_payload)
        rc, applied = self.kz("K1")
        self.assertEqual(rc, 0, applied)
        self.assertTrue(applied["schema"]["manifest_match"], applied)

    def test_an_undeclared_table_reports_at_warning_and_denies_no_write(self):
        direct_sql(
            self._db_path(),
            "CREATE TABLE leftover_operator_table (id TEXT PRIMARY KEY)",
        )
        write_rc, write_payload = self._write("unexpected-table write")
        self.assertEqual(write_rc, 0, write_payload)
        rc, status = self.kz("K2")
        self.assertEqual(rc, 0, status)
        self.assertTrue(status["schema"]["manifest_match"], status)
        section = status["schema_difference"]
        self.assertIn("unexpected", section["classes"], section)
        self.assertFalse(section["blocking"], section)
        row = next(item for item in section["conditions"]
                   if item["subject"] == "leftover_operator_table")
        self.assertEqual(row["code"], "schema-unexpected-table", row)
        self.assertEqual(row["state"], "warning", row)
        self.assertEqual(row["scope"], "repository", row)
        self.assertTrue(row["checked_at"], row)

    def test_a_divergent_shape_still_denies_writes_and_names_the_condition(self):
        direct_sql(
            self._db_path(),
            "DROP TABLE goals",
            divergent_goals_ddl(),
        )
        rc, status = self.kz("K2")
        self.assertEqual(rc, 0, status)
        self.assertTrue(status["schema"]["manifest_match"], status)
        write_rc, denied = self._write("divergent write")
        self.assertEqual(write_rc, 2, denied)
        self.assertEqual(denied.get("code"), "DENIED_SCHEMA_DRIFT", denied)
        self.assertEqual([item["subject"] for item in denied["divergent"]], ["goals.summary"], denied)
        self.assertEqual(denied["divergent"][0]["code"], "schema-shape-divergent", denied)
        self.assertEqual(denied["divergent"][0]["state"], "blocked", denied)

    def test_classifier_failure_denies_before_the_write_operation_runs(self):
        script = (
            "import json\n"
            "from kaizen_components import db\n"
            "from kaizen_components.database_lifecycle import schema_difference\n"
            "from kaizen_components.denials import KaizenDenied\n"
            "schema_difference.classify = lambda conn: (_ for _ in ()).throw(RuntimeError('classifier fault'))\n"
            "try:\n"
            "    db.write_tx(lambda conn, attempt: conn.execute(\"INSERT INTO goals "
            "(id, created_at, title, summary, status, body, content_hash) VALUES "
            "('forbidden', 'now', 'x', 'x', 'open', 'x', 'x')\"))\n"
            "except KaizenDenied as error:\n"
            "    print(json.dumps(error.payload()))\n"
            "else:\n"
            "    raise SystemExit(9)\n"
        )
        env = dict(os.environ)
        env["KAIZEN_REPO_ROOT"] = str(self.root)
        proc = subprocess.run(
            [sys.executable, "-c", script], capture_output=True, text=True,
            cwd=str(REPO_ROOT), env=env,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["code"], "DENIED_SCHEMA_CLASSIFICATION", payload)
        conn = sqlite3.connect(str(self._db_path()))
        try:
            self.assertIsNone(conn.execute("SELECT id FROM goals WHERE id = 'forbidden'").fetchone())
        finally:
            conn.close()

    def test_a_manual_restamp_refuses_to_record_a_shape_the_database_does_not_have(self):
        """Otherwise the gate would fail closed and then be opened by the operator's next command."""

        direct_sql(
            self._db_path(),
            "DROP TABLE goals",
            divergent_goals_ddl(),
            f"UPDATE schema_version SET manifest_hash = '{STALE_HASH}' WHERE id = 'current'",
        )
        rc, denied = self.kz("K1", "--restamp-manifest")
        self.assertEqual(rc, 2, denied)
        self.assertEqual(denied.get("code"), "DENIED_SCHEMA_DRIFT", denied)
        self.assertEqual([item["subject"] for item in denied["divergent"]], ["goals.summary"], denied)
        self.assertEqual(stored_manifest_hash(self._db_path()), STALE_HASH)

    def test_a_k3_backup_succeeds_while_a_divergent_shape_denies_writes(self):
        """Edge 1 survives 3.9: the state that denies writes must still be backed up (memo edge 14)."""

        direct_sql(
            self._db_path(),
            "DROP TABLE goals",
            divergent_goals_ddl(),
            f"UPDATE schema_version SET manifest_hash = '{STALE_HASH}' WHERE id = 'current'",
        )
        write_rc, denied = self._write("divergent write")
        self.assertEqual(write_rc, 2, denied)
        rc, backup = self.kz("K3")
        self.assertEqual(rc, 0, backup)
        self.assertTrue(backup.get("manifest"), backup)
        self.assertTrue(backup.get("manifest_sha256"), backup)

    # --- the report carries the conditions (3.9d) -----------------------------------------------

    def test_the_partitioned_integrity_report_carries_the_schema_conditions(self):
        direct_sql(self._db_path(), "CREATE TABLE leftover_operator_table (id TEXT PRIMARY KEY)")
        rc, payload = self.kz("K1", "--integrity")
        self.assertEqual(rc, 0, payload)
        section = payload["integrity"]["schema"]
        self.assertEqual(list(section["classes"]), ["unexpected"], section)
        codes = {item["code"] for item in section["conditions"]}
        self.assertEqual(codes, {"schema-unexpected-table"}, section)
        # The vector code set and the schema code set stay disjoint on the producing side too.
        self.assertFalse(any(item["code"].startswith("vector-") for item in section["conditions"]))
