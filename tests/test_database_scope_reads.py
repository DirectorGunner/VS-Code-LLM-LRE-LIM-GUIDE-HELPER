"""Explicit installation reads remain query-only and cannot drift into a project database."""

from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from kaizen_components.database_lifecycle import queries_and_integrity, schema_connections
from kaizen_components.denials import KaizenDenied


class DatabaseScopeReadChecks(unittest.TestCase):
    def test_explicit_and_default_reads_are_separate_and_query_only(self):
        with tempfile.TemporaryDirectory(prefix="scope-reads-") as directory:
            root = Path(directory)
            machine, project = root / "machine.db", root / "project.db"
            for path, value in ((machine, "machine"), (project, "project")):
                conn = sqlite3.connect(path)
                conn.execute("CREATE TABLE test_probe (value TEXT)")
                conn.execute("INSERT INTO test_probe VALUES (?)", (value,))
                conn.commit()
                conn.close()
            with patch.object(schema_connections, "DB_PATH", project):
                read = lambda conn: conn.execute("SELECT value FROM test_probe").fetchone()[0]
                self.assertEqual(queries_and_integrity.read_retry(read), "project")
                self.assertEqual(queries_and_integrity.read_retry(read, database_path=machine), "machine")
                with self.assertRaises(KaizenDenied):
                    queries_and_integrity.read_retry(lambda conn: conn.execute("DELETE FROM test_probe"), database_path=machine)
                self.assertEqual(queries_and_integrity.read_retry(read, database_path=machine), "machine")
                self.assertEqual(queries_and_integrity.read_retry(read), "project")
            machine.unlink()
            project.unlink()


KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "database",
    "subjects": ["kaizen_components.database_lifecycle.schema_connections", "kaizen_components.database_lifecycle.queries_and_integrity"]}
