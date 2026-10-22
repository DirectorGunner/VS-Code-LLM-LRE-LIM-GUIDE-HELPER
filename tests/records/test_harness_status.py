"""The harness status: counts by default, each section expanded to id and title by name."""

import json
import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture
from kaizen_components.manage import harness_status
from kaizen_components.doctrine import bootstrap_maintenance
from kaizen_components.denials import KaizenDenied

HASH = "a" * 64
STAMP = "2026-09-17T00:00:00+00:00"


class HarnessStatusChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(harness_status, bootstrap_maintenance)
        self.addCleanup(self.fixture.close)
        self.fixture.execute(
            "INSERT INTO doctrine_sync (id, created_at, doc_hashes, row_count) VALUES (?, ?, ?, ?)",
            ("ds_1", STAMP, json.dumps({}), 0))
        self.fixture.db.commit()

    def goal(self, ident, title, state="ready"):
        self.fixture.execute(
            "INSERT INTO goals (id, created_at, updated_at, title, summary, goal_text, scope_text, "
            "assumptions, acceptance_criteria, work_ids, state, current_revision_id, content_hash, "
            "machine_id_hash, creator_kind) "
            "VALUES (?, ?, ?, ?, '', '', '', '', '', '[]', ?, 'gr_1', 'h', ?, 'human')",
            (ident, STAMP, STAMP, title, state, HASH))

    def plan(self, ident, title, plan_type="plan", state="ready"):
        self.fixture.execute(
            "INSERT INTO plans (id, created_at, updated_at, plan_type, plan_group_id, state, title, "
            "summary, body, current_revision_id, content_hash, machine_id_hash, creator_kind) "
            "VALUES (?, ?, ?, ?, NULL, ?, ?, '', '', 'pr_1', 'h', ?, 'human')",
            (ident, STAMP, STAMP, plan_type, state, title, HASH))

    def program(self, ident, title, state="ready", group="group"):
        self.fixture.execute(
            "INSERT INTO programs (id, created_at, updated_at, plan_group_id, state, title, summary, body, "
            "current_revision_id, content_hash, machine_id_hash, creator_kind) "
            "VALUES (?, ?, ?, ?, ?, ?, '', '', 'prgr_1', 'h', ?, 'human')",
            (ident, STAMP, STAMP, group, state, title, HASH))

    def blocker(self, ident, title, state="open"):
        self.fixture.execute(
            "INSERT INTO blocker (id, task_revision_id, created_at, updated_at, category, state, "
            "title, summary, body, current_event_id, content_hash, machine_id_hash, creator_kind) "
            "VALUES (?, 'tr_1', ?, ?, 'dependency', ?, ?, '', '', 'ble_1', 'h', ?, 'human')",
            (ident, STAMP, STAMP, state, title, HASH))

    def lesson(self, table, ident, title, status="active"):
        self.fixture.execute(
            f"INSERT INTO {table} (id, created_at, updated_at, scope, status, title, summary, body, "
            "content_hash) VALUES (?, ?, ?, 'project', ?, ?, '', '', 'h')",
            (ident, STAMP, STAMP, status, title))

    def status(self, *expand):
        with patch.object(harness_status, '_drifted_docs', lambda stored: ["docs/X.html"]):
            return harness_status.harness_status(expand)

    def test_counts_by_default(self):
        self.goal("g_1", "open goal")
        self.goal("g_2", "done goal", state="completed")
        self.goal("g_3", "implemented goal", state="implemented")
        self.program("prg_1", "program")
        self.plan("p_2", "plan one")
        self.plan("p_3", "research", plan_type="research")
        self.plan("p_4", "implemented", state="implemented")
        self.plan("p_5", "underway", state="progressing")
        self.program("prg_2", "underway program", state="progressing", group="other group")
        self.lesson("learning", "lrn_1", "a learning")
        self.lesson("learned", "lrd_1", "a learned")
        self.lesson("gotcha", "got_1", "a gotcha")
        self.lesson("gotcha", "got_2", "resolved", status="resolved")
        self.blocker("blk_1", "waiting on a dependency")
        self.blocker("blk_2", "cleared", state="resolved")
        self.fixture.db.commit()
        self.assertEqual(self.status(), {
            "status": "OK",
            "doctrine_drift": ["docs/X.html"],
            "language_files_broken": [],
            "language_keys_undeclared": [],
            "goals_ready": 1,
            "programs_ready": 1,
            "programs_progressing": 1,
            "plans_ready": 2,
            "plans_progressing": 1,
            "learning_issues": 1,
            "learned_issues": 1,
            "gotcha_issues": 1,
            "open_blockers": 1,
            "work_allocations_unbound": 0,
            "projects_missing": 0,
            "help": "use --help for more info",
        })

    def test_an_empty_database_reports_every_section_as_zero(self):
        self.assertEqual(self.status(), {
            "status": "OK",
            "doctrine_drift": ["docs/X.html"],
            "language_files_broken": [],
            "language_keys_undeclared": [],
            "goals_ready": 0,
            "programs_ready": 0,
            "programs_progressing": 0,
            "plans_ready": 0,
            "plans_progressing": 0,
            "learning_issues": 0,
            "learned_issues": 0,
            "gotcha_issues": 0,
            "open_blockers": 0,
            "work_allocations_unbound": 0,
            "projects_missing": 0,
            "help": "use --help for more info",
        })

    def test_expanded_sections_serve_id_to_title(self):
        self.goal("g_1", "open goal")
        self.program("prg_1", "program")
        self.plan("p_2", "plan one")
        self.lesson("gotcha", "got_1", "a gotcha")
        self.blocker("blk_1", "waiting on a dependency")
        self.fixture.db.commit()
        status = self.status("goals", "plans", "gotcha", "blockers")
        self.assertEqual(status["goals_ready"], {"g_1": "open goal"})
        self.assertEqual(status["plans_ready"], {"p_2": "plan one"})
        self.assertEqual(status["gotcha_issues"], {"got_1": "a gotcha"})
        self.assertEqual(status["open_blockers"], {"blk_1": "waiting on a dependency"})
        self.assertEqual(status["programs_ready"], 1)
        self.assertEqual(status["learning_issues"], 0)

    def test_schema_behind_serves_null_for_the_sections_it_cannot_count(self):
        self.goal("g_1", "open goal")
        self.fixture.db.commit()
        real = harness_status.fetch_all

        def behind(sql, params=()):
            if "FROM plans" in sql or "FROM programs" in sql:
                raise KaizenDenied("DENIED_SCHEMA_STATUS", {"sqlite_error": "no such column: state"},
                                   exit_code=2)
            return real(sql, params)

        with patch.object(harness_status, 'fetch_all', behind):
            status = self.status()
        self.assertEqual(status["goals_ready"], 1)
        self.assertIsNone(status["programs_ready"])
        self.assertIsNone(status["plans_ready"])
        self.assertNotIn("database", status)

    def test_unsynced_doctrine_reports_as_such(self):
        self.fixture.execute("DELETE FROM doctrine_sync")
        self.fixture.db.commit()
        self.assertEqual(harness_status.harness_status()["doctrine_drift"], "unsynced")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.manage.harness_status",
    ],
    "effect": "database",
}

if __name__ == "__main__":
    unittest.main()
