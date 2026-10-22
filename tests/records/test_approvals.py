"""Explicit decisions, stale revisions, preserved history, answer retries, and the owner_completes switch per record
type: false completes an implemented record outright, true requires the owner's recorded approval against the
current revision."""

from types import SimpleNamespace
import unittest

from records_fixture import RecordsFixture, owner_completes, plan_payload
from kaizen_components import db
from kaizen_components import goal_records
from kaizen_components import plan_aggregate_records as plans
from kaizen_components.scope import plan_qa_records as qa
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
import kaizen_components.adapt.goal_lifecycle as adapt_goal_lifecycle
import kaizen_components.scope.goal_authoring as scope_goal_authoring
from kaizen_components import plan_owned_task_records as tasks, program_records
import kaizen_components.adapt.task_lifecycle as adapt_task_lifecycle
import kaizen_components.scope.task_revision as scope_task_revision
import kaizen_components.scope.task_creation as scope_task_creation
import kaizen_components.adapt.program_lifecycle as adapt_program_lifecycle
import kaizen_components.scope.program_authoring as scope_program_authoring
from kaizen_components.denials import KaizenDenied


def approve(record_id, revision_id):
    """The owner's recorded approval on a completion question asked of the goal, program, plan or research record."""

    asked = qa.add_question(SimpleNamespace(id=record_id, body="Is this plan complete? Every task is.", body_file=None,
                                            expected_record_revision_id=revision_id))
    qa.answer_question(SimpleNamespace(id=asked["id"], body="Yes.", body_file=None,
                                       expected_record_revision_id=revision_id,
                                       expected_content_hash=asked["content_hash"], decision="approved",
                                       answered_by="owner"))


class ApprovalChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(
                           db,
                           adapt_completion_authority,
                           adapt_plan_lifecycle,
                           plans,
                           scope_plan_authoring,
                           qa,
                       )
        self.addCleanup(self.fixture.close)
        self.plan = scope_plan_authoring.create_plan(plan_payload())
        self.number = 0

    def ask(self):
        self.number += 1
        args = SimpleNamespace(id=self.plan["id"], body="Is this plan complete?",
                               body_file=None, expected_record_revision_id=self.plan["revision_id"])
        return qa.add_question(args)

    def answer(self, question, text, decision=None, answered_by="owner", **extra):
        args = SimpleNamespace(id=question["id"], body=text, body_file=None,
                               expected_record_revision_id=self.plan["revision_id"],
                               expected_content_hash=question["content_hash"], decision=decision,
                               answered_by=answered_by,
                               **extra)
        return qa.answer_question(args)

    def assert_blocked(self):
        with self.assertRaises(KaizenDenied) as denied:
            adapt_completion_authority._require_owner_completion_authority(self.fixture, self.plan["id"], self.plan["content_hash"])
        self.assertEqual(denied.exception.code, "DENIED_COMPLETION_NOT_OWNER_AUTHORIZED")

    def test_unbound_no_and_untyped_yes_grant_no_authority(self):
        for text in ("No", "Yes"):
            answered = self.answer(self.ask(), text)
            self.assertEqual(answered["record"]["owner_explicit"], 0)
            self.assertIsNone(answered["record"]["decision"])
            self.assert_blocked()

    def test_approval_is_explicit_and_later_rejection_blocks(self):
        self.answer(self.ask(), "Approved by owner", "approved")
        adapt_completion_authority._require_owner_completion_authority(self.fixture, self.plan["id"], self.plan["content_hash"])
        self.answer(self.ask(), "Rejected by owner", "rejected")
        self.assert_blocked()

    def test_stale_record_and_question_are_rejected(self):
        question = self.ask()
        for field in ("expected_record_revision_id", "expected_content_hash"):
            values = dict(id=question["id"], body="Yes", body_file=None,
                          expected_record_revision_id=self.plan["revision_id"],
                          expected_content_hash=question["content_hash"],
                          decision="approved", answered_by="owner")
            values[field] = "stale"
            before = list(self.fixture.db.iterdump())
            with self.assertRaises(KaizenDenied):
                qa.answer_question(SimpleNamespace(**values))
            self.assertEqual(list(self.fixture.db.iterdump()), before)

    def test_replacing_an_answer_carries_the_decision_and_revising_clears_it(self):
        question = self.ask()
        approved = self.answer(question, "Yes", "approved")
        rejected = self.answer(approved, "No", "rejected")
        self.assertEqual(rejected["record"]["decision"], "rejected")
        self.assertEqual(rejected["record"]["previous_hash"], approved["content_hash"])
        result = qa.revise_question(SimpleNamespace(
            id=question["id"], body="Is this plan complete? Please check again.", body_file=None,
            expected_record_revision_id=self.plan["revision_id"],
            expected_content_hash=rejected["content_hash"]))
        self.assertEqual(result["record"]["status"], "open")
        self.assertIsNone(result["record"]["decision"])
        self.assert_blocked()

    def test_a_null_decision_leaves_the_stored_hash_unchanged(self):
        record = self.ask()["record"]
        original = {key: value for key, value in record.items() if key != "decision"}
        self.assertEqual(qa._content_hash(original), qa._content_hash(record))
        self.assertNotEqual(qa._content_hash(record), qa._content_hash({**record, "decision": "approved"}))


