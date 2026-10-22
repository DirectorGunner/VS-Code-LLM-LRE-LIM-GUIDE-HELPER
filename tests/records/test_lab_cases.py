"""Lab-owned cases preserve advisory judging and do not create learning or blocker records."""

from datetime import datetime, timezone
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture, ROOT
from kaizen_components import db
from kaizen_components.improve import lab
from kaizen_components.improve import lab_cases
from kaizen_components.denials import KaizenDenied


class LabCaseChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(db, lab, lab_cases)
        self.addCleanup(self.fixture.close)

    def create(self, **fields):
        return lab_cases.create_lab_case({
            "title": "Fixture case", "summary": "Check the candidate response.", **fields,
        })

    def count(self, table):
        return self.fixture.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def test_create_return_retains_case_identity_fields_and_defaults(self):
        created = self.create(body="Use the declared vocabulary.", expected_json='{"answer": "yes"}',
                              path="user/fixture.json")
        row = lab_cases.return_lab_case(created["id"])["record"]
        self.assertTrue(row["id"].startswith("qe_"))
        self.assertEqual(row["content_hash"], created["content_hash"])
        self.assertEqual((row["category"], row["scope"], row["status"]), ("behavior", "project", "active"))
        self.assertEqual(row["fixture_path"], "user/fixture.json")
        self.assertEqual(row["expected_json"], '{"answer": "yes"}')
        self.assertEqual(row["body"], "Use the declared vocabulary.")
        self.assertEqual(lab_cases.search_lab_cases({})["records"], [row])
        for table in ("eval_runs", "verification_events", "improvement_proposals", "learning", "learned"):
            self.assertEqual(self.count(table), 0)

    def test_invalid_payload_has_no_record_effects(self):
        invalid = (
            {"title": ""}, {"summary": ""}, {"body": []}, {"expected_json": "{"},
            {"expected_json": {}}, {"category": []}, {"path": []}, {"scope": []},
            {"status": []}, {"blocker_id": "blk_unrelated"},
        )
        for fields in invalid:
            with self.subTest(fields=fields), self.assertRaises(KaizenDenied):
                self.create(**fields)
        self.assertEqual(self.count("eval_cases"), 0)

    def test_search_filters_before_limit_and_treats_wildcards_literally(self):
        wanted = self.create(title="Literal 10%_case", category="routing", status="inactive")
        self.create(title="Literal 1000case", category="routing")
        self.create(title="Unrelated case", category="format", status="inactive")
        result = lab_cases.search_lab_cases({"--query": "%_", "--limit": "1"})
        self.assertEqual([row["id"] for row in result["records"]], [wanted["id"]])
        result = lab_cases.search_lab_cases({"category": "routing", "--status": "inactive", "--limit": 1})
        self.assertEqual([row["id"] for row in result["records"]], [wanted["id"]])
        self.assertEqual(result["count"], 1)
        self.assertEqual(lab_cases.search_lab_cases({"--query": "absent"})["count"], 0)

    def test_invalid_limits_and_missing_id_give_actionable_denials(self):
        for limit in (0, -1, 1001, "wrong", None, True, 1.5):
            with self.subTest(limit=limit), self.assertRaises(KaizenDenied) as caught:
                lab_cases.search_lab_cases({"--limit": limit})
            self.assertEqual(caught.exception.code, "DENIED_LIMIT_INVALID")
            self.assertIn("1000", caught.exception.fields["required_action"])
        with self.assertRaises(KaizenDenied) as caught:
            lab_cases.return_lab_case("qe_missing")
        self.assertEqual(caught.exception.code, "DENIED_RECORD_NOT_FOUND")
        self.assertIn("improve lab_case", caught.exception.fields["required_action"])

    def test_judge_uses_lab_cases_and_keeps_owner_pair_separate(self):
        self.create(category="routing", expected_json='{"rubric": "expected"}')
        self.create(category="routing", body="Body rubric.")
        self.create(category="other", body="Unused rubric.")
        proposal = lab.add_proposal({
            "contract": "contract", "title": "Candidate", "summary": "Choose the declared route.",
            "body": "Candidate response.",
        })
        priorities = list(lab.PRIORITY_RANK)
        lab.record_verdict({"id": proposal["id"], "verdict": "no", "priority": priorities[-1]})
        before = lab.read_proposal(proposal["id"])["record"]
        backend = object()
        with patch("kaizen_components.backends.get_text_backend", return_value=backend):
            with patch("kaizen_components.model_ops.judge_candidate", side_effect=[
                {"verdict": {"verdict": "yes", "priority": priorities[-1]}},
                {"verdict": {"verdict": "yes", "priority": priorities[0]}},
            ]) as judge:
                result = lab.lab_evaluate({"contract": "contract", "category": "routing"})
        self.assertEqual(result["cases"], 2)
        self.assertEqual(result["evaluated"], 1)
        self.assertTrue(result["advisory"])
        self.assertEqual({call.args[1] for call in judge.call_args_list},
                         {'{"rubric": "expected"}', "Body rubric."})
        self.assertTrue(all(call.args[0] is backend for call in judge.call_args_list))
        after = lab.read_proposal(proposal["id"])["record"]
        for key in ("status", "verdict", "priority", "body"):
            self.assertEqual(after[key], before[key])
        self.assertEqual((after["judge_verdict"], after["judge_priority"]), ("yes", priorities[0]))
        for table in ("eval_runs", "verification_events", "learning", "learned"):
            self.assertEqual(self.count(table), 0)

    def test_empty_case_judge_denial_points_to_lab_case_creation(self):
        with patch("kaizen_components.backends.get_text_backend", return_value=object()):
            with self.assertRaises(KaizenDenied) as caught:
                lab.lab_evaluate({"contract": "contract"})
        self.assertEqual(caught.exception.code, "DENIED_NO_LAB_CASES")
        self.assertIn("improve lab_case create", caught.exception.fields["required_action"])

    def test_case_set_reports_lab_case_key_and_retains_exemplar_counts(self):
        self.create(category="routing")
        allocation = ROOT / "work" / (
            datetime.now(timezone.utc).strftime("%Y%m%d%H%M") + "_lab_case_test_fixtures")
        allocation.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: allocation.rmdir() if allocation.exists() and not any(allocation.iterdir()) else None)
        with tempfile.TemporaryDirectory(dir=allocation, prefix="case-") as temporary:
            with patch.object(lab, "REPORT_ROOT", Path(temporary)):
                result = lab.assemble_case_set(SimpleNamespace(contract="contract", category="routing", limit=10))
            report = Path(temporary, "lab-caseset-contract.md").read_text(encoding="utf-8")
        self.assertEqual(result["lab_cases"], 1)
        self.assertNotIn("eval_cases", result)
        self.assertEqual((result["exemplars"], result["active_gotchas"]), (0, 0))
        self.assertIn("Lab cases: 1", report)
        self.assertIn("## Lab cases", report)
        self.assertIn("## LEARNED exemplars", report)
        self.assertIn("## Active GOTCHAs", report)


if __name__ == "__main__":
    unittest.main()


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "subjects": ["kaizen_components.improve.lab_cases", "kaizen_components.improve.lab"],
    "effect": "database",
}
