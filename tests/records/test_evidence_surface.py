"""Evidence commands preserve domain bindings through parsing, loading, dispatch and help."""

from contextlib import ExitStack
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from records_fixture import ROOT, RecordsFixture
from kaizen_components import db, task_records
from kaizen_components import blocker_evaluations
from kaizen_components.verify import delegation_check
from kaizen_components.manage import evidence_history
from kaizen_components import intake_records
import kaizen_components.improve.blocker_evaluations as improve_blocker_evaluations
import kaizen_components.verify.source_checks as verify_source_checks
import kaizen_components.adapt.source_records as adapt_source_records
import kaizen_components.manage.intake_records as manage_intake_records
from kaizen_components.improve import lab_cases
from kaizen_components.manage import reports
from kaizen_components import research_evidence
from kaizen_components import verification_receipts
import kaizen_components.verify.research_records as verify_research_records
import kaizen_components.verify.source_records as verify_source_records
import kaizen_components.verify.delegation_records as verify_delegation_records
from kaizen_components.denials import KaizenDenied
from kaizen_components.adapt import service as adapt_service
from kaizen_components.savmi import contract
from kaizen_components.savmi import help_text
from kaizen_components.improve import service as improve_service
from kaizen_components.manage import service as manage_service
from kaizen_components.savmi import parser
from kaizen_components.scope import service as scope_service
from kaizen_components.verify import service as verify_service


SERVICES = {"adapt": adapt_service, "improve": improve_service, "manage": manage_service, "verify": verify_service}
GATED_NOUNS = (("manage", "intake"), ("adapt", "source"), ("verify", "source"))
HANDLERS = {
    "blocker_create": (improve_blocker_evaluations, 'record_blocker_evaluation'),
    "blocker_search": (improve_blocker_evaluations, 'search_blocker_evaluations'),
    "blocker_return": (improve_blocker_evaluations, 'return_blocker_evaluation'),
    "case_create": (lab_cases, "create_lab_case"),
    "case_search": (lab_cases, "search_lab_cases"),
    "case_return": (lab_cases, "return_lab_case"),
    "receipt_search": (evidence_history, "search_evidence"),
    "receipt_return": (evidence_history, "read_evidence"),
    "research_record": (verify_research_records, 'record_research_evidence'),
    "source_record": (verify_source_records, 'record_source_conformance'),
    "source_check": (verify_source_checks, 'source_check'),
    "source_conform": (adapt_source_records, 'conform_read'),
    "source_submit": (adapt_source_records, 'submit_candidate'),
    "intake_stage": (manage_intake_records, 'stage_object'),
    "intake_admit": (manage_intake_records, 'admit_object'),
    "delegation_record": (verify_delegation_records, 'record_delegation_review'),
    "delegation_check": (delegation_check, "check_delegation"),
}


