"""manage bootstrap sync: plan reports the sections and a confirmation hash without writing, apply
records one immutable generation on that hash or on an owner Scope answer carrying the selection
block and then refreshes the outputs, and search and return serve the generations."""

import hashlib
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import plan_aggregate_records as plans
from kaizen_components.scope import plan_qa_records as qa
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine import bootstrap_sync
from tests.test_bootstrap_template import FIXTURE

NAMESPACE = "fixture"
MARKERS = (b"<!-- kaizen-section {\"targets\": [\"all\"]} -->\n", b"<!-- kaizen-section {\"targets\": [\"agents\"]} -->\n",
           b"<!-- kaizen-section {\"targets\": [\"claude\"]} -->\n")


class BootstrapSyncChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(bootstrap_sync, adapt_completion_authority, adapt_plan_lifecycle, plans,
                                      scope_plan_authoring, qa)
        self.addCleanup(self.fixture.close)
        temporary = tempfile.TemporaryDirectory(prefix="bootstrap-sync-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "docs").mkdir()
        self.template = self.root / "docs" / "BOOTSTRAP.md"
        self.template.write_bytes(FIXTURE)
        self.refreshes = []

    def refresh(self):
        self.refreshes.append(1)
        return {"disclosure": "refreshed"}

    def plan(self):
        return bootstrap_sync.plan_sync(root=self.root, namespace_id=NAMESPACE)

    def apply(self, **values):
        return bootstrap_sync.apply_sync(root=self.root, namespace_id=NAMESPACE, refresh=self.refresh, **values)

    def authorize(self, block, decision="approved", answered_by="owner"):
        plan = scope_plan_authoring.create_plan(plan_payload())
        question = qa.add_question(SimpleNamespace(id=plan["id"], body="Sync this template?\n\n" + block,
                                   body_file=None, expected_record_revision_id=plan["revision_id"]))
        answer = qa.answer_question(SimpleNamespace(id=question["id"], body="Approved as specified.", body_file=None,
            expected_content_hash=question["content_hash"], expected_record_revision_id=plan["revision_id"],
            answered_by=answered_by, decision=decision))
        return [{"qa_id": answer["id"], "content_hash": answer["content_hash"]}]

    def test_plan_reports_sections_outputs_and_hash_without_writing(self):
        before = list(self.fixture.db.iterdump())
        planned = self.plan()
        self.assertEqual(planned["template"], {"path": "docs/BOOTSTRAP.md", "sha256": hashlib.sha256(FIXTURE).hexdigest()})
        self.assertEqual([(s["ordinal"], s["heading"], s["targets"]) for s in planned["sections"]], [
            (0, "", ["all"]), (1, "Shared", ["all"]), (2, "Agents only", ["agents"]), (3, "Claude only", ["claude"]),
            (4, "Unmarked", ["all"]), (5, "Loaded on condition", ["all"])])
        self.assertEqual(planned["outputs"], ["AGENTS.md", "CLAUDE.md"])
        self.assertEqual(len(planned["confirm_plan"]), 64)
        self.assertTrue(planned["selection"].startswith("```kaizen-selection\n"))
        self.assertEqual(self.plan(), planned)
        self.assertEqual(list(self.fixture.db.iterdump()), before)

    def test_direct_apply_records_one_generation_and_refreshes(self):
        planned = self.plan()
        applied = self.apply(confirm_plan=planned["confirm_plan"].upper())
        self.assertEqual((applied["authorization_kind"], applied["authorization_ref"], applied["section_count"],
                          applied["outputs"], applied["disclosure"]),
                         ("direct", planned["confirm_plan"], 6, ["AGENTS.md", "CLAUDE.md"], {"disclosure": "refreshed"}))
        self.assertEqual(self.refreshes, [1])
        record = bootstrap_sync.return_sync(namespace_id=NAMESPACE)["record"]
        self.assertEqual((record["sync_id"], record["file_sha256"], record["section_count"]),
                         (applied["sync_id"], planned["template"]["sha256"], 6))
        self.assertEqual(record["content"], FIXTURE.decode("utf-8"))
        expected = FIXTURE
        for marker in MARKERS:
            expected = expected.replace(marker, b"")
        self.assertEqual(b"".join(s["body"].encode("utf-8") for s in record["sections"]), expected)
        self.assertEqual([s["targets"] for s in record["sections"]], [["all"], ["all"], ["agents"], ["claude"], ["all"], ["all"]])
        self.assertEqual(record["sections"][2]["body_sha256"], hashlib.sha256(b"## Agents only\n\nAgents text.\n\n").hexdigest())
        named = bootstrap_sync.return_sync(namespace_id=NAMESPACE, identifier=applied["sync_id"])["record"]
        self.assertEqual(named, record)
        listed = bootstrap_sync.search_syncs(namespace_id=NAMESPACE)
        self.assertEqual([(r["sync_id"], r["section_count"], r["authorization_kind"]) for r in listed["records"]],
                         [(applied["sync_id"], 6, "direct")])
        self.assertEqual(listed["count"], 1)
        self.assertEqual(bootstrap_sync.search_syncs(namespace_id=NAMESPACE, query=applied["sync_id"][-6:])["count"], 1)
        self.assertEqual(bootstrap_sync.search_syncs(namespace_id=NAMESPACE, query="nomatch")["records"], [])
        self.assertEqual(bootstrap_sync.search_syncs(namespace_id="other")["records"], [])
        second = self.apply(confirm_plan=planned["confirm_plan"])
        self.assertEqual(bootstrap_sync.return_sync(namespace_id=NAMESPACE)["record"]["sync_id"], second["sync_id"])
        self.assertEqual(bootstrap_sync.search_syncs(namespace_id=NAMESPACE, limit=1)["count"], 1)

    def test_stale_or_missing_confirmation_writes_nothing(self):
        planned = self.plan()
        before = list(self.fixture.db.iterdump())
        with self.assertRaises(KaizenDenied) as denied:
            self.apply(confirm_plan="a" * 64)
        self.assertEqual((denied.exception.code, denied.exception.fields["confirm_plan"]),
                         ("DENIED_BOOTSTRAP_SYNC", planned["confirm_plan"]))
        for values in ({}, {"confirm_plan": planned["confirm_plan"], "authorization": []}, {"confirm_plan": 7}):
            with self.subTest(values=values), self.assertRaises(KaizenDenied):
                self.apply(**values)
        self.template.write_bytes(FIXTURE + b"\nChanged.\n")
        with self.assertRaises(KaizenDenied) as denied:
            self.apply(confirm_plan=planned["confirm_plan"])
        self.assertEqual(denied.exception.fields["reason"], "confirm_plan differs from the current plan")
        self.assertEqual(list(self.fixture.db.iterdump()), before)
        self.assertEqual(self.refreshes, [])

    def test_scope_answer_carrying_the_selection_block_applies(self):
        planned = self.plan()
        authorization = self.authorize(planned["selection"])
        applied = self.apply(authorization=authorization)
        self.assertEqual((applied["authorization_kind"], applied["authorization_ref"]), ("scope", authorization[0]["qa_id"]))
        self.assertEqual(self.refreshes, [1])
        record = bootstrap_sync.return_sync(namespace_id=NAMESPACE)["record"]
        self.assertEqual((record["authorization_kind"], record["authorization_ref"], record["request_sha256"]),
                         ("scope", authorization[0]["qa_id"], planned["confirm_plan"]))

    def test_mismatched_rejected_or_stale_scope_answers_deny(self):
        planned = self.plan()
        other = bootstrap_sync.selection_block(namespace_id=NAMESPACE, path="docs/BOOTSTRAP.md", sha256="b" * 64)
        cases = {
            "other file": self.authorize(other),
            "rejected": self.authorize(planned["selection"], decision="rejected"),
            "no block": self.authorize("Sync without a block."),
            "two answers": self.authorize(planned["selection"]) + self.authorize(planned["selection"]),
            "wrong hash": [{"qa_id": self.authorize(planned["selection"])[0]["qa_id"], "content_hash": "c" * 64}],
        }
        for label, authorization in cases.items():
            with self.subTest(label=label), self.assertRaises(KaizenDenied) as denied:
                self.apply(authorization=authorization)
            self.assertEqual(denied.exception.code, "DENIED_BOOTSTRAP_SYNC")
        authorization = self.authorize(planned["selection"])
        self.template.write_bytes(FIXTURE + b"\nChanged.\n")
        with self.assertRaises(KaizenDenied) as denied:
            self.apply(authorization=authorization)
        self.assertEqual(denied.exception.fields["reason"], "selection differs from the current template")
        self.assertEqual(self.refreshes, [])
        with self.assertRaises(KaizenDenied) as denied:
            bootstrap_sync.return_sync(namespace_id=NAMESPACE)
        self.assertEqual(denied.exception.code, "DENIED_BOOTSTRAP_SYNC")
        with self.assertRaises(KaizenDenied) as denied:
            bootstrap_sync.return_sync(namespace_id=NAMESPACE, identifier="bs_missing")
        self.assertEqual(denied.exception.code, "DENIED_RECORD_NOT_FOUND")

    def test_missing_or_malformed_template_denies_the_plan(self):
        self.template.write_bytes(FIXTURE.replace(b"<!-- /kaizen-disclosure -->\n", b""))
        with self.assertRaises(KaizenDenied) as denied:
            self.plan()
        self.assertEqual(denied.exception.code, "DENIED_BOOTSTRAP_TEMPLATE")
        self.template.unlink()
        with self.assertRaises(KaizenDenied) as denied:
            self.plan()
        self.assertEqual((denied.exception.code, denied.exception.fields["reason"]),
                         ("DENIED_BOOTSTRAP_SYNC", "template is missing"))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.doctrine.bootstrap_sync"],
}


if __name__ == "__main__":
    unittest.main()
