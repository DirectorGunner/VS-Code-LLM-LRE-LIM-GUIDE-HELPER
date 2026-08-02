"""A retired ``file_id`` is never reissued to a different file (plan task X1).

``verification_code_files`` hard-deletes: ``_remove_file`` clears the row for a deleted file
(``code_line_audit_store.py:335``). Allocating from ``COALESCE(MAX(file_id), 0) + 1``
(``:41-42``, called at ``:399``) therefore recycles the identifier the deletion just freed, exactly
as ``line_id`` did before task 5.1.

The consequence is NOT the same one, and the difference is the whole reason this module exists.

The **derived plane is protected**. ``code_vector_file_status`` carries ``source_sha256``
(``code_vectors/shard_schema.py:83``), and both the K1 scanner (``code_vectors/integrity.py:221-229``)
and the convergence authority (``code_vectors/maintenance.py:_file_status_leg:325-327``) compare it
against ``verification_code_files.content_sha256`` for the same ``file_id``. A recycled id whose new
content differs is caught by that comparison and repaired. This is asserted rather than assumed, in
``recycled_file_id_derived.py``.

The **history plane is not, and cannot be**. ``verification_code_file_history.former_file_id`` and
``verification_code_file_location_history.former_file_id`` are the durable identity of an archived
file -- ``code_line_audit_schema.py:232`` builds an index on ``(former_file_id, archived_at)``
precisely to read one file's history in time order. Nothing deletes from either table (searched: the
only ``DELETE FROM verification_code_*`` statements in the repository are
``code_line_audit_store.py:233``, ``:312``, ``:334`` and ``:335``, none of them a history table), so a
recycled id permanently merges two unrelated files' archives under one key. No hash test exists for
it and no sweep can ever unpick it: the archive rows carry the content hash of what was archived, and
nothing compares those to anything. Where a stale line vector was a repairable fault, this is an
unrepairable one.

The scenario is the smallest one that reaches it and the shape task 5.1 proved for ``line_id``: a
full audit that establishes ids, a second that deletes the file holding the highest id, and a third
that adds a new file. Delete and add must be separate audits because ``_match_files`` refuses a full
scan carrying unmatched deletions and additions together (``:281-285``). These drive the real Q11 CLI
in three separate processes rather than calling the store directly, because a single in-process call
could not distinguish a durable counter from a value cached in a module.
"""

from __future__ import annotations

import sqlite3
import tempfile
from pathlib import Path

from tests._harness import REPO_ROOT, kaizen
from tests._fixture_isolation import inherited_test_root


WORK_ROOT = inherited_test_root()
DEVROOT = REPO_ROOT.parent

ARC_043 = (
    "A code file should stay below a 500 code-line target and MUST stay below 800 code lines. "
    "Every nonblank line SHOULD contain at most 500 Unicode code points and MUST contain at most "
    "800 Unicode code points."
)
ARC_060 = (
    "A code file name and a directory name SHOULD stay at or below 32 characters and "
    "MUST stay at or below 64 characters."
)

#: ``configuration.toml`` is itself an audited code file, so the seeded names deliberately sort after
#: it: the file holding the highest id is then one of ours and the delete step is ours to make.
SEEDED = ("delta.py", "echo.py", "foxtrot.py")
ADDED = "golf.py"
SOURCE = "first_{tag} = 1\nsecond_{tag} = 2\nthird_{tag} = 3\n"
EDITED = "first_{tag} = 1\nsecond_{tag} = 22\nthird_{tag} = 3\nfourth_{tag} = 4\n"

#: ``verification_code_inventory_state`` exactly as it stood before this task added its counter.
LEGACY_STATE_DDL = (
    "CREATE TABLE verification_code_inventory_state ("
    "state_id INTEGER PRIMARY KEY CHECK (state_id = 1),"
    "inventory_revision INTEGER NOT NULL DEFAULT 0 CHECK (inventory_revision >= 0),"
    "updated_at TEXT NOT NULL CHECK (length(trim(updated_at)) > 0),"
    "line_id_watermark INTEGER NOT NULL DEFAULT 0 CHECK (line_id_watermark >= 0))"
)


