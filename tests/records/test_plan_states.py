"""Derived plan and program states: progressing, implemented, and abandoned follow the tasks and members, revisions
return records by the published rule, and every reader and writer serves the progressing state."""

import copy
import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import configuration_settings, db, plan_state
from kaizen_components.adapt import (
    blocker_records,
    plan_lifecycle,
    plan_resume,
    program_lifecycle,
    program_resume,
    situation_report,
    task_lifecycle,
)
from kaizen_components.program_state import derive_program_state
from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine import bootstrap_maintenance
from kaizen_components.manage import harness_status
from kaizen_components.savmi import parser
from kaizen_components.scope import (
    plan_authoring,
    program_authoring,
    task_creation,
    task_order_records,
    task_revision,
)


class PlanStateChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(plan_authoring, program_authoring, task_lifecycle, plan_lifecycle,
                                      program_lifecycle, task_creation, task_revision, task_order_records,
                                      plan_state, program_resume, blocker_records, situation_report, harness_status)
        self.addCleanup(self.fixture.close)
        self.enterContext(patch.object(db, "read_retry", lambda fn, **kwargs: fn(self.fixture)))
        self.enterContext(patch.object(configuration_settings, "boolean", lambda *args, **kwargs: False))

    def make(self, tasks=2, group=None, title="Scratch"):
        payload = copy.deepcopy(plan_payload())
        payload["title"] = title
        payload["tasks"] = [{"title": f"Task {n}", "summary": f"Task {n}."} for n in range(1, tasks + 1)]
        if group:
            payload["plan_group_id"] = group
        return plan_authoring.create_plan(payload)

    def program(self, group):
        plans = [self.make(group=group, title=name) for name in ("First", "Second")]
        program_id = self.fixture.execute("SELECT id FROM programs WHERE plan_group_id=?", (group,)).fetchone()[0]
        return plans, program_id

    def run_sql(self, sql, parameters=()):
        self.fixture.execute(sql, parameters)
        self.fixture.db.commit()

    def settle(self, plan_id, state, orders=None, plan_to=None):
        where = "" if orders is None else f" AND task_order IN ({','.join(str(order) for order in orders)})"
        self.fixture.execute(f"UPDATE tasks SET state=? WHERE plan_id=?{where}", (state, plan_id))
        if plan_to:
            self.fixture.execute("UPDATE plans SET state=? WHERE id=?", (plan_to, plan_id))
        self.fixture.db.commit()

    def state(self, table, record_id):
        return self.fixture.execute(f"SELECT state FROM {table} WHERE id=?", (record_id,)).fetchone()[0]

    def head(self, table, record_id):
        return self.fixture.execute(f"SELECT current_revision_id FROM {table} WHERE id=?",
                                    (record_id,)).fetchone()[0]

    def task(self, plan_id, order):
        return self.fixture.execute("SELECT id, current_revision_id FROM tasks WHERE plan_id=? AND task_order=?",
                                    (plan_id, order)).fetchone()

    def transition(self, plan_id, order, action, **extra):
        task_id, revision = self.task(plan_id, order)
        return task_lifecycle.transition_task(task_id, {"expected_revision_id": revision,
                                                        "expected_plan_revision_id": self.head("plans", plan_id),
                                                        **extra}, action)

    def revise_program(self, program_id, title):
        return program_authoring.revise_program(program_id, {"expected_revision_id": self.head("programs", program_id),
                                                             "title": title})

    def refused(self, code, call, *args, **kwargs):
        with self.assertRaises(KaizenDenied) as denied:
            call(*args, **kwargs)
        self.assertEqual(denied.exception.code, code)
        return denied.exception

    def test_task_changes_derive_progressing_implemented_and_abandoned(self):
        plan = self.make()
        self.assertEqual(self.transition(plan["id"], 1, "complete")["plan_state"], "progressing")
        self.assertEqual(self.transition(plan["id"], 2, "complete")["plan_state"], "implemented")
        dropped = self.make()
        self.transition(dropped["id"], 1, "abandon", reason="Dropped.")
        self.transition(dropped["id"], 2, "abandon", reason="Dropped.")
        row = self.fixture.execute("SELECT state, abandon_reason, abandoned_by FROM plans WHERE id=?",
                                   (dropped["id"],)).fetchone()
        self.assertEqual(row, ("abandoned", plan_state.EVERY_TASK_ABANDONED, None))

    def test_a_plan_moves_its_program_by_the_owner_rule(self):
        plans, program_id = self.program("states_group")
        self.transition(plans[0]["id"], 1, "complete")
        self.assertEqual(self.state("programs", program_id), "progressing")
        self.assertEqual(derive_program_state(["implemented", "completed", "abandoned"]), "implemented")
        self.assertEqual(derive_program_state(["abandoned", "abandoned"]), "abandoned")
        self.assertEqual(derive_program_state(["ready", "ready"]), "ready")
        self.assertEqual(derive_program_state(["implemented", "ready"]), "progressing")

    def test_revisions_return_records_by_the_settled_work_under_them(self):
        plan = self.make()
        revised = plan_authoring.revise_plan(plan["id"], {"expected_revision_id": plan["revision_id"], "title": "R"})
        self.assertEqual(self.state("plans", plan["id"]), "ready")
        self.settle(plan["id"], "completed", plan_to="implemented")
        plan_authoring.revise_plan(plan["id"], {"expected_revision_id": revised["revision_id"], "title": "R2"})
        self.assertEqual(self.state("plans", plan["id"]), "progressing")
        plans, program_id = self.program("revise_group")
        self.assertEqual(self.revise_program(program_id, "Ready")["state"], "ready")
        self.settle(plans[0]["id"], "completed", plan_to="implemented")
        self.assertEqual(self.revise_program(program_id, "Moving")["state"], "progressing")

    def test_work_added_or_returned_under_a_settled_plan_answers_progressing(self):
        for settled in ("implemented", "completed", "abandoned"):
            with self.subTest(settled=settled):
                plan = self.make()
                self.settle(plan["id"], "abandoned" if settled == "abandoned" else "completed", plan_to=settled)
                added = task_creation.create_task({"plan_id": plan["id"], "title": "Added", "summary": "Added.",
                                                   "expected_plan_revision_id": self.head("plans", plan["id"])})
                self.assertEqual(added["plan_state"], "progressing")
                other = self.make()
                self.settle(other["id"], "abandoned" if settled == "abandoned" else "completed", plan_to=settled)
                task_id, revision = self.task(other["id"], 1)
                revised = task_revision.revise_task(task_id, {
                    "expected_revision_id": revision, "expected_plan_revision_id": self.head("plans", other["id"]),
                    "title": "Returned"})
                self.assertEqual(revised["plan_state"], "progressing")

    def test_reconcile_derives_once_and_leaves_settled_records(self):
        moved, commanded, empty = self.make(), self.make(), self.make()
        self.settle(moved["id"], "completed")
        self.settle(commanded["id"], "completed", orders=[1])
        self.run_sql("UPDATE plans SET state='abandoned', abandon_reason='by command' WHERE id=?", (commanded["id"],))
        self.run_sql("UPDATE plans SET current_revision_id='pr_none' WHERE id=?", (empty["id"],))
        self.assertEqual(plan_state.reconcile_states(),
                         {"plans_changed": {moved["id"]: "implemented"}, "programs_changed": {}})
        self.assertEqual(plan_state.reconcile_states(), {"plans_changed": {}, "programs_changed": {}})

    def test_revising_an_abandoned_plan_returns_its_cascade(self):
        for completed, expected in ((True, "progressing"), (False, "ready")):
            with self.subTest(completed=completed):
                plan = self.make()
                if completed:
                    self.transition(plan["id"], 1, "complete")
                plan_lifecycle.transition_plan(plan["id"], {"expected_revision_id": self.head("plans", plan["id"]),
                                                            "reason": "Dropped."}, "abandon")
                plan_authoring.revise_plan(plan["id"], {"expected_revision_id": self.head("plans", plan["id"]),
                                                        "title": "Back"})
                self.assertEqual(self.state("plans", plan["id"]), expected)
                self.assertEqual(self.fixture.execute("SELECT state FROM tasks WHERE plan_id=? AND task_order=2",
                                                      (plan["id"],)).fetchone()[0], "ready")

    def test_the_only_task_is_never_deleted(self):
        plan = self.make(tasks=1)
        task_id, _revision = self.task(plan["id"], 1)
        self.refused("DENIED_TASK_LAST", task_order_records.delete_task, task_id,
                     {"expected_plan_revision_id": plan["revision_id"]})

    def test_retired_verbs_are_unknown_and_progressing_is_a_status(self):
        for argv in (["adapt", "plan", "implement"], ["adapt", "program", "implement"],
                     ["adapt", "research", "implement"], ["adapt", "task", "revise"]):
            with self.subTest(argv=argv):
                self.refused("DENIED_UNKNOWN_VERB", parser.parse, argv)
        for area in ("plan", "program"):
            invocation = parser.parse(["adapt", area, "search", "--status", "progressing"])
            self.assertEqual(invocation.options["--status"], "progressing")

    def test_complete_follows_implemented_only(self):
        plan = self.make()
        self.settle(plan["id"], "completed", orders=[1], plan_to="progressing")
        self.refused("DENIED_RECORD_NOT_IMPLEMENTED", plan_lifecycle.transition_plan, plan["id"],
                     {"expected_revision_id": plan["revision_id"]}, "complete")
        self.settle(plan["id"], "completed", plan_to="implemented")
        done = plan_lifecycle.transition_plan(plan["id"], {"expected_revision_id": plan["revision_id"]}, "complete")
        self.assertEqual(done["state"], "completed")

    def test_readers_serve_a_progressing_record(self):
        plan = self.make()
        self.settle(plan["id"], "completed", orders=[1], plan_to="progressing")
        resumed = plan_resume.resume_standalone_plan(plan["id"])
        self.assertEqual((resumed["resume_state"], resumed["current"]["task_number"]), ("task", 2))
        self.settle(plan["id"], "completed", orders=[2])
        self.assertEqual(plan_resume.resume_standalone_plan(plan["id"])["resume_state"], "awaiting-task")
        _plans, program_id = self.program("resume_group")
        # Plans made in the same second take their member order from their ids, so the first member is read back.
        first = self.fixture.execute(
            "SELECT m.plan_id FROM program_member m JOIN programs p ON m.program_revision_id=p.current_revision_id "
            "WHERE p.id=? ORDER BY m.execution_order LIMIT 1", (program_id,)).fetchone()[0]
        self.settle(first, "completed", orders=[1], plan_to="progressing")
        self.run_sql("UPDATE programs SET state='progressing' WHERE id=?", (program_id,))
        current = program_resume.resume_program(program_id)["current"]
        self.assertEqual((current["member"]["id"], current["task_number"]), (first, 2))
        note = program_resume.append_program_checkpoint(program_id, {"expected_checkpoint_id": None,
                                                                     "resume_context": "Scratch note."})
        self.assertEqual(note["status"], "OK")
        revision = self.task(first, 2)[1]
        blocker = blocker_records._open_blocker({"task_revision_id": revision, "category": "decision",
                                                 "title": "Scratch", "summary": "A scratch blocker."})
        self.assertEqual(blocker["status"], "OK")

    def test_the_situation_report_offers_no_implement_move(self):
        plan = self.make()
        for state, task_state, expected in (("implemented", "completed", "complete"),
                                             ("progressing", "ready", None), ("ready", "ready", None)):
            with self.subTest(state=state):
                self.settle(plan["id"], task_state, plan_to=state)
                self.assertEqual(situation_report.situation_report(plan["id"]).get("move"), expected)

    def test_plan_commands_write_the_program_state(self):
        plans, program_id = self.program("command_group")
        self.settle(plans[1]["id"], "completed", plan_to="implemented")
        self.settle(plans[0]["id"], "completed", orders=[1], plan_to="progressing")
        self.run_sql("UPDATE programs SET state='progressing' WHERE id=?", (program_id,))
        plan_lifecycle.transition_plan(plans[0]["id"], {"expected_revision_id": plans[0]["revision_id"],
                                                        "reason": "Dropped."}, "abandon")
        self.assertEqual(self.state("programs", program_id), "implemented")
        plan_lifecycle.transition_plan(plans[1]["id"], {"expected_revision_id": plans[1]["revision_id"]}, "complete")
        self.assertEqual(self.state("programs", program_id), "implemented")

    def test_program_abandon_and_revision_cover_progressing_members(self):
        plans, program_id = self.program("abandon_group")
        self.settle(plans[0]["id"], "completed", orders=[1], plan_to="progressing")
        self.run_sql("UPDATE programs SET state='progressing' WHERE id=?", (program_id,))
        guard = {"expected_revision_id": self.head("programs", program_id), "reason": "Dropped."}
        answer = program_lifecycle.transition_program(program_id, guard, "abandon")
        self.assertEqual(sorted(answer["abandoned_member_ids"]), sorted(plan["id"] for plan in plans))
        self.assertEqual(self.fixture.execute("SELECT state FROM tasks WHERE plan_id=? AND task_order=1",
                                              (plans[0]["id"],)).fetchone()[0], "completed")
        self.assertEqual(self.revise_program(program_id, "Back")["state"], "progressing")
        self.assertEqual([self.state("plans", plan["id"]) for plan in plans], ["progressing", "ready"])

    def test_harness_status_counts_and_expands_the_new_sections(self):
        self.enterContext(patch.object(bootstrap_maintenance, "readiness", lambda: {"doctrine_drift": []}))
        plan = self.make()
        self.settle(plan["id"], "completed", orders=[1], plan_to="progressing")
        self.run_sql("INSERT INTO work_allocation (id,work_path,words,created_at,machine_id_hash,creator_kind) "
                     "VALUES ('wa_loose','work/202610060000_loose_scratch_folder','loose scratch folder',"
                     "'2026-10-06T00:00:00Z',?, 'model')", ("a" * 64,))
        counts = harness_status.harness_status()
        self.assertEqual((counts["plans_progressing"], counts["programs_progressing"],
                          counts["work_allocations_unbound"]), (1, 0, 1))
        expanded = harness_status.harness_status(("plans_progressing", "allocations"))
        self.assertEqual(expanded["plans_progressing"], {plan["id"]: "Scratch"})
        self.assertEqual(expanded["work_allocations_unbound"],
                         {"wa_loose": "work/202610060000_loose_scratch_folder"})


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.plan_state",
        "kaizen_components.program_state",
        "kaizen_components.adapt.task_lifecycle",
        "kaizen_components.adapt.plan_lifecycle",
        "kaizen_components.adapt.program_lifecycle",
        "kaizen_components.manage.harness_status",
    ],
    "effect": "database",
}
