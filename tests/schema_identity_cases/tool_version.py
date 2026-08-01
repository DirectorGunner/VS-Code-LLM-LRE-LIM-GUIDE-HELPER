"""``TOOL_VERSION`` is provenance, not identity (ARC-067, plan task 4.1).

The manifest hash exists to answer one question: does this database have the shape this engine
declares? ``TOOL_VERSION`` answered a different one. It moves on every release without changing a
single declared object, so hashing it made every release a manifest shift on every warm database --
and before task 3.9 a manifest shift denied every write until an operator ran a manual restamp.

This is the plan's first manifest-shifting change, so it is proved as a cycle rather than as an
assertion. A database stamped by the engine that still hashed ``TOOL_VERSION`` is deployed against
the engine that does not; a write is attempted BEFORE any command, and must succeed; the next
ordinary ``K1`` reconciles the stamp with no ``--restamp-manifest``; the source-revert path is
rehearsed the same way in the opposite direction; and the ``K3`` backup taken immediately before the
change still verifies afterwards. The column ``schema_version.tool_version`` is untouched: it is
declared inside the DDL, so removing it would move ``ddl_sha256`` AND the declared object set, and an
identity-only change would become a divergent or missing one -- the write-denied state 4.1 removes.

Every leg runs against an isolated ``KAIZEN_REPO_ROOT`` built by ``K1``; nothing here reaches
``AI/db``. The two engines that do not exist in the tree at any one time are simulated out of process,
because ``db_schema`` binds ``TOOL_VERSION`` at import and ``schema_manifest`` is bound by name into
five modules at import: the patch must land before the first import, which needs a fresh interpreter.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from tests._harness import KAIZEN, REPO_ROOT
from tests.schema_difference_cases.classification import (
    classify_file,
    direct_sql,
    stored_manifest_hash,
)
from kaizen_components import TOOL_VERSION
from kaizen_components.database_lifecycle import schema_difference
from kaizen_components.db_schema import DDL, schema_manifest
from kaizen_components.hashing import utc_text_hash


#: A stamp no engine ever computed, for the case where the stamp must be observed NOT to move.
STALE_HASH = "pre-4.1-stale-manifest"

#: A version this repository will never ship, so the bump cannot coincide with the real one.
BUMPED_TOOL_VERSION = "99.0.0-tool-bump-probe"

#: Declared PRIMARY KEY of a table nothing on the write path touches. ``apply_missing_columns``
#: skips a PK column unconditionally (``schema_difference.py:262-263``), so this one stays missing
#: through a ``K1`` -- unlike a NOT NULL column with no default, which SQLite 3.49 re-adds happily as
#: long as the table is empty.
UNREPAIRABLE_COLUMN = ("anti_patterns", "id")


# The engine that reverted 4.1 and the engine that never landed it are the same manifest: the four
# surviving inputs plus ``tool_version``. Built by adding the key back rather than by restating the
# five, so a later input change reaches this fixture instead of leaving it silently describing an
# engine that no longer exists.
def pre_4_1_manifest_hash() -> str:
    """The stored identity of a database stamped by the engine that still hashed ``TOOL_VERSION``."""

    manifest = dict(schema_manifest())
    manifest["tool_version"] = TOOL_VERSION
    return utc_text_hash(manifest)


def engine_manifest_hash() -> str:
    """The identity this engine computes right now -- what a reconciled stamp must equal."""

    return utc_text_hash(schema_manifest())


def anti_patterns_without_its_primary_key() -> str:
    """``anti_patterns`` re-created with its declared PRIMARY KEY column removed, nothing else moved.

    Built from the engine's own CREATE statement, the way ``divergent_goals_ddl`` is, so the fixture
    cannot drift away from the declared shape by accident. Every other column -- including ``scope``,
    which the engine's index replay needs -- stays, so ``K1`` runs to completion and the only thing it
    cannot reach is the one column ``apply_missing_columns`` refuses to add.
    """

    declared = next(stmt for stmt in DDL if "CREATE TABLE IF NOT EXISTS anti_patterns" in stmt)
    reduced = declared.replace("        id TEXT PRIMARY KEY,\n", "")
    if reduced == declared:
        raise AssertionError("anti_patterns no longer declares `id TEXT PRIMARY KEY` on its own line")
    return reduced


# The two engines that cannot both be in the tree at once. Each patches the engine BEFORE the first
# import that would bind the old value, then runs the real CLI through ``runpy`` so the operation
# under test is the shipped one and not a re-implementation of it.
_BUMPED_ENGINE = """
import runpy, sys
import kaizen_components
kaizen_components.TOOL_VERSION = sys.argv[1]
target = sys.argv[2]
sys.argv = ["kaizen.py", *sys.argv[3:]]
runpy.run_path(target, run_name="__main__")
"""

_REVERTED_ENGINE = """
import runpy, sys
import kaizen_components
import kaizen_components.db_schema as db_schema
_engine = db_schema.schema_manifest
def _reverted():
    manifest = dict(_engine())
    manifest["tool_version"] = kaizen_components.TOOL_VERSION
    return manifest
