"""A configured source's current spans record as exact drafts chained to each head and publish through preserve without a file write."""

from dataclasses import replace
import hashlib
import unittest
from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine import publication_engine, published_import, source_sync
from kaizen_components.doctrine.application_selection import published_document
from kaizen_components.doctrine.authored_hashes import envelope_sha256
from kaizen_components.doctrine.item_store import read_revision
from kaizen_components.manage import rules_service as manage_rules
from tests.records.test_rules_surface import RulesSurfaceChecks
from tests.test_portable_metadata import metadata

FIRST = b"# Framework\n\n## 1. Scope\n\nScope wording.\n\n## 2. Adapt\n\nAdapt wording.\n"
EDITED = FIRST.replace(b"Scope wording.", b"`Scope` wording.")
PATH = "docs/framework.md"


class SourceSyncChecks(RulesSurfaceChecks):
    def setUp(self):
        super().setUp()
        for module in (published_import, source_sync):
            self.enterContext(patch.object(module, "write_tx", self.fixture.write))
        self.declared = metadata(document_id="framework", title="Framework", edit_ownership="human")
        adapter = {"reader": "framework-paragraphs", "metadata": self.declared,
                   "sections": {"1. Scope": {"entity_id": "framework_scope", "display_id": "KS-1"},
                                "2. Adapt": {"entity_id": "framework_adapt", "display_id": "KS-2"}}}
        self.config = replace(self.config, adapters={PATH: adapter})
        self.options = {"root": self.root, "config": self.config}
        self.enterContext(patch.object(manage_rules, "command_context", return_value=(self.root, self.config)))
        self.source = self.root / PATH
        self.source.write_bytes(FIRST)
        published_import.import_published_sources(request_id="first-install", noun="rules", **self.options)
        self.heads = {member["entity_id"]: member["revision_id"]
                      for member in published_document(self.fixture, "framework")["members"]}
        self.source.write_bytes(EDITED)

    def sync(self, request="owner-edit", path=PATH, config=None):
        return source_sync.sync_source(request_id=request, path=path, root=self.root,
                                       config=self.config if config is None else config)

    def declared_as(self, **overrides):
        adapter = self.config.adapters[PATH]
        return replace(self.config, adapters={PATH: adapter | {"metadata": self.declared | overrides}})

    def entity_state(self, entity_id):
        return self.fixture.execute("SELECT published_revision_id,draft_revision_id FROM doctrine_entity WHERE id=?",
                                    (entity_id,)).fetchone()

    def test_either_ownership_records_the_changed_span_as_an_exact_draft_without_writing_the_file(self):
        result = self.sync()
        scope, adapt = result["items"]
        self.assertEqual(result["source_sha256"], hashlib.sha256(EDITED).hexdigest())
        self.assertNotEqual(scope["revision_id"], self.heads["framework_scope"])
        self.assertEqual(adapt["revision_id"], self.heads["framework_adapt"])
        record = read_revision(self.fixture, scope["revision_id"])
        predecessor = {"revision_id": self.heads["framework_scope"], "sha256": self.heads["framework_scope"].removeprefix("revision_")}
        self.assertEqual((record["body"], record["predecessor"], record["revision_number"]), ("`Scope` wording.\n", predecessor, 2))
        self.assertNotIn("import_origin", record)
        self.assertEqual(self.fixture.execute("SELECT revision_id FROM doctrine_sync_item WHERE request_id='owner-edit' "
                                              "ORDER BY item_number").fetchall(), [(scope["revision_id"],), (adapt["revision_id"],)])
        self.assertEqual(self.entity_state("framework_scope"), (self.heads["framework_scope"], scope["revision_id"]))
        self.assertEqual(self.entity_state("framework_adapt"), (self.heads["framework_adapt"], None))
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_revision WHERE entity_id='framework_adapt'").fetchone(), (1,))
        self.assertEqual(self.source.read_bytes(), EDITED)
        self.assertEqual(self.sync(), result | {"replayed": True})
        model = self.sync(request="model-owned", config=self.declared_as(edit_ownership="model"))
        self.assertEqual([item["revision_id"] for item in model["items"]], [scope["revision_id"], adapt["revision_id"]])
        self.assertFalse(model["replayed"])
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_revision WHERE entity_id='framework_scope'").fetchone(), (2,))

    def test_other_bytes_machine_scope_another_kind_and_unconfigured_paths_refuse(self):
        self.sync()
        self.source.write_bytes(FIRST)
        for options in ({}, {"request": "other", "path": "docs/items.md"}, {"request": "other", "config": self.declared_as(kind="definitions")},
                        {"request": "other", "config": replace(self.config, scope="machine")}, {"request": " "}):
            with self.subTest(options=options), self.assertRaises(KaizenDenied) as denied:
                self.sync(**options)
            self.assertEqual(denied.exception.code, "DENIED_RULE_SOURCE_SYNC")
        self.assertEqual(self.source.read_bytes(), FIRST)
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_sync_source").fetchone(), (1,))

    def test_preserve_application_publishes_the_recorded_edit_and_leaves_the_file(self):
        scope, adapt = self.sync()["items"]
        members = [{key: item[key] for key in ("entity_id", "revision_id", "revision_sha256")} for item in (scope, adapt)]
        wrapper = {"operation": {"path": PATH, "metadata": self.declared, "members": members, "preserve": True},
                   "expected_revision_id": published_document(self.fixture, "framework")["id"],
                   "expected_file_sha256": hashlib.sha256(EDITED).hexdigest()}
        documents = [{"document_id": "framework", "operation_sha256": envelope_sha256(wrapper)}]
        answer = self.authorize(items=[members[0]], documents=documents)
        values = {"items": [members[0]], "documents": [wrapper], "expected_heads": {"framework_scope": self.heads["framework_scope"]},
                  "authorization": [{"qa_id": answer["id"], "content_hash": answer["content_hash"]}]}
        result = publication_engine.apply_publication(values, request_id="framework-republish", noun="rules", **self.options)
        self.assertEqual(result["state"], "completed")
        self.assertEqual(self.source.read_bytes(), EDITED)
        self.assertEqual(self.entity_state("framework_scope"), (scope["revision_id"], None))
        self.assertEqual([member["revision_id"] for member in published_document(self.fixture, "framework")["members"]],
                         [scope["revision_id"], adapt["revision_id"]])
        self.assertIn(b"- [Framework](docs/framework.md): Widget behavior. When editing widgets.\n",
                      (self.root / "AGENTS.md").read_bytes())

    def test_surface_routes_request_id_and_path_alone_at_project_scope_without_apply(self):
        result = self.invoke("rules", "sync", payload={"request_id": "surface", "path": PATH})
        self.assertEqual([item["entity_id"] for item in result["items"]], ["framework_scope", "framework_adapt"])
        self.assertFalse(result["replayed"])
        with self.assertRaises(KaizenDenied) as denied:
            self.invoke("rules", "sync", "--apply", payload={"request_id": "surface", "path": PATH})
        self.assertEqual(denied.exception.code, "DENIED_RULE_COMMAND")
        with self.assertRaises(KaizenDenied) as denied:
            self.invoke("definitions", "sync", payload={"request_id": "surface", "path": PATH})
        self.assertEqual(denied.exception.code, "DENIED_RULE_COMMAND")


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(SourceSyncChecks(name) for name in SourceSyncChecks.__dict__ if name.startswith("test_"))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.doctrine.source_sync", "kaizen_components.doctrine.preserved_document",
                 "kaizen_components.manage.rules_service"],
}
