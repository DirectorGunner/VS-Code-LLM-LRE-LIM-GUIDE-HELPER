"""Structured package fidelity, immutable replay, source checks and temporal retrieval."""
from contextlib import closing
from copy import deepcopy
import hashlib
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from kaizen_components import intake_io, intake_store as store, intake_store_reads as reads, intake_store_schema as schema
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import utc_text_hash


CONNECT = sqlite3.connect


def rehash(package):
    for unit in package["units"]:
        unit["text_sha256"] = hashlib.sha256(unit["text"].encode("utf-8")).hexdigest() if unit["text"] is not None else None
        unit["unit_hash"] = utc_text_hash({key: value for key, value in unit.items() if key != "unit_hash"})
    package["package_sha256"] = utc_text_hash({key: value for key, value in package.items() if key != "package_sha256"})
    return package


class IntakeStoreChecks(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=os.environ["KAIZEN_TEST_FIXTURE_ROOT"], prefix="intake-store-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for module in (store, intake_io):
            self.enterContext(patch.object(module, "TOOL_ROOT", self.root))
        self.enterContext(patch.object(reads, "DATA_ROOT", self.root))
        self.enterContext(patch.object(store, "word", side_effect=lambda key: key))
        self.enterContext(patch.object(intake_io, "word", side_effect=lambda key: key))
        self.enterContext(patch.object(schema, "TABLES", {
            key: name if name.startswith("test_") else f"test_{name}" for key, name in schema.TABLES.items()}))
        self.ingest, self.digest = store.STORE_FILES["ingest"], store.STORE_FILES["digest"]
        self.lineage = {"from_store_id": "cs_ingest", "candidate_id": "cso_candidate", "verification_id": "qv_acceptable"}
        self.package = self.make_package()

    def make_package(self):
        bundle = "generation/transcriptor/YT_transcripts/channel/video_abcdefghijk"
        assets = []
        for name, kind, body in (("track.json", "transcript", b"local source bytes"),
                                 ("frames.json", "frame_manifest", b"local manifest bytes"),
                                 ("frame.png", "frame", b"synthetic image bytes")):
            path = self.root / bundle / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
            assets.append({"kind": kind, "path": f"{bundle}/{name}", "sha256": hashlib.sha256(body).hexdigest(),
                           "byte_count": len(body)})
        base = {"kind": "caption", "text": "  Café\n東京  ", "text_sha256": None,
                "start_seconds": "0.100", "duration_seconds": "0.200", "end_seconds": "0.300",
                "asset_path": assets[0]["path"], "asset_sha256": assets[0]["sha256"], "time_basis": "declared_caption"}
        first = {**base, "unit_key": "caption/0", "source_pointer": f"{assets[0]['path']}#/snippets/0"}
        second = {**base, "unit_key": "caption/1", "source_pointer": f"{assets[0]['path']}#/snippets/1",
                  "start_seconds": "0.200", "duration_seconds": "0.200", "end_seconds": "0.400"}
        frame = {**base, "unit_key": "frame/0", "kind": "frame", "source_pointer": f"{assets[1]['path']}#/frames/0",
                 "text": None, "text_sha256": None, "start_seconds": "0.200", "duration_seconds": None,
                 "end_seconds": None, "asset_path": assets[2]["path"], "asset_sha256": assets[2]["sha256"],
                 "time_basis": "declared_capture", "label": None, "note": "Declared capture only."}
        return rehash({"adapter": "youtube-v1", "source_key": "youtube/abcdefghijk/generated/en",
                       "video_id": "abcdefghijk", "video_url": "https://www.youtube.com/watch?v=abcdefghijk",
                       "track": "generated", "language": "en", "title": "A title", "channel": None,
                       "transcript_path": assets[0]["path"], "transcript_sha256": assets[0]["sha256"],
                       "transcript_bytes": assets[0]["byte_count"], "frame_manifest_path": assets[1]["path"],
                       "frame_manifest_sha256": assets[1]["sha256"], "assets": assets, "units": [first, second, frame]})

    def write(self, package=None, generation=1):
        return store.put_package(self.ingest, "ingest", "video", generation, package or self.package)

    def test_roundtrip_preserves_exact_text_decimal_strings_optional_nulls_and_files(self):
        before = {item["path"]: (self.root / item["path"]).read_bytes() for item in self.package["assets"]}
        result = self.write()
        self.assertEqual(store.read_package(self.ingest, "ingest", "video", 1), self.package)
        self.assertEqual(result["package_sha256"], self.package["package_sha256"])
        self.assertEqual(result["store_digest"], store.store_digest(self.ingest, "ingest"))
        self.assertEqual(reads.verify_assets(self.package), [])
        self.assertEqual(before, {path: (self.root / path).read_bytes() for path in before})
        with store.connection(self.ingest, "ingest") as conn:
            tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            self.assertTrue(all(name.startswith("test_") for name in tables))
            for table in tables:
                self.assertNotIn("BLOB", [row[2] for row in conn.execute(f"PRAGMA table_info({table})")])

    def test_replay_is_immutable_and_later_generation_keeps_prior_package(self):
        first = self.write()
        self.assertEqual(first, self.write())
        changed = deepcopy(self.package)
        changed["units"][0]["text"] = "Different source segment."
        rehash(changed)
        with self.assertRaises(KaizenDenied) as error:
            self.write(changed)
        self.assertEqual(error.exception.code, "DENIED_INTAKE_PACKAGE_CONFLICT")
        self.write(changed, generation=2)
        self.assertEqual(store.read_package(self.ingest, "ingest", "video", 1), self.package)
        self.assertEqual(store.read_package(self.ingest, "ingest", "video", 2), changed)
        self.assertEqual([row["generation"] for row in store.package_index(self.ingest, "ingest")], [1, 2])

    def test_digest_keeps_lineage_separate_and_rejects_rebinding(self):
        with self.assertRaises(KaizenDenied):
            store.put_package(self.digest, "digest", "video", 1, self.package)
        store.put_package(self.digest, "digest", "video", 1, self.package, self.lineage)
        self.assertEqual(store.read_package(self.digest, "digest", "video", 1), self.package)
        self.assertEqual(store.package_index(self.digest, "digest")[0]["lineage"], self.lineage)
        with self.assertRaises(KaizenDenied) as error:
            store.put_package(self.digest, "digest", "video", 1, self.package, {**self.lineage, "candidate_id": "other"})
        self.assertEqual(error.exception.code, "DENIED_INTAKE_PACKAGE_CONFLICT")

    def test_read_only_missing_store_creates_nothing_and_wrong_role_does_not_change_file(self):
        with self.assertRaises(KaizenDenied):
            store.read_package(self.ingest, "ingest", "video", 1)
        self.assertFalse((self.root / self.ingest).parent.exists())
        self.write()
        database = self.root / self.ingest
        before = database.read_bytes()
        with self.assertRaises(KaizenDenied) as error:
            store.read_package(self.ingest, "digest", "video", 1)
        self.assertEqual(error.exception.code, "DENIED_INTAKE_STORE_LOCATION")
        self.assertEqual(before, database.read_bytes())

    def test_unsupported_store_is_never_initialized_or_repurposed(self):
        database = self.root / self.ingest
        database.parent.mkdir(parents=True)
        with closing(CONNECT(database)) as conn:
            conn.execute("CREATE TABLE test_unrelated(value TEXT)")
            conn.commit()
        before = database.read_bytes()
        with self.assertRaises(KaizenDenied) as error:
            self.write()
        self.assertEqual(error.exception.code, "DENIED_INTAKE_STORE_SCHEMA")
        self.assertEqual(database.read_bytes(), before)

    def test_corrupted_unit_body_is_rejected_even_when_package_row_is_unchanged(self):
        self.write()
        table = schema.TABLES["unit"]
        trigger = next(sql for sql in schema.statements() if sql.startswith(f"CREATE TRIGGER {table}_no_update "))
        with closing(CONNECT(self.root / self.ingest)) as conn:
            conn.execute(f"DROP TRIGGER {table}_no_update")
            conn.execute(f"UPDATE {table} SET text='tampered' WHERE unit_key='caption/0'")
            conn.execute(trigger)
            conn.commit()
        with self.assertRaises(KaizenDenied) as error:
            store.read_package(self.ingest, "ingest", "video", 1)
        self.assertEqual(error.exception.code, "DENIED_INTAKE_PACKAGE_INVALID")

    def test_failed_package_write_rolls_back_all_rows_and_retry_finishes(self):
        class Interrupted(sqlite3.Connection):
            def execute(connection, sql, parameters=()):
                if sql.startswith(f"INSERT INTO {schema.TABLES['unit']}"):
                    raise sqlite3.OperationalError("injected unit write failure")
                return super().execute(sql, parameters)
        with patch.object(store.sqlite3, "connect", side_effect=lambda *args, **kwargs: CONNECT(*args, **kwargs, factory=Interrupted)):
            with self.assertRaises(KaizenDenied) as error:
                self.write()
        self.assertEqual(error.exception.code, "DENIED_INTAKE_STORE_IO")
        self.assertEqual(store.package_index(self.ingest, "ingest"), [])
        self.write()
        self.assertEqual(store.read_package(self.ingest, "ingest", "video", 1), self.package)
        self.assertEqual(list((self.root / self.ingest).parent.iterdir()), [self.root / self.ingest])

    def test_invalid_hashes_and_generation_are_denied_before_store_creation(self):
        for field in ("package", "unit"):
            changed = deepcopy(self.package)
            if field == "package":
                changed["package_sha256"] = "a" * 64
            else:
                changed["units"][0]["unit_hash"] = "a" * 64
                changed["package_sha256"] = utc_text_hash({key: value for key, value in changed.items() if key != "package_sha256"})
            with self.subTest(field=field), self.assertRaises(KaizenDenied):
                self.write(changed)
        with self.assertRaises(KaizenDenied):
            self.write(generation=True)
        self.assertFalse((self.root / self.ingest).parent.exists())

    def test_store_opens_and_creates_only_the_role_file_in_the_db_folder(self):
        self.assertEqual(store.STORE_FILES, {"ingest": "db/ingest.db", "digest": "db/digest.db"})
        for location, role in ((self.digest, "ingest"), (self.ingest, "digest"), ("db/youtube/ingest", "ingest"),
                               ("db", "digest"), ("engines/ingest.db", "ingest")):
            with self.subTest(location=location, role=role):
                with self.assertRaises(KaizenDenied) as error:
                    with store.connection(location, role, writable=True):
                        pass
                self.assertEqual(error.exception.code, "DENIED_INTAKE_STORE_LOCATION")
        self.assertEqual(list(self.root.glob("db*")), [])
        self.write()
        store.put_package(self.digest, "digest", "video", 1, self.package, self.lineage)
        self.assertEqual(sorted(path.relative_to(self.root).as_posix() for path in (self.root / "db").rglob("*")),
                         ["db/digest.db", "db/ingest.db"])

    def test_temporal_selection_preserves_overlaps_exact_frames_and_half_open_end(self):
        first = reads.select_units(self.package, at_seconds="0.200", limit=2)
        self.assertEqual([row["unit_key"] for row in first["units"]], ["caption/0", "caption/1"])
        self.assertEqual(first["next_offset"], 2)
        last = reads.select_units(self.package, at_seconds="0.200", limit=2, offset=2)
        self.assertEqual([row["unit_key"] for row in last["units"]], ["frame/0"])
        self.assertNotIn("next_offset", last)
        self.assertEqual([row["unit_key"] for row in reads.select_units(self.package, at_seconds="0.300")["units"]], ["caption/1"])
        self.assertEqual(reads.select_units(self.package, at_seconds="0.2000000000000000001", kind="frame")["units"], [])
        self.assertEqual(len(reads.select_units(self.package, text="CAFÉ")["units"]), 2)
        for value in ("NaN", "Infinity", "-1", True):
            with self.subTest(value=value), self.assertRaises(KaizenDenied):
                reads.select_units(self.package, at_seconds=value)

    def test_asset_recheck_reports_changed_missing_unreadable_and_unsafe_paths(self):
        (self.root / self.package["assets"][0]["path"]).write_bytes(b"changed")
        (self.root / self.package["assets"][1]["path"]).unlink()
        self.assertEqual([row["observed"] for row in reads.verify_assets(self.package)], ["changed", "missing"])
        with patch.object(reads, "file_sha256", side_effect=PermissionError("unreadable")):
            self.assertIn("unreadable", [row["observed"] for row in reads.verify_assets(self.package)])
        unsafe = deepcopy(self.package)
        unsafe["assets"][0]["path"] = "../outside.json"
        rehash(unsafe)
        with self.assertRaises(KaizenDenied):
            reads.verify_assets(unsafe)
        target = self.root / self.package["assets"][2]["path"]
        original = Path.is_symlink
        with patch.object(Path, "is_symlink", lambda path: path == target or original(path)):
            self.assertIn("unsafe_path", [row["observed"] for row in reads.verify_assets(self.package)])

    def test_retained_hash_vector_rows_are_intact_and_immutable(self):
        self.write()
        with store.connection(self.ingest, "ingest", writable=True) as conn, conn:
            schema.append_hash_vector(conn)
        with store.connection(self.ingest, "ingest") as conn:
            rows = schema.read_test_ledger(conn)
        self.assertEqual([row["record_kind"] for row in rows], ["run", "datum", "result"] * 2)
        self.assertEqual(rows[-1]["passed"], 1)
        for row in rows:
            content = {key: value for key, value in row.items() if key not in ("sequence", "content_hash")}
            self.assertEqual(row["content_hash"], utc_text_hash(content))
        with self.assertRaises(KaizenDenied):
            with store.connection(self.ingest, "ingest", writable=True) as conn:
                conn.execute(f"DELETE FROM \"{schema.TABLES['ledger']}\"")

    def test_valid_hash_does_not_admit_malformed_identity_asset_relationship_or_timing(self):
        mutations = (
            lambda item: item.update(source_key="youtube/wrong/generated/en"),
            lambda item: item["assets"].append(dict(item["assets"][0])),
            lambda item: item["units"][0].update(asset_path=item["assets"][2]["path"]),
            lambda item: item["units"][0].update(end_seconds="0.301"),
            lambda item: item["units"][0].update(start_seconds="NaN"),
            lambda item: item["units"][0].update(duration_seconds="0"),
            lambda item: item["units"][0].update(time_basis="inferred"),
            lambda item: item.update(frame_manifest_path=None),
            lambda item: item["assets"][2].update(path="generation/transcriptor/YT_transcripts/channel/another_video/frame.png"),
        )
        for index, mutate in enumerate(mutations):
            item = deepcopy(self.package)
            mutate(item)
            rehash(item)
            with self.subTest(index=index), self.assertRaises(KaizenDenied) as error:
                self.write(item)
            self.assertEqual(error.exception.code, "DENIED_INTAKE_PACKAGE_INVALID")
        self.assertFalse((self.root / self.ingest).parent.exists())


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "subjects": ["kaizen_components.intake_store", "kaizen_components.intake_store_schema",
                                  "kaizen_components.intake_store_reads"],
    "effect": "database",
}


if __name__ == "__main__":
    unittest.main(verbosity=2)
