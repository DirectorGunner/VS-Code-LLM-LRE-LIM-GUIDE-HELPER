"""Program abandonment cascades and a revision returns exactly what it stamped: `adapt program abandon` abandons
the program, each ready or progressing member and each such member's ready tasks in one transaction, stamping each
with the program's id and leaving a member or task abandoned earlier as it was; a revision of the program returns
only what its abandonment stamped; a task added under an abandoned plan returns the plan to progressing, and an
abandoned program admits no new member; a group with an abandoned member is refused to discover; and help states
the cascade."""

import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import db
from kaizen_components import plan_aggregate_records as plans
from kaizen_components import program_records
from kaizen_components.adapt import program_resume
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
import kaizen_components.adapt.program_lifecycle as adapt_program_lifecycle
import kaizen_components.scope.program_authoring as scope_program_authoring
from kaizen_components import plan_owned_task_records as tasks
import kaizen_components.adapt.task_lifecycle as adapt_task_lifecycle
import kaizen_components.scope.task_revision as scope_task_revision
import kaizen_components.scope.task_creation as scope_task_creation
from kaizen_components.denials import KaizenDenied
from kaizen_components.adapt.plan_resume import resume_standalone_plan
from kaizen_components.adapt import service as adapt_service
from kaizen_components.savmi import contract
from kaizen_components.savmi import help_text
from kaizen_components.savmi import parser
from kaizen_components.scope import service as scope_service

GROUP = "group-abandon"


