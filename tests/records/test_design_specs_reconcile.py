"""Real reconcile dispatch and initializer with test-prefixed schema introspection."""

import re
import sqlite3
import unittest
from unittest.mock import patch

from design_spec_fixture import DesignSpecFixture
from kaizen_components import db, paths
from kaizen_components import plan_state
from kaizen_components.database_lifecycle import schema_connections, schema_initialize
from kaizen_components.design_specs import read_spec
from kaizen_components.design_specs.journal import create_journal
from kaizen_components.design_specs.provenance import assemble, capture_sources
from kaizen_components.design_specs.storage import install, spec_root
from kaizen_components.design_specs.validation import capture_manifest, digest
from kaizen_components.hashing import utc_text_hash
from kaizen_components.manage import service as manage_service
from kaizen_components.savmi import parser


class IntrospectionCursor:
    def __init__(self, cursor, decode):
        self.cursor = cursor
        self.decode = decode

    def fetchone(self):
        row = self.cursor.fetchone()
        return None if row is None else tuple(self.decode(value) for value in row)

    def fetchall(self):
        return [tuple(self.decode(value) for value in row) for row in self.cursor.fetchall()]

    def __iter__(self):
        return iter(self.fetchall())


class IntrospectionConnection:
    """Keep physical test_ tables while exposing their logical names to schema readers."""
    def __init__(self, records):
        self.records = records
        self.mapping = {name: "test_" + name for name in records.names if not name.startswith("test_")}
        self.reverse = {value: key for key, value in self.mapping.items()}

    def logical(self, value):
        if not isinstance(value, str):
            return value
        return re.sub(r"\b[A-Za-z_]\w*\b", lambda match: self.reverse.get(match[0], match[0]), value)

    def execute(self, sql, parameters=()):
        introspection = "sqlite_master" in sql or sql.lstrip().upper().startswith("PRAGMA")
        if introspection:
            sql = re.sub(r"'([A-Za-z_]\w*)'", lambda match: "'" + self.mapping.get(match[1], match[1]) + "'", sql)
            parameters = tuple(self.mapping.get(value, value) if isinstance(value, str) else value for value in parameters)
        cursor = self.records.execute(sql, parameters)
        return IntrospectionCursor(cursor, self.logical) if introspection else cursor


class SpecificationReconcileChecks(unittest.TestCase):
    def test_manage_reconcile_recovers_interrupted_import_and_retains_valid_binding(self):
        fixture = DesignSpecFixture(self)
        valid_binding = fixture.import_spec()
        valid_metadata = read_spec(fixture.records, valid_binding)
        changed = b"A second authorized specification snapshot.\n"
        (fixture.work / "CORE.md").write_bytes(changed)
        fixture.manifest["core"]["sha256"] = digest(changed)
        fixture.save()
        captured = capture_manifest(str(fixture.path))

        def prepare(conn, _attempt):
            _manifest, files, bundle_hash = assemble(captured, capture_sources(conn, captured))
            create_journal(conn, "interrupted-reconcile", bundle_hash, files)
            return files, bundle_hash

        files, bundle_hash = fixture.write(prepare)
        install("interrupted-reconcile", bundle_hash, files)
        fixture.records.execute("INSERT OR REPLACE INTO schema_version "
            "(id,schema_version,migration_id,applied_at,tool_version,manifest_hash) VALUES('current',?,?,?,?,?)",
            (schema_initialize.SCHEMA_VERSION, schema_initialize.MIGRATION_ID, "now", schema_initialize.TOOL_VERSION,
             utc_text_hash(schema_initialize.schema_manifest())))
        fixture.records.db.commit()
        written_tables = set()

        def authorize(action, first, _second, _database, _trigger):
            if action in (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE,
                          sqlite3.SQLITE_CREATE_TABLE):
                written_tables.add(first)
                if first and not first.startswith(("test_", "sqlite_")):
                    return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        fixture.records.db.set_authorizer(authorize)
        self.addCleanup(fixture.records.db.set_authorizer, None)

        def transaction(_connect, operation, **_kwargs):
            return fixture.write(lambda conn, attempt: operation(IntrospectionConnection(conn), attempt))

        def status():
            row = fixture.records.execute("SELECT state FROM operation_receipt WHERE request_id=?",
                                          ("interrupted-reconcile",)).fetchone()
            return {"recovered_import_state": row[0]}

        leaf = parser.parse(["manage", "database", "reconcile"])
        unchanged = {"plans_changed": {}, "programs_changed": {}}
        with patch.object(schema_connections, "DB_PATH", paths.DB_PATH), \
                patch.object(schema_initialize, "DB_PATH", paths.DB_PATH), \
                patch.object(schema_initialize, "with_retry", side_effect=transaction), \
                patch.object(schema_initialize, "schema_status", side_effect=status), \
                patch.object(paths, "ensure_data_dirs", return_value=[]), \
                patch.object(plan_state, "reconcile_states", return_value=unchanged):
            self.assertIs(db.initialize, schema_initialize.initialize)
            result = manage_service.execute(leaf.leaf, leaf.options)
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["states"], unchanged)
        self.assertEqual(result["schema"]["recovered_import_state"], "failed")
        self.assertFalse((spec_root() / bundle_hash).exists())
        self.assertEqual(read_spec(fixture.records, valid_binding), valid_metadata)
        self.assertFalse((spec_root() / ".imports").exists())
        self.assertIn("test_operation_receipt", written_tables)
        self.assertTrue(all(name.startswith(("test_", "sqlite_")) for name in written_tables if name))


if __name__ == "__main__":
    unittest.main()

KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        'kaizen_components.database_lifecycle.schema_initialize',
        'kaizen_components.design_specs',
    ],
    "effect": "database",
}
