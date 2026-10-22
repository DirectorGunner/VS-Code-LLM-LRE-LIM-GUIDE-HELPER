"""Publication defaults, literal phrases and exact historical revision retrieval."""

import json
import unittest

from records_fixture import RecordsFixture
from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine import item_drafts, item_queries
from tests.records.test_item_drafts import payload


class ItemQueryChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(item_drafts, item_queries)
        self.addCleanup(self.fixture.close)
        self.first = self.save(payload(body="  The Straße uses **Mixed CASE phrase**.\r\n\r\n[link](https://example.invalid/a)  "))
        self.fixture.execute("UPDATE doctrine_entity SET published_revision_id=? WHERE id=?",
                             (self.first["id"], self.first["entity_id"]))
        self.fixture.db.commit()
        self.draft = self.save(payload("draft", "Unpublished changes") | {
            "entity_id": self.first["entity_id"], "expected_revision_id": self.first["id"]})

    def save(self, data):
        return item_drafts.save_draft(data, kind="rule", namespace_id="fixture", audience="project")["revision"]

    def search(self, **options):
        return item_queries.search_items(namespace_id="fixture", kind="rule", **options)

    def test_literal_keyword_and_phrase_default_casefold(self):
        for query in ("straße", "STRASSE", "mixed case phrase", "Mixed CASE phrase"):
            with self.subTest(query=query):
                self.assertEqual(self.search(query=query)["matches"][0]["revision_id"], self.first["id"])
        self.assertEqual(self.search(query="Mixed CASE phrase", case_sensitive=True)["matches"][0]["revision_id"], self.first["id"])
        self.assertEqual(self.search(query="mixed case phrase", case_sensitive=True)["matches"], [])
        self.assertEqual(self.search(query=".*")["matches"], [])

    def test_published_default_excludes_drafts_and_history_is_explicit(self):
        self.assertEqual(self.search(query="Unpublished")["matches"], [])
        self.assertEqual(self.search(query="Unpublished", state="draft")["matches"][0]["revision_id"], self.draft["id"])
        self.assertEqual(len(self.search(identifier=self.first["entity_id"], state="history")["matches"]), 2)

    def test_limit_and_empty_results_are_explicit(self):
        response = self.search(state="history", limit=1)
        self.assertEqual(len(response["matches"]), 1)
        self.assertTrue(response["truncated"])
        self.assertEqual(self.search(query="absent"), {"status": "OK", "matches": [], "truncated": False})

    def test_return_json_recovers_exact_authored_text_and_lineage(self):
        result = item_queries.return_item(namespace_id="fixture", kind="rule", identifier=self.first["id"], state="history")
        restored = json.loads(json.dumps(result))["revision"]
        self.assertEqual(restored["body"].encode(), self.first["body"].encode())
        draft = item_queries.return_item(namespace_id="fixture", kind="rule", identifier=self.first["entity_id"], state="draft")
        self.assertEqual(draft["revision"]["previous_revision_id"], self.first["id"])

    def test_ambiguous_historical_number_requires_exact_selector(self):
        for identifier in ("R-001", self.first["entity_id"]):
            with self.subTest(identifier=identifier), self.assertRaises(KaizenDenied) as caught:
                item_queries.return_item(namespace_id="fixture", kind="rule", identifier=identifier, state="history")
            self.assertEqual(caught.exception.code, "DENIED_RULE_QUERY_AMBIGUOUS")

    def test_queries_do_not_mutate_and_validate_user_inputs(self):
        before = list(self.fixture.db.iterdump())
        self.search(query="phrase")
        for options in ({"query": ""}, {"limit": 0}, {"case_sensitive": "yes"}, {"state": "latest"}):
            with self.subTest(options=options), self.assertRaises(KaizenDenied):
                self.search(**options)
        self.assertEqual(list(self.fixture.db.iterdump()), before)

    def test_targeted_similarity_is_advisory_and_excludes_same_entity_history(self):
        original = self.first["body"]
        copy = self.save(payload("copy", original) | {"placement": {
            "document_id": "other", "display_id": "R-001", "order": 1}})
        self.fixture.execute("UPDATE doctrine_entity SET published_revision_id=? WHERE id=?", (copy["id"], copy["entity_id"]))
        self.fixture.db.commit()
        result = self.search(similar_to=self.first["entity_id"])
        self.assertEqual([match["revision_id"] for match in result["matches"]], [copy["id"]])
        self.assertTrue(result["matches"][0]["advisory"])

    def test_machine_return_exposes_authored_and_effective_metadata_separately(self):
        record = item_drafts.save_draft(payload("machine") | {"metadata": {"categories": ["all"],
            "protection": {"kind": "protected-path", "prefixes": ["D:/Protected/Folder"]}}},
            kind="rule", namespace_id="fixture", audience="machine")["revision"]
        result = item_queries.return_item(namespace_id="fixture", kind="rule", scope="machine", state="draft", identifier=record["id"])
        self.assertEqual(result["revision"]["metadata"]["protection"]["prefixes"], ["D:/Protected/Folder"])
        self.assertEqual(result["effective_protection"]["prefixes"], ["d:\\protected\\folder"])

    def test_a_machine_rule_in_draft_reports_its_protection_metadata_and_no_effective_protection(self):
        protection = {"kind": "protected-path", "prefixes": ["D:/Protected/Folder"]}
        record = item_drafts.save_draft(payload("machine-draft") | {"metadata": {"categories": ["all"],
            "protection": protection, "status": "draft"}}, kind="rule", namespace_id="fixture", audience="machine")["revision"]
        result = item_queries.return_item(namespace_id="fixture", kind="rule", scope="machine", state="draft", identifier=record["id"])
        self.assertEqual(result["revision"]["metadata"], {"categories": ["all"], "protection": protection, "status": "draft"})
        self.assertNotIn("effective_protection", result)
        restored = item_drafts.save_draft(payload("machine-in-force") | {"entity_id": record["entity_id"],
            "expected_revision_id": record["id"], "metadata": {"categories": ["all"], "protection": protection}},
            kind="rule", namespace_id="fixture", audience="machine")["revision"]
        result = item_queries.return_item(namespace_id="fixture", kind="rule", scope="machine", state="draft", identifier=restored["id"])
        self.assertEqual(result["effective_protection"]["prefixes"], ["d:\\protected\\folder"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.doctrine.item_queries"],
}
