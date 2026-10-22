"""The situation report: position from record states, nested down the hierarchy, with blockers and lessons."""

import unittest

from records_fixture import RecordsFixture, owner_completes, plan_payload
from kaizen_components.adapt import blocker_records
from kaizen_components import db
from kaizen_components import goal_records
from kaizen_components import plan_aggregate_records as plans
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
import kaizen_components.adapt.goal_lifecycle as adapt_goal_lifecycle
import kaizen_components.scope.goal_authoring as scope_goal_authoring
from kaizen_components import plan_owned_task_records as tasks
import kaizen_components.adapt.task_lifecycle as adapt_task_lifecycle
import kaizen_components.scope.task_revision as scope_task_revision
import kaizen_components.scope.task_creation as scope_task_creation
from kaizen_components import program_records
from kaizen_components.adapt import situation_report
import kaizen_components.adapt.program_lifecycle as adapt_program_lifecycle
import kaizen_components.scope.program_authoring as scope_program_authoring
from kaizen_components.denials import KaizenDenied
from kaizen_components.adapt import service as adapt_service
from kaizen_components.savmi import parser

GROUP = "group-situation"
HASH = "a" * 64
STAMP = "2026-09-18T00:00:00+00:00"


class SituationReportChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(
                           db,
                           adapt_completion_authority,
                           adapt_plan_lifecycle,
                           plans,
                           scope_plan_authoring,
                           adapt_task_lifecycle,
                           scope_task_revision,
                           tasks,
                           scope_task_creation,
                           scope_task_revision,
                           adapt_goal_lifecycle,
                           goal_records,
                           scope_goal_authoring,
                           adapt_program_lifecycle,
                           program_records,
                           scope_program_authoring,
                           blocker_records,
                           situation_report,
                       )
        self.addCleanup(self.fixture.close)

    def _plan(self, count=1, plan_type="plan", **extra):
        payload = {**plan_payload(), **extra}
        payload["tasks"] = [{"title": f"Task {number}", "summary": "Do it."} for number in range(1, count + 1)]
        return scope_plan_authoring.create_plan(payload, plan_type)

    def _tasks(self, plan_id):
        return plans.inspect_plan(plan_id)["record"]["tasks"]

    def _complete_task(self, plan_id, revision_id, index):
        task = self._tasks(plan_id)[index]
        return adapt_task_lifecycle.transition_task(
                   task["task_id"],
                   {"expected_revision_id": task["task_revision_id"],
                                                    "expected_plan_revision_id": revision_id},
                   "complete",
               )

    def _move(self, plan_id, revision_id, action):
        with owner_completes(plan=False, research=False, program=False):
            return (scope_plan_authoring.revise_plan(plan_id, {"expected_revision_id": revision_id}) if action == "revise" else adapt_plan_lifecycle.transition_plan(plan_id, {"expected_revision_id": revision_id}, action))

    def _goal(self, *work):
        return scope_goal_authoring.create_goal({"title": "Goal", "summary": "Anchor the program.",
                                         "goal_text": "Ship the fixture.",
                                         "work_ids": [record["id"] for record in work]})

    def _goal_move(self, goal, action):
        with owner_completes(goal=False):
            return (scope_goal_authoring.revise_goal(goal["id"], {"expected_revision_id": goal["revision_id"]}) if action == "revise" else adapt_goal_lifecycle.transition_goal(
                       goal["id"],
                       {"expected_revision_id": goal["revision_id"]},
                       action=action,
                   ))

    def _program(self, members):
        return scope_program_authoring.create_program({
            "plan_group_id": GROUP, "title": "Program", "summary": "A program.",
            "members": [{"plan_id": member["id"], "plan_revision_id": member["revision_id"]} for member in members],
        })

    def _report(self, anchor):
        return situation_report.situation_report(anchor)

    def _lesson(self, table, ident, task_id, status="active"):
        self.fixture.execute(
            f"INSERT INTO {table} (id, created_at, updated_at, scope, status, title, summary, body, "
            "content_hash, source_task_id) VALUES (?, ?, ?, 'project', ?, ?, '', '', 'h', ?)",
            (ident, STAMP, STAMP, status, f"{table} {ident}", task_id))
        self.fixture.db.commit()

    def test_a_plan_report_follows_its_task_completions_in_order(self):
        created = self._plan(3)
        report = self._report(created["id"])
        self.assertEqual(report["status"], "OK")
        self.assertEqual(report["record"], {"type": "plan", "id": created["id"], "title": "Records fixture",
                                            "state": "ready", "revision_id": created["revision_id"]})
        self.assertEqual(report["tasks"], {"ready": 3})
        self.assertEqual((report["next"]["number"], report["next"]["title"]), (1, "Task 1"))
        self.assertNotIn("order", report["next"])
        self.assertNotIn("last_completed", report)
        self.assertNotIn("move", report)
        self.assertNotIn("path", report)
        self._complete_task(created["id"], created["revision_id"], 0)
        report = self._report(created["id"])
        self.assertEqual(report["tasks"], {"completed": 1, "ready": 2})
        self.assertEqual(report["last_completed"]["number"], 1)
        self.assertEqual(report["next"]["number"], 2)
        self.assertEqual(report["next"]["revision_id"], self._tasks(created["id"])[1]["task_revision_id"])
        for index in (1, 2):
            self._complete_task(created["id"], created["revision_id"], index)
        report = self._report(created["id"])
        self.assertEqual((report["tasks"], report["last_completed"]["number"]), ({"completed": 3}, 3))
        self.assertNotIn("next", report)
        # The last task completed derives implemented, so the move is complete.
        self.assertEqual((report["record"]["state"], report["move"]), ("implemented", "complete"))
        self._move(created["id"], created["revision_id"], "complete")
        report = self._report(created["id"])
        self.assertEqual(report["record"]["state"], "completed")
        self.assertNotIn("move", report)

    def test_a_research_record_reports_like_a_plan(self):
        created = self._plan(1, plan_type="research")
        report = self._report(created["id"])
        self.assertEqual((report["record"]["type"], report["next"]["number"]), ("research", 1))

    def test_a_program_report_nests_the_member_it_is_on(self):
        first = self._plan(1, plan_group_id=GROUP)
        program = self._program([first])
        # A record created into the group joins its program as the last member.
        second = self._plan(2, plan_group_id=GROUP)
        report = self._report(program["id"])
        self.assertEqual(report["record"]["type"], "program")
        self.assertNotIn("path", report)
        self.assertEqual(report["members"], {"ready": 2})
        self.assertEqual(report["plan"]["record"]["id"], first["id"])
        self.assertEqual(report["plan"]["next"]["number"], 1)
        self.assertNotIn("next", report)
        self.assertNotIn("last_completed", report)
        member = self._report(second["id"])
        self.assertEqual(member["path"], {"program": program["id"]})
        # The first member runs to completed; the program then stands on the second.
        self._complete_task(first["id"], first["revision_id"], 0)
        report = self._report(program["id"])
        self.assertEqual((report["members"], report["plan"]["record"]["id"], report["plan"]["move"]),
                         ({"implemented": 1, "ready": 1}, first["id"], "complete"))
        self._move(first["id"], first["revision_id"], "complete")
        report = self._report(program["id"])
        self.assertEqual(report["members"], {"completed": 1, "ready": 1})
        self.assertEqual((report["last_completed"]["id"], report["last_completed"]["order"]), (first["id"], 1))
        self.assertEqual(report["plan"]["record"]["id"], second["id"])
        self.assertNotIn("move", report)
        # A goal reports its own record; nothing below a goal knows the goal, so no report carries a goal path.
        whole = self._report(self._goal()["id"])
        self.assertEqual((whole["record"]["type"], whole["record"]["state"]), ("goal", "ready"))
        self.assertNotIn("path", whole)
        self.assertNotIn("work", whole)
        self.assertNotIn("move", whole)

    def test_a_goal_report_nests_the_listed_record_it_is_on(self):
        member = self._plan(1, plan_group_id=GROUP)
        program = self._program([member])
        research = self._plan(1, plan_type="research")
        goal = self._goal(program, research)
        report = self._report(goal["id"])
        self.assertEqual(report["record"], {"type": "goal", "id": goal["id"], "title": "Goal", "state": "ready",
                                            "revision_id": goal["revision_id"]})
        self.assertEqual(report["work"], {"ready": 2})
        self.assertEqual((report["program"]["record"]["id"], report["program"]["plan"]["record"]["id"]),
                         (program["id"], member["id"]))
        for key in ("next", "move", "path"):
            self.assertNotIn(key, report)
        # The path above a record names the program listing it and the goal listing it or that program.
        self.assertEqual(self._report(program["id"])["path"], {"goal": goal["id"]})
        self.assertEqual(self._report(member["id"])["path"], {"program": program["id"], "goal": goal["id"]})
        self.assertEqual(self._report(research["id"])["path"], {"goal": goal["id"]})
        # The program runs to completed; the goal then stands on the research record.
        self._complete_task(member["id"], member["revision_id"], 0)
        self._move(member["id"], member["revision_id"], "complete")
        with owner_completes(program=False):
            adapt_program_lifecycle.transition_program(program["id"], {"expected_revision_id": program["revision_id"]},
                                                       "complete")
        report = self._report(goal["id"])
        self.assertEqual(report["work"], {"completed": 1, "ready": 1})
        self.assertEqual((report["last_completed"]["id"], report["last_completed"]["order"]), (program["id"], 1))
        self.assertEqual((report["research"]["record"]["id"], report["research"]["next"]["number"]),
                         (research["id"], 1))
        self._complete_task(research["id"], research["revision_id"], 0)
        self._move(research["id"], research["revision_id"], "complete")
        report = self._report(goal["id"])
        # A goal gets no move of its own until it is implemented.
        self.assertEqual(report["work"], {"completed": 2})
        self.assertNotIn("move", report)
        self.assertNotIn("research", report)
        self._goal_move(goal, "implement")
        report = self._report(goal["id"])
        self.assertEqual((report["record"]["state"], report["move"]), ("implemented", "complete"))
        self._goal_move(goal, "complete")
        report = self._report(goal["id"])
        self.assertEqual(report["record"]["state"], "completed")
        self.assertNotIn("move", report)

    def test_blockers_and_lessons_come_from_the_tasks_under_the_record(self):
        plan = self._plan(2, plan_group_id=GROUP)
        other = self._plan(1)
        program = self._program([plan])
        first, second = self._tasks(plan["id"])
        opened = blocker_records.open_blocker({"task_revision_id": first["task_revision_id"], "category": "decision",
                                               "title": "Which root", "summary": "Two roots fit."})
        self._lesson("learning", "l_one", first["task_id"])
        self._lesson("learning", "l_gone", first["task_id"], status="resolved")
        self._lesson("learned", "ld_one", second["task_id"])
        self._lesson("learning", "l_link", self._tasks(other["id"])[0]["task_id"])
        goal = self._goal(program)
        for anchor in (plan["id"], program["id"], goal["id"]):
            report = self._report(anchor)
            self.assertEqual(report["blockers"], [{"id": opened["id"], "title": "Which root", "category": "decision",
                                                   "task_id": first["task_id"]}])
            self.assertEqual(report["learning"],
                             [{"id": "l_one", "title": "learning l_one", "task_id": first["task_id"]}])
            self.assertEqual(report["learned"],
                             [{"id": "ld_one", "title": "learned ld_one", "task_id": second["task_id"]}])
        elsewhere = self._report(other["id"])
        self.assertNotIn("blockers", elsewhere)
        self.assertEqual(elsewhere["learning"], [{"id": "l_link", "title": "learning l_link",
                                                  "task_id": self._tasks(other["id"])[0]["task_id"]}])
        self.assertNotIn("learned", elsewhere)

    def test_an_unknown_or_foreign_id_is_denied(self):
        for anchor in ("g_missing", "p_missing", "prg_missing", "t_task", ""):
            with self.assertRaises(KaizenDenied) as denied:
                self._report(anchor)
            self.assertEqual(denied.exception.code, "DENIED_RECORD_NOT_FOUND")
            self.assertIn("adapt situation search", denied.exception.fields["required_action"])

    def test_search_lists_the_records_the_report_accepts_with_their_counts(self):
        goal = self._goal()
        member = self._plan(2, plan_group_id=GROUP)
        program = self._program([member])
        research = self._plan(1, plan_type="research")
        listing = self._goal(program, research)
        self._complete_task(member["id"], member["revision_id"], 0)
        listed = situation_report.search_situations(None)
        self.assertEqual(listed["count"], 5)
        by_id = {row["id"]: row for row in listed["records"]}
        self.assertEqual((by_id[goal["id"]]["type"], by_id[goal["id"]]["state"]), ("goal", "ready"))
        self.assertNotIn("work", by_id[goal["id"]])
        # The member's first completed task made it progressing, and its program with it.
        self.assertEqual(by_id[listing["id"]]["work"], {"progressing": 1, "ready": 1})
        self.assertEqual(by_id[program["id"]]["members"], {"progressing": 1})
        self.assertEqual(by_id[member["id"]]["tasks"], {"completed": 1, "ready": 1})
        self.assertEqual((by_id[research["id"]]["type"], by_id[research["id"]]["tasks"]), ("research", {"ready": 1}))
        self.assertEqual([row["id"] for row in situation_report.search_situations(1)["records"]],
                         [max(listed["records"], key=lambda row: (row["updated_at"], row["id"]))["id"]])
        invocation = parser.parse(["adapt", "situation", "search", "--status", "ready", "--query", "research"])
        filtered = adapt_service.execute(invocation.leaf, invocation.options)
        self.assertEqual([row["id"] for row in filtered["records"]], [research["id"]])

    def test_the_leaves_are_report_and_search_only(self):
        created = self._plan(1)
        invocation = parser.parse(["adapt", "situation", "report", "--id", created["id"]])
        self.assertEqual(adapt_service.execute(invocation.leaf, invocation.options)["record"]["id"], created["id"])
        with self.assertRaises(KaizenDenied) as denied:
            adapt_service.execute(*self._leaf(["adapt", "situation", "report"]))
        self.assertEqual(denied.exception.code, "DENIED_ID_REQUIRED")
        for argv in (["adapt", "situation", "return", "--id", created["id"]],
                     ["adapt", "situation_report", "update"]):
            with self.assertRaises(KaizenDenied) as denied:
                parser.parse(argv)
            self.assertTrue(denied.exception.code.startswith("DENIED_UNKNOWN"), denied.exception.code)

    def _leaf(self, argv):
        invocation = parser.parse(argv)
        return invocation.leaf, invocation.options


if __name__ == "__main__":
    unittest.main()

KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        'kaizen_components.adapt.situation_report',
    ],
    "effect": "database",
}