class MonotonicFileIdPart:
    """Bound to a tokenizer-gated ``unittest.TestCase`` in ``tests/test_code_audit_cli``."""

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(dir=WORK_ROOT)
        self.addCleanup(temporary.cleanup)
        self.workspace = Path(temporary.name) / "project"
        (self.workspace / "docs").mkdir(parents=True)
        (self.workspace / "docs" / "ARCHITECTURE_main.html").write_text(
            f'<ol><li id="ARC-043">{ARC_043}</li><li id="ARC-060">{ARC_060}</li></ol>',
            encoding="utf-8",
        )
        (self.workspace / "configuration.toml").write_text(
            'schema_version = 1\n\n[code_audit.filename_review]\nruntime = "llama.cpp"\n'
            'filename_gen_prompt = "Limit {arc_060_should}\\n<source>"\n',
            encoding="utf-8",
        )
        self.environment = {"DEVROOT": str(DEVROOT)}
        for filename in SEEDED:
            self._write_source(filename)
        rc, payload = kaizen(self.workspace, "K1", env=self.environment)
        self.assertEqual(rc, 0, payload)

    # --- fixture helpers ---------------------------------------------------------------------

    def _database(self) -> Path:
        return self.workspace / "AI" / "db" / "kaizen.db"

    def _write_source(self, filename: str, template: str = SOURCE) -> None:
        (self.workspace / filename).write_text(
            template.format(tag=filename.split(".")[0]), encoding="utf-8",
        )

    def _audit(self) -> dict[str, object]:
        rc, payload = kaizen(
            self.workspace, "Q11", "--action", "audit", env=self.environment, timeout=300,
        )
        self.assertEqual(rc, 0, payload)
        self.assertTrue(payload["complete"], payload)
        return payload

    def _query(self, sql: str, params: tuple[object, ...] = ()) -> list[tuple[object, ...]]:
        connection = sqlite3.connect(str(self._database()))
        try:
            return [tuple(row) for row in connection.execute(sql, params).fetchall()]
        finally:
            connection.close()

    def _file_ids(self) -> dict[str, int]:
        """``{filename: file_id}`` straight out of the current inventory."""

        return {str(row[0]): int(row[1]) for row in
                self._query("SELECT filename,file_id FROM verification_code_files")}

    def _recycle(self) -> tuple[str, int]:
        """Audit, delete the highest-id file, audit, add a new file, audit. Returns the retired pair."""

        seeded = self._audit()
        self.assertEqual(seeded["inventory"]["added"], len(SEEDED) + 1, seeded)
        first = self._file_ids()
        highest_file = max(first, key=lambda name: first[name])
        self.assertEqual(highest_file, SEEDED[-1], first)
        retired = first[highest_file]

        (self.workspace / highest_file).unlink()
        removed = self._audit()
        self.assertEqual(removed["inventory"]["deleted"], 1, removed)
        surviving = self._file_ids()
        self.assertNotIn(highest_file, surviving, surviving)
        self.assertLess(max(surviving.values()), retired, surviving)

        self._write_source(ADDED)
        added = self._audit()
        self.assertEqual(added["inventory"]["added"], 1, added)
        return highest_file, retired

    # --- the reuse itself --------------------------------------------------------------------

    def test_a_deleted_files_file_id_is_never_reissued_to_a_new_file(self) -> None:
        retired_file, retired = self._recycle()
        final = self._file_ids()
        self.assertIn(ADDED, final, final)
        self.assertNotEqual(
            final[ADDED],
            retired,
            f"the file id retired with {retired_file} was reissued to {ADDED}: file_id={retired}",
        )
        self.assertGreater(
            final[ADDED],
            retired,
            f"a new file must allocate above every id ever issued (ceiling {retired}): "
            f"new={final[ADDED]}",
        )

    # --- the consequence the content hash cannot reach ----------------------------------------

    def test_a_recycled_file_id_merges_two_files_archives_under_one_identity(self) -> None:
        """The archive is append-only, so this fault is permanent and no sweep can converge it.

        ``_archive_file`` stamps ``former_file_id`` on every content, metrics, location and deletion
        record. Once the id is reissued, one identity carries a ``deleted`` record for one path and a
        live lifecycle for a different path, and the two are distinguishable only by re-reading the
        per-row ``path``/``filename`` columns -- which is exactly what the ``(former_file_id,
        archived_at)`` index exists so a reader does not have to do.
        """

        retired_file, retired = self._recycle()
        self._write_source(ADDED, EDITED)
        self._audit()

        archived = self._query(
            "SELECT change_kind,filename FROM verification_code_file_history "
            "WHERE former_file_id=? ORDER BY file_history_id",
            (retired,),
        )
        self.assertIn(("deleted", retired_file), archived, archived)
        self.assertEqual(
            sorted({str(row[1]) for row in archived}),
            [retired_file],
            f"file_id {retired} carries archive records for more than one file: {archived}",
        )

    # --- the warm database that predates the counter -----------------------------------------

    def test_a_database_predating_the_counter_requires_k1_before_write(self) -> None:
        """A live inventory whose state table has no file counter: apply, reconcile, seed, allocate.

        The table is rebuilt in its exact pre-task shape rather than altered, because the counter
        column carries a CHECK and SQLite refuses to drop a column a CHECK names. Rebuilding is also
        the truthful fixture: this is what the table looks like in a database created by the engine as
        it stood after task 5.1 and before this one, with a populated inventory already in it.
        """

        self._audit()
        first = self._file_ids()
        retired_file = max(first, key=lambda name: first[name])
        retired = first[retired_file]

        connection = sqlite3.connect(str(self._database()))
        try:
            row = connection.execute(
                "SELECT inventory_revision,updated_at,line_id_watermark "
                "FROM verification_code_inventory_state WHERE state_id=1"
            ).fetchone()
            connection.execute("DROP TABLE verification_code_inventory_state")
            connection.execute(LEGACY_STATE_DDL)
            connection.execute(
                "INSERT INTO verification_code_inventory_state "
                "(state_id,inventory_revision,updated_at,line_id_watermark) VALUES (1,?,?,?)",
                row,
            )
            connection.execute(
                "UPDATE schema_version SET manifest_hash='pre-x1-stale-manifest' WHERE id='current'"
            )
            connection.commit()
        finally:
            connection.close()

        rc, status = kaizen(self.workspace, "K2", env=self.environment)
        self.assertEqual(rc, 0, status)
        self.assertFalse(status["schema"]["manifest_match"], status)
        self.assertTrue(status["schema"]["schema_ok"], status)
        difference = status["schema_difference"]
        self.assertEqual(list(difference["classes"]), ["expected_additive"], difference)
        self.assertFalse(difference["blocking"], difference)

        # Missing declared columns deny ordinary writes until the explicit K1 additive upgrade.
        rc, written = kaizen(
            self.workspace, "G1", "--title", "file counter migration probe",
            "--summary", "One sentence.", "--body", "x", env=self.environment,
        )
        self.assertEqual(rc, 2, written)
        self.assertEqual(written["code"], "DENIED_SCHEMA_STATUS", written)
        self.assertEqual(
            written["missing_columns"],
            ["verification_code_inventory_state.file_id_watermark"],
            written,
        )

        rc, applied = kaizen(self.workspace, "K1", env=self.environment)
        self.assertEqual(rc, 0, applied)
        self.assertTrue(applied["schema"]["manifest_match"], applied)
        rc, written = kaizen(
            self.workspace, "G1", "--title", "file counter migration probe",
            "--summary", "One sentence.", "--body", "x", env=self.environment,
        )
        self.assertEqual(rc, 0, written)

        # The seed must clear the live rows, or the first post-migration audit collides with them.
        (self.workspace / retired_file).unlink()
        self._audit()
        self._write_source(ADDED)
        self._audit()
        self.assertGreater(
            self._file_ids()[ADDED],
            retired,
            f"the migrated counter seeded below the live inventory (ceiling {retired})",
        )