db_schema.schema_manifest = _reverted
target = sys.argv[1]
sys.argv = ["kaizen.py", *sys.argv[2:]]
runpy.run_path(target, run_name="__main__")
"""


class SchemaIdentityPart:
    """Bound to an ``IsolatedDBTest`` in ``tests/test_schema``."""

    def _db_path(self) -> Path:
        return self.root / "AI" / "db" / "kaizen.db"

    def _write(self, title: str = "schema identity probe"):
        return self.kz("G1", "--title", title, "--summary", "One sentence.", "--body", "x")

    def _patched_cli(self, script: str, *args: str) -> tuple[int, dict[str, Any]]:
        """Run the real CLI in a fresh interpreter whose engine was patched before its first import."""

        env = dict(os.environ)
        env["KAIZEN_REPO_ROOT"] = str(self.root)
        proc = subprocess.run(
            [sys.executable, "-c", script, *args, "--json"],
            capture_output=True, text=True, encoding="utf-8",
            cwd=str(REPO_ROOT), env=env, timeout=120,
        )
        raw = (proc.stdout or "").strip() or (proc.stderr or "").strip()
        try:
            payload = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            payload = {"_unparsed_stdout": proc.stdout, "_unparsed_stderr": proc.stderr}
        return proc.returncode, payload

    def bumped_cli(self, *args: str) -> tuple[int, dict[str, Any]]:
        """The same engine with a different ``TOOL_VERSION``: one release, no schema change."""

        return self._patched_cli(_BUMPED_ENGINE, BUMPED_TOOL_VERSION, str(KAIZEN), *args)

    def reverted_cli(self, *args: str) -> tuple[int, dict[str, Any]]:
        """The engine 4.1 was reverted out of: ``tool_version`` back among the hashed inputs."""

        return self._patched_cli(_REVERTED_ENGINE, str(KAIZEN), *args)

    # --- the input set, and the column that is not in it ------------------------------------------

    def test_tool_version_is_not_a_hashed_manifest_input(self):
        """The single edit, asserted at the surface every other case in this file reaches through."""

        manifest = schema_manifest()
        self.assertNotIn("tool_version", manifest, manifest)
        self.assertEqual(
            sorted(manifest), ["ddl_sha256", "migration_id", "schema_version", "tables"], manifest,
        )

    def test_the_tool_version_column_stays_declared_and_keeps_recording_provenance(self):
        """Removing the column would move ``ddl_sha256`` and the declared object set, not just the hash.

        That is the difference between the identity-only change this task makes and a divergent or
        missing one, which is the write-denied state it exists to remove. The column is declared
        inside the DDL, so it is asserted against the materialised declared side rather than against
        the DDL text.
        """

        shape = schema_difference.declared_objects()["tables"]["schema_version"]["tool_version"]
        self.assertEqual(shape.type, "TEXT", shape)
        self.assertEqual(shape.notnull, 1, shape)
        self.assertEqual(shape.pk, 0, shape)
        rc, k2 = self.kz("K2")
        self.assertEqual(rc, 0, k2)
        self.assertEqual(k2["schema"]["tool_version"], TOOL_VERSION, k2)
        self.assertTrue(k2["schema"]["manifest_match"], k2)

    # --- (a) a release bump is not a schema change ------------------------------------------------

    def test_bumping_tool_version_leaves_the_stored_identity_matching(self):
        """The proof obligation in one line: a new release must not shift a warm database's manifest.

        Run out of process because ``db_schema`` binds ``TOOL_VERSION`` at import; the patch lands
        before ``kaizen_components.db_schema`` is first imported, which is the only point at which it
        can be seen. ``kaizen_components/__init__.py`` imports no submodule, so that window exists.
        """

        rc, k2 = self.bumped_cli("K2")
        self.assertEqual(rc, 0, k2)
        self.assertTrue(
            k2["schema"]["manifest_match"],
            f"a TOOL_VERSION bump shifted the manifest identity: {k2['schema']}",
        )
        self.assertTrue(k2["schema"]["schema_ok"], k2)
        self.assertEqual(k2["schema_difference"]["classes"], [], k2)

    def test_a_release_bump_denies_no_write_and_leaves_the_provenance_column_alone(self):
        """What the column means after 4.1: the tool version that last wrote this database's identity.

        A bump alone writes no identity, so it moves nothing -- which is the point. Pinned because the
        alternative reading (the column tracks the running tool) would need a write on every K1 and
        would quietly reintroduce a per-release write to a row nothing asked to change.
        """

        rc, ok = self._patched_cli(
            _BUMPED_ENGINE, BUMPED_TOOL_VERSION, str(KAIZEN),
            "G1", "--title", "bumped release write", "--summary", "One sentence.", "--body", "x",
        )
        self.assertEqual(rc, 0, ok)
        rc, applied = self.bumped_cli("K1")
        self.assertEqual(rc, 0, applied)
        self.assertTrue(applied["schema"]["manifest_match"], applied)
        self.assertEqual(applied["schema"]["tool_version"], TOOL_VERSION, applied)
        self.assertEqual(stored_manifest_hash(self._db_path()), engine_manifest_hash())

    # --- (b) deployment: the stamp of the engine 4.1 replaced -------------------------------------

    def test_a_database_stamped_before_the_change_reconciles_at_the_next_plain_k1(self):
        """The whole cycle, in the order an operator would meet it, with the write going first.

        The write is attempted immediately after deployment and before any command at all, because
        "no write-denied window" is a claim about that exact instant and a K2 first would prove it
        about a later one.
        """

        stored, current = pre_4_1_manifest_hash(), engine_manifest_hash()
        self.assertNotEqual(
            stored, current,
            "tool_version is still a hashed manifest input, so deploying 4.1 shifts no identity",
        )
        direct_sql(
            self._db_path(),
            f"UPDATE schema_version SET manifest_hash = '{stored}' WHERE id = 'current'",
        )

        write_rc, write_payload = self._write("post-deployment write")
        self.assertEqual(write_rc, 0, write_payload)
        self.assertEqual(stored_manifest_hash(self._db_path()), stored,
                         "a write must not restamp anything; only K1 reconciles")

        rc, k2 = self.kz("K2")
        self.assertEqual(rc, 0, k2)
        self.assertFalse(k2["schema"]["manifest_match"], k2)
        self.assertTrue(k2["schema"]["schema_ok"], k2)
        self.assertEqual(k2["schema_difference"]["classes"], ["identity_only"], k2)
        self.assertIs(k2["schema_difference"]["blocking"], False, k2)
        self.assertEqual(k2["schema_difference"]["conditions"], [], k2)

        rc, applied = self.kz("K1")
        self.assertEqual(rc, 0, applied)
        self.assertTrue(applied["schema"]["manifest_match"], applied)
        self.assertEqual(stored_manifest_hash(self._db_path()), current)
        self.assertTrue(classify_file(self._db_path()).aligned,
                        "not one declared object moved; only the input set did")

    # --- (c) rollback: source revert, no operator action ------------------------------------------

    def test_reverting_the_source_reconciles_the_same_way_with_no_operator_action(self):
        """D-04's rollback is source revert plus reconcile, so the revert leg is rehearsed too.

        The reverted engine is simulated by re-inserting ``tool_version`` into ``schema_manifest``
        before ``kaizen_components.db`` is imported, so every module that binds the name by import
        (``db_support``, ``schema_lifecycle``, ``queries_and_integrity``, ``backup_snapshot``,
        ``db_recovery.verification``) sees the reverted engine. The CLI itself is the shipped one.
        """

        current, reverted = engine_manifest_hash(), pre_4_1_manifest_hash()
        self.assertNotEqual(
            current, reverted,
            "tool_version is still a hashed manifest input, so reverting 4.1 shifts no identity",
        )
        self.assertEqual(stored_manifest_hash(self._db_path()), current)

        write_rc, write_payload = self.reverted_cli(
            "G1", "--title", "post-revert write", "--summary", "One sentence.", "--body", "x")
        self.assertEqual(write_rc, 0, write_payload)
        self.assertEqual(stored_manifest_hash(self._db_path()), current)

        rc, k2 = self.reverted_cli("K2")
        self.assertEqual(rc, 0, k2)
        self.assertFalse(k2["schema"]["manifest_match"], k2)
        self.assertEqual(k2["schema_difference"]["classes"], ["identity_only"], k2)
        self.assertIs(k2["schema_difference"]["blocking"], False, k2)

        rc, applied = self.reverted_cli("K1")
        self.assertEqual(rc, 0, applied)
        self.assertTrue(applied["schema"]["manifest_match"], applied)
        self.assertEqual(stored_manifest_hash(self._db_path()), reverted)

    # --- (d) the backup taken immediately before the change ---------------------------------------

    def test_the_k3_backup_taken_before_the_change_still_verifies_afterwards(self):
        """Verifies, stays applicable, and classifies ``drifted`` -- not ``current``.

        ``drifted`` is the correct answer, not a defect: ``verification.py:177`` recomputes the
        expected hash with the engine doing the reading, and a backup written before the input set
        changed cannot carry that value. ``verification.py:169-176`` states outright that drifted is
        deliberately not a blocker, so the rescue this task's rollback depends on stays available.
        """

        stored, current = pre_4_1_manifest_hash(), engine_manifest_hash()
        self.assertNotEqual(
            stored, current,
            "tool_version is still a hashed manifest input, so the pre-change backup is not stale",
        )
        direct_sql(
            self._db_path(),
            f"UPDATE schema_version SET manifest_hash = '{stored}' WHERE id = 'current'",
        )

        rc, backup = self.kz("K3")
        self.assertEqual(rc, 0, backup)
        self.assertTrue(backup.get("manifest_sha256"), backup)

        rc, plan = self.kz("K4", "--action", "plan",
                           "--backup-dir", Path(backup["backup_dir"]).name)
        self.assertEqual(rc, 0, plan)
        self.assertTrue(plan["control"]["verified"], plan["control"])
        self.assertEqual(plan["control"]["integrity"], "ok", plan["control"])
        self.assertTrue(plan["applicable"], plan["blockers"])
        self.assertNotEqual(plan["operations"], [])
        self.assertEqual(plan["schema"]["classification"], "drifted", plan["schema"])
        self.assertFalse(plan["schema"]["manifest_match"], plan["schema"])
        self.assertEqual(plan["schema"]["stored_manifest_hash"], stored, plan["schema"])
        self.assertEqual(plan["schema"]["expected_manifest_hash"], current, plan["schema"])

    # --- the quiet failure mode this change must not be mistaken for ------------------------------

    def test_a_declared_object_k1_cannot_apply_leaves_the_stamp_stale_with_writes_open(self):
        """Pinned, not fixed: only ``blocking`` denies, and ``missing`` is not blocking.

        The MISSING class is the one place where the two verdicts disagree in the quiet direction.
        ``reconcilable`` is false, so ``K1`` skips the restamp; ``blocking`` is false, so
        ``ensure_schema`` lets every write through. The stamp then stays stale indefinitely with the
        database open for business, and nothing in the K1 payload says so out loud. That is a real
        state, reachable independently of task 4.1, and this case exists so it cannot change -- in
        either direction -- without a test saying so.
        """

        table, column = UNREPAIRABLE_COLUMN
        direct_sql(
            self._db_path(),
            f"DROP TABLE {table}",
            anti_patterns_without_its_primary_key(),
            f"UPDATE schema_version SET manifest_hash = '{STALE_HASH}' WHERE id = 'current'",
        )
        before = classify_file(self._db_path())
        self.assertIn(UNREPAIRABLE_COLUMN, before.missing_columns, before)
        self.assertFalse(before.reconcilable, before)
        self.assertFalse(before.blocking, before)

        rc, applied = self.kz("K1")
        self.assertEqual(rc, 0, applied)
        self.assertFalse(applied["schema"]["manifest_match"], applied)
        self.assertEqual(stored_manifest_hash(self._db_path()), STALE_HASH,
                         "K1 must not restamp over a declared object it could not apply")
        self.assertIn(UNREPAIRABLE_COLUMN, classify_file(self._db_path()).missing_columns)

        write_rc, write_payload = self._write("stale-stamp write")
        self.assertEqual(write_rc, 0, write_payload)
        self.assertEqual(stored_manifest_hash(self._db_path()), STALE_HASH)

        rc, k2 = self.kz("K2")
        self.assertEqual(rc, 0, k2)
        section = k2["schema_difference"]
        self.assertIn("expected_additive", section["classes"], section)
        self.assertIs(section["blocking"], False, section)
        self.assertIs(section["reconcilable"], False, section)
        self.assertIn(f"{table}.{column}", section["missing_columns"], section)
