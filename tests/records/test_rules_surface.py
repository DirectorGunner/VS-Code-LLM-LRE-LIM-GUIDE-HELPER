"""Public rule/definition leaves parse, preserve inputs and dispatch shared services."""

import hashlib
import json
import unittest
from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine import bootstrap_maintenance, design_sync, item_authoring, item_sync
from kaizen_components.doctrine import item_layout, item_queries, publication_maintenance
from kaizen_components.doctrine.authored_hashes import envelope_sha256
from kaizen_components.doctrine.document_operations import render_document_marker
from kaizen_components.doctrine.exact_packets import packet_fields, render_packet
from kaizen_components.doctrine.publication_archive import operation_directory
from kaizen_components.manage import command_doc
from kaizen_components.savmi import help_text
from kaizen_components.manage import rules_service as manage_rules
from kaizen_components.manage import service as manage_service
from kaizen_components.savmi import parser
from kaizen_components.savmi.contract import LEAVES, VERBS
from tests.records.test_publication_engine import PublicationEngineChecks
from tests.test_portable_metadata import metadata


class RulesSurfaceChecks(PublicationEngineChecks):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(manage_rules, 'command_context', return_value=(self.root, self.config)))
        for module in (design_sync, item_authoring, item_sync, item_layout, publication_maintenance):
            self.enterContext(patch.object(module, "write_tx", self.fixture.write))
        self.enterContext(patch.object(item_queries, "read_retry", lambda operation: operation(self.fixture)))
        self.enterContext(patch.object(publication_maintenance, "read_retry", lambda operation: operation(self.fixture)))
        self.enterContext(patch.object(bootstrap_maintenance, "fetch_one", lambda sql, params=(): self.fixture.execute(sql, params).fetchone()))
        self.enterContext(patch.object(bootstrap_maintenance, "load_source_configuration", return_value=self.config))
        self.enterContext(patch.object(bootstrap_maintenance, "DATA_ROOT", self.root))

    def invoke(self, noun, verb, *flags, payload=None):
        words = ["manage", noun, verb, *flags, "--output_json"]
        if payload is not None:
            path = self.root / "request.json"
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            words += ["--input_json", str(path)]
        call = parser.parse(words)
        assert not isinstance(call, parser.HelpRequest)
        return manage_service.execute(call.leaf, call.options)

    def test_exact_six_verbs_help_catalogue_and_flag_groups(self):
        from kaizen_components.savmi.leaf_inputs import inputs_for

        for noun in ("rules", "definitions"):
            self.assertEqual(set(VERBS[("manage", noun)]), {"search", "return", "hash", "create", "edit", "sync"})
            for verb in VERBS[("manage", noun)]:
                leaf = LEAVES[("manage", noun, verb)]
                self.assertNotIn("--preview", leaf.flags)
                text = help_text.render_leaf("manage", noun, verb)
                self.assertIn(noun, text)
                self.assertNotIn("effect:", text)
        self.assertIn(f"{command_doc.DIRECTORY}/{command_doc.page_path('manage', 'rules')}", command_doc.render_tree())
        rule_fields = dict(inputs_for("manage", "rules", "edit").optional)
        definition_fields = dict(inputs_for("manage", "definitions", "edit").optional)
        self.assertIn("migration", rule_fields)
        self.assertNotIn("migration", definition_fields)
        self.assertNotIn("retire_archive_id", definition_fields)

    def test_search_and_return_literal_phrase_and_exact_revision(self):
        self.apply()
        query = self.item["body"].split()[0]
        result = self.invoke("rules", "search", "--query", query.upper())
        self.assertEqual(result["matches"][0]["revision_id"], self.item["id"])
        result = self.invoke("rules", "return", "--id", self.item["id"], "--state", "history")
        self.assertEqual(json.loads(json.dumps(result))["revision"]["body"], self.item["body"])
        category = self.item["metadata"]["categories"][0].upper()
        self.assertEqual(self.invoke("rules", "search", "--file", "docs/items.md", "--category", category)["matches"][0]["revision_id"], self.item["id"])
        self.assertEqual(self.invoke("rules", "search", "--file", "docs/absent.md")["matches"], [])

    def test_return_with_document_id_alone_answers_the_published_document(self):
        self.apply()
        before = list(self.fixture.db.iterdump())
        document = self.invoke("rules", "return", "--document_id", "widget_guidance")["document"]
        stored = self.fixture.execute(
            "SELECT r.id,r.path,r.file_sha256,r.revision_sha256,r.metadata_json,r.framing_json FROM doctrine_document d "
            "JOIN doctrine_document_revision r ON r.id=d.published_revision_id WHERE d.id=?", ("widget_guidance",)).fetchone()
        self.assertEqual((document["id"], document["path"], document["file_sha256"], document["revision_sha256"]), stored[:4])
        self.assertEqual((document["metadata"], document["framing"]), (json.loads(stored[4]), json.loads(stored[5])))
        self.assertEqual(document["file_sha256"], hashlib.sha256((self.root / document["path"]).read_bytes()).hexdigest())
        members = [list(row) for row in self.fixture.execute(
            "SELECT entity_id,item_revision_id FROM doctrine_membership WHERE document_revision_id=? ORDER BY position",
            (stored[0],))]
        self.assertEqual([[member["entity_id"], member["revision_id"]] for member in document["members"]], members)
        self.assertEqual(document["members"][0]["revision_id"], self.item["id"])
        for words in (("definitions", "return", "--document_id", "widget_guidance"),
                      ("rules", "return", "--document_id", "absent_document"),
                      ("rules", "return", "--document_id", "widget_guidance", "--state", "draft")):
            with self.subTest(words=words), self.assertRaises(KaizenDenied) as refused:
                self.invoke(*words)
            self.assertEqual(refused.exception.code, "DENIED_RULE_QUERY_DOCUMENT")
        self.assertEqual(list(self.fixture.db.iterdump()), before)

    def test_create_edit_and_return_keep_unpublished_wording_exact(self):
        body = "  A **Mixed CASE phrase**.\r\n\r\n[Link](https://example.invalid/one)  "
        request = {"request_id": "cli-create", "target": "item", "path": "docs/other.md",
            "document": metadata(document_id="other"), "item": {"body": body, "metadata": {"categories": ["all"]},
            "placement": {"document_id": "other", "display_id": "R-002", "order": 1}}}
        revision = self.invoke("rules", "create", payload=request)["revision"]
        self.assertEqual(revision["body"], body)
        self.assertFalse((self.root / "docs/other.md").exists())
        self.assertEqual(self.invoke("rules", "search", "--query", "mixed case phrase")["matches"], [])
        for query, sensitive, expected in (("mixed case phrase", False, 1), ("mixed case phrase", True, 0),
                                           ("Mixed CASE phrase", True, 1)):
            flags = ("--case_sensitive",) if sensitive else ()
            result = self.invoke("rules", "search", "--query", query, "--state", "draft", *flags)
            self.assertEqual(len(result["matches"]), expected)
        request["request_id"] = "cli-edit"
        request["item"] = {"entity_id": revision["entity_id"], "expected_revision_id": revision["id"], "body": body + "\n"}
        changed = self.invoke("rules", "edit", payload=request)["revision"]
        self.assertEqual(changed["body"], body + "\n")
        self.assertEqual(changed["previous_revision_id"], revision["id"])

    def test_apply_and_read_only_hash_use_shared_publication(self):
        result = self.invoke("rules", "create", "--apply", payload={"request_id": "cli-apply", "application": self.values})
        self.assertEqual(result["state"], "completed")
        before = list(self.fixture.db.iterdump())
        self.assertEqual(self.invoke("rules", "hash")["integrity"], "passed")
        self.assertEqual(list(self.fixture.db.iterdump()), before)
        with self.assertRaises(KaizenDenied):
            self.invoke("rules", "hash", payload={"request_id": "invalid"})

    def test_invalid_flags_and_ambiguous_return_refuse(self):
        for verb, flags in (("show", ()), ("search", ("--regex", "rule")), ("edit", ("--preview",))):
            with self.subTest(verb=verb), self.assertRaises(KaizenDenied):
                self.invoke("rules", verb, *flags)
        with self.assertRaises(KaizenDenied):
            self.invoke("rules", "return")

    def test_definitions_create_return_search_edit_and_hash(self):
        request = {"request_id": "definition", "target": "item", "path": "docs/definitions.md",
            "document": metadata(document_id="dictionary", kind="definitions"), "item": {
            "body": "An **exact** definition.\r\n", "term": "Mixed Word", "metadata": {"semantic_key": "mixed_word", "category": "general"},
            "placement": {"document_id": "dictionary", "display_id": "D-1", "order": 1}}}
        record = self.invoke("definitions", "create", payload=request)["revision"]
        self.assertEqual(self.invoke("definitions", "search", "--query", "mixed word", "--state", "draft")["matches"][0]["revision_id"], record["id"])
        self.assertEqual(self.invoke("definitions", "return", "--id", record["id"], "--state", "draft")["revision"]["body"], request["item"]["body"])
        request["request_id"] = "definition-edit"
        request["item"] = {"entity_id": record["entity_id"], "expected_revision_id": record["id"], "body": "Edited definition."}
        self.invoke("definitions", "edit", payload=request)
        self.assertEqual(self.invoke("definitions", "hash", "--state", "draft")["integrity"], "passed")

    def test_sync_each_noun_archives_individual_exact_items(self):
        for noun, kind in (("rules", "rule"), ("definitions", "definition")):
            body = "Supplied **exact** content.\r\n"
            fields = packet_fields(entity_id="supplied_" + kind, kind=kind, body=body, term="Word" if kind == "definition" else "",
                metadata={"categories": ["docs"]} if kind == "rule" else {"semantic_key": "word", "category": "general"},
                placement={"document_id": "supplied", "display_id": "ENTRY-1", "order": 1}, predecessor=None)
            raw = render_packet(kind, fields, body)
            path = self.root / (noun + ".md")
            path.write_bytes(raw)
            request = {"request_id": "sync-" + noun, "source_path": str(path), "path": "docs/" + noun + ".md",
                       "document": metadata(document_id=noun, kind=noun)}
            result = self.invoke(noun, "sync", payload=request)
            self.assertEqual(len(result["items"]), 1)
            revision = self.invoke(noun, "return", "--id", result["items"][0]["revision_id"], "--state", "draft")
            self.assertEqual(revision["revision"]["body"], body)
            self.assertEqual(path.read_bytes(), raw)
            self.assertEqual(self.fixture.execute("SELECT source_path FROM doctrine_sync_source WHERE request_id=?",
                                                  ("sync-" + noun,)).fetchone()[0], noun + ".md")
            self.assertTrue(self.invoke(noun, "sync", payload=request)["replayed"])

    def test_hash_repair_preserves_manual_edits_and_published_identity(self):
        self.apply()
        source = self.root / "docs/items.md"
        original = source.read_bytes()
        observed = b"Manual unpublished text\r\n"
        source.write_bytes(observed)
        import hashlib

        document = self.fixture.execute("SELECT id,published_revision_id FROM doctrine_document").fetchone()
        request = {"request_id": "repair", "repair": [{"document_id": document[0], "revision_id": document[1],
                                                       "observed_sha256": hashlib.sha256(observed).hexdigest()}]}
        self.assertEqual(self.invoke("rules", "hash")["integrity"], "failed")
        self.assertEqual(self.invoke("rules", "hash", "--apply", payload=request)["state"], "completed")
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual(self.recorded("repair", "docs/items.md"), observed)
        self.assertFalse((self.root / operation_directory("repair")).exists())
        self.assertEqual(self.fixture.execute("SELECT published_revision_id FROM doctrine_document").fetchone()[0], document[1])
        self.assertEqual(self.invoke("rules", "hash", "--apply", payload=request)["state"], "completed")

    def test_draft_save_refreshes_only_published_disclosure(self):
        self.apply()
        expected = (self.root / "AGENTS.md").read_bytes()
        (self.root / "AGENTS.md").write_bytes(b"stale output")
        request = {"request_id": "draft-with-refresh", "target": "item", "path": "docs/items.md", "document": metadata(),
            "item": {"entity_id": self.item["entity_id"], "expected_revision_id": self.item["id"], "body": "Unapproved replacement"}}
        result = self.invoke("rules", "edit", payload=request)
        self.assertEqual(result["disclosure"]["state"], "completed")
        self.assertEqual((self.root / "AGENTS.md").read_bytes(), expected)
        self.assertNotIn(b"Unapproved replacement", expected)

    def test_missing_sync_reports_no_template_and_renders_no_outputs(self):
        self.apply()
        with patch.object(publication_maintenance, "read_latest", return_value=None):
            status = publication_maintenance.disclosure_status(root=self.root, config=self.config)
            self.assertEqual((status["disclosure"], status["drift"]), ("no_template", [".gitattributes"]))
            result = bootstrap_maintenance.bootstrap_operation(check=False)
        self.assertEqual((result["disclosure"], result["state"]), ("no_template", "completed"))

    def test_template_drift_is_reported_against_the_synced_hash(self):
        self.apply()
        self.assertNotIn("template_drift", publication_maintenance.disclosure_status(root=self.root, config=self.config))
        (self.root / "docs/BOOTSTRAP.md").write_bytes(self.template + b"\nEdited after the sync.\n")
        status = publication_maintenance.disclosure_status(root=self.root, config=self.config)
        self.assertEqual((status["template_drift"]["path"], status["drift"]), ("docs/BOOTSTRAP.md", []))
        self.assertEqual(status["template_drift"]["synced_sha256"], hashlib.sha256(self.template).hexdigest())
        self.assertEqual(bootstrap_maintenance.readiness()["doctrine_template_drift"], status["template_drift"])

    def test_local_instruction_changes_and_absence_are_not_drift(self):
        self.apply()
        local = b"Current session context, independent of the bootstrap template.\n"
        for name in ("AGENTS.md", "CLAUDE.md"):
            (self.root / name).write_bytes(local)
        before = list(self.fixture.db.iterdump())
        self.assertEqual(bootstrap_maintenance.bootstrap_operation(check=True)["drift"], [])
        self.assertEqual(bootstrap_maintenance.readiness()["doctrine_drift"], [])
        for name in ("AGENTS.md", "CLAUDE.md"):
            self.assertEqual((self.root / name).read_bytes(), local)
            (self.root / name).unlink()
        self.assertEqual(bootstrap_maintenance.bootstrap_operation(check=True)["drift"], [])
        self.assertEqual(bootstrap_maintenance.readiness()["doctrine_drift"], [])
        self.assertEqual(list(self.fixture.db.iterdump()), before)
        self.assertFalse((self.root / "AGENTS.md").exists())
        self.assertFalse((self.root / "CLAUDE.md").exists())

    def test_other_outputs_stay_checked_and_explicit_render_restores_local_files(self):
        template = self.template + b'\n## Gemini\n<!-- kaizen-section {"targets": ["gemini"]} -->\n\nGemini context.\n'
        (self.root / "docs/BOOTSTRAP.md").write_bytes(template)
        self.sync_template("fixture")
        self.apply()
        expected = {name: (self.root / name).read_bytes() for name in ("AGENTS.md", "CLAUDE.md", "GEMINI.md")}
        for name in expected:
            (self.root / name).write_bytes(b"Locally changed\n")
        self.assertEqual(bootstrap_maintenance.bootstrap_operation(check=True)["drift"], ["GEMINI.md"])
        bootstrap_maintenance.bootstrap_operation(check=False)
        for name, content in expected.items():
            self.assertEqual((self.root / name).read_bytes(), content)
        self.assertEqual(bootstrap_maintenance.bootstrap_operation(check=True)["drift"], [])

    def test_draft_write_accepts_document_drift_and_reports_it(self):
        self.apply()
        source = self.root / "docs/items.md"
        observed = b"Manual unpublished text\r\n"
        source.write_bytes(observed)
        request = {"request_id": "draft-under-drift", "target": "item", "path": "docs/items.md", "document": metadata(),
            "item": {"entity_id": self.item["entity_id"], "expected_revision_id": self.item["id"], "body": "Drafted from the edited file"}}
        result = self.invoke("rules", "edit", payload=request)
        self.assertEqual(result["revision"]["body"], "Drafted from the edited file")
        self.assertEqual(result["disclosure"]["drift"], ["docs/items.md"])
        self.assertEqual(source.read_bytes(), observed)
        self.assertEqual(bootstrap_maintenance.bootstrap_operation(check=False)["drift"], ["docs/items.md"])
        self.assertEqual(source.read_bytes(), observed)

    def test_layout_and_design_kind_validation_reach_shared_writers(self):
        request = {"request_id": "renumber", "target": "number", "documents": {
            "widget_guidance": {"path": "docs/items.md", "metadata": metadata()}},
            "assignments": [{"entity_id": self.item["entity_id"], "expected_revision_id": self.item["id"], "display_id": "R-009"}]}
        record = self.invoke("rules", "edit", payload=request)["revisions"][0]
        self.assertEqual(record["entity_id"], self.item["entity_id"])
        self.assertEqual(record["body"], self.item["body"])
        with self.assertRaises(KaizenDenied):
            self.invoke("definitions", "create", "--apply", payload={"request_id": "wrong-noun", "application": self.values})

    def test_readiness_exposes_drift_without_writes(self):
        self.apply()
        (self.root / "docs/items.md").write_bytes(b"manual change")
        before = list(self.fixture.db.iterdump())
        result = publication_maintenance.disclosure_status(root=self.root, config=self.config)
        self.assertIn("docs/items.md", result["drift"])
        self.assertEqual(list(self.fixture.db.iterdump()), before)
        self.assertIn("docs/items.md", bootstrap_maintenance.bootstrap_operation(check=True)["drift"])

    def test_repair_rejects_stale_observed_fingerprint(self):
        self.apply()
        document = self.fixture.execute("SELECT id,published_revision_id FROM doctrine_document").fetchone()
        request = {"request_id": "stale-repair", "repair": [{"document_id": document[0], "revision_id": document[1],
                                                            "observed_sha256": "0" * 64}]}
        before = (self.root / "docs/items.md").read_bytes()
        with self.assertRaises(KaizenDenied):
            self.invoke("rules", "hash", "--apply", payload=request)
        self.assertEqual((self.root / "docs/items.md").read_bytes(), before)

    def test_rules_sync_retains_authorized_design_html_before_application(self):
        declared = metadata(document_id="design", kind="design-reference")
        raw = render_document_marker(declared) + b"<html><style>.card{color:red}</style><div class='card'>Design</div></html>"
        supplied = self.root / "supplied.html"
        supplied.write_bytes(raw)
        wrapper = {"operation": {"path": "docs/design.html", "metadata": declared, "content": raw.decode()},
                   "expected_revision_id": None, "expected_file_sha256": None}
        answer = self.authorize(items=[], documents=[{"document_id": "design", "operation_sha256": envelope_sha256(wrapper)}])
        application = {"items": [], "documents": [wrapper], "expected_heads": {},
                       "authorization": [{"qa_id": answer["id"], "content_hash": answer["content_hash"]}]}
        request = {"request_id": "design-sync", "source_path": str(supplied), "application": application}
        with self.assertRaises(KaizenDenied):
            self.invoke("definitions", "sync", "--apply", payload=request)
        result = self.invoke("rules", "sync", "--apply", payload=request)
        self.assertEqual(result["state"], "completed")
        self.assertEqual((self.root / "docs/design.html").read_bytes(), raw)
        self.assertEqual(self.fixture.execute("SELECT source_bytes FROM doctrine_sync_source WHERE request_id=?",
                                             ("design-sync/source",)).fetchone()[0], raw)
        self.assertEqual(self.fixture.execute("SELECT source_path FROM doctrine_sync_source WHERE request_id=?",
                                             ("design-sync/source",)).fetchone()[0], "supplied.html")


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(RulesSurfaceChecks(name) for name in RulesSurfaceChecks.__dict__ if name.startswith("test_"))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.manage.rules_service", "kaizen_components.manage.rule_surface",
                 "kaizen_components.manage.languages.english.english_rules", "kaizen_components.doctrine.item_queries",
                 "kaizen_components.doctrine.application_selection"],
}
