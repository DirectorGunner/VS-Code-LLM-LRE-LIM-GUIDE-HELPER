"""Delegation results preserve request identities and reads expose honest integrity facts."""

import json
from unittest.mock import patch

from tests.records.test_delegation import ROOT, PacketFixture, request_payload
from tests.records.delegation_conversion_fixture import convert, original_hash, original_rows
from kaizen_components import db, delegation_conversion
from kaizen_components.configuration_settings import integer
from kaizen_components.adapt import delegation_records as packets
from kaizen_components import delegation_reads as reads
import kaizen_components.scope.plan_authoring as scope_plan_authoring
import kaizen_components.scope.task_revision as scope_task_revision
from kaizen_components.delegation_hashes import packet_hash
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import character_count


class DelegationReadChecks(PacketFixture):
    def test_results_are_multiple_ordered_and_change_computed_state(self):
        plan = self.plan()
        request = packets.prepare_packet(plan["id"], request_payload(payload_json={"owner": "parent"}))
        with patch.object(db, "now", return_value="2026-09-20T10:00:00+00:00"):
            first = packets.accept_packet(request["id"], request_payload(title="First result", payload_json={"evidence": "verified"}))
        with patch.object(db, "now", return_value="2026-09-20T11:00:00+00:00"):
            second = packets.accept_packet(request["id"], request_payload(title="Second result"))
        returned = reads.read_packet(request["id"])
        self.assertEqual(returned["state"], "answered")
        self.assertEqual([item["id"] for item in returned["results"]], [second["id"], first["id"]])
        result = reads.read_packet(first["id"])
        self.assertTrue(result["request_link_verified"])
        self.assertEqual(result["request"]["id"], request["id"])
        self.assertEqual(result["record"]["payload"]["metadata"], {"evidence": "verified"})
        self.assertEqual(self.generated(first["id"]), self.generated(request["id"]))
        self.assertEqual(reads.search_packets(status="unanswered")["records"], [])
        self.assertEqual([item["id"] for item in reads.search_packets(status="answered")["records"]], [request["id"]])
        self.fixture.execute("DELETE FROM subagent_packets WHERE id=?", (first["id"],))
        self.fixture.db.commit()
        self.assertEqual(reads.read_packet(request["id"])["state"], "answered")
        self.fixture.execute("DELETE FROM subagent_packets WHERE id=?", (second["id"],))
        self.fixture.db.commit()
        self.assertEqual(reads.read_packet(request["id"])["state"], "unanswered")

    def test_result_bound_is_8000_and_missing_or_nonrequest_anchor_refuses(self):
        plan = self.plan()
        request = packets.prepare_packet(plan["id"], request_payload())
        result = packets.accept_packet(request["id"], request_payload(body="w" * 8000))
        self.assertEqual(character_count(reads.read_packet(result["id"])["record"]["body"]), 8000)
        for anchor, payload in ((request["id"], request_payload(body="w" * 8001)),
                                ("missing", request_payload()), (result["id"], request_payload()),
                                (plan["id"], request_payload())):
            with self.assertRaises(KaizenDenied) as denied:
                packets.accept_packet(anchor, payload)
            self.assertIn("required_action", denied.exception.fields)
        self.assertEqual(self.packet_count(), 2)

    def test_every_active_hash_field_is_verified_and_tampered_request_cannot_accept(self):
        request = packets.prepare_packet(self.plan()["id"], request_payload())
        original = reads.packet_row(self.fixture, request["id"])
        for field in ("created_at", "packet_type", "target_id", "request_id", "title", "summary", "body", "payload_json"):
            with self.subTest(field=field):
                self.fixture.execute(f"UPDATE subagent_packets SET {field}=? WHERE id=?", ("changed", request["id"]))
                self.fixture.db.commit()
                self.assertFalse(reads.read_packet(request["id"])["content_hash_verified"])
                with self.assertRaises(KaizenDenied):
                    packets.accept_packet(request["id"], request_payload())
                self.fixture.execute(f"UPDATE subagent_packets SET {field}=? WHERE id=?", (original[field], request["id"]))
                self.fixture.db.commit()
        self.assertTrue(reads.read_packet(request["id"])["content_hash_verified"])

    def test_historical_null_and_missing_targets_accept_without_inferred_pairing(self):
        convert(self.fixture)
        for anchor, target in (("sp_0", "t_missing"), ("sp_2", None)):
            before = reads.read_packet(anchor)
            self.assertTrue(before["historical_unlinked"])
            self.assertFalse(before["target_exists"])
            self.assertFalse(before["historical_evidence"]["original_target_authenticated"])
            result = packets.accept_packet(anchor, request_payload())
            returned = reads.read_packet(result["id"])
            self.assertEqual(returned["record"].get("target_id"), target)
            self.assertEqual("target_id" in returned["record"], target is not None)
            self.assertTrue(returned["request_link_verified"])
            self.assertFalse(returned["request_historical_evidence"]["original_target_authenticated"])
            self.assertNotIn("historical_unlinked", reads.read_packet(anchor))
        self.assertNotIn("request_id", reads.read_packet("sp_1")["record"])

    def test_each_read_validates_the_conversion_receipt_once(self):
        convert(self.fixture)
        validate = delegation_conversion._validated_receipt
        for read in (reads.search_packets, lambda: reads.read_packet("sp_1"),
                     lambda: reads.open_requests(self.fixture, {"t_missing"})):
            calls = []
            with patch.object(delegation_conversion, "_validated_receipt",
                              side_effect=lambda conn: calls.append(1) or validate(conn)):
                read()
            self.assertEqual(len(calls), 1)

    def test_return_carries_one_payload_form_and_no_null_keys(self):
        request = packets.prepare_packet(self.plan()["id"], request_payload())
        returned = reads.read_packet(request["id"])["record"]
        self.assertIn("payload", returned)
        self.assertNotIn("payload_json", returned)
        self.assertNotIn("request_id", returned)
        listed = reads.search_packets()["records"][0]
        self.assertNotIn("request_id", listed)
        self.fixture.execute("UPDATE subagent_packets SET payload_json='not json' WHERE id=?", (request["id"],))
        self.fixture.db.commit()
        damaged = reads.read_packet(request["id"])
        self.assertFalse(damaged["payload_integrity_ok"])
        self.assertEqual(damaged["record"]["payload_json"], "not json")
        self.assertNotIn("payload", damaged["record"])

    def test_request_removed_before_accept_transaction_leaves_no_result(self):
        request = packets.prepare_packet(self.plan()["id"], request_payload())
        original_write = self.fixture.write

        def concurrent_remove(operation, **kwargs):
            self.fixture.execute("DELETE FROM subagent_packets WHERE id=?", (request["id"],))
            self.fixture.db.commit()
            return original_write(operation, **kwargs)

        with patch.object(db, "write_tx", side_effect=concurrent_remove), self.assertRaises(KaizenDenied):
            packets.accept_packet(request["id"], request_payload())
        self.assertEqual(self.packet_count(), 0)

    def test_historical_metadata_never_becomes_validated_sources_or_task_selection(self):
        rows = original_rows()
        prior = rows[0]
        prior["payload_json"] = json.dumps({"delegation": {"task_ids": ["unvalidated"], "design_specs": ["unvalidated"]}})
        prior["content_hash"] = original_hash(prior)
        convert(self.fixture, rows)
        with patch.object(reads, "read_spec", side_effect=AssertionError("historical caller metadata was trusted")):
            returned = reads.read_packet(prior["id"])
            listed = reads.search_packets(anchor="t_missing")
            open_rows = reads.open_requests(self.fixture, {"t_missing"})
            result = packets.accept_packet(prior["id"], request_payload())
        self.assertEqual(returned["record"]["payload"], json.loads(prior["payload_json"]))
        self.assertTrue(all("task_ids" not in item for item in listed["records"]))
        self.assertTrue(all("task_ids" not in item for item in open_rows))
        self.assertEqual(self.generated(result["id"]), {})

    def test_mismatched_pinned_revision_is_reported_without_changing_body(self):
        request = packets.prepare_packet(self.plan()["id"], request_payload())
        record = reads.packet_row(self.fixture, request["id"])
        payload = json.loads(record["payload_json"])
        payload["delegation"]["source_manifest"]["plans"][0]["plan_revision_hash"] = "0" * 64
        record["payload_json"] = json.dumps(payload)
        self.fixture.execute("UPDATE subagent_packets SET payload_json=?,content_hash=? WHERE id=?",
                             (record["payload_json"], packet_hash(record), record["id"]))
        self.fixture.db.commit()
        returned = reads.read_packet(record["id"])
        self.assertTrue(returned["content_hash_verified"])
        self.assertFalse(returned["source_integrity_ok"])
        self.assertEqual(returned["record"]["body"], record["body"])
        self.assertEqual(returned["source_problems"][0]["code"], "DENIED_DELEGATION_SOURCE_INTEGRITY")

    def test_later_sources_do_not_replace_packet_body_and_corruption_is_reported(self):
        plan = self.plan()
        request = packets.prepare_packet(plan["id"], request_payload())
        stored = reads.read_packet(request["id"])["record"]
        member = self.member_tasks(plan)[0]
        revised = scope_plan_authoring.revise_plan(
                      plan["id"],
                      {"expected_revision_id": plan["revision_id"],
                                                "summary": "Later plan revision."},
                  )
        scope_task_revision.revise_task(
            member["task_id"],
            {"expected_revision_id": member["task_revision_id"],
                                             "expected_plan_revision_id": revised["revision_id"],
                                             "summary": "Later task revision."},
        )
        self.assertTrue(reads.read_packet(request["id"])["source_integrity_ok"])
        binding = self.bundle("NEW CURRENT SPECIFICATION")
        self.fixture.execute("UPDATE plans SET design_spec_json=? WHERE id=?", (json.dumps(binding), plan["id"]))
        self.fixture.db.commit()
        self.assertEqual(reads.read_packet(request["id"])["record"], stored)
        section = ROOT / stored["payload"]["delegation"]["design_specs"][0]["sections"][0]["path"]
        section.write_text("corrupt managed bytes", encoding="utf-8")
        returned = reads.read_packet(request["id"])
        self.assertTrue(returned["content_hash_verified"])
        self.assertFalse(returned["source_integrity_ok"])
        self.assertEqual(returned["record"], stored)
        result = packets.accept_packet(request["id"], request_payload())
        self.assertEqual(self.generated(result["id"]), stored["payload"]["delegation"])

    def test_all_read_entrypoints_leave_durable_rows_unchanged(self):
        plan = self.plan()
        request = packets.prepare_packet(plan["id"], request_payload())
        before = list(self.fixture.db.iterdump())
        with patch.object(db, "write_tx", side_effect=AssertionError("read invoked a durable write")):
            reads.read_packet(request["id"])
            reads.search_packets(anchor=plan["id"], status="unanswered")
            reads.open_requests(self.fixture, {plan["id"]})
        self.assertEqual(list(self.fixture.db.iterdump()), before)

    def test_search_exact_anchor_query_status_limit_and_metadata_only_open_requests(self):
        first, second = self.plan(), self.plan()
        wanted = packets.prepare_packet(first["id"], request_payload(title="Literal % marker"))
        unrelated = packets.prepare_packet(second["id"], request_payload(title="Other"))
        self.assertEqual([item["id"] for item in reads.search_packets(query="%")["records"]], [wanted["id"]])
        self.assertEqual([item["id"] for item in reads.search_packets(anchor=first["id"])["records"]], [wanted["id"]])
        self.assertEqual(len(reads.search_packets(limit=1)["records"]), 1)
        for status in ("recorded", "ingest"):
            with self.assertRaises(KaizenDenied):
                reads.search_packets(status=status)
        for limit in (0, -1, True, integer("record_search.rows_limit") + 1):
            with self.assertRaises(KaizenDenied):
                reads.search_packets(limit=limit)
        with patch.object(reads, "read_spec", side_effect=AssertionError("report expanded specification")):
            open_rows = reads.open_requests(self.fixture, {first["id"]})
        self.assertEqual([item["id"] for item in open_rows], [wanted["id"]])
        self.assertNotIn("body", open_rows[0])
        self.assertNotIn("payload_json", open_rows[0])
        self.assertEqual(reads.open_requests(self.fixture, set()), [])
        packets.accept_packet(wanted["id"], request_payload())
        self.assertEqual(reads.open_requests(self.fixture, {first["id"]}), [])
        self.assertEqual([item["id"] for item in reads.open_requests(self.fixture, {second["id"]})], [unrelated["id"]])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "subjects": ["kaizen_components.delegation_reads", "kaizen_components.adapt.delegation_records"],
    "effect": "database",
}
