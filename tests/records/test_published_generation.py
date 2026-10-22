"""Only completed exact generations serve; history and newer drafts remain distinct."""

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine import item_drafts, publication_engine
from kaizen_components.doctrine.published_generation import read_generation
from tests.records.test_publication_engine import PublicationEngineChecks


class PublishedGenerationChecks(PublicationEngineChecks):
    def read(self, request=None):
        return read_generation(self.fixture, namespace_id="fixture", request_id=request)

    def draft(self, request, body):
        return item_drafts.save_draft({"request_id": request, "entity_id": self.item["entity_id"],
            "expected_revision_id": self.item["id"], "body": body, "term": "", "metadata": self.item["metadata"],
            "placement": self.item["placement"]}, kind="rule", namespace_id="fixture", audience="project")["revision"]

    def test_pending_publication_and_draft_heads_are_not_served(self):
        publication_engine.prepare_publication(self.values, request_id="pending", noun="rules", **self.options)
        self.assertEqual(self.read()["items"], {})
        with self.assertRaises(KaizenDenied):
            self.read("pending")

    def test_new_draft_does_not_change_completed_generation(self):
        self.apply()
        before = self.read()
        self.draft("draft", "Unapproved new body")
        self.assertEqual(self.read(), before)

    def test_approved_edit_reuses_container_and_history_stays_exact(self):
        self.apply()
        initial = self.read()
        revised = self.draft("edit", "  Approved second body.\r\n ")
        self.selection = {"entity_id": revised["entity_id"], "revision_id": revised["id"], "revision_sha256": revised["revision_sha256"]}
        answer = self.authorize(documents=[])
        self.values = {"items": [self.selection], "documents": [], "expected_heads": {revised["entity_id"]: self.item["id"]},
                       "authorization": [{"qa_id": answer["id"], "content_hash": answer["content_hash"]}]}
        self.assertEqual(self.apply("second")["state"], "completed")
        self.assertEqual(self.read()["items"][revised["entity_id"]]["body"], revised["body"])
        self.assertEqual(self.read("publish"), initial)
        self.assertEqual(self.read()["generation_id"], "second")


def load_tests(loader, tests, pattern):
    import unittest
    return unittest.TestSuite(PublishedGenerationChecks(name) for name in PublishedGenerationChecks.__dict__ if name.startswith("test_"))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.doctrine.published_generation", "kaizen_components.doctrine.publication_engine"],
}
