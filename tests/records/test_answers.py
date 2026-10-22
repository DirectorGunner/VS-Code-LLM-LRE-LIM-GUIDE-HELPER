"""Answer provenance: who answered and the session turn, on the record and the scope answer leaves; and a
question asked of a goal, a program and a research record, answered against each record's content hash."""

import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import db
from kaizen_components import goal_records
from kaizen_components import plan_aggregate_records as plans
from kaizen_components.scope import plan_qa_records as qa
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
import kaizen_components.adapt.goal_lifecycle as adapt_goal_lifecycle
import kaizen_components.scope.goal_authoring as scope_goal_authoring
from kaizen_components import program_records
import kaizen_components.adapt.program_lifecycle as adapt_program_lifecycle
import kaizen_components.scope.program_authoring as scope_program_authoring
from kaizen_components.denials import KaizenDenied
from kaizen_components.citation_grammar import parse_citation
from kaizen_components.configuration_settings import integer
from kaizen_components.scope import service as scope_service
from kaizen_components.savmi.contract import LEAVES

ASK = LEAVES[("scope", "question", "ask")]
CREATE = LEAVES[("scope", "answer", "create")]
REVISE = LEAVES[("scope", "answer", "revise")]
SEARCH = LEAVES[("scope", "answer", "search")]
RETURN = LEAVES[("scope", "answer", "return")]
TURN = "turn-fixture-1"


class AnswerChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(
                           db,
                           adapt_completion_authority,
                           adapt_plan_lifecycle,
                           plans,
                           scope_plan_authoring,
                           qa,
                           adapt_goal_lifecycle,
                           goal_records,
                           scope_goal_authoring,
                           adapt_program_lifecycle,
                           program_records,
                           scope_program_authoring,
                       )
        self.addCleanup(self.fixture.close)
        self.plan = scope_plan_authoring.create_plan(plan_payload())
        self.question = self.ask("Which root holds the models?")
        self.fixture.execute(
            "INSERT INTO session_turn (id, session_id, turn_number, client_request_id, request_sha256, "
            "accepted_at, turn_state, content_hash, machine_id_hash, creator_kind) "
            "VALUES (?, ?, 1, ?, ?, ?, 'running', ?, ?, 'human')",
            (TURN, "session-fixture", "request-fixture", "0" * 64, "2026-09-09T00:00:00+00:00",
             "b" * 64, "a" * 64))
        self.fixture.db.commit()

    def ask(self, text, record=None):
        record = record or self.plan
        return qa.add_question(SimpleNamespace(
            id=record["id"], body=text, body_file=None,
            expected_record_revision_id=record["revision_id"]))

    def options(self, question, record=None, **fields):
        record = record or self.plan
        pairs = {"expected_content_hash": question["content_hash"],
                 "expected_record_revision_id": record["revision_id"], **fields}
        return {"--id": question["id"], "--set": [f"{key}={value}" for key, value in pairs.items()]}

    def answer_json(self, leaf, payload, question=None):
        with tempfile.TemporaryDirectory(dir=os.environ["KAIZEN_TEST_FIXTURE_ROOT"], prefix="answer-") as directory:
            path = Path(directory) / "answer.json"
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            return scope_service._answer(leaf, leaf.verb, {
                "--id": (question or self.question)["id"], "--input_json": str(path)})

    def assert_denied_unchanged(self, code, operation):
        before = list(self.fixture.db.iterdump())
        with self.assertRaises(KaizenDenied) as denied:
            operation()
        self.assertEqual(denied.exception.code, code)
        self.assertEqual(list(self.fixture.db.iterdump()), before)
        return denied.exception.fields

    def test_minimal_set_create_and_json_revise_bind_current_parent_and_question_hashes(self):
        created = scope_service._answer(CREATE, "create", {
            "--id": self.question["id"], "--set": ["answer=El segundo directorio de modelos."]})
        self.assertEqual(created["record"]["previous_hash"], self.question["content_hash"])
        self.assertEqual(created["record"]["answered_at_revision_id"], self.plan["revision_id"])
        self.assertEqual(created["record"]["answered_at_revision_content_hash"], self.plan["content_hash"])
        current = scope_plan_authoring.revise_plan(self.plan["id"], {
            "expected_revision_id": self.plan["revision_id"], "summary": "A revised parent record."})
        revised = self.answer_json(REVISE, {"answer": "El directorio actualizado."})
        self.assertEqual(revised["record"]["previous_hash"], created["content_hash"])
        self.assertEqual(revised["record"]["answered_at_revision_id"], current["revision_id"])
        self.assertEqual(revised["record"]["answered_at_revision_content_hash"], current["content_hash"])
        for result in (created, revised):
            for field in ("answered_by", "answered_turn_id", "decision", "evidence_ref"):
                self.assertIsNone(result["record"][field])
            self.assertEqual(result["record"]["owner_explicit"], 0)
        returned = qa.inspect_question(SimpleNamespace(id=self.question["id"]))
        self.assertTrue(returned["content_hash_ok"])
        self.assertEqual(returned["record"]["answer"], "El directorio actualizado.")

    def test_minimal_json_create_and_set_revise_preserve_create_overwrite_behavior(self):
        created = self.answer_json(CREATE, {"answer": "First answer.", "answered_by": "owner", "decision": "approved"})
        replaced = scope_service._answer(REVISE, "revise", {
            "--id": self.question["id"], "--set": ["answer=Replacement answer."]})
        overwritten = self.answer_json(CREATE, {"answer": "Current answer."})
        self.assertEqual(replaced["record"]["previous_hash"], created["content_hash"])
        self.assertEqual(overwritten["record"]["previous_hash"], replaced["content_hash"])
        self.assertEqual(overwritten["record"]["answer"], "Current answer.")
        for result in (replaced, overwritten):
            self.assertIsNone(result["record"]["answered_by"])
            self.assertIsNone(result["record"]["decision"])
            self.assertEqual(result["record"]["owner_explicit"], 0)

    def test_direct_minimal_answer_does_not_infer_attribution(self):
        answered = qa.answer_question(SimpleNamespace(id=self.question["id"], body="Yes.", body_file=None))
        self.assertIsNone(answered["record"]["answered_by"])
        self.assertIsNone(answered["record"]["decision"])
        self.assertEqual(answered["record"]["owner_explicit"], 0)

    def test_model_answer_and_owner_decision_both_return_their_provenance(self):
        model = scope_service._answer(CREATE, "create", self.options(
            self.question, answer="Under the second model root.", answered_by="model"))
        self.assertEqual(model["record"]["answered_by"], "model")
        self.assertIsNone(model["record"]["answered_turn_id"])
        self.assertIsNone(model["record"]["decision"])
        returned = scope_service._answer(RETURN, "return", {"--id": self.question["id"]})
        self.assertEqual(returned["record"]["answered_by"], "model")
        owner = scope_service._answer(REVISE, "revise", self.options(
            model, answer="The second model root, decided.", answered_by="owner",
            decision="approved", turn_id=TURN))
        self.assertEqual(owner["record"]["answered_by"], "owner")
        self.assertEqual(owner["record"]["answered_turn_id"], TURN)
        self.assertEqual(owner["record"]["decision"], "approved")
        returned = scope_service._answer(RETURN, "return", {"--id": self.question["id"]})
        self.assertEqual(returned["record"]["answered_by"], "owner")
        self.assertEqual(returned["record"]["answered_turn_id"], TURN)
        self.assertEqual(returned["record"]["previous_hash"], model["content_hash"])
        self.assertTrue(returned["content_hash_ok"])

    def test_search_lists_answered_rows_only_and_honours_the_cap(self):
        self.ask("Second question, still open?")
        scope_service._answer(CREATE, "create", self.options(
            self.question, answer="Yes.", answered_by="joint"))
        listed = scope_service._answer(SEARCH, "search", {"--id": self.plan["id"]})
        self.assertEqual([row["id"] for row in listed["records"]], [self.question["id"]])
        self.assertEqual((listed["record_id"], listed["count"], listed["open_count"]), (self.plan["id"], 1, 1))
        capped = scope_service._answer(SEARCH, "search", {"--id": self.plan["id"], "--limit": "1"})
        self.assertEqual(capped["count"], 1)
        with self.assertRaises(KaizenDenied) as denied:
            scope_service._answer(SEARCH, "search", {})
        self.assertEqual(denied.exception.code, "DENIED_ID_REQUIRED")

    def test_supplied_attribution_is_bounded_and_the_turn_must_be_recorded(self):
        before = list(self.fixture.db.iterdump())
        with self.assertRaises(KaizenDenied) as denied:
            scope_service._answer(CREATE, "create", self.options(
                self.question, answer="Yes.", answered_by="committee"))
        self.assertEqual(denied.exception.code, "DENIED_FIELD_VALUE")
        self.assertEqual(denied.exception.fields["field"], "answered_by")
        with self.assertRaises(KaizenDenied) as denied:
            scope_service._answer(CREATE, "create", self.options(
                self.question, answer="Yes.", answered_by="owner", turn_id="turn-unknown"))
        self.assertEqual(denied.exception.code, "DENIED_RECORD_NOT_FOUND")
        self.assertEqual(denied.exception.fields["table"], "session_turn")
        with self.assertRaises(KaizenDenied) as denied:
            qa.answer_question(SimpleNamespace(
                id=self.question["id"], body="Yes.", body_file=None, answered_by="committee",
                expected_content_hash=self.question["content_hash"],
                expected_record_revision_id=self.plan["revision_id"]))
        self.assertEqual(denied.exception.code, "DENIED_FIELD_VALUE")
        self.assertEqual(list(self.fixture.db.iterdump()), before)

    def test_supplied_stale_guards_refuse_without_writes(self):
        for leaf in (CREATE, REVISE):
            if leaf is REVISE:
                self.answer_json(CREATE, {"answer": "Initial answer."})
            for field, value, code in (
                ("expected_content_hash", "0" * 64, "DENIED_STALE_REVISION"),
                ("expected_record_revision_id", "pr_stale", "DENIED_STALE_RECORD_REVISION"),
            ):
                with self.subTest(verb=leaf.verb, field=field):
                    self.assert_denied_unchanged(code, lambda: self.answer_json(leaf, {"answer": "Yes.", field: value}))

    def test_supplied_invalid_metadata_and_content_refuse_without_writes(self):
        invalid = [
            ({}, "DENIED_REQUIRED_FIELDS"),
            ({"answer": " "}, "DENIED_REQUIRED_FIELDS"),
            ({"answer": 7}, "DENIED_REQUIRED_FIELDS"),
            ({"answer": "x" * (integer("record_text.answer_text_character_limit") + 1)}, "DENIED_FIELD_CHARACTER_LIMIT"),
            ({"answer": "Yes.", "extra": "unrecognized"}, "DENIED_UNKNOWN_FIELDS"),
            ({"answer": "Yes.", "decision": "maybe"}, "DENIED_FIELD_VALUE"),
            ({"answer": "Yes.", "turn_id": 42}, "DENIED_FIELD_VALUE"),
        ]
        for field in ("answered_by", "expected_content_hash", "expected_record_revision_id"):
            for value in (None, "", 7):
                code = "DENIED_FIELD_VALUE" if field == "answered_by" else "DENIED_REQUIRED_FIELDS"
                invalid.append(({"answer": "Yes.", field: value}, code))
        for payload, code in invalid:
            with self.subTest(payload=payload):
                self.assert_denied_unchanged(code, lambda: self.answer_json(CREATE, payload))

    def test_invalid_citation_identifies_field_and_a_usable_correction(self):
        for evidence in ("not a citation", "docs/KAIZEN_SYSTEM.md:0", "id.", " "):
            with self.subTest(evidence=evidence):
                fields = self.assert_denied_unchanged("DENIED_CITATION_INVALID", lambda: self.answer_json(
                    CREATE, {"answer": "Yes.", "evidence_ref": evidence}))
                self.assertEqual(fields["field"], "evidence_ref")
                self.assertTrue(fields["reason"])
                example = parse_citation(fields["example"], admit=("commit", "timestamp"))
                self.assertFalse(Path(example.path).is_absolute())
                self.assertIn("evidence_ref", fields["required_action"])
                self.assertIn("omit", fields["required_action"].lower())
        fields = self.assert_denied_unchanged("DENIED_REQUIRED_FIELDS", lambda: self.answer_json(
            CREATE, {"answer": "Yes.", "evidence_ref": ["docs/KAIZEN_SYSTEM.md:1"]}))
        self.assertEqual(fields["field"], "evidence_ref")
        valid = self.answer_json(CREATE, {"answer": "Yes.", "evidence_ref": "docs/KAIZEN_SYSTEM.md:1"})
        self.assertEqual(valid["record"]["evidence_ref"], "docs/KAIZEN_SYSTEM.md:1")

    def test_missing_superseded_and_unanswered_revise_targets_refuse_without_writes(self):
        self.assert_denied_unchanged("DENIED_PLAN_QA_NOT_FOUND", lambda: self.answer_json(
            CREATE, {"answer": "Yes."}, {"id": "pqa_missing"}))
        self.assert_denied_unchanged("DENIED_PLAN_QA_TRANSITION_INVALID", lambda: self.answer_json(REVISE, {"answer": "Yes."}))
        qa.supersede_question(SimpleNamespace(
            id=self.question["id"], summary="This question is no longer applicable.",
            expected_content_hash=self.question["content_hash"], expected_record_revision_id=self.plan["revision_id"]))
        for leaf in (CREATE, REVISE):
            self.assert_denied_unchanged("DENIED_PLAN_QA_TRANSITION_INVALID", lambda: self.answer_json(leaf, {"answer": "Yes."}))

    def test_corrupt_question_refuses_automatic_guard_without_writes(self):
        self.fixture.execute("UPDATE plan_qa SET question=? WHERE id=?", ("Tampered question.", self.question["id"]))
        self.fixture.db.commit()
        self.assert_denied_unchanged("DENIED_PLAN_QA_INTEGRITY", lambda: self.answer_json(CREATE, {"answer": "Yes."}))

    def test_corrupt_parent_head_refuses_automatic_guard_without_writes(self):
        self.fixture.execute("UPDATE plans SET content_hash=? WHERE id=?", ("0" * 64, self.plan["id"]))
        self.fixture.db.commit()
        self.assert_denied_unchanged("DENIED_PLAN_QA_ANCHOR_INVALID", lambda: self.answer_json(CREATE, {"answer": "Yes."}))

    def test_question_writes_still_require_explicit_guards(self):
        for operation, args in (
            (qa.add_question, SimpleNamespace(id=self.plan["id"], body="A new question?", body_file=None)),
            (qa.revise_question, SimpleNamespace(id=self.question["id"], body="A revised question?", body_file=None)),
            (qa.supersede_question, SimpleNamespace(id=self.question["id"], summary="The question is superseded.")),
        ):
            with self.subTest(operation=operation.__name__):
                self.assert_denied_unchanged("DENIED_REQUIRED_FIELDS", lambda: operation(args))

    def test_retry_does_not_rebind_automatic_guards_to_concurrent_changes(self):
        for changed in ("question", "parent"):
            question = self.ask(f"Can the {changed} snapshot change during retry?")
            after_concurrent = []

            def retry(operation, **kwargs):
                self.fixture.db.execute("BEGIN IMMEDIATE")
                try:
                    operation(self.fixture, 1)
                finally:
                    self.fixture.db.rollback()
                with patch.object(qa, "write_tx", self.fixture.write):
                    if changed == "question":
                        qa.answer_question(SimpleNamespace(id=question["id"], body="Concurrent answer.", body_file=None))
                    else:
                        scope_plan_authoring.revise_plan(self.plan["id"], {"expected_revision_id": self.plan["revision_id"],
                                                                           "title": "Changed concurrently"})
                after_concurrent.extend(self.fixture.db.iterdump())
                return self.fixture.write(lambda conn, attempt: operation(conn, 2))

            with self.subTest(changed=changed), patch.object(qa, "write_tx", retry):
                with self.assertRaises(KaizenDenied) as denied:
                    qa.answer_question(SimpleNamespace(id=question["id"], body="Original answer.", body_file=None))
                expected = "DENIED_STALE_REVISION" if changed == "question" else "DENIED_STALE_RECORD_REVISION"
                self.assertEqual(denied.exception.code, expected)
                self.assertEqual(list(self.fixture.db.iterdump()), after_concurrent)

    def test_revising_the_question_clears_the_answer_provenance(self):
        answered = scope_service._answer(CREATE, "create", self.options(
            self.question, answer="Yes.", answered_by="model", turn_id=TURN))
        revised = qa.revise_question(SimpleNamespace(
            id=self.question["id"], body="Which root holds the models now?", body_file=None,
            expected_content_hash=answered["content_hash"],
            expected_record_revision_id=self.plan["revision_id"]))
        self.assertIsNone(revised["record"]["answered_by"])
        self.assertIsNone(revised["record"]["answered_turn_id"])
        self.assertEqual(revised["record"]["previous_hash"], answered["content_hash"])
        inspected = qa.inspect_question(SimpleNamespace(id=self.question["id"]))
        self.assertEqual(inspected["record"]["status"], "open")
        self.assertTrue(inspected["content_hash_ok"])

    def _ask_through_leaf(self, record, text):
        """`scope question ask` with the record named as record_id in the payload."""

        payload = {"record_id": record["id"], "question": text,
                   "expected_record_revision_id": record["revision_id"]}
        with patch.object(scope_service, '_payload', return_value=payload):
            return scope_service._question(ASK, "ask", {})

    def test_a_question_asked_of_a_goal_a_program_and_a_research_record_pins_each_record(self):
        research = scope_plan_authoring.create_plan(plan_payload(), "research")
        program = scope_program_authoring.create_program({"plan_group_id": "group-q", "title": "Program",
                                                  "summary": "A program."})
        goal = scope_goal_authoring.create_goal({"title": "Goal", "summary": "A goal.", "goal_text": "Intent.",
                                         "work_ids": [program["id"]]})
        for record, table in ((goal, "goals"), (program, "programs"), (research, "plans")):
            with self.subTest(table=table):
                asked = self._ask_through_leaf(record, f"Is the {table} record complete?")
                self.assertEqual((asked["record_id"], asked["question_number"]), (record["id"], 1))
                self.assertEqual(asked["record"]["asked_at_revision_id"], record["revision_id"])
                self.assertEqual(asked["record"]["asked_at_revision_content_hash"], record["content_hash"])
                answered = scope_service._answer(CREATE, "create", {
                    "--id": asked["id"], "--set": ["answer=Yes."]})
                self.assertEqual(answered["record"]["answered_at_revision_id"], record["revision_id"])
                self.assertEqual(answered["record"]["answered_at_revision_content_hash"], record["content_hash"])
                self.assertEqual(self.fixture.execute(
                    "SELECT record_id, status FROM plan_qa WHERE id=?", (asked["id"],)).fetchone(),
                    (record["id"], "answered"))
                listed = scope_service._answer(SEARCH, "search", {"--id": record["id"]})
                self.assertEqual([row["id"] for row in listed["records"]], [asked["id"]])
                inspected = qa.inspect_question(SimpleNamespace(id=asked["id"]))
                self.assertEqual(inspected["record_id"], record["id"])
                self.assertTrue(inspected["content_hash_ok"])
                revised = self.answer_json(REVISE, {"answer": "Confirmed."}, asked)
                self.assertEqual(revised["record"]["previous_hash"], answered["content_hash"])
                self.assertEqual(revised["record"]["answered_at_revision_id"], record["revision_id"])
                self.assertIsNone(revised["record"]["answered_by"])

    def test_a_question_names_an_existing_record_at_its_current_revision(self):
        before = list(self.fixture.db.iterdump())
        with self.assertRaises(KaizenDenied) as denied:
            self.ask("Asked of nothing?", {"id": "g_missing", "revision_id": "gr_missing"})
        self.assertEqual((denied.exception.code, denied.exception.fields["table"]),
                         ("DENIED_RECORD_NOT_FOUND", "goals"))
        self.assertIn("required_action", denied.exception.fields)
        with self.assertRaises(KaizenDenied) as denied:
            self.ask("Asked of a stale revision?", {"id": self.plan["id"], "revision_id": "pr_stale"})
        self.assertEqual(denied.exception.code, "DENIED_STALE_RECORD_REVISION")
        self.assertEqual(denied.exception.fields["current_record_revision_id"], self.plan["revision_id"])
        with self.assertRaises(KaizenDenied) as denied:
            scope_service._answer(CREATE, "create", self.options(
                self.question, {"revision_id": "pr_stale"}, answer="Yes.", answered_by="owner"))
        self.assertEqual(denied.exception.code, "DENIED_STALE_RECORD_REVISION")
        self.assertEqual(list(self.fixture.db.iterdump()), before)
        with self.assertRaises(KaizenDenied) as denied:
            scope_service._answer(SEARCH, "search", {"--id": "prg_missing"})
        self.assertEqual((denied.exception.code, denied.exception.fields["table"]),
                         ("DENIED_RECORD_NOT_FOUND", "programs"))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.db",
        "kaizen_components.denials",
        "kaizen_components.citation_grammar",
        "kaizen_components.configuration_settings",
        'kaizen_components.adapt.goal_lifecycle', 'kaizen_components.goal_records', 'kaizen_components.scope.goal_authoring',
        'kaizen_components.adapt.completion_authority', 'kaizen_components.adapt.plan_lifecycle', 'kaizen_components.plan_aggregate_records', 'kaizen_components.scope.plan_authoring',
        "kaizen_components.scope.plan_qa_records",
        'kaizen_components.adapt.program_lifecycle', 'kaizen_components.program_records', 'kaizen_components.scope.program_authoring',
        "kaizen_components.savmi.contract",
        'kaizen_components.savmi.annotation_support', 'kaizen_components.savmi.request', 'kaizen_components.savmi.service_errors', 'kaizen_components.scope.service',
    ],
    "effect": "database",
}



if __name__ == "__main__":
    unittest.main()
