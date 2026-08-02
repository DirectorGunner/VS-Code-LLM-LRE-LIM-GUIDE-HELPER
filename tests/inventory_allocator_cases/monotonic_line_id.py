"""A retired ``line_id`` is never reissued to different content (plan task 5.1).

``verification_code_lines`` hard-deletes: ``_reconcile_lines`` clears a file's rows before rewriting
them (``code_line_audit_store.py:293``) and ``_remove_file`` clears them for a deleted file
(``:315``). There is no line-level history table -- ``code_line_audit_schema.py`` declares history for
directories, files, and file locations and nothing for lines -- so a deleted line id leaves no trace
anywhere in the database. Allocating from ``COALESCE(MAX(line_id), 0) + 1`` over that table therefore
does not allocate a new identifier, it recycles the one the deletion just freed, and the recycled id
is handed to unrelated content in the very next audit.

The scenario is the smallest one that reaches it and the one the plan names: a full audit that
establishes ids, a second full audit that deletes the file holding the highest ids, and a third full
audit that adds a new file. Delete and add must be separate audits because ``_match_files`` refuses a
full scan carrying unmatched deletions and additions together (``:262-266``) -- it cannot tell them
apart from a moved-and-edited file.

These drive the real Q11 CLI rather than calling the store directly. ``line_id`` matters only because
other planes cite it across processes, and three separate CLI invocations are what show the reuse
surviving process boundaries; a single in-process call could not distinguish a durable counter from a
value cached in a module.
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
#: it: the file holding the highest ids is then one of ours and the delete step is ours to make.
SEEDED = ("delta.py", "echo.py", "foxtrot.py")
ADDED = "golf.py"
SOURCE = "first_{tag} = 1\nsecond_{tag} = 2\nthird_{tag} = 3\n"
LINES_PER_FILE = 3

#: ``verification_code_inventory_state`` exactly as it stood before this task added its counter.
LEGACY_STATE_DDL = (
    "CREATE TABLE verification_code_inventory_state ("
    "state_id INTEGER PRIMARY KEY CHECK (state_id = 1),"
    "inventory_revision INTEGER NOT NULL DEFAULT 0 CHECK (inventory_revision >= 0),"
    "updated_at TEXT NOT NULL CHECK (length(trim(updated_at)) > 0))"
)


class MonotonicLineIdPart:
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

    def _write_source(self, filename: str) -> None:
        (self.workspace / filename).write_text(
            SOURCE.format(tag=filename.split(".")[0]), encoding="utf-8",
        )

    def _audit(self) -> dict[str, object]:
        rc, payload = kaizen(
            self.workspace, "Q11", "--action", "audit", env=self.environment, timeout=300,
        )
        self.assertEqual(rc, 0, payload)
        self.assertTrue(payload["complete"], payload)
        return payload

    def _line_ids(self) -> dict[str, set[int]]:
        """``{filename: {line_id, ...}}`` straight out of the current inventory."""

        connection = sqlite3.connect(str(self._database()))
        try:
            rows = connection.execute(
                "SELECT f.filename,l.line_id FROM verification_code_lines l "
                "JOIN verification_code_files f ON f.file_id=l.file_id"
            ).fetchall()
        finally:
            connection.close()
        allocated: dict[str, set[int]] = {}
        for filename, line_id in rows:
            allocated.setdefault(str(filename), set()).add(int(line_id))
        return allocated

    def _ceiling(self) -> int:
        allocated = self._line_ids()
        return max(set().union(*allocated.values())) if allocated else 0

    # --- the reuse itself --------------------------------------------------------------------

    def test_a_deleted_files_line_ids_are_never_reissued_to_a_new_file(self) -> None:
        seeded = self._audit()
        self.assertEqual(seeded["inventory"]["added"], len(SEEDED) + 1, seeded)
        first = self._line_ids()
        highest_file = max(first, key=lambda name: max(first[name]))
        self.assertEqual(highest_file, SEEDED[-1], first)
        retired = first[highest_file]
        ceiling = max(retired)
        self.assertEqual(len(retired), LINES_PER_FILE, first)

        (self.workspace / highest_file).unlink()
        removed = self._audit()
        self.assertEqual(removed["inventory"]["deleted"], 1, removed)
        surviving = self._line_ids()
        self.assertNotIn(highest_file, surviving, surviving)
        self.assertLess(self._ceiling(), ceiling, surviving)

        self._write_source(ADDED)
        added = self._audit()
        self.assertEqual(added["inventory"]["added"], 1, added)
        final = self._line_ids()
        self.assertIn(ADDED, final, final)

        self.assertEqual(
            sorted(retired & final[ADDED]),
            [],
            f"line ids retired with {highest_file} were reissued to {ADDED}: "
            f"retired={sorted(retired)} new={sorted(final[ADDED])}",
        )
        self.assertGreater(
            min(final[ADDED]),
            ceiling,
            f"a new file must allocate above every id ever issued (ceiling {ceiling}): "
            f"new={sorted(final[ADDED])}",
        )

    # --- the warm database that predates the counter -----------------------------------------

    def test_a_database_predating_the_counter_requires_k1_before_write(self) -> None:
        """A live inventory whose state table has no counter column: apply, reconcile, seed, allocate.

        The table is rebuilt in its exact pre-task shape rather than altered, because the counter
        column carries a CHECK and SQLite refuses to drop a column a CHECK names. Rebuilding is also
        the truthful fixture: this is what the table looks like in a database created by the engine
        as it stood before this change, with a populated inventory already in it.
        """

        self._audit()
        first = self._line_ids()
        highest_file = max(first, key=lambda name: max(first[name]))
        retired = first[highest_file]
        ceiling = self._ceiling()

        connection = sqlite3.connect(str(self._database()))
        try:
            revision, updated_at = connection.execute(
                "SELECT inventory_revision,updated_at FROM verification_code_inventory_state "
                "WHERE state_id=1"
            ).fetchone()
            connection.execute("DROP TABLE verification_code_inventory_state")
            connection.execute(LEGACY_STATE_DDL)
            connection.execute(
                "INSERT INTO verification_code_inventory_state "
                "(state_id,inventory_revision,updated_at) VALUES (1,?,?)",
                (revision, updated_at),
            )
            connection.execute(
                "UPDATE schema_version SET manifest_hash='pre-5.1-stale-manifest' WHERE id='current'"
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
            self.workspace, "G1", "--title", "counter migration probe",
            "--summary", "One sentence.", "--body", "x", env=self.environment,
        )
        self.assertEqual(rc, 2, written)
        self.assertEqual(written["code"], "DENIED_SCHEMA_STATUS", written)
        self.assertEqual(
            written["missing_columns"],
            [
                "verification_code_inventory_state.file_id_watermark",
                "verification_code_inventory_state.line_id_watermark",
            ],
            written,
        )

        rc, applied = kaizen(self.workspace, "K1", env=self.environment)
        self.assertEqual(rc, 0, applied)
        self.assertTrue(applied["schema"]["manifest_match"], applied)
        rc, written = kaizen(
            self.workspace, "G1", "--title", "counter migration probe",
            "--summary", "One sentence.", "--body", "x", env=self.environment,
        )
        self.assertEqual(rc, 0, written)

        # The seed must clear the live rows, or the first post-migration audit collides with them.
        (self.workspace / highest_file).unlink()
        self._audit()
        self._write_source(ADDED)
        self._audit()
        final = self._line_ids()
        self.assertEqual(
            sorted(retired & final[ADDED]),
            [],
            f"the migrated counter seeded below the live inventory (ceiling {ceiling}): "
            f"retired={sorted(retired)} new={sorted(final[ADDED])}",
        )
