"""Empty-schema repair admits inserts, preserves records, and rolls back failed DDL."""
import sqlite3
import unittest
from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.database_lifecycle import empty_planning
from kaizen_components.database_lifecycle.schema_difference import declared_objects
from kaizen_components.manage import service
from kaizen_components.savmi import parser


class EmptyPlanningChecks(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.addCleanup(self.conn.close)
        tables = empty_planning.TABLES
        declared = declared_objects()["tables"]
        self.enterContext(patch.object(empty_planning, "TABLES", tuple("test_" + table for table in tables)))
        self.enterContext(patch.object(empty_planning, "RELATED", ("test_plans", "test_plan_revision")))
        self.enterContext(patch.object(empty_planning, "declared_objects", return_value={
            "tables": {"test_" + table: declared[table] for table in tables}}))
        self.conn.execute("CREATE TABLE test_plans(id TEXT)")
        self.conn.execute("CREATE TABLE test_plan_revision(id TEXT, extra_required TEXT NOT NULL, extra_optional TEXT)")
        self.conn.execute("CREATE TABLE test_doctrine(id TEXT)")
        self.conn.execute("INSERT INTO test_doctrine VALUES ('retained')")
        self.conn.commit()

    def test_empty_repair_removes_only_insert_blocking_columns_and_is_idempotent(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO test_plan_revision(id) VALUES ('new')")
        self.conn.rollback()
        with self.conn:
            result = empty_planning.repair(self.conn)
        self.assertEqual(result, [{"table": "test_plan_revision", "column": "extra_required", "type": "TEXT"}])
        self.assertIn("extra_optional", {row[1] for row in self.conn.execute("PRAGMA table_info(test_plan_revision)")})
        self.conn.execute("INSERT INTO test_plan_revision(id) VALUES ('new')")
        self.assertEqual(empty_planning.repair(self.conn), [])
        self.assertEqual(self.conn.execute("SELECT * FROM test_doctrine").fetchall(), [("retained",)])

    def test_populated_related_table_refuses_before_any_schema_change(self):
        self.conn.execute("INSERT INTO test_plans VALUES ('owner-record')")
        before = self.conn.execute("SELECT sql FROM sqlite_master ORDER BY name").fetchall()
        with self.assertRaises(KaizenDenied) as denied:
            empty_planning.repair(self.conn)
        self.assertEqual(denied.exception.code, "DENIED_PLANNING_REPAIR_HAS_RECORDS")
        self.assertEqual(self.conn.execute("SELECT sql FROM sqlite_master ORDER BY name").fetchall(), before)
        self.assertEqual(self.conn.execute("SELECT * FROM test_plans").fetchall(), [("owner-record",)])

    def test_failed_drop_rolls_back_prior_repairs_in_the_transaction(self):
        self.conn.execute("ALTER TABLE test_plans ADD COLUMN extra_required TEXT NOT NULL")
        self.conn.execute("CREATE INDEX test_extra_guard ON test_plan_revision(extra_required)")
        self.conn.commit()
        before = self.conn.execute("SELECT sql FROM sqlite_master ORDER BY name").fetchall()
        with self.assertRaises(sqlite3.OperationalError):
            with self.conn:
                self.conn.execute("BEGIN IMMEDIATE")
                empty_planning.repair(self.conn)
        self.assertEqual(self.conn.execute("SELECT sql FROM sqlite_master ORDER BY name").fetchall(), before)

    def test_cli_repair_is_explicit_and_requires_a_boolean(self):
        from kaizen_components import db, paths, plan_state

        call = parser.parse(["manage", "database", "reconcile"])
        assert not isinstance(call, parser.HelpRequest)
        with patch.object(paths, "ensure_data_dirs", return_value=[]), \
                patch.object(plan_state, "reconcile_states", return_value={}), \
                patch.object(db, "initialize", return_value={}) as initialize:
            service.execute(call.leaf, call.options)
            initialize.assert_called_once_with()
            initialize.reset_mock()
            with patch.object(service, "_payload", return_value={"repair_empty_planning": True}):
                service.execute(call.leaf, call.options)
            initialize.assert_called_once_with(repair_empty_planning=True)
            with patch.object(service, "_payload", return_value={"repair_empty_planning": "true"}), self.assertRaises(KaizenDenied):
                service.execute(call.leaf, call.options)


KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "database", "subjects": [
    "kaizen_components.database_lifecycle.empty_planning", "kaizen_components.database_lifecycle.schema_initialize",
    "kaizen_components.manage.service"]}
