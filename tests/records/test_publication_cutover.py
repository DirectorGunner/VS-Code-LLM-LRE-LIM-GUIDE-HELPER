"""Mixed corpus and template change together through exact authorization and recoverable files."""

from copy import deepcopy
import hashlib
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine import item_drafts, publication_cutover as cutover, publication_engine as engine
from kaizen_components.doctrine import bootstrap_sync
from kaizen_components.doctrine.authored_hashes import envelope_sha256
from kaizen_components.doctrine.publication_journal import publication
from kaizen_components.doctrine.item_store import read_revision
from kaizen_components.scope import plan_qa_records as qa
from tests.records.test_rules_surface import RulesSurfaceChecks
from tests.test_portable_metadata import metadata


class PublicationCutoverChecks(RulesSurfaceChecks):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(cutover, "write_tx", self.fixture.write))
        definition = item_drafts.save_draft({"request_id": "cutover-definition", "body": "Exact **definition**.\r\n",
            "term": "Term", "metadata": {"semantic_key": "term", "category": "general"},
            "placement": {"document_id": "dictionary", "display_id": "D-1", "order": 1}},
            kind="definition", namespace_id="fixture", audience="project")["revision"]
        selection = {"entity_id": definition["entity_id"], "revision_id": definition["id"], "revision_sha256": definition["revision_sha256"]}
        changed = item_drafts.save_draft({"request_id": "cutover-reference", "entity_id": self.item["entity_id"],
            "expected_revision_id": self.item["id"], "body": self.item["body"], "placement": self.item["placement"],
            "metadata": self.item["metadata"] | {"references": [{"entity_id": definition["entity_id"]}]}},
            kind="rule", namespace_id="fixture", audience="project")["revision"]
        rule = {"entity_id": changed["entity_id"], "revision_id": changed["id"], "revision_sha256": changed["revision_sha256"]}
        self.document["operation"]["members"] = [rule]
        dictionary = {"operation": {"path": "docs/dictionary.md", "metadata": metadata(document_id="dictionary", kind="definitions"),
            "framing": [{"document_metadata": True}, {"entity_id": definition["entity_id"]}], "members": [selection]},
            "expected_revision_id": None, "expected_file_sha256": None}
        documents = [self.document, dictionary]
        exact = [{"document_id": value["operation"]["metadata"]["document_id"], "operation_sha256": envelope_sha256(value)} for value in documents]
        answer = self.authorize(items=[rule, selection], documents=exact)
        self.candidate = {"application": {"items": [rule, selection], "documents": documents,
            "expected_heads": {changed["entity_id"]: None, definition["entity_id"]: None},
            "authorization": [{"qa_id": answer["id"], "content_hash": answer["content_hash"]}]}}

    def run_cutover(self):
        return self.invoke("rules", "edit", "--apply", payload={"request_id": "cutover", "migration": self.candidate})

    def template_candidate(self):
        application = self.candidate["application"]
        previous = read_revision(self.fixture, application["items"][0]["revision_id"])
        revision = item_drafts.save_draft({"request_id": "critical-cutover-rule", "entity_id": previous["entity_id"],
            "expected_revision_id": previous["id"], "body": previous["body"], "placement": previous["placement"],
            "metadata": previous["metadata"] | {"categories": ["all"], "critical": ["all"]}},
            kind="rule", namespace_id="fixture", audience="project")["revision"]
        selection = {"entity_id": revision["entity_id"], "revision_id": revision["id"],
                     "revision_sha256": revision["revision_sha256"]}
        application["items"][0] = selection
        application["documents"][0]["operation"]["members"] = [selection]
        documents = [{"document_id": value["operation"]["metadata"]["document_id"],
                      "operation_sha256": envelope_sha256(value)} for value in application["documents"]]
        answer = self.authorize(items=application["items"], documents=documents)
        application["authorization"] = [{"qa_id": answer["id"], "content_hash": answer["content_hash"]}]
        raw = self.template.replace(b"# Owner mechanics", b"# Owner mechanics\n\n{{critical:rules}}")
        block = bootstrap_sync.selection_block(namespace_id="fixture", path="docs/BOOTSTRAP.md",
                                                 sha256=hashlib.sha256(raw).hexdigest())
        question = qa.add_question(SimpleNamespace(id=self.plan["id"], body=block, body_file=None,
                                    expected_record_revision_id=self.plan["revision_id"]))
        approved = qa.answer_question(SimpleNamespace(id=question["id"], body="Apply this exact template with these rules.",
            body_file=None, expected_content_hash=question["content_hash"], expected_record_revision_id=self.plan["revision_id"],
            answered_by="owner", decision="approved"))
        self.candidate["template"] = {"path": "docs/BOOTSTRAP.md", "content": raw.decode(),
            "expected_sha256": hashlib.sha256(self.template).hexdigest(),
            "authorization": [{"qa_id": approved["id"], "content_hash": approved["content_hash"]}]}
        return raw

    def test_template_and_critical_rules_become_visible_in_one_commit(self):
        raw = self.template_candidate()
        baseline = bootstrap_sync.read_latest(self.fixture, "fixture")
        cutover.prepare_cutover(self.candidate, request_id="cutover", **self.options)
        engine.stage_publication("cutover", **self.options)
        self.assertEqual(bootstrap_sync.read_latest(self.fixture, "fixture"), baseline)
        self.assertEqual((self.root / "docs/BOOTSTRAP.md").read_bytes(), self.template)
        self.assertEqual(engine.promote_publication("cutover", **self.options)["state"], "completed")
        self.assertEqual(bootstrap_sync.read_latest(self.fixture, "fixture")["content"].encode(), raw)
        self.assertIn(self.item["body"].encode(), (self.root / "AGENTS.md").read_bytes())
        self.assertNotIn(b"{{critical:", (self.root / "AGENTS.md").read_bytes())
        self.assertEqual(self.run_cutover()["state"], "completed")

    def test_interrupted_template_commit_rolls_back_generation_and_resumes(self):
        raw = self.template_candidate()
        baseline = bootstrap_sync.read_latest(self.fixture, "fixture")
        commit = engine.commit_selection

        def fail_after_commit(*args, **kwargs):
            commit(*args, **kwargs)
            raise OSError("interrupt after inserting new template and doctrine heads")

        with patch.object(engine, "commit_selection", side_effect=fail_after_commit), self.assertRaises(OSError):
            cutover.apply_cutover(self.candidate, request_id="cutover", **self.options)
        self.assertEqual(publication(self.fixture, "cutover")["state"], "recoverable")
        self.assertEqual(bootstrap_sync.read_latest(self.fixture, "fixture"), baseline)
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_document").fetchone()[0], 0)
        self.assertEqual(engine.promote_publication("cutover", **self.options)["state"], "completed")
        self.assertEqual(bootstrap_sync.read_latest(self.fixture, "fixture")["content"].encode(), raw)

    def test_interrupted_template_publication_restores_original_files_and_sync(self):
        self.template_candidate()
        baseline = bootstrap_sync.read_latest(self.fixture, "fixture")
        with patch.object(engine, "commit_selection", side_effect=OSError("interrupt before commit")), self.assertRaises(OSError):
            cutover.apply_cutover(self.candidate, request_id="cutover", **self.options)
        self.assertEqual(bootstrap_sync.read_latest(self.fixture, "fixture"), baseline)
        self.assertEqual(engine.restore_publication("cutover", **self.options)["state"], "aborted")
        self.assertEqual((self.root / "docs/BOOTSTRAP.md").read_bytes(), self.template)
        self.assertEqual(bootstrap_sync.read_latest(self.fixture, "fixture"), baseline)

    def test_template_authority_and_stale_file_are_checked_before_journaling(self):
        self.template_candidate()
        for field, value in (("authorization", self.candidate["application"]["authorization"]),
                             ("expected_sha256", "0" * 64), ("path", "docs/other.md"),
                             ("content", self.candidate["template"]["content"] + "unapproved")):
            candidate = deepcopy(self.candidate)
            candidate["template"][field] = value
            with self.subTest(field=field), self.assertRaises(KaizenDenied):
                cutover.prepare_cutover(candidate, request_id="invalid", **self.options)
            self.assertIsNone(publication(self.fixture, "invalid"))

    def test_an_intervening_sync_refuses_promotion(self):
        self.template_candidate()
        cutover.prepare_cutover(self.candidate, request_id="cutover", **self.options)
        self.sync_template("fixture")
        with self.assertRaises(KaizenDenied):
            engine.stage_publication("cutover", **self.options)
        self.assertEqual((self.root / "docs/BOOTSTRAP.md").read_bytes(), self.template)

    def test_recovery_never_overwrites_an_owner_template_edit(self):
        self.template_candidate()
        with patch.object(engine, "commit_selection", side_effect=OSError("interrupt before commit")), self.assertRaises(OSError):
            cutover.apply_cutover(self.candidate, request_id="cutover", **self.options)
        authored = b"# Owner intervening edit\n"
        (self.root / "docs/BOOTSTRAP.md").write_bytes(authored)
        for recover in (engine.restore_publication, engine.promote_publication):
            with self.subTest(recover=recover.__name__), self.assertRaises(KaizenDenied):
                recover("cutover", **self.options)
            self.assertEqual((self.root / "docs/BOOTSTRAP.md").read_bytes(), authored)

    def test_a_missing_or_unapproved_template_never_prepares(self):
        unapproved = deepcopy(self.candidate) | {"template": {"path": "docs/BOOTSTRAP.md", "expected_sha256": "0" * 64,
                                                              "content": "Unapproved template"}}
        for label, changed in (("missing", deepcopy(self.candidate)), ("unapproved", unapproved)):
            with self.subTest(label=label), self.assertRaises(KaizenDenied):
                cutover.prepare_cutover(changed, request_id="invalid", **self.options)
            self.assertIsNone(publication(self.fixture, "invalid"))


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(PublicationCutoverChecks(name) for name in PublicationCutoverChecks.__dict__ if name.startswith("test_"))


KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "database",
    "subjects": ["kaizen_components.doctrine.publication_cutover", "kaizen_components.doctrine.publication_template",
                 "kaizen_components.manage.rules_service"]}
