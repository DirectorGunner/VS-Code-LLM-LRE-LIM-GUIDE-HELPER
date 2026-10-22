"""Independent integrity claims distinguish authored content, metadata and lineage."""

from copy import deepcopy
import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture
from kaizen_components.doctrine import item_drafts, item_integrity
from kaizen_components.doctrine.exact_packets import packet_fields
from kaizen_components.doctrine.structural_sources import read_structural_source
from tests.records.test_item_drafts import payload
from tests.test_portable_metadata import metadata


class ItemIntegrityChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(item_drafts, item_integrity)
        self.addCleanup(self.fixture.close)
        self.record = item_drafts.save_draft(payload(), kind="rule", namespace_id="fixture", audience="project")["revision"]

    def test_body_link_change_has_independent_body_and_envelope_findings(self):
        changed = self.record | {"body": self.record["body"].replace("invalid/target", "invalid/different")}
        self.assertEqual({finding["claim"] for finding in item_integrity.revision_findings(changed, None)},
                         {"authored_body", "revision_envelope"})

    def test_metadata_change_does_not_mislabel_body_integrity(self):
        changed = deepcopy(self.record)
        changed["metadata"]["categories"] = ["different"]
        self.assertEqual([finding["claim"] for finding in item_integrity.revision_findings(changed, None)], ["revision_envelope"])

    def test_lineage_gap_is_separate_from_exact_body_agreement(self):
        changed = self.record | {"revision_number": 2}
        self.assertEqual([finding["claim"] for finding in item_integrity.revision_findings(changed, None)], ["predecessor_link"])

    def test_check_is_read_only_and_does_not_claim_owner_approval(self):
        before = list(self.fixture.db.iterdump())
        result = item_integrity.check_items(root=None, namespace_id="fixture", kind="rule", state="draft")
        self.assertEqual(result["integrity"], "passed")
        self.assertEqual(result["findings"], [])
        self.assertNotIn("approved", result)
        self.assertEqual(list(self.fixture.db.iterdump()), before)

    def test_structural_span_past_its_first_revision_matches_its_membership(self):
        options = {"reader": "framework-paragraphs", "metadata": metadata(edit_ownership="human"),
                   "sections": {"1. Scope": {"entity_id": "custom_scope", "display_id": "CX-01"}}}
        raw = b"# Custom\n\n## 1. Scope\n\nKeep `exact` bytes.\n"
        packet = read_structural_source("manual/custom.md", raw, options).packets[0]
        predecessor = {"revision_id": "revision_" + "a" * 64, "sha256": "a" * 64}
        second = packet_fields(entity_id=packet.entity_id, kind=packet.kind, body=packet.body, term="",
                               metadata=packet.fields["metadata"], placement=packet.fields["placement"],
                               predecessor=predecessor)
        members = [(packet.entity_id, second["revision_id"])]
        self.assertNotEqual(packet.revision_id, second["revision_id"])
        with patch.object(item_integrity, "stored_revision", return_value={"predecessor": predecessor}) as stored:
            self.assertEqual(item_integrity.structural_selection(None, [packet], members), members)
            stored.assert_called_once_with(None, second["revision_id"])
            changed = read_structural_source("manual/custom.md", raw.replace(b"exact", b"other"), options).packets
            self.assertNotEqual(item_integrity.structural_selection(None, changed, members), members)
        self.assertEqual(item_integrity.structural_selection(None, [packet], []), [(packet.entity_id, packet.revision_id)])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.doctrine.item_integrity"],
}
