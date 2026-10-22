"""Individual exact drafts retain history while published selections remain stable."""

import sqlite3
import unittest

from records_fixture import RecordsFixture
from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine import item_drafts
from kaizen_components.doctrine.item_store import allocate_identity, read_revision


def payload(request="request", body="  Exact **é** e\u0301\r\n\r\n[link](https://example.invalid/target)\r\n "):
    return {"request_id": request, "body": body, "metadata": {"categories": ["docs"]},
            "placement": {"document_id": "document", "display_id": "R-001", "order": 1}}


class ItemDraftChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(item_drafts)
        self.addCleanup(self.fixture.close)

    def save(self, values, **kwargs):
        return item_drafts.save_draft(values, **({"kind": "rule", "namespace_id": "fixture", "audience": "project"} | kwargs))

    def edit(self, first, request, body):
        return self.save(payload(request, body) | {"entity_id": first["entity_id"], "expected_revision_id": first["id"]})

    def test_exact_save_and_readback_leave_publication_and_documents_untouched(self):
        supplied = payload()
        record = self.save(supplied)["revision"]
        self.assertEqual(read_revision(self.fixture, record["id"])["body"].encode(), supplied["body"].encode())
        self.assertEqual(self.fixture.execute("SELECT draft_revision_id,published_revision_id FROM doctrine_entity").fetchone(),
                         (record["id"], None))
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_document").fetchone()[0], 0)

    def test_identical_request_replays_but_changed_input_refuses(self):
        first = self.save(payload())
        second = self.save(payload())
        self.assertEqual(second["revision"], first["revision"])
        self.assertTrue(second["replayed"])
        with self.assertRaises(KaizenDenied) as denied:
            self.save(payload(body="Changed"))
        self.assertEqual(denied.exception.code, "DENIED_RULE_DRAFT_REQUEST")
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_revision").fetchone()[0], 1)

    def test_equal_bodies_do_not_merge_entities_and_counter_cannot_recede(self):
        first = self.save(payload())["revision"]
        second = self.save(payload("another_request"))["revision"]
        self.assertNotEqual(first["entity_id"], second["entity_id"])
        self.assertEqual(first["body_sha256"], second["body_sha256"])
        with self.assertRaises(sqlite3.IntegrityError):
            self.fixture.execute("UPDATE doctrine_identity_counter SET allocated=1")
        with self.assertRaises(sqlite3.IntegrityError):
            self.fixture.execute("DELETE FROM doctrine_identity_counter")

    def test_independent_project_databases_allocate_distinct_identities(self):
        first = allocate_identity(self.fixture, "project", "rule")
        other = RecordsFixture()
        self.addCleanup(other.close)
        second = allocate_identity(other, "project", "rule")
        self.assertNotEqual(first, second)
        self.assertEqual(len(first), len("rule_") + 32)

    def test_stale_competing_save_keeps_winning_history_and_published_head(self):
        first = self.save(payload())["revision"]
        self.fixture.execute("UPDATE doctrine_entity SET published_revision_id=?", (first["id"],))
        self.fixture.db.commit()
        winner = self.edit(first, "winner", "Winner")["revision"]
        with self.assertRaises(KaizenDenied) as denied:
            self.edit(first, "loser", "Loser")
        self.assertEqual(denied.exception.code, "DENIED_RULE_DRAFT_STALE")
        self.assertEqual(self.fixture.execute("SELECT draft_revision_id,published_revision_id FROM doctrine_entity").fetchone(),
                         (winner["id"], first["id"]))
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_revision").fetchone()[0], 2)

    def test_reverting_prose_creates_a_new_linked_revision(self):
        first = self.save(payload())["revision"]
        changed = self.edit(first, "changed", "Changed")["revision"]
        reverted = self.edit(changed, "reverted", first["body"])["revision"]
        self.assertEqual(reverted["body_sha256"], first["body_sha256"])
        self.assertNotEqual(reverted["id"], first["id"])
        self.assertEqual(reverted["previous_revision_id"], changed["id"])
        self.assertEqual(reverted["revision_number"], 3)

    def test_definition_term_preserves_authored_spacing(self):
        record = self.save(payload() | {"term": "  Café term  "}, kind="definition")["revision"]
        self.assertEqual(record["term"], "  Café term  ")

    def test_invalid_reference_rolls_back_entity_revision_and_counter(self):
        values = payload() | {"metadata": {"references": [{"entity_id": "missing"}]}}
        with self.assertRaises(KaizenDenied):
            self.save(values)
        for table in ("doctrine_entity", "doctrine_revision", "doctrine_identity_counter", "doctrine_draft_request"):
            self.assertEqual(self.fixture.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)

    def test_cross_namespace_edit_and_invalid_payload_refuse_with_no_side_effects(self):
        first = self.save(payload())["revision"]
        with self.assertRaises(KaizenDenied):
            self.save(payload("wrong_namespace") | {"entity_id": first["entity_id"], "expected_revision_id": first["id"]},
                      namespace_id="other")
        for bad in (payload("bad") | {"metadata": []}, payload("bad") | {"body": None}):
            with self.subTest(bad=bad), self.assertRaises(KaizenDenied):
                self.save(bad)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.doctrine.item_drafts", "kaizen_components.doctrine.item_store",
                 "kaizen_components.doctrine.draft_schema"],
}