class EvidenceDispatchChecks(unittest.TestCase):
    def setUp(self):
        allocation = ROOT / "work" / (datetime.now(timezone.utc).strftime("%Y%m%d%H%M") + "_evidence_surface_test_fixtures")
        allocation.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: allocation.rmdir() if allocation.exists() and not any(allocation.iterdir()) else None)
        temporary = tempfile.TemporaryDirectory(dir=allocation, prefix="case-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def invoke(self, words, target=None, args=(), payload=None, denial=None):
        argv = [*words, "--output_json"]
        if payload is not None:
            path = self.root / "payload.json"
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            argv += ["--input_json", str(path)]
        with ExitStack() as stack:
            handlers = {key: stack.enter_context(patch.object(module, name, return_value={"handler": key}))
                        for key, (module, name) in HANDLERS.items()}
            if denial:
                with self.assertRaises(KaizenDenied) as refused:
                    invocation = parser.parse(argv)
                    SERVICES[invocation.leaf.family].execute(invocation.leaf, invocation.options)
                self.assertEqual(refused.exception.code, denial)
            else:
                invocation = parser.parse(argv)
                result = SERVICES[invocation.leaf.family].execute(invocation.leaf, invocation.options)
                self.assertEqual(result, {"handler": target})
                handlers[target].assert_called_once_with(*args)
            for key, handler in handlers.items():
                if denial or key != target:
                    handler.assert_not_called()

    def test_blocker_creation_keeps_occurrence_revision_and_snapshot_bindings(self):
        payload = {"blocker_id": "b_selected", "expected_event_id": "be_current", "task_revision_id": "tr_exact",
                   "question": "Does the reproduction succeed?", "method": "Run the bounded reproduction.",
                   "subjects": [{"path": "package/subject.py", "sha256": "a" * 64}],
                   "observations": "Observed café output.", "findings": "The failure remains reproducible.",
                   "evidence": [{"path": "work/output.txt", "sha256": "b" * 64}]}
        for optional in ({}, {"limitations": "One platform only.", "previous_evaluation_id": "bev_prior"}):
            with self.subTest(optional=optional):
                supplied = {**payload, **optional}
                self.invoke(["improve", "blocker_eval", "create"], "blocker_create", (supplied,), supplied)

    def test_blocker_search_and_return_use_the_selected_anchor_and_integer_limit(self):
        self.invoke(["improve", "blocker_eval", "search", "--id", "b_selected", "--limit", "7"],
                    "blocker_search", ("b_selected", 7))
        self.invoke(["improve", "blocker_eval", "search", "--id", "b_selected"],
                    "blocker_search", ("b_selected", 50))
        self.invoke(["improve", "blocker_eval", "return", "--id", "bev_selected"],
                    "blocker_return", ("bev_selected",))

    def test_lab_creation_keeps_required_summary_and_json_encoded_expectations(self):
        payload = {"title": "Unicode rubric", "summary": "A required case description.", "body": "Details.",
                   "category": "regression", "scope": "lab", "status": "active", "path": "fixtures/case.json",
                   "expected_json": '{"text": "café", "accepted": false}'}
        self.invoke(["improve", "lab_case", "create"], "case_create", (payload,), payload)

    def test_lab_search_preserves_filters_and_return_preserves_case_identity(self):
        self.invoke(["improve", "lab_case", "search", "--query", "rubric %_", "--status", "active", "--limit", "7"],
                    "case_search", ({"--query": "rubric %_", "--status": "active", "--limit": "7", "--output_json": True},))
        self.invoke(["improve", "lab_case", "return", "--id", "qe_selected"], "case_return", ("qe_selected",))

    def test_research_accepts_evidence_or_evidence_path_payloads_without_dropping_revision(self):
        for material in ({"evidence": [{"source": "paper", "section": "3"}]}, {"evidence_paths": ["work/research.txt"]}):
            with self.subTest(material=material):
                payload = {"research_revision_id": "pr_exact", "summary": "Research observation.", **material}
                self.invoke(["verify", "research", "record"], "research_record", (payload,), payload)

    def test_source_and_intake_verbs_answer_under_development_before_any_domain_handler(self):
        payload = {"store_id": "cs_selected", "object_key": "youtube/video/generated/en", "generation": 2}
        for family, area in GATED_NOUNS:
            for verb in contract.VERBS[(family, area)]:
                with self.subTest(leaf=f"{family} {area} {verb}"):
                    self.invoke([family, area, verb], denial="DENIED_UNDER_DEVELOPMENT")
                    self.invoke([family, area, verb], payload=payload, denial="DENIED_UNDECLARED_FLAG")

    def test_adapt_source_reads_name_the_scope_source_route(self):
        area_page = " ".join(help_text.render("adapt", "source", None).split())
        for verb in ("search", "return"):
            with self.subTest(verb=verb):
                invocation = parser.parse(["adapt", "source", verb, "--output_json"])
                with self.assertRaises(KaizenDenied) as refused:
                    adapt_service.execute(invocation.leaf, invocation.options)
                self.assertEqual(refused.exception.code, "DENIED_UNDER_DEVELOPMENT")
                self.assertIn(f"`scope source {verb}`", refused.exception.fields["required_action"])
                self.assertIn(f"scope source {verb}", area_page)

    def test_scope_source_search_and_return_read_a_recorded_source(self):
        fixture = RecordsFixture(db, task_records)
        self.addCleanup(fixture.close)
        payload = {"source_id": "replacement-route", "authority_tier": "official_docs",
                   "url_or_repository": "https://example.invalid/replacement-route",
                   "summary": "A source read through scope."}
        path = self.root / "source.json"
        path.write_text(json.dumps(payload), encoding="utf-8")

        def run(*words):
            invocation = parser.parse([*words, "--output_json"])
            return scope_service.execute(invocation.leaf, invocation.options)

        created = run("scope", "source", "assess", "--input_json", str(path))
        self.assertEqual((created["status"], created["source_id"]), ("OK", "replacement-route"))
        found = run("scope", "source", "search", "--query", "replacement-route")
        self.assertEqual([row["id"] for row in found["records"]], [created["id"]])
        returned = run("scope", "source", "return", "--id", created["id"])
        self.assertEqual({key: returned["record"][key] for key in payload}, payload)

    def test_delegation_record_preserves_review_and_check_keeps_both_ids(self):
        payload = {"summary": "Bound review.", "review": {"kind": "delegation-review", "assignment_id": "da_exact",
                   "result_id": "dr_exact", "checks": [{"path": "work/check.txt", "sha256": "d" * 64}]},
                   "conclusion": "PASS", "findings": ["The selected result meets the assignment."], "remedies": []}
        self.invoke(["verify", "delegation", "record"], "delegation_record", (payload,), payload)
        self.invoke(["verify", "delegation", "check", "--id", "dr_exact"],
                    "delegation_check", ("dr_exact", "qv_exact"), {"verification_id": "qv_exact"})
        self.invoke(["verify", "delegation", "check", "--id", "dr_exact"], "delegation_check", ("dr_exact", None))

    def test_manage_search_keeps_literal_query_kind_limit_and_all_archive_id_prefixes(self):
        self.invoke(["manage", "evidence", "search", "--query", "literal %_", "--kind", "run", "--limit", "7"],
                    "receipt_search", ("literal %_", "run", 7))
        self.invoke(["manage", "evidence", "search"], "receipt_search", (None, None, 50))
        for anchor in ("qv_receipt", "qe_case", "qr_orphan"):
            with self.subTest(anchor=anchor):
                self.invoke(["manage", "evidence", "return", "--id", anchor], "receipt_return", (anchor,))

    def test_missing_anchors_and_invalid_limits_refuse_before_any_domain_handler(self):
        for route in ("improve blocker_eval search", "improve blocker_eval return", "improve lab_case return",
                      "manage evidence return", "verify delegation check"):
            with self.subTest(route=route):
                self.invoke(route.split(), denial="DENIED_ID_REQUIRED")
        for route in (["improve", "blocker_eval", "search", "--id", "b_selected"], ["manage", "evidence", "search"]):
            for limit in ("0", "invalid"):
                with self.subTest(route=route, limit=limit):
                    self.invoke([*route, "--limit", limit], denial="DENIED_FLAG_VALUE_INVALID")


class EvidenceHelpChecks(unittest.TestCase):
    def body_fields(self, family, area, verb):
        request = parser.parse([family, area, verb, "--help"])
        self.assertIsInstance(request, parser.HelpRequest)
        page = help_text.render(request.family, request.area, request.verb)
        body = page.split("\n  required:\n", 1)[1]
        required, _, optional = body.partition("\n  optional:\n")
        fields = lambda text: set(re.findall(r"^ {4}([a-z][a-z_0-9]*) {2,}", text, re.MULTILINE))
        return fields(required), fields(optional), " ".join(page.split())

    def test_blocker_help_requires_binding_and_evidence_but_limits_are_optional(self):
        required, optional, page = self.body_fields("improve", "blocker_eval", "create")
        self.assertEqual(required, {"blocker_id", "expected_event_id", "task_revision_id", "question", "method",
                                    "subjects", "observations", "findings", "evidence"})
        self.assertEqual(optional, {"limitations", "previous_evaluation_id"})
        self.assertIn("does not execute checks", page)
        self.assertIn("A reopened blocker requires a new investigation", page)

    def test_lab_help_requires_summary_and_research_help_allows_evidence_path_alternative(self):
        required, optional, _ = self.body_fields("improve", "lab_case", "create")
        self.assertEqual(required, {"title", "summary"})
        self.assertIn("expected_json", optional)
        required, optional, page = self.body_fields("verify", "research", "record")
        self.assertEqual(required, {"research_revision_id", "summary"})
        self.assertTrue({"evidence", "evidence_paths"}.issubset(optional))
        self.assertNotIn("artifact_ids", optional)
        self.assertIn("required unless evidence_paths is nonempty", page)

    def test_delegation_help_publishes_review_binding_fields(self):
        required, optional, page = self.body_fields("verify", "delegation", "record")
        self.assertEqual(required, {"summary", "review"})
        self.assertIn("evidence_paths", optional)
        self.assertNotIn("artifact_ids", optional)
        self.assertIn("does not execute the named checks", page)

    def test_source_and_intake_help_publishes_only_global_flags_and_no_payload(self):
        payload_flag = help_text.surface_flag("--input_json")
        for family, area in GATED_NOUNS:
            area_page = " ".join(help_text.render(family, area, None).split())
            self.assertIn("every invocation answers DENIED_UNDER_DEVELOPMENT", area_page)
            for verb in contract.VERBS[(family, area)]:
                with self.subTest(leaf=f"{family} {area} {verb}"):
                    self.assertEqual(contract.LEAVES[(family, area, verb)].flags, contract.GLOBAL_BOOL_FLAGS)
                    request = parser.parse([family, area, verb, "--help"])
                    self.assertIsInstance(request, parser.HelpRequest)
                    page = help_text.render(request.family, request.area, request.verb)
                    self.assertNotIn(payload_flag, page)
                    self.assertNotIn("\n  required:\n", page)

    def test_removed_verify_nouns_have_no_parser_or_help_route(self):
        page = help_text.render_family("verify")
        for area in ("impact", "eval", "proof"):
            with self.subTest(area=area):
                with self.assertRaises(KaizenDenied) as refused:
                    parser.parse(["verify", area, "--help"])
                self.assertEqual(refused.exception.code, "DENIED_UNKNOWN_AREA")
                self.assertNotIn(area, refused.exception.fields["allowed"])
                self.assertNotRegex(page, rf"(?m)^\s*{area}(?:\s|$)")
        with self.assertRaises(KaizenDenied) as refused:
            parser.parse(["manage", "evidence", "record"])
        self.assertEqual(refused.exception.code, "DENIED_UNKNOWN_VERB")


class EvidenceReportChecks(unittest.TestCase):
    def test_inventory_kinds_select_receipts_and_cases_and_reject_other_names(self):
        for kind, table in (("evidence", "verification_events"), ("lab_case", "eval_cases")):
            with self.subTest(kind=kind):
                selected = reports._kind({"kind": kind})
                self.assertEqual(reports.REPORT_MAP[selected], table)
        for kind in ("proof", "eval"):
            with self.assertRaises(KaizenDenied) as refused:
                reports._kind({"kind": kind})
            self.assertEqual(refused.exception.code, "DENIED_REPORT_KIND_INVALID")

    def test_severity_and_actionability_filters_apply_only_to_evidence(self):
        conditions, params = reports._filters({"severity": "high", "actionability": "actionable"},
                                              "evidence", "verification_events")
        self.assertEqual(conditions, ["severity = ?", "actionability = ?"])
        self.assertEqual(params, ["high", "actionable"])
        for kind, table in reports.REPORT_MAP.items():
            if kind == "evidence":
                continue
            for field in ("severity", "actionability"):
                with self.subTest(kind=kind, field=field), self.assertRaises(KaizenDenied) as refused:
                    reports._filters({"query": "bounded", field: "high"}, kind, table)
                self.assertEqual(refused.exception.code, "DENIED_FILTER_UNSUPPORTED")
                self.assertEqual(refused.exception.fields["field"], field)
                self.assertIn("evidence kind only", refused.exception.fields["required_action"])


if __name__ == "__main__":
    unittest.main()

KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        'kaizen_components.adapt.source_records',
        'kaizen_components.manage.intake_records',
        'kaizen_components.verify.source_records',
    ],
    "effect": "database",
}
