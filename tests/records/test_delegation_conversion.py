"""The delegation conversion receipt serves its original rows, bounds their evidence, and refuses any tampering."""

import unittest

from records_fixture import RecordsFixture
from delegation_conversion_fixture import convert
from kaizen_components import delegation_conversion as conversion
from kaizen_components.delegation_hashes import PACKET_FIELDS, packet_hash
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import utc_text_hash
from kaizen_components.json_text import json_text


class DelegationConversionChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture()
        self.addCleanup(self.fixture.close)

    def test_historical_evidence_is_bounded_and_pairing_is_not_inferred(self):
        self.assertEqual(conversion.converted_originals(self.fixture), {})
        self.assertIsNone(conversion.historical_evidence(self.fixture, "sp_0"))
        original = convert(self.fixture)
        self.assertEqual(conversion.converted_originals(self.fixture), {row["id"]: row for row in original})
        request = conversion.historical_evidence(self.fixture, "sp_0")
        self.assertTrue(request["historical_unlinked"])
        self.assertFalse(request["original_target_authenticated"])
        self.assertEqual(request["original_target_id"], "t_missing")
        self.assertNotIn("body", request)
        self.assertNotIn("historical_unlinked", conversion.historical_evidence(self.fixture, "sp_1"))
        self.assertIsNone(conversion.historical_evidence(self.fixture, "sp_other"))
        self.fixture.execute("UPDATE subagent_packets SET request_id='sp_0' WHERE id='sp_1'")
        self.assertNotIn("historical_unlinked", conversion.historical_evidence(self.fixture, "sp_0"))

    def test_receipt_tampering_refuses_even_when_evidence_hash_is_recomputed(self):
        convert(self.fixture)
        evidence = conversion._validated_receipt(self.fixture)
        self.fixture.execute("DROP TRIGGER trg_operation_receipt_terminal")
        evidence["converted"][0]["content_hash"] = "a" * 64
        self.fixture.execute("UPDATE operation_receipt SET reconciliation_facts=?, result_hash=? WHERE request_id=?",
                             (json_text(evidence), utc_text_hash(evidence), conversion.RECEIPT_ID))
        with self.assertRaises(KaizenDenied):
            conversion.historical_evidence(self.fixture, "sp_0")

    def test_hash_authenticates_every_current_field(self):
        row = {field: "sample" for field in PACKET_FIELDS}
        row.update(target_id=None, request_id=None, content_hash="ignored")
        baseline = packet_hash(row)
        for field in PACKET_FIELDS:
            with self.subTest(field=field):
                self.assertNotEqual(packet_hash({**row, field: "changed"}), baseline)
        self.assertEqual(packet_hash({**row, "content_hash": "different"}), baseline)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.delegation_hashes", "kaizen_components.delegation_conversion"],
}


if __name__ == "__main__":
    unittest.main()