class ProgramAbandonChecks(unittest.TestCase):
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
                           adapt_program_lifecycle,
                           program_records,
                           scope_program_authoring,
                           program_resume,
                       )
        self.addCleanup(self.fixture.close)
        first = self._member(("Skipped task", "Open task"))
        self.program = scope_program_authoring.create_program({
            "plan_group_id": GROUP, "title": "Program", "summary": "A program over two plans.",
            "members": [{"plan_id": first["id"], "plan_revision_id": first["revision_id"]}],
        })["id"]
        self.first, self.second = first["id"], self._member(("Dropped task",))["id"]
        self.skipped, self.open = self._task_ids(self.first)
        (self.dropped,) = self._task_ids(self.second)
        # Abandoned before the program is: one task of the first member, and the second member with its task.
        self._task(self.skipped, "abandon", reason="Skipped.")
        self._move(self.second, "abandon", reason="Dropped.")
        self.pins_before = self._pins()

    def _member(self, titles):
        return scope_plan_authoring.create_plan({**plan_payload(), "plan_group_id": GROUP,
                                  "tasks": [{"title": title, "summary": "Runs."} for title in titles]})

    def _task_ids(self, plan_id):
        return [item["task_id"] for item in plans.inspect_plan(plan_id)["record"]["tasks"]]

    def _revision(self, record_id):
        if record_id.startswith("prg_"):
            return program_records.inspect_program(record_id)["record"]["current_revision_id"]
        return plans.inspect_plan(record_id)["record"]["current_revision_id"]

    def _move(self, record_id, action, **extra):
        payload = {"expected_revision_id": self._revision(record_id), **extra}
        if record_id.startswith("prg_"):
            return (scope_program_authoring.revise_program(record_id, payload) if action == "revise" else adapt_program_lifecycle.transition_program(record_id, payload, action))
        return (scope_plan_authoring.revise_plan(record_id, payload) if action == "revise" else adapt_plan_lifecycle.transition_plan(record_id, payload, action))

    def _task(self, task_id, action, **extra):
        plan_id, revision = self.fixture.execute(
            "SELECT plan_id, current_revision_id FROM tasks WHERE id=?", (task_id,)).fetchone()
        return (scope_task_revision.revise_task(
                   task_id,
                   {"expected_revision_id": revision,
                                            "expected_plan_revision_id": self._revision(plan_id),
                                            **extra},
               ) if action == "revise" else adapt_task_lifecycle.transition_task(
                   task_id,
                   {"expected_revision_id": revision,
                                            "expected_plan_revision_id": self._revision(plan_id),
                                            **extra},
                   action,
               ))

    def _pins(self):
        return {item["plan_id"]: item["plan_revision_id"]
                for item in program_records.inspect_program(self.program)["record"]["members"]}

    def _states(self, table, ids):
        rows = self.fixture.execute(
            f"SELECT id, state, abandon_reason, abandoned_by FROM {table} WHERE id IN ({','.join('?' * len(ids))})",
            tuple(ids))
        return {row[0]: row[1:] for row in rows.fetchall()}

    def _assert_linked(self):
        self.assertTrue(program_records.inspect_program(self.program)["links_ok"])
        for plan_id in (self.first, self.second):
            inspected = plans.inspect_plan(plan_id)
            self.assertTrue(inspected["links_ok"], plan_id)
            current = dict(self.fixture.execute(
                "SELECT id, current_revision_id FROM tasks WHERE plan_id=?", (plan_id,)).fetchall())
            self.assertEqual({item["task_id"]: item["task_revision_id"] for item in inspected["record"]["tasks"]},
                             current)

    def test_abandoning_a_program_abandons_its_ready_members_and_their_ready_tasks(self):
        revision = self._revision(self.program)
        result = self._move(self.program, "abandon", reason="Stopped.")
        self.assertEqual((result["state"], result["abandon_reason"], result["abandoned_member_ids"],
                          result["abandoned_task_ids"], result["revision_id"]),
                         ("abandoned", "Stopped.", [self.first], [self.open], revision))
        # The reason lives on the record abandoned on its own; a record the cascade took down carries the
        # abandoning record's id instead, and one abandoned earlier keeps what it had.
        self.assertEqual(self._states("programs", (self.program,)), {self.program: ("abandoned", "Stopped.", None)})
        self.assertEqual(self._states("plans", (self.first, self.second)),
                         {self.first: ("abandoned", None, self.program), self.second: ("abandoned", "Dropped.", None)})
        self.assertEqual(self._states("tasks", (self.skipped, self.open, self.dropped)),
                         {self.skipped: ("abandoned", "Skipped.", None), self.open: ("abandoned", None, self.program),
                          self.dropped: ("abandoned", None, self.second)})
        # Abandonment is a state move, so no member is re-pinned and no revision is written.
        self.assertEqual(self._pins(), self.pins_before)
        self.assertEqual(self._pins()[self.first], self._revision(self.first))
        self._assert_linked()
        self.assertTrue(self._move(self.program, "abandon", reason="Again.")["unchanged"])
        with self.assertRaises(KaizenDenied) as denied:
            self._move(self.program, "complete")
        self.assertEqual(denied.exception.code, "DENIED_RECORD_ABANDONED")
        self.assertIn("revise the abandoned program", denied.exception.fields["required_action"])
        with self.assertRaises(KaizenDenied) as denied:
            self._move(self.first, "complete")
        self.assertEqual((denied.exception.code, denied.exception.fields["abandoned_by"]),
                         ("DENIED_RECORD_ABANDONED", self.program))

    def test_a_revision_of_the_program_returns_exactly_what_its_abandonment_stamped(self):
        self._move(self.program, "abandon", reason="Stopped.")
        pins_abandoned = self._pins()
        result = self._move(self.program, "revise", title="Program, revised")
        # The first member holds a settled task, so it and the program return to progressing.
        self.assertEqual((result["state"], result["returned_member_ids"], result["returned_task_ids"]),
                         ("progressing", [self.first], [self.open]))
        self.assertEqual(self._states("programs", (self.program,)), {self.program: ("progressing", None, None)})
        self.assertEqual(self._states("plans", (self.first, self.second)),
                         {self.first: ("progressing", None, None), self.second: ("abandoned", "Dropped.", None)})
        self.assertEqual(self._states("tasks", (self.skipped, self.open, self.dropped)),
                         {self.skipped: ("abandoned", "Skipped.", None), self.open: ("ready", None, None),
                          self.dropped: ("abandoned", None, self.second)})
        self.assertEqual(self._pins(), pins_abandoned)
        self.assertEqual(self._pins()[self.first], self._revision(self.first))
        self._assert_linked()
        resumed = resume_standalone_plan(self.first)
        self.assertEqual((resumed["resume_state"], resumed["current"]["task_number"],
                          resumed["current"]["task_revision"]["task_id"]), ("task", 2, self.open))
        again = self._move(self.program, "revise", title="Program, revised again")
        self.assertEqual(again["state"], "progressing")
        self.assertNotIn("returned_member_ids", again)
        # The second member was abandoned on its own, so only its own revision returns it and its task.
        returned = self._move(self.second, "revise", title="Second, revised")
        self.assertEqual(returned["returned_task_ids"], [self.dropped])
        self.assertEqual(self._states("tasks", (self.dropped,)), {self.dropped: ("ready", None, None)})

    def test_an_abandoned_plan_admits_a_new_task_and_an_abandoned_program_no_new_member(self):
        self._move(self.program, "abandon", reason="Stopped.")
        # A task added under an abandoned plan returns the plan to progressing; the abandoned program stays.
        added = scope_task_creation.create_task({"plan_id": self.first,
                                                 "expected_plan_revision_id": self._revision(self.first),
                                                 "title": "Late task", "summary": "Reworked."})
        self.assertEqual(added["plan_state"], "progressing")
        self.assertEqual(self._states("plans", (self.first,)), {self.first: ("progressing", None, None)})
        self.assertEqual(self._states("programs", (self.program,)), {self.program: ("abandoned", "Stopped.", None)})
        with self.assertRaises(KaizenDenied) as denied:
            self._member(("Late task",))
        self.assertEqual(denied.exception.code, "DENIED_RECORD_ABANDONED")
        self.assertIn("revise the abandoned program", denied.exception.fields["required_action"])
        self.assertEqual(self.fixture.execute(
            "SELECT COUNT(*) FROM plans WHERE plan_group_id=?", (GROUP,)).fetchone()[0], 2)
        self.assertEqual(len(self._task_ids(self.first)), 3)

    def test_a_group_with_an_abandoned_member_is_refused_to_discover(self):
        with self.assertRaises(KaizenDenied) as denied:
            program_resume.discover_plan_group({"plan_group_id": GROUP})
        self.assertEqual((denied.exception.code, denied.exception.fields["plan_ids"]),
                         ("DENIED_PLAN_GROUP_ABANDONED_MEMBER", [self.second]))
        self._move(self.second, "revise", title="Second, revised")
        listed = program_resume.discover_plan_group({"plan_group_id": GROUP})
        self.assertEqual([(item["plan_id"], item["state"]) for item in listed["members"]],
                         [(self.first, "progressing"), (self.second, "ready")])

    def test_the_program_abandon_leaf_parses_and_help_states_the_cascade(self):
        invocation = parser.parse(["adapt", "program", "abandon", "--id", self.program])
        payload = {"expected_revision_id": self._revision(self.program), "reason": "Stopped."}
        with patch.object(adapt_service, '_payload', return_value=payload):
            result = adapt_service.execute(invocation.leaf, invocation.options)
        self.assertEqual((result["state"], result["abandoned_member_ids"]), ("abandoned", [self.first]))
        invocation = parser.parse(["scope", "program", "revise", "--id", self.program])
        payload = {"expected_revision_id": result["revision_id"], "title": "Program, revised"}
        with patch.object(scope_service, '_payload', return_value=payload):
            revised = scope_service.execute(invocation.leaf, invocation.options)
        self.assertEqual((revised["state"], revised["returned_member_ids"]), ("progressing", [self.first]))
        for area, phrase in (("program", "every ready or progressing member"), ("plan", "every ready task")):
            page = " ".join(help_text.render_leaf("adapt", area, "abandon").split())
            self.assertIn(phrase, page)
            if area == "plan":
                self.assertIn("returning the tasks its abandonment abandoned", page)
                self.assertIn("tasks abandoned separately keep their state", page)
            else:
                self.assertIn("returning what its abandonment abandoned", page)
            self.assertNotIn(("adapt", area, "reopen"), contract.LEAVES)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.db",
        "kaizen_components.denials",
        'kaizen_components.adapt.completion_authority', 'kaizen_components.adapt.plan_lifecycle', 'kaizen_components.plan_aggregate_records', 'kaizen_components.scope.plan_authoring',
        "kaizen_components.plan_cascade_records",
        'kaizen_components.adapt.task_lifecycle', 'kaizen_components.scope.task_revision', 'kaizen_components.plan_owned_task_records', 'kaizen_components.scope.task_creation', 'kaizen_components.scope.task_revision',
        "kaizen_components.adapt.plan_resume",
        'kaizen_components.adapt.program_lifecycle', 'kaizen_components.program_records', 'kaizen_components.scope.program_authoring',
        "kaizen_components.adapt.program_resume",
        'kaizen_components.adapt.service', 'kaizen_components.savmi.lifecycle_reads', 'kaizen_components.savmi.request',
        "kaizen_components.savmi.contract",
        "kaizen_components.savmi.help_text",
        "kaizen_components.savmi.parser",
        'kaizen_components.savmi.annotation_support', 'kaizen_components.savmi.request', 'kaizen_components.savmi.service_errors', 'kaizen_components.scope.service',
    ],
    "effect": "database",
}


if __name__ == "__main__":
    unittest.main()
