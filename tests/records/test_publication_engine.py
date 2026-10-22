"""Real fixture files and managed receipts survive interrupted promotion and restoration."""

import base64
from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine import bootstrap_sync, publication_archive, publication_engine
from kaizen_components.doctrine import item_integrity
from kaizen_components.doctrine.authored_hashes import envelope_sha256
from kaizen_components.doctrine.document_operations import render_document_marker
from tests.doctrine_manifest_fixture import read_published
from kaizen_components.doctrine.publication_archive import operation_directory
from kaizen_components.doctrine.publication_journal import publication
from tests.records.test_application_selection import ApplicationSelectionChecks
from tests.test_portable_metadata import metadata

AGENTS_TAIL = b"## Agents\n\nAgents footer.\n\n"
CLAUDE_TAIL = b"## Claude\n\nClaude footer.\n"


class PublicationEngineChecks(ApplicationSelectionChecks):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(publication_engine, "write_tx", self.fixture.write))
        self.enterContext(patch.object(bootstrap_sync, "write_tx", self.fixture.write))
        self.enterContext(patch.object(bootstrap_sync, "read_retry", lambda operation: operation(self.fixture)))
        self.enterContext(patch.object(publication_archive, "DATA_ROOT", self.root))
        self.enterContext(patch.object(publication_archive, "DB_PATH", self.root / "db/test.db"))
        self.enterContext(patch.object(publication_archive, "PROJECT_RUNTIME_ROOT", self.root / "runtime"))
        self.enterContext(patch.object(item_integrity, "read_retry", lambda operation: operation(self.fixture)))
        self.template = (b"# Owner mechanics\n\n<!-- kaizen-disclosure -->\n<!-- /kaizen-disclosure -->\n\n"
                         b"## Agents\n<!-- kaizen-section {\"targets\": [\"agents\"]} -->\n\nAgents footer.\n\n"
                         b"## Claude\n<!-- kaizen-section {\"targets\": [\"claude\"]} -->\n\nClaude footer.\n")
        (self.root / "docs/BOOTSTRAP.md").write_bytes(self.template)
        self.sync_template("fixture")
        self.options = {"root": self.root, "config": self.config}

    def sync_template(self, namespace_id):
        """Record the fixture template as the newest sync generation of one namespace."""
        planned = bootstrap_sync.plan_sync(root=self.root, namespace_id=namespace_id)
        return bootstrap_sync.apply_sync(root=self.root, namespace_id=namespace_id, confirm_plan=planned["confirm_plan"])

    def apply(self, request="publish"):
        return publication_engine.apply_publication(self.values, request_id=request, noun="rules", **self.options)

    def recorded(self, request, path, field="original"):
        """Bytes the publication journal holds for one output of the request."""
        outputs = {output["path"]: output for output in self.publication_record(request)["request"]["outputs"]}
        return base64.b64decode(outputs[path][field], validate=True)

    def publication_record(self, request):
        record = publication(self.fixture, request)
        assert record is not None
        return record

    def test_completed_publication_has_exact_files_heads_instruction_files_and_journal_content(self):
        result = self.apply()
        self.assertEqual(result["state"], "completed")
        packets = read_published(self.root, self.config, (self.root / "docs/items.md").read_bytes(), "docs/items.md")
        self.assertEqual(packets[0].body.encode(), self.item["body"].encode())
        self.assertEqual(self.fixture.execute("SELECT published_revision_id,draft_revision_id FROM doctrine_entity WHERE id=?",
                                             (self.item["entity_id"],)).fetchone(),
                         (self.item["id"], None))
        agents, claude = (self.root / "AGENTS.md").read_bytes(), (self.root / "CLAUDE.md").read_bytes()
        self.assertTrue(agents.startswith(b"# Owner mechanics\n\n<!-- kaizen-disclosure -->\n- [Widget guidance](docs/items.md)"))
        self.assertTrue(agents.endswith(AGENTS_TAIL) and claude.endswith(CLAUDE_TAIL))
        self.assertEqual(agents.removesuffix(AGENTS_TAIL), claude.removesuffix(CLAUDE_TAIL))
        self.assertEqual(self.recorded("publish", "AGENTS.md", "content"), agents)
        self.assertEqual((self.root / "docs/BOOTSTRAP.md").read_bytes(), self.template)
        self.assertFalse((self.root / operation_directory("publish")).exists())
        self.assertFalse((self.root / "db").exists())
        self.assertEqual(self.apply()["request_sha256"], result["request_sha256"])
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_document_revision").fetchone()[0], 1)

    def test_preparation_and_staging_leave_visible_guidance_unchanged(self):
        publication_engine.prepare_publication(self.values, request_id="publish", noun="rules", **self.options)
        publication_engine.stage_publication("publish", **self.options)
        self.assertFalse((self.root / "AGENTS.md").exists())
        self.assertFalse((self.root / "docs/items.md").exists())
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_document").fetchone()[0], 0)

    def interrupt(self, fail_at=2):
        actual = publication_engine.promote_source
        calls = []

        def failing(*args, **kwargs):
            calls.append(args[2])
            if len(calls) == fail_at:
                raise OSError("injected interruption")
            return actual(*args, **kwargs)

        with patch.object(publication_engine, "promote_source", side_effect=failing), self.assertRaises(OSError):
            self.apply()
        return calls

    def test_partial_promotion_resumes_without_duplicate_heads(self):
        failed = self.interrupt()[-1]
        self.assertEqual(self.publication_record("publish")["state"], "recoverable")
        paths = [output["path"] for output in self.publication_record("publish")["request"]["outputs"]]
        staged = self.root / operation_directory("publish") / f"staging/{paths.index(failed)}.bin"
        self.assertEqual(staged.read_bytes(), self.recorded("publish", failed, "content"))
        self.assertTrue((self.root / "docs/items.md").exists())
        self.assertEqual(self.fixture.execute("SELECT published_revision_id FROM doctrine_entity WHERE id=?",
                                             (self.item["entity_id"],)).fetchone()[0], None)
        self.assertEqual(self.apply()["state"], "completed")
        self.assertFalse((self.root / operation_directory("publish")).exists())
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_document_revision").fetchone()[0], 1)

    def test_same_request_id_in_two_databases_stages_into_separate_runtime_folders(self):
        self.interrupt()
        first = self.root / operation_directory("publish")
        self.assertTrue(list(first.glob("staging/*.bin")))
        other = PublicationEngineChecks()
        other.setUp()
        self.addCleanup(other.doCleanups)
        # The other journal database stages beneath this same runtime root.
        other.enterContext(patch.object(publication_archive, "DATA_ROOT", self.root))
        other.enterContext(patch.object(publication_archive, "PROJECT_RUNTIME_ROOT", self.root / "runtime"))
        other.interrupt()
        second = self.root / operation_directory("publish")
        self.assertNotEqual(first, second)
        self.assertEqual(first.parent, second.parent)
        self.assertTrue(list(second.glob("staging/*.bin")))
        self.assertEqual(other.apply()["state"], "completed")
        self.assertFalse(second.exists())
        self.assertTrue(list(first.glob("staging/*.bin")))
        other.doCleanups()
        self.assertEqual(self.apply()["state"], "completed")
        self.assertFalse(first.exists())

    def test_restore_recovers_absent_files_and_original_mechanics(self):
        self.assertIn("AGENTS.md", self.interrupt(fail_at=4)[:3])
        result = publication_engine.restore_publication("publish", **self.options)
        self.assertEqual(result["state"], "aborted")
        self.assertFalse((self.root / "docs/items.md").exists())
        self.assertFalse((self.root / "AGENTS.md").exists())
        self.assertFalse((self.root / "CLAUDE.md").exists())
        self.assertEqual((self.root / "docs/BOOTSTRAP.md").read_bytes(), self.template)
        self.assertFalse((self.root / operation_directory("publish")).exists())
        self.assertEqual(publication_engine.restore_publication("publish", **self.options)["state"], "aborted")

    def test_unexpected_manual_edit_is_preserved_on_resume_and_restore(self):
        self.interrupt()
        edited = b"Uncaptured user text\r\n"
        (self.root / "docs/items.md").write_bytes(edited)
        with self.assertRaises(KaizenDenied):
            self.apply()
        with self.assertRaises(KaizenDenied):
            publication_engine.restore_publication("publish", **self.options)
        self.assertEqual((self.root / "docs/items.md").read_bytes(), edited)
        self.assertEqual(self.publication_record("publish")["state"], "recoverable")

    def test_competing_request_does_not_overwrite_prepared_operation(self):
        publication_engine.prepare_publication(self.values, request_id="one", noun="rules", **self.options)
        with self.assertRaises(KaizenDenied):
            publication_engine.prepare_publication(self.values, request_id="two", noun="rules", **self.options)
        self.assertIsNone(publication(self.fixture, "two"))

    def test_file_tampering_is_reported_without_accepting_or_restamping_it(self):
        self.apply()
        valid = item_integrity.check_items(root=self.root, namespace_id="fixture", kind="rule")
        self.assertEqual(valid["findings"], [])
        original = (self.root / "docs/items.md").read_bytes()
        changed = original.replace(b"invalid/target", b"invalid/edited")
        (self.root / "docs/items.md").write_bytes(changed)
        checked = item_integrity.check_items(root=self.root, namespace_id="fixture", kind="rule")
        self.assertEqual({finding["claim"] for finding in checked["findings"]}, {"published_file", "source_packet"})
        self.assertEqual((self.root / "docs/items.md").read_bytes(), changed)

    def test_design_reference_applies_exact_scope_content_without_an_item_draft(self):
        declared = metadata(kind="design-reference")
        content = render_document_marker(declared) + b'<html><style>.card { color:red; }</style><script>const x=1;</script></html>'
        wrapper = {"operation": {"path": "docs/design.html", "metadata": declared, "content": content.decode()},
                   "expected_revision_id": None, "expected_file_sha256": None}
        self.approved_documents = [{"document_id": declared["document_id"], "operation_sha256": envelope_sha256(wrapper)}]
        answer = self.authorize(items=[])
        self.values = {"items": [], "documents": [wrapper], "expected_heads": {},
                       "authorization": [{"qa_id": answer["id"], "content_hash": answer["content_hash"]}]}
        self.assertEqual(self.apply()["state"], "completed")
        self.assertEqual((self.root / "docs/design.html").read_bytes(), content)
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_revision r JOIN doctrine_entity e ON e.id=r.entity_id "
                                             "WHERE e.namespace_id=?", ("fixture",)).fetchone()[0], 1)
        self.assertEqual(self.fixture.execute("SELECT published_revision_id FROM doctrine_entity WHERE id=?",
                                             (self.item["entity_id"],)).fetchone()[0], None)
        self.assertEqual(item_integrity.check_items(root=self.root, namespace_id="fixture", kind="rule")["findings"], [])


def load_tests(loader, tests, pattern):
    import unittest
    return unittest.TestSuite(PublicationEngineChecks(name) for name in PublicationEngineChecks.__dict__ if name.startswith("test_"))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.doctrine.publication_engine", "kaizen_components.doctrine.publication_archive",
                 "kaizen_components.doctrine.publication_commit"],
}
