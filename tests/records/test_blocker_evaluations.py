"""Exact blocker investigation bindings, immutable evidence, and atomic resolution."""

import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import db, paths, plan_aggregate_records as plans
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
from kaizen_components.adapt import blocker_records as blockers
from kaizen_components import blocker_support
from kaizen_components import blocker_evaluations as evaluations
import kaizen_components.improve.blocker_evaluations as improve_blocker_evaluations
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import file_sha256
from kaizen_components.paths import stored_path


class BlockerEvaluationChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(
                           db,
                           adapt_completion_authority,
                           adapt_plan_lifecycle,
                           plans,
                           scope_plan_authoring,
                           blockers,
                           blocker_support,
                           evaluations,
                           improve_blocker_evaluations,
                       )
        self.addCleanup(self.fixture.close)
        temporary = tempfile.TemporaryDirectory(dir=os.environ["KAIZEN_TEST_FIXTURE_ROOT"], prefix="blocker-evaluation-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.subject = self.root / "subject.py"
        self.subject.write_text("repaired = True\n", encoding="utf-8")
        self.evidence = self.root / "observations.txt"
        self.evidence.write_text("The named reproduction now reaches the expected state.\n", encoding="utf-8")
        self.digest = file_sha256(self.evidence)
        plan = scope_plan_authoring.create_plan(plan_payload())
        self.task = plans.inspect_plan(plan["id"])["record"]["tasks"][0]
        self.blocker = self.open()
        self.payload = {
            "blocker_id": self.blocker["id"], "expected_event_id": self.blocker["event_id"],
            "task_revision_id": self.task["task_revision_id"], "question": "Does the reproduction reach its required state?",
            "method": "Run the focused reproduction against the named subject.",
            "observations": "The reproduction reached its required state.",
            "findings": "This observation supports clearing the reported condition.", "limitations": "Only the named subject was examined.",
            "subjects": [{"path": str(self.subject), "sha256": file_sha256(self.subject)}],
            "evidence": [{"path": str(self.evidence), "sha256": self.digest}],
        }

    def open(self, category="terminal_failure"):
        return blockers.open_blocker({"task_revision_id": self.task["task_revision_id"], "category": category,
                                      "title": category, "summary": "A current condition stops this task."})

    def record(self, **values):
        return improve_blocker_evaluations.record_blocker_evaluation({**self.payload, **values})

    def resolve(self, evaluation_id=None, **values):
        payload = {"expected_state": "open", "expected_event_id": self.blocker["event_id"],
                   "summary": "The cited observations establish clearance of this occurrence.", **values}
        if evaluation_id is not None:
            payload["evaluation_id"] = evaluation_id
        return blockers.resolve_blocker(self.blocker["id"], payload)

    def denied(self, code, operation, *args, **kwargs):
        with self.assertRaises(KaizenDenied) as caught:
            operation(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def count(self, table):
        return self.fixture.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def test_findings_append_without_binary_verdict_or_blocker_transition(self):
        first = self.record(findings="The observation is inconclusive because the fixture omits the failing branch.")
        second = self.record(previous_evaluation_id=first["id"])
        previous = improve_blocker_evaluations.return_blocker_evaluation(first["id"])["record"]
        current = improve_blocker_evaluations.return_blocker_evaluation(second["id"])["record"]
        self.assertIn("inconclusive", previous["findings"])
        self.assertEqual(current["previous_evaluation_id"], first["id"])
        self.assertNotIn("verdict", current)
        self.assertEqual(blockers.read_blocker(self.blocker["id"])["record"]["state"], "open")
        selected = improve_blocker_evaluations.search_blocker_evaluations(self.blocker["id"])
        self.assertEqual({record["id"] for record in selected["records"]}, {first["id"], second["id"]})
        self.assertEqual(len(improve_blocker_evaluations.search_blocker_evaluations(self.blocker["id"], 1)["records"]), 1)

    def test_binding_and_payload_errors_never_write_an_evaluation(self):
        for values in ({"expected_event_id": "ble_missing"}, {"task_revision_id": "tr_missing"}):
            self.denied("DENIED_BLOCKER_EVALUATION_BINDING", self.record, **values)
        self.denied("DENIED_RECORD_NOT_FOUND", self.record, blocker_id="blk_missing")
        self.denied("DENIED_PAYLOAD_FIELDS", self.record, verdict="yes")
        self.denied("DENIED_REQUIRED_FIELDS", self.record, findings="")
        self.assertEqual(self.count("blocker_evaluation"), 0)

    def test_subject_and_evidence_references_are_exact(self):
        malformed = ([], [{"path": str(self.subject)}], self.payload["subjects"] * 2,
                     [{"path": str(self.subject), "sha256": "x" * 64}], [{"path": str(self.subject), "sha256": True}])
        for subjects in malformed:
            self.denied("DENIED_BLOCKER_EVALUATION_REFERENCES", self.record, subjects=subjects)
        self.denied("DENIED_BLOCKER_EVALUATION_SUBJECT", self.record,
                    subjects=[{"path": str(self.subject), "sha256": "0" * 64}])
        self.denied("DENIED_EVIDENCE_CHANGED", self.record, evidence=[{"path": str(self.evidence), "sha256": "0" * 64}])
        self.denied("DENIED_EVIDENCE_FILE_MISSING", self.record,
                    evidence=[{"path": str(self.root / "absent.txt"), "sha256": self.digest}])
        self.denied("DENIED_BLOCKER_EVALUATION_REFERENCES", self.record,
                    evidence=[{"artifact_id": "a_missing", "sha256": self.digest}])
        self.denied("DENIED_BLOCKER_EVALUATION_REFERENCES", self.record, evidence=self.payload["evidence"] * 2)
        self.assertEqual(self.count("blocker_evaluation"), 0)
        self.assertEqual(self.count("artifacts"), 0)

    def test_cited_evidence_is_recorded_once_and_stored_by_id(self):
        first, second = self.record(), self.record()
        rows = self.fixture.execute("SELECT id, kind, path, sha256 FROM artifacts").fetchall()
        self.assertEqual([tuple(row[1:]) for row in rows], [("evidence", stored_path(self.evidence), self.digest)])
        for evaluation in (first, second):
            stored = improve_blocker_evaluations.return_blocker_evaluation(evaluation["id"])["record"]["evidence"]
            self.assertEqual(stored, [{"artifact_id": rows[0][0], "sha256": self.digest}])

    def test_subjects_remain_inside_declared_roots_and_name_existing_files(self):
        outside = [{"path": str(self.root.parent / "outside.py"), "sha256": "0" * 64}]
        with patch.object(paths, "declared_roots", return_value=(self.root,)):
            self.denied("DENIED_PATH_OUTSIDE_ROOTS", self.record, subjects=outside)
        self.denied("DENIED_FILE_NOT_FOUND", self.record,
                    subjects=[{"path": str(self.root), "sha256": "0" * 64}])
        self.subject.unlink()
        self.denied("DENIED_FILE_NOT_FOUND", self.record)
        self.assertEqual(self.count("blocker_evaluation"), 0)

    def test_occurrence_event_must_belong_to_the_blocker(self):
        other = self.open("dependency")
        self.fixture.execute("UPDATE blocker SET current_event_id=? WHERE id=?", (other["event_id"], self.blocker["id"]))
        self.fixture.db.commit()
        self.denied("DENIED_BLOCKER_EVALUATION_BINDING", self.record, expected_event_id=other["event_id"])
        self.assertEqual(self.count("blocker_evaluation"), 0)

    def test_resolution_requires_current_evaluation_and_rechecks_bytes(self):
        self.denied("DENIED_BLOCKER_EVALUATION_REQUIRED", self.resolve)
        evaluation = self.record()
        self.subject.write_text("repaired = False\n", encoding="utf-8")
        self.denied("DENIED_BLOCKER_EVALUATION_SUBJECT", self.resolve, evaluation["id"])
        self.subject.write_text("repaired = True\n", encoding="utf-8")
        self.evidence.write_text("Different observations.\n", encoding="utf-8")
        self.denied("DENIED_BLOCKER_EVALUATION_EVIDENCE", self.resolve, evaluation["id"])
        self.assertEqual(self.count("blocker_event"), 1)
        self.assertEqual(self.count("blocker_resolution_evaluation"), 0)

    def test_resolution_binding_is_atomic_and_readable(self):
        evaluation = self.record()
        with patch.object(evaluations, "bind_resolution_evaluation", side_effect=RuntimeError("injected write failure")):
            with self.assertRaisesRegex(RuntimeError, "injected write failure"):
                self.resolve(evaluation["id"])
        self.assertEqual(self.count("blocker_event"), 1)
        self.assertEqual(self.count("blocker_resolution_evaluation"), 0)
        self.assertEqual(blockers.read_blocker(self.blocker["id"])["record"]["state"], "open")
        resolved = self.resolve(evaluation["id"])
        read = blockers.read_blocker(self.blocker["id"])
        link = read["resolution_evaluations"][0]
        self.assertEqual((link["resolution_event_id"], link["evaluation_id"]), (resolved["event_id"], evaluation["id"]))
        self.assertTrue(read["event_chain_ok"] and read["state_consistent"] and read["current_event_consistent"])

    def test_evaluations_and_resolution_bindings_are_immutable(self):
        evaluation = self.record()
        self.resolve(evaluation["id"])
        for table in ("blocker_evaluation", "blocker_resolution_evaluation"):
            for statement in (f"UPDATE {table} SET content_hash=content_hash", f"DELETE FROM {table}"):
                with self.assertRaisesRegex(sqlite3.IntegrityError, "append-only"):
                    self.fixture.execute(statement)
                self.fixture.db.rollback()
            self.assertEqual(self.count(table), 1)

    def test_recurrence_requires_new_occurrence_evidence(self):
        evaluation = self.record()
        resolved = self.resolve(evaluation["id"])
        reopened = blockers.reopen_blocker(self.blocker["id"], {
            "expected_state": "resolved", "expected_event_id": resolved["event_id"], "summary": "The condition recurred."})
        self.denied("DENIED_BLOCKER_STATE_CHANGED", self.resolve, evaluation["id"])
        self.denied("DENIED_BLOCKER_EVALUATION_BINDING", self.resolve, evaluation["id"], expected_event_id=reopened["event_id"])
        self.denied("DENIED_BLOCKER_EVALUATION_BINDING", self.record)
        fresh = self.record(expected_event_id=reopened["event_id"], previous_evaluation_id=evaluation["id"])
        self.resolve(fresh["id"], expected_event_id=reopened["event_id"])
        self.assertEqual(len(blockers.read_blocker(self.blocker["id"])["resolution_evaluations"]), 2)

    def test_cross_blocker_evidence_and_revision_drift_refuse(self):
        other = self.open("dependency")
        evaluation = self.record(blocker_id=other["id"], expected_event_id=other["event_id"])
        self.denied("DENIED_BLOCKER_EVALUATION_BINDING", self.record, previous_evaluation_id=evaluation["id"])
        self.denied("DENIED_BLOCKER_EVALUATION_BINDING", self.resolve, evaluation["id"])
        own = self.record()
        self.fixture.execute("UPDATE tasks SET current_revision_id='tr_changed' WHERE id=?", (self.task["task_id"],))
        self.fixture.db.commit()
        self.denied("DENIED_BLOCKER_TASK_NOT_ACTIVE", self.record)
        self.denied("DENIED_BLOCKER_TASK_NOT_ACTIVE", self.resolve, own["id"])

    def test_authority_and_dependency_categories_keep_explicit_resolution(self):
        for category in ("decision", "approval", "guidance", "dependency"):
            blocker = self.open(category)
            result = blockers.resolve_blocker(blocker["id"], {"expected_state": "open", "summary": "The required condition was supplied."})
            self.assertEqual(result["state"], "resolved")
        self.assertEqual(self.count("blocker_evaluation"), 0)
        self.assertEqual(self.count("blocker_resolution_evaluation"), 0)

    def test_selected_evaluation_requires_exact_event_and_other_transitions_reject_it(self):
        evaluation = self.record()
        self.denied("DENIED_REQUIRED_FIELDS", blockers.resolve_blocker, self.blocker["id"], {
            "expected_state": "open", "summary": "Clearance evidence was reviewed.", "evaluation_id": evaluation["id"]})
        self.denied("DENIED_PAYLOAD_FIELDS", blockers.supersede_blocker, self.blocker["id"], {
            "expected_state": "open", "summary": "The work changed.", "evaluation_id": evaluation["id"]})
        self.assertEqual(self.count("blocker_event"), 1)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "subjects": ['kaizen_components.blocker_evaluations', 'kaizen_components.improve.blocker_evaluations', "kaizen_components.blocker_evaluation_evidence",
                                  "kaizen_components.blocker_evaluation_schema", "kaizen_components.adapt.blocker_records"],
    "effect": "database",
}
