"""Request ownership drives purge closure without erasing retained conversion evidence."""

import json
import unittest

from records_fixture import RecordsFixture
from design_spec_fixture import DesignSpecFixture
from delegation_conversion_fixture import STAMP, convert
from kaizen_components import delegation_conversion as conversion
from kaizen_components.manage import record_purge, record_purge_apply, record_purge_planning
from kaizen_components.database_lifecycle.integrity_report import REFERENCE_DOMAINS
from kaizen_components.delegation_hashes import packet_hash
from kaizen_components.denials import KaizenDenied


class DelegationPurgeChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(record_purge)
        self.addCleanup(self.fixture.close)
        for identifier, parent in (("sp_request", None), ("sp_first", "sp_request"), ("sp_second", "sp_request")):
            row = dict(id=identifier, created_at=STAMP, packet_type="ingest" if parent else "request",
                       target_id="p_missing", request_id=parent, title="Packet", summary="Evidence.",
                       body="Body.", payload_json="{}")
            row["content_hash"] = packet_hash(row)
            self.fixture.execute(f"INSERT INTO subagent_packets ({','.join(row)}) VALUES ({','.join('?' for _ in row)})",
                                 tuple(row.values()))
        self.fixture.db.commit()

    def selected(self, identifier):
        return record_purge_planning._assemble_plan(self.fixture, {"targets": [{"table": "subagent_packets",
                                                                     "record_ids": [identifier]}]}, planned_at=STAMP)

    def delete(self, identifier):
        plan, selected, metadata = self.selected(identifier)
        return self.fixture.write(lambda conn, attempt: record_purge_apply._delete_selected(
            conn, plan, selected, metadata))

    def test_request_preview_and_delete_include_all_results(self):
        plan, selected, _ = self.selected("sp_request")
        self.assertEqual(plan["counts"], {"subagent_packets": 3})
        self.assertEqual(set(selected["subagent_packets"]), {("sp_request",), ("sp_first",), ("sp_second",)})
        self.assertEqual(plan["delete_order"], ["subagent_packets"])
        self.delete("sp_request")
        self.assertEqual(self.fixture.execute("SELECT COUNT(*) FROM subagent_packets").fetchone()[0], 0)

    def test_result_delete_retains_request_and_sibling_until_final_answer_removed(self):
        self.delete("sp_first")
        self.assertEqual(self.fixture.execute("SELECT id FROM subagent_packets ORDER BY id").fetchall(),
                         [("sp_request",), ("sp_second",)])
        self.delete("sp_second")
        self.assertEqual(self.fixture.execute("SELECT COUNT(*) FROM subagent_packets WHERE request_id='sp_request'").fetchone()[0], 0)
        self.assertEqual(self.fixture.execute("SELECT id FROM subagent_packets").fetchall(), [("sp_request",)])

    def test_reference_is_classified_and_detects_orphans(self):
        reference = ("subagent_packets", "request_id", "subagent_packets", "id")
        self.assertIn(reference, record_purge_planning.REFERENCES)
        self.assertEqual(REFERENCE_DOMAINS[reference], "record_reads")
        self.fixture.execute("UPDATE subagent_packets SET request_id='sp_absent' WHERE id='sp_first'")
        orphans = self.fixture.execute(
            "SELECT ct.id FROM subagent_packets ct LEFT JOIN subagent_packets pt ON ct.request_id=pt.id "
            "WHERE ct.request_id IS NOT NULL AND pt.id IS NULL").fetchall()
        self.assertEqual(orphans, [("sp_first",)])

    def test_receipt_retention_refuses_surviving_dependents(self):
        convert(self.fixture)
        selected = {"operation_receipt": {(conversion.RECEIPT_ID,): {"request_id": conversion.RECEIPT_ID}}}
        with self.assertRaises(KaizenDenied) as refused:
            conversion.protect_conversion_receipts(self.fixture, selected)
        self.assertEqual(refused.exception.code, "DENIED_DELEGATION_EVIDENCE_REFERENCED")
        selected["subagent_packets"] = {(f"sp_{index}",): {"id": f"sp_{index}"} for index in range(3)}
        conversion.protect_conversion_receipts(self.fixture, selected)
        conversion.protect_conversion_receipts(self.fixture, {})

    def test_purge_preview_refuses_artifact_bound_by_retained_packet(self):
        self.fixture.execute(
            "INSERT INTO artifacts (id,created_at,kind,path,sha256,summary,body,content_hash) "
            "VALUES (?,?, 'design_spec', 'managed/MANIFEST.json',?,'Specification.','{}',?)",
            ("a_spec", STAMP, "a" * 64, "b" * 64))
        payload = json.dumps({"delegation": {"design_specs": [{"artifact_id": "a_spec", "sha256": "a" * 64}]}})
        self.set_payload(payload)
        target = {"targets": [{"table": "artifacts", "record_ids": ["a_spec"]}]}
        with self.assertRaises(KaizenDenied) as refused:
            record_purge_planning._assemble_plan(self.fixture, target, planned_at=STAMP)
        self.assertEqual(refused.exception.code, "DENIED_DESIGN_SPEC_REFERENCED")
        self.set_payload("{}")
        plan, _, _ = record_purge_planning._assemble_plan(self.fixture, target, planned_at=STAMP)
        self.assertEqual(plan["counts"], {"artifacts": 1})

    def set_payload(self, payload):
        from kaizen_components.delegation_hashes import PACKET_FIELDS

        row = self.fixture.execute(
            f"SELECT {','.join(PACKET_FIELDS)} FROM subagent_packets WHERE id='sp_request'").fetchone()
        packet = dict(zip(PACKET_FIELDS, row, strict=True))
        packet["payload_json"] = payload
        self.fixture.execute("UPDATE subagent_packets SET payload_json=?,content_hash=? WHERE id='sp_request'",
                             (payload, packet_hash(packet)))

    def test_purge_cannot_target_specification_ownership_receipt(self):
        spec = DesignSpecFixture(self, record_purge)
        spec.import_spec()
        receipt = spec.records.execute(
            "SELECT request_id FROM operation_receipt WHERE operation='design_spec/import'").fetchone()[0]
        with self.assertRaises(KaizenDenied) as refused:
            record_purge_planning._assemble_plan(spec.records, {"targets": [
                {"table": "operation_receipt", "record_ids": [receipt]}]}, planned_at=STAMP)
        self.assertEqual(refused.exception.code, "DENIED_PURGE_TABLE_NOT_ORDINARY_ROOT")
        from kaizen_components.design_specs import assert_receipts_unreferenced

        with self.assertRaises(KaizenDenied) as retained:
            assert_receipts_unreferenced(spec.records, [receipt])
        self.assertEqual(retained.exception.code, "DENIED_DESIGN_SPEC_REFERENCED")


if __name__ == "__main__":
    unittest.main()

KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        'kaizen_components.manage.record_purge',
        'kaizen_components.manage.record_purge_apply',
        'kaizen_components.manage.record_purge_planning',
        'kaizen_components.delegation_conversion',
    ],
    "effect": "database",
}
