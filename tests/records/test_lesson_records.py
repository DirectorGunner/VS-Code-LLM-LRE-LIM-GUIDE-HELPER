"""The lesson pipeline in order: a LEARNING files the observed problem with write-once evidence, a root cause with
the files that prove it, each named by its repository path, promotes it into a LEARNED, the LEARNED is promoted into a
GOTCHA, and the status read projects the GOTCHAs."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from records_fixture import ROOT, RecordsFixture, plan_payload
from kaizen_components.adapt import blocker_records
from kaizen_components import blocker_support
from kaizen_components.configuration_settings import integer
from kaizen_components import db
from kaizen_components import glld_promotion
from kaizen_components import glld_status
from kaizen_components import planning_support
import kaizen_components.manage.gotcha_records as manage_gotcha_records_2
import kaizen_components.verify.learned_records as verify_learned_records
from kaizen_components import plan_aggregate_records as plans, task_records
import kaizen_components.adapt.learning_records as adapt_learning_records
import kaizen_components.manage.gotcha_records as manage_gotcha_records
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import file_sha256, utc_text_hash


def learning_args(**overrides):
    fields = {"title": "Observed problem", "summary": "The command failed.", "body": "Detail of the failure.",
              "operation": "adapt learning create"}
    fields.update(overrides)
    return SimpleNamespace(**fields)


class LessonPipelineChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(
                           db,
                           planning_support,
                           adapt_learning_records,
                           manage_gotcha_records,
                           task_records,
                           glld_promotion,
                           manage_gotcha_records_2,
                           verify_learned_records,
                           blocker_records,
                           blocker_support,
                           adapt_completion_authority,
                           adapt_plan_lifecycle,
                           plans,
                           scope_plan_authoring,
                       )
        self.addCleanup(self.fixture.close)
        git_state = patch.object(task_records, "capture_git_state", lambda: ("abc", 0))
        git_state.start()
        self.addCleanup(git_state.stop)

    def row(self, sql, *params):
        return self.fixture.execute(sql, params).fetchone()

    def learning(self, **overrides):
        return adapt_learning_records.create_learning(learning_args(**overrides))

    def recorded(self):
        """The artifacts rows the cited files were recorded in, as kind, path and sha256."""
        return [tuple(row) for row in self.fixture.execute("SELECT kind, path, sha256 FROM artifacts ORDER BY id")]

    def learned(self, learning_id, **overrides):
        fields = {"learning_id": learning_id, "root_cause": "The runner read the mode from the wrong position.",
                  "rejected_alternative": "The file was never opened.", "evidence_paths": ["kaizen.py"]}
        fields.update(overrides)
        return verify_learned_records.promote_learning_to_learned(SimpleNamespace(**fields))

    def gotcha(self, learned_id, **overrides):
        fields = {"learned_id": learned_id, "title": "Pitfall", "summary": "Avoid the pitfall.",
                  "body": "How the pitfall is avoided."}
        fields.update(overrides)
        return manage_gotcha_records_2.promote_learned_to_gotcha(SimpleNamespace(**fields))

    def denied(self, code, function, *args, **kwargs):
        with self.assertRaises(KaizenDenied) as denial:
            function(*args, **kwargs)
        self.assertEqual(denial.exception.code, code)
        return denial.exception

    def test_learning_create_records_defaults_and_write_once_evidence(self):
        created = self.learning(surfaced_by_command="kaizen.py verify test", exit_code=1, error_excerpt="boom",
                                repro="run it again")
        self.assertEqual((created["category"], created["priority"]), ("behavior", "normal"))
        self.assertEqual(
            self.row("SELECT category, priority, surfaced_by_command, exit_code, error_excerpt, commit_sha, "
                     "commit_dirty, repro, status, source_command FROM learning WHERE id = ?", created["id"]),
            ("behavior", "normal", "kaizen.py verify test", 1, "boom", "abc", 0, "run it again", "active",
             "adapt learning create"))
        self.assertEqual(
            self.row("SELECT revision_number, category, priority, previous_hash FROM learning_revision "
                     "WHERE learning_id = ?", created["id"]),
            (1, "behavior", "normal", None))
        with self.assertRaises(KaizenDenied) as category:
            self.learning(category="nope")
        self.assertEqual(category.exception.code, "DENIED_LEARNING_CATEGORY_INVALID")
        with self.assertRaises(KaizenDenied) as excerpt:
            self.learning(error_excerpt="x" * (integer("record_text.learning_error_excerpt_character_limit") + 1))
        self.assertEqual(excerpt.exception.code, "DENIED_LEARNING_ERROR_EXCERPT_TOO_LARGE")

    def test_learning_revise_changes_text_and_triage_but_never_evidence(self):
        created = self.learning()
        revised = adapt_learning_records.revise_learning(
                      SimpleNamespace(
            id=created["id"], summary="Sharper summary.", category="tooling", priority="high",
            status="superseded", operation="adapt learning revise"),
                  )
        self.assertEqual((revised["revision_number"], revised["category"], revised["priority"]), (2, "tooling", "high"))
        self.assertEqual(
            self.row("SELECT summary, body, category, priority, status, content_hash FROM learning WHERE id = ?",
                     created["id"]),
            ("Sharper summary.", "Detail of the failure.", "tooling", "high", "superseded", revised["content_hash"]))
        self.assertEqual(
            self.row("SELECT previous_hash, category FROM learning_revision WHERE id = ?", revised["revision_id"]),
            (created["content_hash"], "tooling"))
        self.denied(
            "DENIED_LEARNING_EVIDENCE_IMMUTABLE",
            adapt_learning_records.revise_learning,
            SimpleNamespace(id=created["id"], error_excerpt="changed"),
        )
        self.denied(
            "DENIED_STATUS_INVALID",
            adapt_learning_records.revise_learning,
            SimpleNamespace(id=created["id"], status="resolved"),
        )
        self.assertEqual(self.row("SELECT COUNT(*) FROM learning_revision")[0], 2)

    def test_learning_create_records_its_cited_evidence_paths_once(self):
        created = self.learning(evidence_paths=["kaizen.py"])
        artifact_id = self.row("SELECT id FROM artifacts WHERE path = ?", "kaizen.py")[0]
        self.assertEqual(created["artifact_ids"], [artifact_id])
        self.assertEqual(self.row("SELECT artifact_ids_json FROM learning WHERE id = ?", created["id"]),
                         (f'["{artifact_id}"]',))
        self.assertEqual(self.recorded(), [("evidence", "kaizen.py", file_sha256(ROOT / "kaizen.py"))])
        self.assertEqual(self.learning(evidence_paths=[str(ROOT / "kaizen.py")])["artifact_ids"], [artifact_id])
        plain = self.learning()
        self.assertEqual(self.row("SELECT artifact_ids_json FROM learning WHERE id = ?", plain["id"]), ("[]",))
        self.denied("DENIED_EVIDENCE_FILE_MISSING", self.learning, evidence_paths=["no_such_evidence.txt"])
        self.denied("DENIED_LEARNING_EVIDENCE_IMMUTABLE", adapt_learning_records.revise_learning,
                    SimpleNamespace(id=created["id"], evidence_paths=["kaizen.py"]))
        self.assertEqual(self.row("SELECT COUNT(*) FROM learning")[0], 3)
        self.assertEqual(len(self.recorded()), 1)

    def test_learned_promotion_needs_the_research_shape(self):
        learning_id = self.learning()["id"]
        for absent in ("root_cause", "rejected_alternative"):
            self.denied("DENIED_REQUIRED_FIELDS", self.learned, learning_id, **{absent: None})
        self.denied("DENIED_EVIDENCE_REQUIRED", self.learned, learning_id, evidence_paths=None)
        self.denied("DENIED_EVIDENCE_REQUIRED", self.learned, learning_id, evidence_paths=[])
        self.denied("DENIED_FIELD_VALUE", self.learned, learning_id, evidence_paths="kaizen.py")
        for repeated in (["kaizen.py", "kaizen.py"], ["kaizen.py", str(ROOT / "kaizen.py")]):
            self.denied("DENIED_EVIDENCE_REPEATED", self.learned, learning_id, evidence_paths=repeated)
        self.assertEqual(self.row("SELECT COUNT(*) FROM learned")[0], 0)

    def test_learned_promotion_refuses_a_path_that_is_not_a_readable_file(self):
        learning_id = self.learning()["id"]
        for paths, code in ((["no_such_evidence.txt"], "DENIED_EVIDENCE_FILE_MISSING"),
                            (["docs"], "DENIED_EVIDENCE_FILE_MISSING"),
                            ([" kaizen.py"], "DENIED_FIELD_VALUE"),
                            (["x" * (integer("record_text.evidence_path_character_limit") + 1)],
                             "DENIED_FIELD_CHARACTER_LIMIT"),
                            (["kaizen.py"] * (integer("record_text.evidence_path_count_limit") + 1),
                             "DENIED_EVIDENCE_TOO_MANY")):
            with self.subTest(code=code, first=paths[0][:20]):
                self.denied(code, self.learned, learning_id, evidence_paths=paths)
        self.assertEqual(self.row("SELECT COUNT(*) FROM learned")[0], 0)
        self.assertEqual(self.recorded(), [])

    def test_learned_promotion_records_the_root_cause_and_pins_its_evidence(self):
        learning_id = self.learning()["id"]
        promoted = self.learned(learning_id)
        digest = file_sha256(ROOT / "kaizen.py")
        self.assertEqual(self.recorded(), [("evidence", "kaizen.py", digest)])
        cited = self.row("SELECT id FROM artifacts")[0]
        self.assertEqual((promoted["source_learning_id"], promoted["evidence_ids"]), (learning_id, [cited]))
        self.assertEqual(promoted["evidence_hash"], utc_text_hash(
            {"kind": "learned_evidence", "citations": [{"artifact_id": cited, "sha256": digest}]}))
        self.assertEqual(
            self.row("SELECT source_learning_id, root_cause, rejected_alternative, evidence_ids, evidence_hash, "
                     "status, source_command, scope FROM learned WHERE id = ?", promoted["id"]),
            (learning_id, "The runner read the mode from the wrong position.", "The file was never opened.",
             f'["{cited}"]', promoted["evidence_hash"], "active", "verify learned create", "project"))
        self.assertEqual(self.row("SELECT summary, body FROM learned WHERE id = ?", promoted["id"]),
                         ("The runner read the mode from the wrong position.",
                          "Root cause: The runner read the mode from the wrong position.\n\n"
                          "Ruled out: The file was never opened."))
        self.denied("DENIED_LEARNING_ALREADY_PROMOTED", self.learned, learning_id)
        self.denied("DENIED_RECORD_NOT_FOUND", self.learned, "l_missing")
        self.assertEqual(self.row("SELECT status FROM learning WHERE id = ?", learning_id), ("active",))

    def test_gotcha_promotion_revision_and_trace(self):
        learning_id = self.learning()["id"]
        learned_id = self.learned(learning_id)["id"]
        with self.assertRaises(KaizenDenied) as missing_plan:
            self.gotcha(learned_id, fix_plan_id="p_missing")
        self.assertEqual(missing_plan.exception.code, "DENIED_FIX_PLAN_NOT_FOUND")
        plan = scope_plan_authoring.create_plan(plan_payload())
        gotcha = self.gotcha(learned_id, fix_plan_id=plan["id"])
        self.assertEqual((gotcha["source_learned_id"], gotcha["fix_plan_id"]), (learned_id, plan["id"]))
        self.assertEqual(
            self.row("SELECT source_learned_id, fix_plan_id, status, source_command FROM gotcha WHERE id = ?",
                     gotcha["id"]),
            (learned_id, plan["id"], "active", "manage gotcha create"))
        self.denied("DENIED_LEARNED_ALREADY_PROMOTED", self.gotcha, learned_id)
        self.denied("DENIED_RECORD_NOT_FOUND", self.gotcha, "ld_missing")
        revised = manage_gotcha_records.revise_gotcha(
                      SimpleNamespace(
            id=gotcha["id"], status="resolved", summary="The fix landed.", operation="manage gotcha revise"),
                  )
        self.assertEqual((revised["revision_number"], revised["fix_plan_id"]), (2, plan["id"]))
        self.assertEqual(
            self.row("SELECT status, summary, current_revision_id FROM gotcha WHERE id = ?", gotcha["id"]),
            ("resolved", "The fix landed.", revised["revision_id"]))
        self.denied(
            "DENIED_STATUS_INVALID",
            manage_gotcha_records.revise_gotcha,
            SimpleNamespace(id=gotcha["id"], status="completed"),
        )
        self.denied(
            "DENIED_FIX_PLAN_NOT_FOUND",
            manage_gotcha_records.revise_gotcha,
            SimpleNamespace(id=gotcha["id"], fix_plan_id="p_missing"),
        )
        trace = task_records.learned_context(learned_id)["record"]
        self.assertEqual((trace["chain"]["learning"]["id"], trace["chain"]["gotcha"]["id"]),
                         (learning_id, gotcha["id"]))
        self.assertEqual(trace["narrative"],
                         "LEARNING: The command failed. -> LEARNED: The runner read the mode from the "
                         "wrong position. -> GOTCHA: The fix landed.")

    def test_status_read_projects_open_and_closed_plan_gotchas(self):
        learning_id = self.learning()["id"]
        learned_id = self.learned(learning_id)["id"]
        plan = scope_plan_authoring.create_plan(plan_payload())
        gotcha = self.gotcha(learned_id, fix_plan_id=plan["id"])
        status = glld_status.read_pipeline_status(self.fixture)
        self.assertEqual(status["counts"], {"open_gotchas": {"returned": 1, "total": 1},
                                            "closed_plan_gotchas": {"returned": 0, "total": 0}})
        record = status["sections"]["open_gotchas"][0]
        self.assertEqual((record["id"], record["learning_id"], record["source_learned_id"], record["fix_plan_id"]),
                         (gotcha["id"], learning_id, learned_id, plan["id"]))
        self.fixture.execute("UPDATE plans SET state = 'completed' WHERE id = ?", (plan["id"],))
        self.fixture.db.commit()
        status = glld_status.read_pipeline_status(self.fixture)
        self.assertEqual(status["counts"]["closed_plan_gotchas"], {"returned": 1, "total": 1})
        closed = status["sections"]["closed_plan_gotchas"][0]
        self.assertEqual((closed["id"], closed["fix_plan_state"]), (gotcha["id"], "completed"))
        self.assertIn("required_action", closed)
        manage_gotcha_records.revise_gotcha(SimpleNamespace(id=gotcha["id"], status="resolved"))
        status = glld_status.read_pipeline_status(self.fixture)
        self.assertEqual({name: counts["total"] for name, counts in status["counts"].items()},
                         {"open_gotchas": 0, "closed_plan_gotchas": 0})


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.adapt.blocker_records",
        "kaizen_components.blocker_support",
        "kaizen_components.db",
        "kaizen_components.denials",
        'kaizen_components.glld_promotion', 'kaizen_components.manage.gotcha_records', 'kaizen_components.verify.learned_records',
        "kaizen_components.glld_records",
        "kaizen_components.glld_evidence",
        "kaizen_components.glld_status",
        'kaizen_components.adapt.completion_authority', 'kaizen_components.adapt.plan_lifecycle', 'kaizen_components.plan_aggregate_records', 'kaizen_components.scope.plan_authoring',
        'kaizen_components.adapt.learning_records', 'kaizen_components.manage.gotcha_records', 'kaizen_components.task_records',
    ],
    "effect": "database",
}


if __name__ == "__main__":
    unittest.main()
