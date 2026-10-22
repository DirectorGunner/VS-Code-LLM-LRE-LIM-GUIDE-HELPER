"""Configured field limits govern writes, schemas and revisions without a second text cap."""

from contextlib import contextmanager
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from records_fixture import ROOT, RecordsFixture, plan_payload
from kaizen_components import artifact_records
from kaizen_components import blocker_evaluations
from kaizen_components.adapt import blocker_records
from kaizen_components import blocker_support
import kaizen_components.improve.blocker_evaluations as improve_blocker_evaluations
from kaizen_components import configuration_settings
from kaizen_components import db
from kaizen_components.adapt import delegation_payload
from kaizen_components import glld_promotion
from kaizen_components import hashing
from kaizen_components.improve import lab_cases
import kaizen_components.manage.gotcha_records as manage_gotcha_records_2
import kaizen_components.verify.learned_records as verify_learned_records
from kaizen_components import plan_aggregate_records as plans, plan_owned_task_records as tasks
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
import kaizen_components.adapt.task_lifecycle as adapt_task_lifecycle
import kaizen_components.scope.task_revision as scope_task_revision
import kaizen_components.scope.task_creation as scope_task_creation
from kaizen_components.scope import plan_qa_records as qa
from kaizen_components import planning_support
from kaizen_components import program_records
from kaizen_components import task_records
import kaizen_components.adapt.program_lifecycle as adapt_program_lifecycle
import kaizen_components.scope.program_authoring as scope_program_authoring
import kaizen_components.adapt.learning_records as adapt_learning_records
import kaizen_components.manage.gotcha_records as manage_gotcha_records
from kaizen_components import verification_receipts
import kaizen_components.verify.delegation_records as verify_delegation_records
import kaizen_components.verify.source_records as verify_source_records
from kaizen_components.savmi import entrypoint as source_records
import kaizen_components.scope.source_records as scope_source_records
from kaizen_components.denials import KaizenDenied
from kaizen_components.schemas import validate_record


def words(count):
    return " ".join(["word"] * count)


