"""Specification admission, source pinning, file identity and recovery checks."""

import json
import os
from pathlib import Path
import stat
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from design_spec_fixture import DesignSpecFixture
from delegation_conversion_fixture import convert, original_hash
from kaizen_components.scope import plan_qa_records as qa
from kaizen_components.denials import KaizenDenied
from kaizen_components.design_specs import (
    assert_artifacts_unreferenced, import_plan_spec, read_spec, recover_imports, referenced_spec_files,
)
from kaizen_components.design_specs import importing, validation
from kaizen_components.design_specs.journal import create_journal
from kaizen_components.design_specs.provenance import assemble, capture_sources
from kaizen_components.design_specs.storage import install, spec_root
from kaizen_components.design_specs.validation import capture_manifest
from kaizen_components.design_specs.references import bindings
from kaizen_components.paths import TOOL_ROOT
from kaizen_components.plan_qa_schema import plan_qa_content_hash


class DurableFileBoundaryChecks(unittest.TestCase):
    def test_linked_parent_escape_is_refused_before_file_read(self):
        declared = os.environ.get("DEVROOT")
        if not declared:
            self.skipTest("Set DEVROOT and run setup/provision-test-fixtures.py once")
        outside = Path(declared).resolve() / "test/file_symlink_escape/test_outside_repo.md"
        source = TOOL_ROOT / "tests/fixtures/file_symlink_escape"
        link = source / "OUTSIDE"
        present_outside, present_link = os.path.lexists(outside), os.path.lexists(link)
        if present_outside:
            details = outside.lstat()
            self.assertTrue(stat.S_ISREG(details.st_mode))
            self.assertFalse(getattr(details, "st_file_attributes", 0) & 0x400)
        if present_link:
            self.assertTrue(link.is_junction() if os.name == "nt" else link.is_symlink())
            self.assertEqual(link.resolve(), outside.parent)
        self.assertFalse(outside.resolve().is_relative_to(TOOL_ROOT.resolve()))
        if not present_outside or not present_link:
            self.skipTest("Durable directory-link fixture is absent; run setup/provision-test-fixtures.py once")

        def metadata():
            details = outside.stat()
            return details.st_ino, details.st_size, details.st_mtime_ns, os.readlink(link)

        before = metadata()
        relative = "OUTSIDE/test_outside_repo.md"
        sentinel_hash = "363a2072baff4863ed43e1ccc7a6ed2d67fd9d056bbaadd22870b9b7338023c6"
        with patch.object(Path, "read_bytes", side_effect=AssertionError("Outside content must not be read")) as reader:
            with self.assertRaises(KaizenDenied) as denied:
                validation._file(source, {"path": relative, "sha256": sentinel_hash}, {}, set())
        reader.assert_not_called()
        self.assertEqual(denied.exception.code, "DENIED_DESIGN_SPEC_INVALID")
        self.assertEqual(denied.exception.fields["path"], relative)
        self.assertEqual(metadata(), before)


class DesignSpecificationChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = DesignSpecFixture(self)
        self.records = self.fixture.records

    def test_import_pins_all_bytes_and_discloses_only_core(self):
        binding = self.fixture.import_spec()
        metadata = read_spec(self.records, binding)
        self.assertTrue(metadata["integrity_ok"])
        self.assertEqual(metadata["core"], "Preserve the user's exact specification.\n")
        self.assertNotIn("before changing storage", json.dumps(metadata))
        self.assertNotIn("core", read_spec(self.records, binding, include_core=False))
        recorded = [metadata[key] for key in ("core_path", "index_path", "manifest_path")]
        recorded += [section["path"] for section in metadata["sections"]]
        recorded += [item["path"] for item in referenced_spec_files(self.records)]
        recorded.append(self.records.execute("SELECT path FROM artifacts").fetchone()[0])
        for value in recorded:
            self.assertFalse(Path(value).is_absolute(), value)
            self.assertNotIn("\\", value)
            self.assertTrue((TOOL_ROOT / value).is_file(), value)
        self.assertEqual((TOOL_ROOT / metadata["sections"][0]["path"]).read_bytes(),
                         (self.fixture.work / "STORAGE.md").read_bytes())
        for path in self.fixture.work.iterdir():
            path.unlink()
        self.assertTrue(read_spec(self.records, binding)["integrity_ok"])
        self.assertEqual(len(referenced_spec_files(self.records)), 6)
        self.assertFalse((spec_root() / ".imports").exists())

    def test_source_changes_after_capture_do_not_change_installed_bytes(self):
        original = importing.install

        def changed_source(*args):
            (self.fixture.work / "CORE.md").write_bytes(b"Changed after validation")
            return original(*args)

        with patch.object(importing, "install", side_effect=changed_source):
            binding = self.fixture.import_spec()
        self.assertEqual(read_spec(self.records, binding)["core"], "Preserve the user's exact specification.\n")

    def test_later_answer_replacement_preserves_provenance_snapshot(self):
        binding = self.fixture.import_spec()
        qa.replace_answer(SimpleNamespace(id=self.fixture.answer["id"], body="A later design.", body_file=None,
            expected_content_hash=self.fixture.answer["content_hash"],
            expected_record_revision_id=self.fixture.plan["revision_id"], answered_by="owner"))
        metadata = read_spec(self.records, binding)
        provenance = json.loads((TOOL_ROOT / metadata["index_path"]).with_name("PROVENANCE.json").read_text("utf-8"))
        self.assertEqual(provenance["sources"][0]["record"]["content_hash"], self.fixture.answer["content_hash"])

    def test_invalid_manifest_shapes_and_routes_are_refused(self):
        for mutation in (
            lambda m: m.update(format=True),
            lambda m: m["core"].update(path="../CORE.md"),
            lambda m: m["sections"][0].update(path="CORE.md"),
            lambda m: m["sections"][0].update(load_when="read if needed"),
            lambda m: m["coverage"][0].update(targets=["missing"]),
            lambda m: m["coverage"][0].update(source_id=[]),
            lambda m: m["sources"][0].update(role="inferred"),
        ):
            with self.subTest(mutation=mutation):
                original = json.loads(json.dumps(self.fixture.manifest))
                mutation(self.fixture.manifest)
                self.fixture.save()
                with self.assertRaises(KaizenDenied):
                    capture_manifest(str(self.fixture.path))
                self.fixture.manifest = original

    def test_duplicate_json_keys_and_changed_file_hash_are_refused(self):
        self.fixture.path.write_text('{"format":1,"format":1}', encoding="utf-8")
        with self.assertRaises(KaizenDenied):
            capture_manifest(str(self.fixture.path))
        self.fixture.save()
        (self.fixture.work / "STORAGE.md").write_bytes(b"Different bytes")
        with self.assertRaises(KaizenDenied):
            capture_manifest(str(self.fixture.path))

    def test_model_or_superseded_binding_source_is_refused(self):
        for answered_by, status in (("model", "answered"), ("owner", "superseded")):
            with self.subTest(answered_by=answered_by, status=status):
                row = self.records.execute(f"SELECT {qa._ROW_SELECT} FROM plan_qa WHERE id=?",
                                           (self.fixture.answer["id"],)).fetchone()
                source = {**dict(zip(qa._ROW_FIELDS, row, strict=True)), "answered_by": answered_by, "status": status}
                expected = plan_qa_content_hash(source)
                self.records.execute("UPDATE plan_qa SET answered_by=?,status=?,content_hash=? WHERE id=?",
                                     (answered_by, status, expected, self.fixture.answer["id"]))
                self.records.db.commit()
                self.fixture.manifest["sources"][0]["content_hash"] = expected
                self.fixture.save()
                with self.assertRaises(KaizenDenied) as denied:
                    self.fixture.import_spec()
                self.assertEqual(denied.exception.fields["status"], status)
                self.assertEqual(denied.exception.fields["answered_by"], answered_by)

    def test_reparse_file_is_refused_before_capture(self):
        target = self.fixture.work / "STORAGE.md"
        original = Path.lstat

        def reparse(path, *args, **kwargs):
            info = original(path, *args, **kwargs)
            if path == target:
                return SimpleNamespace(st_mode=info.st_mode, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
            return info

        with patch.object(Path, "lstat", reparse):
            with self.assertRaises(KaizenDenied):
                capture_manifest(str(self.fixture.path))

    def test_qa_changed_between_journal_and_commit_is_refused(self):
        calls = 0

        def writer(operation, **kwargs):
            nonlocal calls
            result = self.fixture.write(operation, **kwargs)
            calls += 1
            if calls == 1:
                self.records.execute("UPDATE plan_qa SET answered_by='model' WHERE id=?", (self.fixture.answer["id"],))
                self.records.db.commit()
            return result

        with self.assertRaises(KaizenDenied):
            import_plan_spec(str(self.fixture.path), self.fixture.bind, write_tx=writer)
        self.assertEqual(self.records.execute("SELECT state FROM operation_receipt WHERE operation='design_spec/import'")
                         .fetchone()[0], "failed")

    def test_failed_record_write_removes_only_owned_bundle(self):
        def fail(*args):
            raise ValueError("fixture failure")

        with self.assertRaises(ValueError):
            import_plan_spec(str(self.fixture.path), fail, write_tx=self.fixture.write)
        self.assertFalse(any(spec_root().iterdir()))
        self.assertEqual(self.records.execute("SELECT COUNT(*) FROM artifacts").fetchone()[0], 0)
        binding = self.fixture.import_spec()
        with self.assertRaises(ValueError):
            import_plan_spec(str(self.fixture.path), fail, write_tx=self.fixture.write)
        self.assertTrue(read_spec(self.records, binding)["integrity_ok"])

    def test_interrupted_install_recovers_from_prepared_receipt(self):
        captured = capture_manifest(str(self.fixture.path))

        def prepared(conn, _attempt):
            _manifest, files, bundle_hash = assemble(captured, capture_sources(conn, captured))
            create_journal(conn, "interrupted", bundle_hash, files)
            return files, bundle_hash

        files, bundle_hash = self.fixture.write(prepared)
        install("interrupted", bundle_hash, files)
        result = self.fixture.write(lambda conn, _attempt: recover_imports(conn))
        self.assertTrue(result["design_spec_imports"][0]["cleaned"])
        self.assertFalse((spec_root() / bundle_hash).exists())
        self.assertEqual(self.fixture.write(lambda conn, _attempt: recover_imports(conn)), {})

    def test_repeated_import_reuses_immutable_bundle_and_artifact(self):
        first = self.fixture.import_spec()
        second = self.fixture.import_spec()
        self.assertEqual(first, second)
        self.assertEqual(self.records.execute("SELECT COUNT(*) FROM artifacts").fetchone()[0], 1)

    def test_tamper_is_refused_and_tolerant_read_reports_it(self):
        binding = self.fixture.import_spec()
        metadata = read_spec(self.records, binding)
        (TOOL_ROOT / metadata["sections"][0]["path"]).write_bytes(b"Corrupt")
        with self.assertRaises(KaizenDenied) as denied:
            read_spec(self.records, binding)
        self.assertEqual(denied.exception.fields["path"], metadata["sections"][0]["path"])
        report = read_spec(self.records, binding, strict=False, include_core=False)
        self.assertNotIn(str(TOOL_ROOT), json.dumps(report))
        self.assertNotIn(TOOL_ROOT.as_posix(), json.dumps(report))
        self.assertFalse(report["integrity_ok"])
        self.assertIn("problems", report)
        self.assertNotIn("core", report)

    def test_purge_protects_typed_binding(self):
        binding = json.loads(self.fixture.import_spec())
        with self.assertRaises(KaizenDenied):
            assert_artifacts_unreferenced(self.records, [binding["artifact_id"]])
        assert_artifacts_unreferenced(self.records, ["unrelated"])

    def test_historical_caller_metadata_never_becomes_a_specification_binding(self):
        payload = json.dumps({"delegation": {"design_specs": [{"artifact_id": "untrusted", "sha256": "f" * 64}]}})
        row = dict(id="sp_prior", created_at="now", task_id=None, packet_type="request", status="recorded",
                   title="Prior", summary="Prior.", body="Prior bytes", payload_json=payload)
        row["content_hash"] = original_hash(row)
        convert(self.records, [row], stamp="now")
        self.assertEqual(bindings(self.records), [])


if __name__ == "__main__":
    unittest.main()


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.design_specs"
    ],
    "effect": "database"
}
