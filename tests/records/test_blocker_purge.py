"""A blocker is a purge target in its own right: the plan selects the named blocker with its events, leaves the task
revision it stops and every other blocker alone, and the apply deletes exactly those rows with the append-only guard
of blocker_event suspended and recreated. The database is an in-memory copy of the declared schema under its own
names, so the guard lookup runs as it does in production."""

import sqlite3
import unittest

from kaizen_components import db_schema
from kaizen_components.denials import KaizenDenied
from kaizen_components.manage import record_purge_apply, record_purge_planning

HASH = "a" * 64
STAMP = "2026-09-01T00:00:00+00:00"
PROVENANCE = (None, HASH, "model")
GUARD = "SELECT sql FROM sqlite_master WHERE type='trigger' AND name='trg_blocker_event_no_delete'"


class BlockerPurgeChecks(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(self.db.close)
        for sql in (*db_schema.DDL, *db_schema.INDEXES):
            self.db.execute(sql)
        for table, column, definition in db_schema.ADDITIVE_COLUMNS:
            columns = {row[1] for row in self.db.execute(f'PRAGMA table_info("{table}")')}
            if columns and column not in columns:
                self.db.execute(f'ALTER TABLE "{table}" ADD COLUMN "{column}" {definition}')
        self.db.execute(
            "INSERT INTO task_revision (id, task_id, plan_id, created_at, revision_number, title, summary, body, "
            "content_hash, previous_hash, model_execution_id, machine_id_hash, creator_kind) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("tr_1", "t_1", "p_1", STAMP, 1, "Task", "Summary.", "Body.", HASH, None, *PROVENANCE))

    def blocker(self, number, events=1):
        blocker_id = f"blk_{number}"
        self.db.execute(
            "INSERT INTO blocker (id, task_revision_id, created_at, updated_at, category, state, title, summary, body, "
            "current_event_id, content_hash, model_execution_id, machine_id_hash, creator_kind) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (blocker_id, "tr_1", STAMP, STAMP, "dependency", "open", f"Blocker {number}", "Summary.", "Body.",
             f"ble_{number}_{events}", HASH, *PROVENANCE))
        for event in range(1, events + 1):
            self.db.execute(
                "INSERT INTO blocker_event (id, blocker_id, event_number, created_at, event_kind, summary, content_hash, "
                "previous_hash, model_execution_id, machine_id_hash, creator_kind) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (f"ble_{number}_{event}", blocker_id, event, STAMP, "opened" if event == 1 else "reopened", "Event.",
                 HASH, None, *PROVENANCE))
        return blocker_id

    def count(self, table):
        return self.db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def plan(self, *blocker_ids):
        return record_purge_planning._assemble_plan(
            self.db, {"targets": [{"table": "blocker", "record_ids": list(blocker_ids)}]}, planned_at=STAMP)

    def test_a_blocker_is_planned_with_its_events_and_without_its_task_revision(self):
        purged, kept = self.blocker(1, events=2), self.blocker(2)
        plan, selected, _meta = self.plan(purged)
        self.assertEqual(plan["counts"], {"blocker": 1, "blocker_event": 2})
        self.assertEqual(plan["delete_order"], ["blocker_event", "blocker"])
        self.assertEqual(sorted(key[0] for key in selected["blocker_event"]), ["ble_1_1", "ble_1_2"])
        self.assertEqual(self.count("blocker"), 2)
        with self.assertRaises(KaizenDenied) as missing:
            self.plan(kept, "blk_9")
        self.assertEqual(missing.exception.code, "DENIED_PURGE_RECORD_NOT_FOUND")

    def test_apply_deletes_the_planned_rows_and_recreates_the_event_guard(self):
        purged, kept = self.blocker(1, events=2), self.blocker(2)
        plan, selected, meta = self.plan(purged)
        guard = self.db.execute(GUARD).fetchone()
        self.assertIsNotNone(guard)
        self.db.execute("BEGIN IMMEDIATE")
        result = record_purge_apply._delete_selected(self.db, plan, selected, meta)
        self.db.execute("COMMIT")
        self.assertEqual(result["counts"], {"blocker_event": 2, "blocker": 1})
        facts = self.db.execute("SELECT reconciliation_facts FROM operation_receipt WHERE request_id=?",
                                (result["operation_receipt_id"],)).fetchone()[0]
        self.assertIn('"suspended_delete_guards":["trg_blocker_event_no_delete"]', facts)
        self.assertEqual([row[0] for row in self.db.execute("SELECT id FROM blocker")], [kept])
        self.assertEqual([row[0] for row in self.db.execute("SELECT id FROM blocker_event")], ["ble_2_1"])
        self.assertEqual(self.count("task_revision"), 1)
        self.assertEqual(self.db.execute(GUARD).fetchone(), guard)
        with self.assertRaises(sqlite3.DatabaseError):
            self.db.execute("DELETE FROM blocker_event WHERE id='ble_2_1'")
        self.assertEqual(self.count("blocker_event"), 1)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.manage.record_purge_tables"],
}


if __name__ == "__main__":
    unittest.main()
