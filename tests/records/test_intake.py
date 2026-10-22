"""Structured intake rollback, replay, fidelity, admission, and bounded retrieval."""

from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture
from kaizen_components import db
from kaizen_components.manage import content_store_records as stores
from kaizen_components import verification_receipts as receipts
import kaizen_components.verify.delegation_records as verify_delegation_records
import kaizen_components.verify.source_records as verify_source_records
from kaizen_components import intake_records as intake
from kaizen_components.manage import intake_operations as operations
from kaizen_components import intake_io
import kaizen_components.adapt.source_records as adapt_source_records
import kaizen_components.manage.intake_records as manage_intake_records
import kaizen_components.verify.source_checks as verify_source_checks
from kaizen_components import intake_source_parser as parser, intake_store as storage, intake_store_schema as schema
from kaizen_components import intake_store_reads as reads
from kaizen_components.denials import KaizenDenied


class IntakeFixture:
    extra_modules = ()

    def setUp(self):
        self.fixture = RecordsFixture(
                           db,
                           stores,
                           adapt_source_records,
                           intake,
                           manage_intake_records,
                           verify_source_checks,
                           operations,
                           receipts,
                           verify_delegation_records,
                           verify_source_records,
                           *self.extra_modules,
                       )
        self.addCleanup(self.fixture.close)
        temporary = tempfile.TemporaryDirectory(dir=os.environ["KAIZEN_TEST_FIXTURE_ROOT"], prefix="intake-integration-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for module, name in ((parser, "DATA_ROOT"), (reads, "DATA_ROOT"), (storage, "TOOL_ROOT"), (intake_io, "TOOL_ROOT")):
            self.enterContext(patch.object(module, name, self.root))
        names = {key: name if name.startswith("test_") else "test_" + name for key, name in schema.TABLES.items()}
        self.enterContext(patch.object(schema, "TABLES", names))
        self.bundle = self.root / "generation/transcriptor/YT_transcripts/channel/video_abcdefghijk"
        frames = self.bundle / "frames"
        frames.mkdir(parents=True)
        self.source = self.bundle / "abcdefghijk.generated.json"
        self.image = frames / "capture.png"
        self.image.write_bytes(b"\x89PNG\r\n\x1a\nsynthetic frame")
        self.frame_manifest = frames / "frames.manifest.json"
        self.video_url = "https://www.youtube.com/watch?v=abcdefghijk"
        self.document = {"video_id": "abcdefghijk", "video_url": self.video_url, "source": "generated",
                         "is_generated": True, "language_code": "en", "snippet_count": 3, "snippets": [
                             {"text": "Enable 雪 capture", "start": 0.25, "duration": 3.75},
                             {"text": "Capture overlaps", "start": 2, "duration": 2},
                             {"text": "Save the level", "start": 4, "duration": 2}]}
        self.source.write_text(json.dumps(self.document, ensure_ascii=False), encoding="utf-8")
        self.frame_manifest.write_text(json.dumps({"source_url": self.video_url, "frame_count": 1, "frames": [
            {"index": 0, "seconds": 4, "frame_file": "capture.png", "note": "Capture cue."}]}), encoding="utf-8")
        self.ingest, self.digest = self.store("ingest"), self.store("digest")
        self.ingest_location, self.digest_location = storage.STORE_FILES["ingest"], storage.STORE_FILES["digest"]
        self.fixture.execute("INSERT INTO source_locks(id,created_at,source_id,authority_tier,"
                             "url_or_repository,summary,body) VALUES(?,?,?,?,?,?,?)",
                             ("source", "now", "source", "primary", self.video_url, "Fixture", "Fixture"))
        self.fixture.db.commit()
        self.stage = {"store_id": self.ingest, "source_id": "source", "path": self.relative(self.source),
                      "frame_manifest_path": self.relative(self.frame_manifest), "request_id": "stage"}
        self.source_bytes = {path: path.read_bytes() for path in self.bundle.rglob("*") if path.is_file()}

    def relative(self, path):
        return path.relative_to(self.root).as_posix()

    def store(self, role):
        return stores.register_content_store({"role": role, "scope_kind": "project", "scope_name": "fixture",
            "location": storage.STORE_FILES[role], "schema_contract": f"youtube-{role}/v1"})["id"]

    def selection(self, staged, *, store_id=None):
        return {"store_id": store_id or self.ingest, "object_key": staged["object_key"], "generation": staged["generation"]}

    def proof(self, staged, conclusion="VERIFIED_ACCEPTABLE", target=None):
        return verify_source_records.record_source_conformance({"summary": "Fixture verification.", "body": "Fidelity reviewed.",
            "conclusion": conclusion, "candidate_id": staged["id"], "object_sha256": staged["object_sha256"],
            "to_store_id": target or self.digest, "object_key": staged["object_key"]})["id"]

    def admission(self, staged, **proof_options):
        return {"from_store_id": self.ingest, "to_store_id": self.digest, "object_key": staged["object_key"],
                "generation": staged["generation"], "verification_id": self.proof(staged, **proof_options),
                "request_id": "admit"}

    def assert_sources_unchanged(self):
        self.assertEqual({path: path.read_bytes() for path in self.source_bytes}, self.source_bytes)
        self.assertEqual({path for path in self.bundle.rglob("*") if path.is_file()}, set(self.source_bytes))

    def fail_binding(self, sql, parameters=()):
        if sql.startswith("INSERT INTO content_store_object"):
            raise RuntimeError("injected finalization failure")
        return self.execute(sql, parameters)


class IntakeChecks(IntakeFixture, unittest.TestCase):
    def test_stage_interruption_recovers_one_generation_and_locks_store(self):
        self.execute = self.fixture.execute
        with patch.object(self.fixture, "execute", self.fail_binding), self.assertRaisesRegex(RuntimeError, "injected"):
            manage_intake_records.stage_object(self.stage)
        self.assertEqual(self.fixture.execute("SELECT state FROM operation_receipt WHERE request_id='stage'").fetchone(), ("prepared",))
        with self.assertRaises(KaizenDenied) as busy:
            manage_intake_records.stage_object({**self.stage, "request_id": "contender", "object_key": "another/source"})
        self.assertEqual(busy.exception.code, "DENIED_CONTENT_OBJECT_BUSY")
        result = manage_intake_records.stage_object(self.stage)
        self.assertEqual(result["generation"], 1)
        self.assertEqual(manage_intake_records.stage_object(self.stage), {**result, "replayed": True})
        with storage.connection(self.ingest_location, "ingest") as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM test_source_package").fetchone(), (1,))
            names = [row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            self.assertTrue(all(name.startswith("test_") for name in names))
        self.assert_sources_unchanged()

    def test_effect_interruption_reports_prepared_intent_and_retries(self):
        with patch.object(storage, "put_package", side_effect=RuntimeError("injected store failure")):
            with self.assertRaisesRegex(RuntimeError, "injected"):
                manage_intake_records.stage_object(self.stage)
        report = manage_intake_records.reconcile_intake({"store_id": self.ingest})
        self.assertEqual(report["pending"][0]["request_id"], "stage")
        self.assertEqual(report["findings"][0]["observed"], "store_absent")
        self.assertFalse((self.root / self.ingest_location).exists())
        self.assertEqual(manage_intake_records.stage_object(self.stage)["generation"], 1)

    def test_admission_interruption_preserves_structured_lineage_without_copying_assets(self):
        staged = manage_intake_records.stage_object(self.stage)
        payload = self.admission(staged)
        self.execute = self.fixture.execute
        with patch.object(self.fixture, "execute", self.fail_binding), self.assertRaisesRegex(RuntimeError, "injected"):
            manage_intake_records.admit_object(payload)
        indexed = storage.package_index(self.digest_location, "digest")
        self.assertEqual(indexed[0]["lineage"], {"from_store_id": self.ingest, "candidate_id": staged["id"],
                                              "verification_id": payload["verification_id"]})
        result = manage_intake_records.admit_object(payload)
        self.assertEqual(manage_intake_records.admit_object(payload), {**result, "replayed": True})
        self.assertEqual(self.fixture.execute("SELECT COUNT(*) FROM content_store_object WHERE content_store_id=?",
                                             (self.digest,)).fetchone(), (1,))
        self.assertEqual(sorted(path.relative_to(self.root).as_posix() for path in (self.root / self.digest_location).parent.rglob("*")),
                         sorted([self.ingest_location, self.digest_location]))
        self.assertEqual(storage.read_package(self.ingest_location, "ingest", staged["object_key"], 1),
                         storage.read_package(self.digest_location, "digest", result["object_key"], result["generation"]))
        self.assert_sources_unchanged()

    def test_failed_or_unbound_verification_cannot_admit(self):
        staged = manage_intake_records.stage_object(self.stage)
        for kwargs in ({"conclusion": "VERIFICATION_FAILED"}, {"target": "unrelated"}):
            with self.assertRaises(KaizenDenied) as denied:
                manage_intake_records.admit_object(self.admission(staged, **kwargs))
            self.assertEqual(denied.exception.code, "DENIED_ADMIT_WITHOUT_VERIFY_RECEIPT")
        with self.assertRaises(KaizenDenied):
            verify_source_records.record_source_conformance({"summary": "Missing candidate identity."})
        self.assertFalse((self.root / self.digest_location).exists())

    def test_source_checks_changed_and_missing_frames_block_admission(self):
        staged = manage_intake_records.stage_object(self.stage)
        payload = self.admission(staged)
        self.assertEqual(verify_source_checks.source_check(self.selection(staged))["verdict"], "match")
        for observed in ("changed", "missing"):
            if observed == "changed":
                self.image.write_bytes(b"changed image")
            else:
                self.image.unlink()
            report = verify_source_checks.source_check(self.selection(staged))
            self.assertEqual(report["verdict"], "mismatch")
            self.assertEqual(report["findings"][0]["observed"], observed)
            with self.assertRaises(KaizenDenied):
                manage_intake_records.admit_object(payload)
        self.assertFalse((self.root / self.digest_location).exists())

    def test_corrupted_structured_text_is_refused_despite_unchanged_package_hash(self):
        staged = manage_intake_records.stage_object(self.stage)
        with closing(sqlite3.connect(self.root / self.ingest_location)) as connection:
            trigger = connection.execute("SELECT sql FROM sqlite_master WHERE name='test_source_unit_no_update'").fetchone()[0]
            connection.execute("DROP TRIGGER test_source_unit_no_update")
            connection.execute("UPDATE test_source_unit SET text='changed' WHERE unit_key='caption/0'")
            connection.execute(trigger)
            connection.commit()
        with self.assertRaises(KaizenDenied) as denied:
            adapt_source_records.conform_read(self.selection(staged))
        self.assertEqual(denied.exception.code, "DENIED_INTAKE_PACKAGE_INVALID")

    def test_read_selectors_preserve_overlap_and_half_open_caption_bounds(self):
        staged = manage_intake_records.stage_object(self.stage)
        selection = self.selection(staged)
        overlap = adapt_source_records.conform_read({**selection, "kind": "caption", "at_seconds": "2"})
        self.assertEqual([unit["unit_key"] for unit in overlap["units"]], ["caption/0", "caption/1"])
        boundary = adapt_source_records.conform_read({**selection, "at_seconds": "4"})
        self.assertEqual([unit["unit_key"] for unit in boundary["units"]], ["caption/2", "frame/0"])
        first = adapt_source_records.conform_read({**selection, "text": "CAPTURE", "limit": 1})
        second = adapt_source_records.conform_read({**selection, "text": "CAPTURE", "limit": 1, "offset": first["next_offset"]})
        self.assertEqual(first["units"][0]["text"], "Enable 雪 capture")
        self.assertEqual(second["units"][0]["unit_key"], "caption/1")
        for field, value in (("limit", True), ("offset", -1), ("at_seconds", True)):
            with self.subTest(field=field), self.assertRaises(KaizenDenied):
                adapt_source_records.conform_read({**selection, field: value})

    def test_manual_and_generated_tracks_have_separate_default_keys(self):
        generated = manage_intake_records.stage_object(self.stage)
        manual = self.bundle / "abcdefghijk.manual.json"
        manual.write_text(json.dumps({**self.document, "source": "manual", "is_generated": False}), encoding="utf-8")
        other = manage_intake_records.stage_object({**self.stage, "path": self.relative(manual), "request_id": "manual"})
        self.assertEqual(generated["object_key"], "youtube/abcdefghijk/generated/en")
        self.assertEqual(other["object_key"], "youtube/abcdefghijk/manual/en")
        self.assertEqual((generated["generation"], other["generation"]), (1, 1))
        self.assertEqual(len(storage.package_index(self.ingest_location, "ingest")), 2)

    def test_paths_boolean_generation_and_unbound_source_lock_are_refused(self):
        for key in ("../outside", "D:/outside", "/outside", "result:stream", "CON", "folder/result. "):
            with self.subTest(key=key), self.assertRaises(KaizenDenied):
                manage_intake_records.stage_object({**self.stage, "object_key": key})
        with self.assertRaises(KaizenDenied):
            intake._resolve_staged({"store_id": self.ingest, "object_key": "source", "generation": True})
        self.fixture.execute("UPDATE source_locks SET url_or_repository='https://example.invalid/other'")
        self.fixture.db.commit()
        with self.assertRaises(KaizenDenied):
            manage_intake_records.stage_object(self.stage)
        self.assertFalse((self.root / self.ingest_location).exists())

    def test_read_of_missing_store_creates_nothing(self):
        with self.assertRaises(KaizenDenied) as denied:
            storage.read_package(self.ingest_location, "ingest", "source", 1)
        self.assertEqual(denied.exception.code, "DENIED_STAGED_STORE_MISSING")
        self.assertFalse((self.root / self.ingest_location).parent.exists())

    def test_prepare_rollback_has_no_external_effect(self):
        execute = self.fixture.execute
        def fail_prepare(sql, parameters=()):
            result = execute(sql, parameters)
            if sql.startswith("INSERT INTO operation_receipt"):
                raise RuntimeError("injected prepare failure")
            return result
        with patch.object(self.fixture, "execute", fail_prepare), self.assertRaisesRegex(RuntimeError, "injected"):
            manage_intake_records.stage_object(self.stage)
        self.assertFalse((self.root / self.ingest_location).exists())
        self.assertIsNone(self.fixture.execute("SELECT request_id FROM operation_receipt WHERE request_id='stage'").fetchone())
        self.assert_sources_unchanged()

    def test_conflicting_external_package_is_not_overwritten_by_prepared_retry(self):
        with patch.object(storage, "put_package", side_effect=RuntimeError("interrupted")):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                manage_intake_records.stage_object(self.stage)
        manual = self.bundle / "abcdefghijk.manual.json"
        manual.write_text(json.dumps({**self.document, "source": "manual", "is_generated": False}), encoding="utf-8")
        package = parser.load_package(self.relative(manual))
        key = "youtube/abcdefghijk/generated/en"
        storage.put_package(self.ingest_location, "ingest", key, 1, package)
        with self.assertRaises(KaizenDenied) as denied:
            manage_intake_records.stage_object(self.stage)
        self.assertEqual(denied.exception.code, "DENIED_INTAKE_PACKAGE_CONFLICT")
        self.assertEqual(storage.read_package(self.ingest_location, "ingest", key, 1), package)
        self.assertEqual(self.fixture.execute("SELECT state FROM operation_receipt WHERE request_id='stage'").fetchone(), ("prepared",))
        self.assertEqual(self.fixture.execute("SELECT COUNT(*) FROM content_store_object").fetchone(), (0,))

    def test_changed_request_cannot_reuse_completed_retry_identity(self):
        first = manage_intake_records.stage_object(self.stage)
        with self.assertRaises(KaizenDenied) as denied:
            manage_intake_records.stage_object({**self.stage, "object_key": "different/key"})
        self.assertEqual(denied.exception.code, "DENIED_REQUEST_ID_CONFLICT")
        self.assertEqual(storage.package_index(self.ingest_location, "ingest"), [
            {"object_key": first["object_key"], "generation": 1, "package_sha256": first["object_sha256"]}])
        self.assert_sources_unchanged()

    def test_stage_and_admit_require_explicit_retry_ids_before_external_writes(self):
        stage = {key: value for key, value in self.stage.items() if key != "request_id"}
        with self.assertRaises(KaizenDenied) as denied:
            manage_intake_records.stage_object(stage)
        self.assertEqual(denied.exception.code, "DENIED_REQUIRED_FIELDS")
        self.assertFalse((self.root / self.ingest_location).exists())
        staged = manage_intake_records.stage_object(self.stage)
        admit = {key: value for key, value in self.admission(staged).items() if key != "request_id"}
        with self.assertRaises(KaizenDenied) as denied:
            manage_intake_records.admit_object(admit)
        self.assertEqual(denied.exception.code, "DENIED_REQUIRED_FIELDS")
        self.assertFalse((self.root / self.digest_location).exists())
        self.assert_sources_unchanged()




KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "subjects": ['kaizen_components.adapt.source_records', 'kaizen_components.intake_records', 'kaizen_components.manage.intake_records', 'kaizen_components.verify.source_checks', "kaizen_components.manage.intake_operations",
                                  "kaizen_components.intake_store", "kaizen_components.intake_store_reads",
                                  'kaizen_components.verification_receipts', 'kaizen_components.verify.delegation_records', 'kaizen_components.verify.source_records'],
    "effect": "database",
}
