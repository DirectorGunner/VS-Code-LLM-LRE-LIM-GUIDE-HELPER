"""Complete placement maps preserve identities through rotations, ordering and moves."""

from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine import item_layout
from kaizen_components.doctrine.item_store import read_revision
from tests.records.test_item_authoring import ItemAuthoringChecks
from tests.test_portable_metadata import metadata


class ItemLayoutChecks(ItemAuthoringChecks):
    # Reuse fixture helpers without running the creation suite again in this class.
    def setUp(self):
        super().setUp()
        self.writer = patch.object(item_layout, "write_tx", self.fixture.write)
        self.writer.start()
        self.addCleanup(self.writer.stop)
        self.items = [self.create(self.values(f"create-{i}", i, body=f"Exact item **{i}**.\r\n"))["revision"]
                      for i in range(1, 4)]
        self.documents = {"widget_guidance": {"path": "docs/items.md", "metadata": metadata()},
                          "other": {"path": "docs/other.md", "metadata": metadata(document_id="other")}}

    def apply(self, changes, mode="number", request="mapping", **options):
        assignments = [{"entity_id": item["entity_id"], "expected_revision_id": item["id"], **change}
                       for item, change in zip(self.items, changes, strict=True)]
        return item_layout.change_layout({"request_id": request, "assignments": assignments}, mode=mode,
                                          kind="rule", root=self.root, config=self.config,
                                          documents=options.get("documents", self.documents))

    def test_three_way_rotation_retains_exact_content_and_references(self):
        result = self.apply([{"display_id": f"R-{i}"} for i in (2, 3, 1)])
        self.assertEqual([item["placement"]["display_id"] for item in result["revisions"]], ["R-2", "R-3", "R-1"])
        for old, new in zip(self.items, result["revisions"], strict=True):
            self.assertEqual(old["entity_id"], new["entity_id"])
            self.assertEqual(old["body"].encode(), new["body"].encode())
            self.assertEqual(old["metadata"], new["metadata"])
        self.assertTrue(self.apply([{"display_id": f"R-{i}"} for i in (2, 3, 1)])["replayed"])

    def test_incomplete_collision_rolls_back_entire_rotation(self):
        with self.assertRaises(KaizenDenied):
            self.apply([{"display_id": f"R-{i}"} for i in (2, 2, 1)])
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_revision").fetchone()[0], 3)

    def test_changed_or_disjoint_retry_is_refused(self):
        self.apply([{"display_id": f"R-{i}"} for i in (2, 3, 1)])
        with self.assertRaises(KaizenDenied):
            self.apply([{"display_id": f"R-{i}"} for i in (3, 1, 2)])

    def test_order_requires_complete_dense_membership_and_preserves_labels(self):
        with self.assertRaises(KaizenDenied):
            self.apply([{"order": i} for i in (1, 3, 4)], mode="order")
        result = self.apply([{"order": i} for i in (3, 1, 2)], mode="order")
        self.assertEqual([item["placement"]["order"] for item in result["revisions"]], [3, 1, 2])
        self.assertEqual([item["placement"]["display_id"] for item in result["revisions"]], ["R-1", "R-2", "R-3"])

    def test_omitted_member_and_stale_mapping_refuse(self):
        first = self.items[0]
        with self.assertRaises(KaizenDenied):
            item_layout.change_layout({"request_id": "incomplete", "assignments": [
                {"entity_id": first["entity_id"], "expected_revision_id": first["id"], "order": 1}]},
                mode="order", kind="rule", root=self.root, config=self.config, documents=self.documents)
        self.edit(first, body="User's new body")
        with self.assertRaises(KaizenDenied):
            self.apply([{"display_id": f"R-{i}"} for i in (2, 3, 1)])
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_revision").fetchone()[0], 4)

    def test_cross_document_move_changes_placement_only_and_keeps_files(self):
        source = self.root / "docs/items.md"
        source.write_bytes(b"Retained source bytes\r\n")
        result = self.apply([{"document_id": "other", "display_id": f"Q-{i}", "order": i}
                             for i in range(1, 4)], mode="move")
        self.assertEqual(source.read_bytes(), b"Retained source bytes\r\n")
        self.assertFalse((self.root / "docs/other.md").exists())
        for old, new in zip(self.items, result["revisions"], strict=True):
            self.assertEqual(old["body"], new["body"])
            self.assertEqual(read_revision(self.fixture, old["id"])["placement"]["document_id"], "widget_guidance")

    def test_reused_label_gets_new_identity_after_old_assignment_moves(self):
        self.apply([{"display_id": f"Q-{i}"} for i in range(1, 4)])
        fresh = self.create(self.values("reuse", 4, placement={
            "document_id": "widget_guidance", "display_id": "R-1", "order": 4}))["revision"]
        self.assertNotEqual(fresh["entity_id"], self.items[0]["entity_id"])

    def test_wrong_kind_or_human_destination_refuses(self):
        for declared in (metadata(document_id="other", edit_ownership="human"),
                         metadata(document_id="other", kind="definitions")):
            documents = self.documents | {"other": {"path": "docs/other.md", "metadata": declared}}
            with self.subTest(declared=declared), self.assertRaises(KaizenDenied):
                self.apply([{"document_id": "other", "display_id": f"Q-{i}", "order": i}
                            for i in range(1, 4)], mode="move", documents=documents)


# Keep the inherited helpers while selecting only this module's behavior checks.
def load_tests(loader, tests, pattern):
    import unittest
    return unittest.TestSuite(ItemLayoutChecks(name) for name in ItemLayoutChecks.__dict__ if name.startswith("test_"))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.doctrine.item_layout"],
}
