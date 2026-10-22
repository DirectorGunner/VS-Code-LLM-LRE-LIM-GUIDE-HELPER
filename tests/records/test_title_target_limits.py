"""Record titles and a task's target and destination meet their own configuration.toml limits.

Every check runs in memory through RecordsFixture, and the connection path points into a temporary folder, so no call
can open the control database. A value one character past its
limit is refused with DENIED_FIELD_CHARACTER_LIMIT and leaves the database as it was, a value at the limit is stored
whole, a lowered or raised key moves the limit, a revision meets the same limit, a path too long for the file system is
refused before it is resolved, and a missing or unusable key refuses without falling back."""

from contextlib import contextmanager
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import artifact_records, blocker_support, configuration_settings, db, glld_promotion
from kaizen_components import goal_records, planning_support, program_records, task_records
from kaizen_components import plan_aggregate_records as plans, plan_owned_task_records as tasks
from kaizen_components.adapt import blocker_records
from kaizen_components.database_lifecycle import schema_connections
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.learning_records as adapt_learning_records
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.adapt.program_lifecycle as adapt_program_lifecycle
import kaizen_components.adapt.task_lifecycle as adapt_task_lifecycle
from kaizen_components.denials import KaizenDenied
from kaizen_components.improve import lab, lab_cases
import kaizen_components.manage.gotcha_records as manage_gotcha_records
import kaizen_components.scope.goal_authoring as scope_goal_authoring
import kaizen_components.scope.plan_authoring as scope_plan_authoring
import kaizen_components.scope.program_authoring as scope_program_authoring
import kaizen_components.scope.task_creation as scope_task_creation
import kaizen_components.scope.task_revision as scope_task_revision
import kaizen_components.verify.learned_records as verify_learned_records


@contextmanager
def configured(**limits):
    values = dict(configuration_settings.snapshot())
    values.update({"record_text." + key + "_character_limit": value for key, value in limits.items()})
    with patch.object(configuration_settings, "snapshot", return_value=values):
        yield


def character_limit(key):
    return configuration_settings.integer("record_text." + key + "_character_limit")


class TitleAndTargetLimitChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(
            db, planning_support, adapt_completion_authority, adapt_plan_lifecycle, plans, scope_plan_authoring,
            adapt_task_lifecycle, tasks, scope_task_creation, scope_task_revision, adapt_program_lifecycle,
            program_records, scope_program_authoring, goal_records, scope_goal_authoring, adapt_learning_records,
            task_records, glld_promotion, verify_learned_records, manage_gotcha_records, artifact_records,
            lab_cases, lab, blocker_records, blocker_support,
        )
        self.addCleanup(self.fixture.close)
        # A call that escaped the fixture would open this file in a folder of its own, never the control database.
        stray = Path(self.enterContext(tempfile.TemporaryDirectory(
            dir=os.environ.get("KAIZEN_TEST_FIXTURE_ROOT"), prefix="title-limits-")))
        self.enterContext(patch.object(schema_connections, "DB_PATH", stray / "absent.db"))
        self.enterContext(patch.object(task_records, "capture_git_state", return_value=("abc", 0)))
        self.groups = 0

    def denied(self, limit, operation, *args, **kwargs):
        before = list(self.fixture.db.iterdump())
        with self.assertRaises(KaizenDenied) as caught:
            operation(*args, **kwargs)
        self.assertEqual(caught.exception.code, "DENIED_FIELD_CHARACTER_LIMIT")
        self.assertEqual(caught.exception.fields["limit"], limit)
        self.assertGreater(caught.exception.fields["characters"], limit)
        self.assertIn("required_action", caught.exception.fields)
        self.assertEqual(list(self.fixture.db.iterdump()), before)
        return caught.exception.fields

    def plan(self, **fields):
        return scope_plan_authoring.create_plan({**plan_payload(), **fields})

    def program(self, title):
        self.groups += 1
        return scope_program_authoring.create_program({"plan_group_id": f"titles-{self.groups}", "title": title,
                                                       "summary": "Check program titles."})

    def goal(self, title):
        return scope_goal_authoring.create_goal({"title": title, "summary": "Goal.", "goal_text": "Reach it."})

    def learned(self):
        """The arguments that promote a fresh LEARNING, citing its evidence by path, given a title."""

        learning = adapt_learning_records.create_learning(
            SimpleNamespace(title="Learning", summary="Problem.", body="Observed."))
        return lambda title: verify_learned_records.promote_learning_to_learned(SimpleNamespace(
            learning_id=learning["id"], root_cause="Cause.", rejected_alternative="Alternative.",
            evidence_paths=["kaizen.py"], title=title, summary="Lesson.", body="Lesson."))

    def gotcha(self):
        learned_id = self.learned()("Lesson")["id"]
        return lambda title: manage_gotcha_records.promote_learned_to_gotcha(SimpleNamespace(
            learned_id=learned_id, title=title, summary="Avoid it.", body="Pitfall."))

    def blocker(self):
        record = plans.inspect_plan(self.plan()["id"])["record"]
        revision = record["tasks"][0]["task_revision_id"]
        return lambda title: blocker_records.open_blocker({"task_revision_id": revision,
                                                           "category": "terminal_failure", "title": title,
                                                           "summary": "Blocked."})

    def cases(self):
        """Each record, its title's key, and a preparation that writes whatever the record needs first and answers
        the call writing one record with a given title."""

        return (
            ("task", "task_title", lambda: lambda title: self.plan(tasks=[{"title": title, "summary": "Task."}])),
            ("plan", "plan_title", lambda: lambda title: self.plan(title=title)),
            ("research", "plan_title", lambda: lambda title: scope_plan_authoring.create_plan(
                {**plan_payload(), "title": title}, "research")),
            ("program", "program_title", lambda: self.program),
            ("goal", "goal_title", lambda: self.goal),
            ("blocker", "blocker_title", self.blocker),
            ("lab case", "lab_case_title", lambda: lambda title: lab_cases.create_lab_case(
                {"title": title, "summary": "Case."})),
            ("improvement proposal", "improvement_proposal_title", lambda: lambda title: lab.add_proposal(
                {"contract": "Contract", "title": title, "summary": "Proposal."})),
            ("learned", "learned_title", self.learned),
            ("gotcha", "gotcha_title", self.gotcha),
        )

    def test_each_record_title_meets_its_own_key(self):
        for name, key, prepare in self.cases():
            with self.subTest(record=name):
                limit = character_limit(key)
                fields = self.denied(limit, prepare(), "t" * (limit + 1))
                self.assertTrue(fields["field"].endswith("title"), fields["field"])
                with configured(**{key: 3}):
                    self.denied(3, prepare(), "four")
                self.assertEqual(prepare()("t" * limit)["status"], "OK")
                with configured(**{key: limit + 1}):
                    self.assertEqual(prepare()("t" * (limit + 1))["status"], "OK")

    def test_a_title_at_its_limit_is_stored_whole(self):
        limit = character_limit("task_title")
        created = self.plan(title="p" * character_limit("plan_title"), tasks=[{"title": "t" * limit, "summary": "Task."}])
        self.assertEqual(tasks.list_tasks(created["id"], limit=1)["records"][0]["title"], "t" * limit)
        self.assertEqual(plans.inspect_plan(created["id"])["record"]["title"], "p" * character_limit("plan_title"))

    def test_revisions_meet_the_same_title_limits(self):
        limit = character_limit("task_title")
        plan = self.plan()
        record = plans.inspect_plan(plan["id"])["record"]
        task = record["tasks"][0]
        payload = {"expected_revision_id": task["task_revision_id"],
                   "expected_plan_revision_id": record["current_revision_id"]}
        self.denied(limit, scope_task_revision.revise_task, task["task_id"], {**payload, "title": "t" * (limit + 1)})
        self.assertEqual(scope_task_revision.revise_task(task["task_id"], {**payload, "title": "t" * limit})["status"],
                         "OK")
        plan_limit = character_limit("plan_title")
        record = plans.inspect_plan(plan["id"])["record"]
        self.denied(plan_limit, scope_plan_authoring.revise_plan, plan["id"],
                    {"expected_revision_id": record["current_revision_id"], "title": "p" * (plan_limit + 1)})
        program, program_limit = self.program("Program"), character_limit("program_title")
        self.denied(program_limit, scope_program_authoring.revise_program, program["id"],
                    {"expected_revision_id": program["revision_id"], "title": "r" * (program_limit + 1)})
        goal, goal_limit = self.goal("Goal"), character_limit("goal_title")
        self.denied(goal_limit, scope_goal_authoring.revise_goal, goal["id"],
                    {"expected_revision_id": goal["revision_id"], "title": "g" * (goal_limit + 1)})

    def test_a_task_target_and_destination_meet_their_own_keys(self):
        target, destination = character_limit("task_target"), character_limit("task_destination")

        def query(text):
            return self.plan(tasks=[{"title": "Ask", "summary": "Ask.", "action": "query", "target": text}])

        self.assertEqual(self.denied(target, query, "q" * (target + 1))["field"], "tasks[0].target")
        created = query("q" * target)
        self.assertEqual(tasks.list_tasks(created["id"], limit=1)["records"][0]["target"], "q" * target)
        move = [{"title": "Move", "summary": "Move.", "action": "move", "target": "kaizen.py",
                 "destination": "work/" + "d" * destination}]
        self.assertEqual(self.denied(destination, self.plan, tasks=move)["field"], "tasks[0].destination")
        with configured(task_target=3):
            self.denied(3, query, "four")
        with configured(task_target=target + 1):
            self.assertEqual(query("q" * (target + 1))["status"], "OK")

    def test_a_path_too_long_for_the_file_system_is_refused_before_it_is_resolved(self):
        limit = character_limit("task_target")
        edit = [{"title": "Edit", "summary": "Edit.", "action": "edit", "target": "work/" + "d" * 40000}]
        fields = self.denied(limit, self.plan, tasks=edit)
        self.assertEqual((fields["field"], fields["characters"]), ("tasks[0].target", 40005))

    def test_a_missing_or_unusable_key_refuses_without_falling_back(self):
        setting = "record_text.task_title_character_limit"
        for invalid in (None, 0, "256"):
            with self.subTest(invalid=invalid):
                values = dict(configuration_settings.snapshot())
                if invalid is None:
                    del values[setting]
                else:
                    values[setting] = invalid
                with patch.object(configuration_settings, "snapshot", return_value=values):
                    with self.assertRaises(KaizenDenied) as caught:
                        self.plan()
                self.assertEqual((caught.exception.code, caught.exception.fields["setting"]),
                                 ("DENIED_SETTING_UNUSABLE", setting))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.plan_task_support", "kaizen_components.scope.plan_authoring",
        "kaizen_components.scope.task_revision", "kaizen_components.program_support",
        "kaizen_components.scope.program_authoring", "kaizen_components.goal_records",
        "kaizen_components.scope.goal_authoring", "kaizen_components.adapt.blocker_records",
        "kaizen_components.improve.lab_cases", "kaizen_components.improve.lab", "kaizen_components.glld_promotion",
        "kaizen_components.verify.learned_records", "kaizen_components.manage.gotcha_records",
        "kaizen_components.hashing", "kaizen_components.configuration_settings",
    ],
    "effect": "database",
}


if __name__ == "__main__":
    unittest.main()