class CompletionSwitchChecks(unittest.TestCase):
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
                           qa,
                           adapt_program_lifecycle,
                           program_records,
                           scope_program_authoring,
                           adapt_goal_lifecycle,
                           goal_records,
                           scope_goal_authoring,
                       )
        self.addCleanup(self.fixture.close)
        self.groups = 0

    def _implemented(self, plan_type):
        """A record of the type at implemented: a plan or research record by completing its one task, a program by
        completing the task of each of its two member plans, and a goal, with nothing under it, by its implement
        verb."""

        if plan_type == "goal":
            created = scope_goal_authoring.create_goal({"title": "Goal", "summary": "A goal.", "goal_text": "Intent."})
            self.assertEqual(self._move(created, "implement")["state"], "implemented")
            return created
        if plan_type == "program":
            self.groups += 1
            group = f"group-{self.groups}"
            for _ in range(2):
                self._complete_tasks(scope_plan_authoring.create_plan({**plan_payload(), "plan_group_id": group}))
            program = self.fixture.execute("SELECT id, current_revision_id FROM programs WHERE plan_group_id=?",
                                           (group,)).fetchone()
            created = {"id": program[0], "revision_id": program[1]}
        else:
            created = scope_plan_authoring.create_plan(plan_payload(), plan_type)
            self._complete_tasks(created)
        self.assertEqual(self._state(created), "implemented")
        return created

    def _complete_tasks(self, created):
        for task in plans.inspect_plan(created["id"])["record"]["tasks"]:
            adapt_task_lifecycle.transition_task(
                task["task_id"],
                {"expected_revision_id": task["task_revision_id"], "expected_plan_revision_id": created["revision_id"]},
                "complete",
            )

    def _move(self, created, action):
        payload = {"expected_revision_id": created["revision_id"]}
        if created["id"].startswith("g_"):
            return (scope_goal_authoring.revise_goal(created["id"], payload) if action == "revise" else adapt_goal_lifecycle.transition_goal(created["id"], payload, action=action))
        if created["id"].startswith("prg_"):
            return (scope_program_authoring.revise_program(created["id"], payload) if action == "revise" else adapt_program_lifecycle.transition_program(created["id"], payload, action))
        return (scope_plan_authoring.revise_plan(created["id"], payload) if action == "revise" else adapt_plan_lifecycle.transition_plan(created["id"], payload, action))

    def _state(self, created):
        if created["id"].startswith("g_"):
            return goal_records.inspect_goal(created["id"])["record"]["state"]
        if created["id"].startswith("prg_"):
            return program_records.inspect_program(created["id"])["record"]["state"]
        return plans.inspect_plan(created["id"])["record"]["state"]

    def _complete(self, created):
        return self._move(created, "complete")

    def test_the_switch_off_completes_an_implemented_record_outright(self):
        with owner_completes(plan=False, research=False, program=False, goal=False):
            for plan_type in ("plan", "research", "program", "goal"):
                with self.subTest(plan_type=plan_type):
                    created = self._implemented(plan_type)
                    completed = self._complete(created)
                    self.assertEqual((completed["state"], completed["revision_id"]),
                                     ("completed", created["revision_id"]))
                    self.assertEqual(self._state(created), "completed")

    def test_the_switch_on_requires_the_owners_recorded_approval(self):
        with owner_completes(plan=True, research=True, program=True, goal=True):
            for plan_type in ("plan", "research", "program", "goal"):
                with self.subTest(plan_type=plan_type):
                    created = self._implemented(plan_type)
                    with self.assertRaises(KaizenDenied) as denied:
                        self._complete(created)
                    self.assertEqual(denied.exception.code, "DENIED_COMPLETION_NOT_OWNER_AUTHORIZED")
                    self.assertIn("owner_completes", denied.exception.fields["required_action"])
                    self.assertEqual(self._state(created), "implemented")
                    approve(created["id"], created["revision_id"])
                    self.assertEqual(self._complete(created)["state"], "completed")

    def test_each_record_type_reads_its_own_switch(self):
        with owner_completes(plan=True, research=False, program=False, goal=False):
            self.assertEqual(self._complete(self._implemented("research"))["state"], "completed")
            self.assertEqual(self._complete(self._implemented("program"))["state"], "completed")
            self.assertEqual(self._complete(self._implemented("goal"))["state"], "completed")
            with self.assertRaises(KaizenDenied) as denied:
                self._complete(self._implemented("plan"))
            self.assertEqual(denied.exception.code, "DENIED_COMPLETION_NOT_OWNER_AUTHORIZED")

    def test_an_undeclared_switch_refuses_rather_than_reading_as_off(self):
        created = self._implemented("plan")
        with owner_completes(plan=None):
            with self.assertRaises(KaizenDenied) as denied:
                self._complete(created)
        self.assertEqual((denied.exception.code, denied.exception.fields["setting"]),
                         ("DENIED_SETTING_UNUSABLE", "adapt.owner_completes_plan"))
        self.assertIn("required_action", denied.exception.fields)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.db",
        "kaizen_components.denials",
        'kaizen_components.adapt.goal_lifecycle', 'kaizen_components.goal_records', 'kaizen_components.scope.goal_authoring',
        'kaizen_components.adapt.completion_authority', 'kaizen_components.adapt.plan_lifecycle', 'kaizen_components.plan_aggregate_records', 'kaizen_components.scope.plan_authoring',
        'kaizen_components.adapt.task_lifecycle', 'kaizen_components.scope.task_revision', 'kaizen_components.plan_owned_task_records', 'kaizen_components.scope.task_creation', 'kaizen_components.scope.task_revision',
        "kaizen_components.scope.plan_qa_records",
        'kaizen_components.adapt.program_lifecycle', 'kaizen_components.program_records', 'kaizen_components.scope.program_authoring',
    ],
    "effect": "database",
}



if __name__ == "__main__":
    unittest.main(verbosity=2)