def characters(count):
    """Exactly count characters of short words, so a value past its limit can split at word boundaries."""
    text = ("abcd " * (count // 5 + 1))[:count]
    return text[:-1] + "x" if text.endswith(" ") else text


@contextmanager
def configured(**limits):
    values = dict(configuration_settings.snapshot())
    values.update({"record_text." + key + "_character_limit": value for key, value in limits.items()})
    with patch.object(configuration_settings, "snapshot", return_value=values):
        yield


def character_limit(key):
    return configuration_settings.integer("record_text." + key + "_character_limit")


class RecordTextLimitChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(
                           db,
                           planning_support,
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
                           qa,
                           adapt_learning_records,
                           manage_gotcha_records,
                           task_records,
                           glld_promotion,
                           manage_gotcha_records_2,
                           verify_learned_records,
                           artifact_records,
                           lab_cases,
                           blocker_records,
                           blocker_support,
                           blocker_evaluations,
                           improve_blocker_evaluations,
                           verification_receipts,
                           verify_delegation_records,
                           verify_source_records,
                       )
        self.addCleanup(self.fixture.close)
        self.git = patch.object(task_records, "capture_git_state", return_value=("abc", 0))
        self.git.start()
        self.addCleanup(self.git.stop)

    def denied(self, limit, operation, *args, code="DENIED_FIELD_CHARACTER_LIMIT", **kwargs):
        before = list(self.fixture.db.iterdump())
        with self.assertRaises(KaizenDenied) as caught:
            operation(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)
        self.assertEqual(caught.exception.fields["limit"], limit)
        self.assertGreater(caught.exception.fields["characters"], limit)
        self.assertIn("required_action", caught.exception.fields)
        self.assertEqual(list(self.fixture.db.iterdump()), before)
        return caught.exception.fields

    def learning(self, **text):
        return adapt_learning_records.create_learning(
            SimpleNamespace(**{"title": "Learning", "summary": "Problem.", "body": "Original.", **text}))

    def program(self, body):
        return scope_program_authoring.create_program({"plan_group_id": "limits", "title": "Program",
                                               "summary": "Check program limits.", "body": body})

    def task(self):
        plan = scope_plan_authoring.create_plan(plan_payload())
        return plans.inspect_plan(plan["id"])["record"]["tasks"][0]

    def artifact(self, body=""):
        """Record kaizen.py through the one artifacts writer with the body given, answering as the other writers do."""
        cited = artifact_records.cited_file("kaizen.py", field="evidence_paths")
        record_id = self.fixture.write(
            lambda conn, _attempt: artifact_records.record_file(conn, cited, kind="workflow", body=body))
        return {"status": "OK", "id": record_id, "sha256": cited.sha256}

    def test_program_create_and_revise_enforce_the_limit_without_losing_history(self):
        limit = character_limit("program_body")
        self.denied(limit, self.program, characters(limit + 1))
        created = self.program(characters(limit))
        original = program_records.inspect_program(created["id"])["record"]
        self.assertEqual(original["body"], characters(limit))
        payload = {"expected_revision_id": created["revision_id"], "body": characters(limit + 1)}
        self.denied(limit, scope_program_authoring.revise_program, created["id"], payload)
        self.assertEqual(program_records.inspect_program(created["id"])["record"], original)
        revised_body = "r" * limit
        revised = scope_program_authoring.revise_program(created["id"], {**payload, "body": revised_body})
        self.assertEqual(revised["revision_number"], 2)
        self.assertEqual(program_records.inspect_program(created["id"])["record"]["body"], revised_body)
        self.assertEqual(self.fixture.execute("SELECT body FROM program_revision WHERE id=?",
                                              (created["revision_id"],)).fetchone()[0], characters(limit))

    def test_program_setting_can_be_lowered_and_raised_independently(self):
        limit, task_limit = character_limit("program_body"), character_limit("task_body")
        with configured(program_body=3):
            self.denied(3, self.program, characters(4))
        with configured(program_body=limit + 1, field=1):
            self.program(characters(limit + 1))
            self.denied(task_limit, scope_plan_authoring.create_plan, {**plan_payload(), "tasks": [
                {"title": "Task", "summary": "Check task.", "body": characters(task_limit + 1)}]})

    def test_a_body_past_130_percent_is_offered_a_split_at_word_boundaries(self):
        body = "aaaa bbbb cccc dddd"
        with configured(task_body=10, learning_body=10, delegation_title=10):
            fields = self.denied(10, scope_plan_authoring.create_plan, {**plan_payload(), "tasks": [
                {"title": "Task", "summary": "Task.", "body": body}]}, code="DENIED_FIELD_SPLIT_REQUIRED")
            self.assertEqual((fields["field"], fields["characters"], fields["words"]), ("tasks[0].body", 19, 4))
            self.assertIn("2", fields["required_action"])
            self.denied(10, self.learning, body=body, code="DENIED_FIELD_SPLIT_REQUIRED")
            self.denied(10, scope_plan_authoring.create_plan, {**plan_payload(), "tasks": [
                {"title": "Task", "summary": "Task.", "body": "a" * 19}]})
            self.denied(10, delegation_payload.packet_input,
                        {"title": body, "summary": "Summary.", "body": "Body."}, preparing=False)

    def test_record_writers_honor_individual_body_settings_above_and_below_default(self):
        task = self.task()
        source = dict(source_id="limit-source", authority_tier="implementation", url_or_repository="kaizen.py",
                      summary="Source.", version_or_commit=None, retrieved_at=None,
                      content_hash=None, license=None, supersedes=None)
        writers = {
            "artifact": lambda body: self.artifact(body),
            "lab_case": lambda body: lab_cases.create_lab_case({"title": "Case", "summary": "Case.", "body": body}),
            "source_lock": lambda body: scope_source_records.source_add(SimpleNamespace(**source, body=body)),
            "verification": lambda body: verification_receipts.record_receipt(
                {"summary": "Observation.", "body": body}, ["Observed fixture."], source_command="fixture"),
            "blocker": lambda body: blocker_records.open_blocker({"task_revision_id": task["task_revision_id"],
                "category": "terminal_failure", "title": "Blocked", "summary": "Blocked.", "body": body}),
            "task": lambda body: scope_plan_authoring.create_plan({**plan_payload(), "tasks": [
                {"title": "Task", "summary": "Task.", "body": body}]}),
        }
        for kind, write in writers.items():
            with self.subTest(kind=kind):
                limit = character_limit(kind + "_body")
                self.denied(limit, write, characters(limit + 1))
                with configured(**{kind + "_body": 3}):
                    self.denied(3, write, characters(4))
                with configured(**{kind + "_body": limit + 1, "field": 1}):
                    self.assertEqual(write(characters(limit + 1))["status"], "OK")
                    self.denied(limit + 1, write, characters(limit + 2))

    def test_learning_text_follows_its_character_keys_on_create_and_revise(self):
        body_limit, title_limit = character_limit("learning_body"), character_limit("learning_title")
        self.denied(body_limit, self.learning, body="b" * (body_limit + 1))
        self.denied(title_limit, self.learning, title="t" * (title_limit + 1))
        with configured(learning_body=3):
            self.denied(3, self.learning, body="four")
        with configured(learning_title=title_limit + 1):
            self.assertEqual(self.learning(title="t" * (title_limit + 1))["status"], "OK")
        created = self.learning(title=words(41), body=words(1001))
        self.assertEqual(created["status"], "OK")
        args = SimpleNamespace(id=created["id"], body="b" * (body_limit + 1))
        self.denied(body_limit, adapt_learning_records.revise_learning, args)
        with configured(learning_body=body_limit + 1):
            revised = adapt_learning_records.revise_learning(args)
        self.assertEqual(revised["revision_number"], 2)
        self.assertEqual(self.fixture.execute("SELECT body FROM learning WHERE id=?",
                                              (created["id"],)).fetchone()[0], "b" * (body_limit + 1))

    def test_learned_and_gotcha_promotion_fields_are_independent(self):
        for field in ("body", "root_cause", "rejected_alternative"):
            with self.subTest(field=field):
                learning = adapt_learning_records.create_learning(
                               SimpleNamespace(
                    title="Learning", summary="Problem.", body="Observed."),
                           )
                args = dict(learning_id=learning["id"], root_cause="Cause.", rejected_alternative="Alternative.",
                            evidence_paths=["kaizen.py"], body="Lesson.", summary="Lesson.")
                limit, gotcha_limit = character_limit("learned_" + field), character_limit("gotcha_body")
                args[field] = characters(limit + 1)
                promote = verify_learned_records.promote_learning_to_learned
                self.denied(limit, promote, SimpleNamespace(**args))
                with configured(**{"learned_" + field: limit + 1, "field": 1}):
                    learned = promote(SimpleNamespace(**args))
                self.assertEqual(self.fixture.execute(f"SELECT {field} FROM learned WHERE id=?",
                                                      (learned["id"],)).fetchone()[0], characters(limit + 1))
                gotcha = SimpleNamespace(learned_id=learned["id"], title="Pitfall", summary="Avoid it.",
                                         body=characters(gotcha_limit + 1))
                self.denied(gotcha_limit, manage_gotcha_records_2.promote_learned_to_gotcha, gotcha)
                with configured(gotcha_body=gotcha_limit + 1):
                    created = manage_gotcha_records_2.promote_learned_to_gotcha(gotcha)
                    revised = manage_gotcha_records.revise_gotcha(
                                  SimpleNamespace(
                        id=created["id"], body="r" * (gotcha_limit + 1)),
                              )
                self.assertEqual(revised["revision_number"], 2)

    def test_question_and_answer_limits_are_independent_on_create_and_revise(self):
        question_limit, answer_limit = character_limit("question_text"), character_limit("answer_text")
        plan = scope_plan_authoring.create_plan(plan_payload())
        ask = SimpleNamespace(id=plan["id"], body=characters(question_limit + 1),
                              expected_record_revision_id=plan["revision_id"])
        self.denied(question_limit, qa.add_question, ask)
        with configured(question_text=question_limit + 1):
            question = qa.add_question(ask)
        args = dict(id=question["id"], body=characters(answer_limit + 1), expected_content_hash=question["content_hash"],
                    expected_record_revision_id=plan["revision_id"], answered_by="model")
        with configured(question_text=question_limit * 2):
            self.denied(answer_limit, qa.answer_question, SimpleNamespace(**args))
        with configured(answer_text=answer_limit + 1):
            answer = qa.answer_question(SimpleNamespace(**args))
            args["expected_content_hash"] = answer["content_hash"]
            args["body"] = "r" * (answer_limit + 1)
            answer = qa.replace_answer(SimpleNamespace(**args))
        args["expected_content_hash"] = answer["content_hash"]
        args["body"] = "r" * (question_limit + 1)
        self.denied(question_limit, qa.revise_question, SimpleNamespace(**args))
        with configured(question_text=question_limit + 1):
            revised = qa.revise_question(SimpleNamespace(**args))
        self.assertEqual(revised["record"]["question"], args["body"])
        self.assertIsNone(revised["record"]["answered_by"])

    def test_each_blocker_investigation_field_has_its_own_limit(self):
        task = self.task()
        blocker = blocker_records.open_blocker({"task_revision_id": task["task_revision_id"],
            "category": "terminal_failure", "title": "Blocked", "summary": "Blocked."})
        digest = hashing.file_sha256(ROOT / "kaizen.py")
        fields = ("question", "method", "observations", "findings", "limitations")
        payload = {"blocker_id": blocker["id"], "expected_event_id": blocker["event_id"],
                   "task_revision_id": task["task_revision_id"], **dict.fromkeys(fields, "Observation."),
                   "subjects": [{"path": "kaizen.py", "sha256": digest}],
                   "evidence": [{"path": "kaizen.py", "sha256": digest}]}
        for field in fields:
            with self.subTest(field=field):
                write = improve_blocker_evaluations.record_blocker_evaluation
                limit = character_limit("blocker_evaluation_" + field)
                self.denied(limit, write, {**payload, field: characters(limit + 1)})
                with configured(**{"blocker_evaluation_" + field: 3}):
                    self.denied(3, write, {**payload, field: characters(4)})
                with configured(**{"blocker_evaluation_" + field: limit + 1, "field": 1}):
                    record = write({**payload, field: characters(limit + 1)})
                saved = improve_blocker_evaluations.return_blocker_evaluation(record["id"])["record"]
                self.assertEqual(saved[field], characters(limit + 1))

    def test_learning_schema_caps_follow_their_character_keys(self):
        record = {"title": "Learning", "summary": "Summary.", "body": "Body."}
        for field in ("title", "body"):
            with self.subTest(field=field):
                limit = character_limit("learning_" + field)
                validate_record("learning", {**record, field: "x" * limit})
                self.denied(limit, validate_record, "learning", {**record, field: "x" * (limit + 1)})
                with configured(**{"learning_" + field: limit + 1}):
                    validate_record("learning", {**record, field: "x" * (limit + 1)})
                    self.denied(limit + 1, validate_record, "learning", {**record, field: "x" * (limit + 2)})
                with configured(**{"learning_" + field: 3}):
                    self.denied(3, validate_record, "learning", {**record, field: "four"})
        validate_record("learning", {**record, "title": words(41), "body": words(1001)})

    def test_schema_character_caps_follow_their_keys_and_preserve_literal_word_caps(self):
        payloads = {
            "verification": {}, "gotcha": {"title": "Gotcha"},
            "source_lock": {"source_id": "Source", "authority_tier": "normative", "url_or_repository": "kaizen.py"},
            "improvement_proposal": {"contract": "Contract", "title": "Proposal"},
            "user_instruction": {"session_id": "session-fixture"},
        }
        for kind, required in payloads.items():
            with self.subTest(kind=kind):
                field = "instruction" if kind == "user_instruction" else "body"
                key = kind if field == "instruction" else kind + "_body"
                limit = character_limit(key)
                payload = {**required, "summary": "Summary.", field: characters(limit + 1)}
                self.denied(limit, validate_record, kind, payload)
                with configured(**{key: limit + 1}):
                    validate_record(kind, payload)
                    self.denied(limit + 1, validate_record, kind, {**payload, field: characters(limit + 2)})
                with configured(**{key: 3}):
                    self.denied(3, validate_record, kind, {**payload, field: characters(4)})
        with self.assertRaises(KaizenDenied) as caught:
            validate_record("gotcha", {"title": words(41), "summary": "Summary.", "body": "Body."})
        self.assertEqual((caught.exception.code, caught.exception.fields["limit"], caught.exception.fields["words"]),
                         ("DENIED_FIELD_WORD_LIMIT", 40, 41))

    def test_delegation_title_keeps_its_own_limit_and_body_keeps_its_own_denial(self):
        title_limit = character_limit("delegation_title")
        body_limit = configuration_settings.integer("delegation.body_character_limit")
        payload = {"title": characters(title_limit + 1), "summary": "Summary.", "body": characters(body_limit)}
        self.denied(title_limit, delegation_payload.packet_input, payload, preparing=False)
        with configured(delegation_title=title_limit + 1, field=1):
            delegation_payload.packet_input(payload, preparing=False)
            delegation_payload.validate_body(payload["body"])
        with self.assertRaises(KaizenDenied) as caught:
            delegation_payload.validate_body(characters(body_limit * 2))
        self.assertEqual((caught.exception.code, caught.exception.fields["limit"], caught.exception.fields["characters"]),
                         ("DENIED_DELEGATION_BODY_CHARACTER_LIMIT", body_limit, body_limit * 2))

    def test_missing_or_invalid_setting_refuses_without_falling_back(self):
        for key, write in (("program_body", lambda: self.program("Body.")),
                           ("user_instruction", lambda: validate_record("user_instruction", {
                               "session_id": "session", "summary": "Summary.", "instruction": "Instruction."}))):
            for invalid in (None, True, 0, -1, "1000"):
                with self.subTest(key=key, invalid=invalid):
                    values = dict(configuration_settings.snapshot())
                    setting = "record_text." + key + "_character_limit"
                    if invalid is None:
                        del values[setting]
                    else:
                        values[setting] = invalid
                    with patch.object(configuration_settings, "snapshot", return_value=values):
                        with self.assertRaises(KaizenDenied) as caught:
                            write()
                    self.assertEqual(caught.exception.code, "DENIED_SETTING_UNUSABLE")
                    self.assertEqual(caught.exception.fields["setting"], setting)

    def test_indexed_task_denials_keep_the_label_and_fallback_remains_available(self):
        with configured(task_body=3):
            fields = self.denied(3, scope_plan_authoring.create_plan, {**plan_payload(), "tasks": [
                {"title": "Task", "summary": "Summary.", "body": characters(4)}]})
        self.assertEqual(fields["field"], "tasks[0].body")
        fallback = character_limit("field")
        hashing.validate_text_fields({"summary": "Summary.", "body": characters(fallback)})
        self.denied(fallback, hashing.validate_text_fields, {"summary": "Summary.", "body": characters(fallback + 1)})
        limit = character_limit("summary")
        self.denied(limit, self.program_with_summary, "s" * (limit + 1))
        hashing.validate_text_fields({"summary": " ".join(["One."] * 200), "body": "Body."})
        with configured(summary=3):
            self.denied(3, self.program_with_summary, "four")

    def program_with_summary(self, summary):
        return scope_program_authoring.create_program({"plan_group_id": "summary", "title": "Program", "summary": summary})


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.hashing", "kaizen_components.program_support", 'kaizen_components.adapt.program_lifecycle', 'kaizen_components.program_records', 'kaizen_components.scope.program_authoring',
        "kaizen_components.plan_task_support", 'kaizen_components.adapt.completion_authority', 'kaizen_components.adapt.plan_lifecycle', 'kaizen_components.plan_aggregate_records', 'kaizen_components.scope.plan_authoring',
        'kaizen_components.adapt.learning_records', 'kaizen_components.manage.gotcha_records', 'kaizen_components.task_records', 'kaizen_components.glld_promotion', 'kaizen_components.manage.gotcha_records', 'kaizen_components.verify.learned_records', "kaizen_components.scope.plan_qa_records",
        'kaizen_components.artifact_records', "kaizen_components.improve.lab_cases", "kaizen_components.adapt.blocker_records",
        'kaizen_components.blocker_evaluations', 'kaizen_components.improve.blocker_evaluations', 'kaizen_components.verification_receipts', 'kaizen_components.verify.delegation_records', 'kaizen_components.verify.source_records',
        'kaizen_components.savmi.entrypoint', 'kaizen_components.scope.source_records', 'kaizen_components.source_records', "kaizen_components.adapt.delegation_payload",
        "kaizen_components.schemas", "kaizen_components.schemas.registry", "kaizen_components.schemas.validator",
        "kaizen_components.configuration_settings", "kaizen_components.planning_support",
    ],
    "effect": "database",
}


if __name__ == "__main__":
    unittest.main()
