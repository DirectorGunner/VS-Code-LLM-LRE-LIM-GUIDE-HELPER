"""Delegation preparation pins record revisions and supplies complete conditional routes."""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from records_fixture import ROOT, RecordsFixture, plan_payload
from kaizen_components import configuration_settings, db, paths
from kaizen_components.adapt import delegation_payload
from kaizen_components.adapt import delegation_records as packets
from kaizen_components import delegation_sources as sources
from kaizen_components import plan_aggregate_records as plans, plan_owned_task_records as tasks, program_records
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
import kaizen_components.adapt.task_lifecycle as adapt_task_lifecycle
import kaizen_components.scope.task_revision as scope_task_revision
import kaizen_components.scope.task_creation as scope_task_creation
import kaizen_components.adapt.program_lifecycle as adapt_program_lifecycle
import kaizen_components.scope.program_authoring as scope_program_authoring
from kaizen_components.scope import task_order_records as ordering
from kaizen_components.delegation_reads import read_packet
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import character_count, utc_text_hash


def request_payload(**changes):
    return {"title": "Scoped assignment", "summary": "Execute the selected specification.",
            "body": "Allowed: selected implementation. Forbidden: unrelated files. Verify the stated acceptance criteria.",
            **changes}


class PacketFixture(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(
                           db,
                           adapt_completion_authority,
                           adapt_plan_lifecycle,
                           plans,
                           scope_plan_authoring,
                           adapt_task_lifecycle,
                           scope_task_revision,
                           tasks,
                           scope_task_creation,
                           scope_task_revision,
                           adapt_program_lifecycle,
                           program_records,
                           scope_program_authoring,
                           ordering,
                       )
        self.addCleanup(self.fixture.close)
        allocation = ROOT / "work" / (datetime.now(timezone.utc).strftime("%Y%m%d%H%M") + "_packet_source_test_fixtures")
        allocation.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: allocation.rmdir() if allocation.exists() and not any(allocation.iterdir()) else None)
        temporary = tempfile.TemporaryDirectory(dir=allocation, prefix="case-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.enterContext(patch.object(paths, "DB_PATH", self.root / "control.db"))
        settings = {**configuration_settings.snapshot(), "delegation.body_character_limit": 8000}
        self.enterContext(patch.object(configuration_settings, "snapshot", return_value=settings))

    def bundle(self, core="Binding decision: preserve exact bytes."):
        """A real reader fixture: preserved bytes and an integrity-hashed artifact registration."""
        core_bytes, leaf = core.encode("utf-8"), b"COMPLETE CONDITIONAL LEAF: implement all branch requirements."
        files = {"CORE.md": core_bytes, "DETAIL.md": leaf,
                 "INDEX.md": b"Read CORE.md now; read DETAIL.md before branch implementation.",
                 "PROVENANCE.json": b'{"owner_answer":"PRIVATE Q AND A PROVENANCE"}'}
        hashes = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
        manifest = {
            "format": 1, "core": {"path": "CORE.md", "sha256": hashes["CORE.md"]},
            "sections": [{"key": "branch", "path": "DETAIL.md", "sha256": hashes["DETAIL.md"],
                          "covers": "branch requirements", "load_when": "before implementing a branch"}],
            "sources": [], "coverage": [], "files": hashes,
        }
        raw = delegation_payload.canonical(manifest).encode("utf-8")
        digest = hashlib.sha256(raw).hexdigest()
        destination = self.root / "design_specs" / digest
        destination.mkdir(parents=True, exist_ok=True)
        for name, data in {**files, "MANIFEST.json": raw}.items():
            (destination / name).write_bytes(data)
        artifact_id = "a_" + digest[:20]
        path = (destination / "MANIFEST.json").relative_to(ROOT).as_posix()
        value = {"id": artifact_id, "path": path, "sha256": digest, "body": "Preserved specification."}
        self.fixture.execute(
            "INSERT INTO artifacts (id,created_at,kind,path,sha256,summary,body,content_hash) "
            "VALUES (?,?,'design_spec',?,?,'Preserved specification.',?,?) ON CONFLICT(id) DO NOTHING",
            (artifact_id, db.now(), path, digest, value["body"], utc_text_hash(value)),
        )
        self.fixture.db.commit()
        return {"artifact_id": artifact_id, "sha256": digest}

    def plan(self, *, count=2, kind="plan", group=None, core="Binding decision: preserve exact bytes."):
        payload = {**plan_payload(), "tasks": [
            {"title": f"Task {index}", "summary": "Exercise selection."} for index in range(count)]}
        if group:
            payload["plan_group_id"] = group
        binding = self.bundle(core)
        serialized = delegation_payload.canonical(binding)
        with patch.object(
                 scope_plan_authoring,
                 'write_tx',
                 side_effect=lambda operation: self.fixture.write(
                lambda conn, attempt: operation(conn, attempt, serialized)),
             ):
            return scope_plan_authoring.create_plan(payload, kind)

    def member_tasks(self, plan):
        return plans.inspect_plan(plan["id"])["record"]["tasks"]

    def packet_count(self):
        return self.fixture.execute("SELECT COUNT(*) FROM subagent_packets").fetchone()[0]

    def generated(self, packet_id):
        return read_packet(packet_id)["record"]["payload"]["delegation"]


class DelegationPrepareChecks(PacketFixture):
    def test_plan_research_task_and_subset_supply_core_and_defer_leaves(self):
        for kind in ("plan", "research"):
            with self.subTest(kind=kind):
                plan = self.plan(kind=kind)
                members = self.member_tasks(plan)
                for anchor, payload, expected in (
                    (plan["id"], request_payload(), [item["task_id"] for item in members]),
                    (members[0]["task_id"], request_payload(), [members[0]["task_id"]]),
                    (plan["id"], request_payload(task_ids=[members[1]["task_id"], members[0]["task_id"]]),
                     [item["task_id"] for item in members]),
                ):
                    created = packets.prepare_packet(anchor, payload)
                    returned = read_packet(created["id"])
                    self.assertTrue(returned["content_hash_verified"])
                    self.assertTrue(returned["source_integrity_ok"])
                    body = returned["record"]["body"]
                    self.assertIn("Binding decision: preserve exact bytes.", body)
                    self.assertIn("before implementing a branch", body)
                    self.assertNotIn("COMPLETE CONDITIONAL LEAF", json.dumps(returned))
                    self.assertNotIn("PRIVATE Q AND A", json.dumps(returned))
                    self.assertEqual(self.generated(created["id"])["task_ids"], expected)

    def test_program_preserves_pinned_member_order_and_defers_cores(self):
        first = self.plan(group="delegation-program", core="FIRST CORE MUST STAY DEFERRED")
        second = self.plan(group="delegation-program", core="SECOND CORE MUST STAY DEFERRED")
        admitted = second["program_admission"]
        program = scope_program_authoring.reorder_members(admitted["program_id"], {
            "expected_revision_id": admitted["program_revision_id"], "plan_ids": [second["id"], first["id"]]})
        created = packets.prepare_packet(program["id"], request_payload())
        returned = read_packet(created["id"])
        body = returned["record"]["body"]
        self.assertLess(body.index(second["id"]), body.index(first["id"]))
        self.assertIn("before executing this member's work", body)
        self.assertNotIn("CORE MUST STAY DEFERRED", json.dumps(returned))
        manifest = self.generated(created["id"])["source_manifest"]
        self.assertEqual(manifest["program"]["program_revision_id"], program["revision_id"])
        self.assertEqual([item["plan_revision_id"] for item in manifest["plans"]],
                         [second["revision_id"], first["revision_id"]])
        scope_plan_authoring.revise_plan(
            first["id"],
            {"expected_revision_id": first["revision_id"],
                                       "summary": "Current head changes after program membership."},
        )
        later = packets.prepare_packet(program["id"], request_payload())
        self.assertEqual(self.generated(later["id"])["source_manifest"]["plans"][1]["plan_revision_id"],
                         first["revision_id"])

    def test_current_task_revision_is_pinned_after_task_edit(self):
        plan = self.plan()
        member = self.member_tasks(plan)[0]
        revised = scope_task_revision.revise_task(
                      member["task_id"],
                      {
            "expected_revision_id": member["task_revision_id"], "expected_plan_revision_id": plan["revision_id"],
            "summary": "Revised task content.",
        },
                  )
        created = packets.prepare_packet(plan["id"], request_payload())
        manifest = self.generated(created["id"])["source_manifest"]
        self.assertEqual(manifest["plans"][0]["tasks"][0]["task_revision_id"], revised["revision_id"])

    def test_wrong_targets_unbound_plans_and_invalid_subsets_write_nothing(self):
        plan, other = self.plan(), self.plan()
        member = self.member_tasks(plan)[0]["task_id"]
        wrong = self.member_tasks(other)[0]["task_id"]
        unbound = scope_plan_authoring.create_plan(plan_payload())
        cases = [("absent", request_payload()), (unbound["id"], request_payload()),
                 (plan["id"], request_payload(task_ids=[wrong])), (plan["id"], request_payload(task_ids=[])),
                 (plan["id"], request_payload(task_ids=[member, member])),
                 (member, request_payload(task_ids=[member]))]
        for anchor, payload in cases:
            with self.subTest(anchor=anchor, payload=payload):
                with self.assertRaises(KaizenDenied) as denied:
                    packets.prepare_packet(anchor, payload)
                self.assertIn("required_action", denied.exception.fields)
                self.assertEqual(self.packet_count(), 0)

    def test_reserved_metadata_and_unknown_fields_are_refused(self):
        plan = self.plan()
        for key in ("task_ids", "source_manifest", "design_specs", "delegation"):
            with self.subTest(key=key), self.assertRaises(KaizenDenied):
                packets.prepare_packet(plan["id"], request_payload(payload_json={key: []}))
        for metadata in ("{}", [], None):
            with self.assertRaises(KaizenDenied):
                packets.prepare_packet(plan["id"], request_payload(payload_json=metadata))
        with self.assertRaises(KaizenDenied):
            packets.prepare_packet(plan["id"], request_payload(target_id="invented"))
        self.assertEqual(self.packet_count(), 0)

    def test_removed_task_is_refused_as_anchor_or_subset_member(self):
        plan = self.plan()
        member = self.member_tasks(plan)[0]["task_id"]
        ordering.delete_task(member, {"expected_plan_revision_id": plan["revision_id"]})
        for anchor, payload, code in ((member, request_payload(), "DENIED_DELEGATION_TARGET"),
                                      (plan["id"], request_payload(task_ids=[member]), "DENIED_DELEGATION_TASK_SELECTION")):
            with self.assertRaises(KaizenDenied) as denied:
                packets.prepare_packet(anchor, payload)
            self.assertEqual(denied.exception.code, code)
        self.assertEqual(self.packet_count(), 0)

    def test_final_request_body_accepts_8000_and_refuses_8001_and_larger(self):
        plan = self.plan()
        sample = packets.prepare_packet(plan["id"], request_payload(body="assignment"))
        generated_characters = character_count(read_packet(sample["id"])["record"]["body"]) - len("assignment")
        accepted = packets.prepare_packet(plan["id"], request_payload(body="w" * (8000 - generated_characters)))
        self.assertEqual(character_count(read_packet(accepted["id"])["record"]["body"]), 8000)
        before = self.packet_count()
        for final_characters in (8001, 12000):
            with self.assertRaises(KaizenDenied) as denied:
                packets.prepare_packet(plan["id"], request_payload(body="w" * (final_characters - generated_characters)))
            self.assertEqual(denied.exception.code, "DENIED_DELEGATION_BODY_CHARACTER_LIMIT")
        self.assertEqual(self.packet_count(), before)

    def test_selection_changes_between_snapshot_and_insert_refuse(self):
        plan = self.plan()
        member = self.member_tasks(plan)[0]
        original_write = self.fixture.write

        def concurrent_write(operation, **kwargs):
            scope_task_revision.revise_task(
                member["task_id"],
                {
                "expected_revision_id": member["task_revision_id"], "expected_plan_revision_id": plan["revision_id"],
                "summary": "Concurrent valid revision.",
            },
            )
            return original_write(operation, **kwargs)

        with patch.object(db, "write_tx", side_effect=concurrent_write), self.assertRaises(KaizenDenied) as denied:
            packets.prepare_packet(plan["id"], request_payload())
        self.assertEqual(denied.exception.code, "DENIED_DELEGATION_SOURCE_CHANGED")
        self.assertEqual(self.packet_count(), 0)

    def test_missing_or_corrupt_managed_bytes_refuse_preparation(self):
        plan = self.plan()
        created = packets.prepare_packet(plan["id"], request_payload())
        recorded = self.generated(created["id"])["design_specs"][0]["sections"][0]["path"]
        self.assertFalse(Path(recorded).is_absolute())
        stored = self.fixture.execute("SELECT body,payload_json FROM subagent_packets").fetchone()
        self.assertNotIn(str(ROOT), stored[0] + stored[1])
        self.assertNotIn(ROOT.as_posix(), stored[0] + stored[1])
        section = ROOT / recorded
        for missing in (False, True):
            if missing:
                section.unlink()
            else:
                section.write_text("tampered", encoding="utf-8")
            with self.assertRaises(KaizenDenied):
                packets.prepare_packet(plan["id"], request_payload())
        self.assertEqual(self.packet_count(), 1)


class DelegationImportChecks(unittest.TestCase):
    def test_typed_import_plan_preparation_and_later_owner_answer_edit_keep_original_specification(self):
        from types import SimpleNamespace
        from design_spec_fixture import DesignSpecFixture
        from kaizen_components.scope import plan_qa_records as qa

        fixture = DesignSpecFixture(self)
        settings = {**configuration_settings.snapshot(), "delegation.body_character_limit": 8000}
        with patch.object(configuration_settings, "snapshot", return_value=settings), \
                patch.object(scope_plan_authoring, 'write_tx', side_effect=fixture.write):
            plan = scope_plan_authoring.create_plan({**plan_payload(), "design_spec_path": str(fixture.path)})
        with patch.object(configuration_settings, "snapshot", return_value=settings):
            request = packets.prepare_packet(plan["id"], request_payload())
        before = read_packet(request["id"])
        qa.answer_question(SimpleNamespace(
            id=fixture.answer["id"], body="A later owner answer changes the current decision.", body_file=None,
            expected_content_hash=fixture.answer["content_hash"], expected_record_revision_id=fixture.plan["revision_id"],
            answered_by="owner"))
        (fixture.work / "CORE.md").unlink()
        after = read_packet(request["id"])
        self.assertEqual(before["record"], after["record"])
        self.assertTrue(after["source_integrity_ok"])
        self.assertIn("Preserve the user's exact specification.", after["record"]["body"])
        self.assertNotIn("A later owner answer", json.dumps(after))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "subjects": ["kaizen_components.adapt.delegation_records", "kaizen_components.delegation_sources",
                                  "kaizen_components.adapt.delegation_payload"],
    "effect": "database",
}
