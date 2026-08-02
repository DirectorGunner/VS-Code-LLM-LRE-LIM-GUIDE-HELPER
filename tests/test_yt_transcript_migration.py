"""Focused safety tests for the flat-to-nested transcript migration utility."""

from __future__ import annotations

import importlib.util
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = REPO_ROOT / "AI" / "work" / "extension-v6" / "model-research" / "organize_transcripts.py"

# The subject lives under AI/work, which `AI/.gitignore` excludes in full, so it is present in a
# working checkout and absent from every clone and every CI runner. Importing it at module scope
# therefore raised FileNotFoundError during COLLECTION, which aborts the whole lane before a single
# test runs -- a missing optional fixture took down core and platform on both operating systems.
# Guarding the import degrades that to a skip, which is what an absent optional subject deserves.
MIGRATION_AVAILABLE = MODULE_PATH.is_file()
migration = None
if MIGRATION_AVAILABLE:
    SPEC = importlib.util.spec_from_file_location("organize_transcripts", MODULE_PATH)
    assert SPEC is not None and SPEC.loader is not None
    migration = importlib.util.module_from_spec(SPEC)
    sys.modules[SPEC.name] = migration
    SPEC.loader.exec_module(migration)


VIDEO_ID = "abcDEF12345"
TITLE = "Demo Video"
CHANNEL = "Test Channel"
STEM = "demo-video_{0}".format(VIDEO_ID)


@unittest.skipUnless(MIGRATION_AVAILABLE,
    "organize_transcripts.py lives under gitignored AI/work and is absent from clones")
class TranscriptMigrationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "transcripts"
        self.root.mkdir()

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _write_track(
        self,
        source: str,
        *,
        video_id: str = VIDEO_ID,
        title: object = TITLE,
        channel: object = CHANNEL,
        metadata_source: object | None = None,
    ) -> Path:
        stem = migration._legacy_stem(video_id, title) if isinstance(title, str) else STEM
        path = self.root / "{0}_{1}_transcript.json".format(stem, source)
        value = {
            "video_id": video_id,
            "video_url": "https://www.youtube.com/watch?v={0}".format(video_id),
            "title": title,
            "channel": channel,
            "source": source if metadata_source is None else metadata_source,
            "is_generated": source == "generated",
            "language": "English",
            "language_code": "en",
            "snippet_count": 1,
            "snippets": [{"text": "fixture", "start": 0.0, "duration": 1.0}],
        }
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def _destination(self, artifact: str) -> Path:
        return migration.build_output_paths(self.root, VIDEO_ID, TITLE, CHANNEL)[artifact]

    def _manifest_path(self, source: Path, *, status: str = "fetched") -> tuple[Path, dict]:
        source_reference = str(source)
        value = {
            "schema_version": 19,
            "requested_count": 2,
            "valid_count": 2,
            "failed_count": 0,
            "owner_metadata": {"preserve": [1, "two", {"three": True}]},
            "entries": [
                {
                    "index": 1,
                    "video_id": VIDEO_ID,
                    "status": status,
                    "attempt_exit_code": 0,
                    "artifacts": [{"path": source_reference, "sha256": "declared-value", "extra": "keep"}],
                },
                {
                    "index": 2,
                    "video_id": "zyxWVU98765",
                    "status": "reused",
                    "artifacts": [{"path": "unrelated/path.json", "bytes": 42}],
                },
            ],
        }
        path = self.root.parent / "manifest.json"
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return path, value

    def test_single_track_plan_is_deterministic_and_dry_run_is_read_only(self) -> None:
        source = self._write_track("generated")
        ignored = self.root / "notes.txt"
        ignored.write_text("keep", encoding="utf-8")
        protected = self.root / "unreal-sensei"
        protected.mkdir()
        protected_file = protected / "keep.json"
        protected_file.write_text("keep", encoding="utf-8")

        first = migration.build_plan(self.root)
        second = migration.build_plan(self.root)

        self.assertEqual(first, second)
        self.assertEqual(first["operation_count"], 1)
        self.assertEqual(first["errors"], [])
        self.assertTrue(source.is_file())
        self.assertFalse(self._destination("generated").exists())
        self.assertEqual(ignored.read_text(encoding="utf-8"), "keep")
        self.assertEqual(protected_file.read_text(encoding="utf-8"), "keep")

    def test_single_track_apply_requires_exact_hash_and_is_idempotent(self) -> None:
        source = self._write_track("manual")
        before = source.read_bytes()
        plan = migration.build_plan(self.root)
        with self.assertRaises(migration.MigrationError):
            migration.apply_migration(self.root, plan["plan_sha256"].upper())
        self.assertTrue(source.exists())

        result = migration.apply_migration(self.root, plan["plan_sha256"])

        destination = self._destination("manual")
        self.assertEqual(result["moved_count"], 1)
        self.assertFalse(source.exists())
        self.assertEqual(destination.read_bytes(), before)
        next_plan = migration.build_plan(self.root)
        self.assertEqual(next_plan["operation_count"], 0)
        self.assertEqual(next_plan["errors"], [])

    def test_dual_tracks_move_with_exact_paired_comparison(self) -> None:
        manual = self._write_track("manual")
        generated = self._write_track("generated")
        comparison = self.root / "{0}_comparison.md".format(STEM)
        comparison.write_text("# comparison\n", encoding="utf-8")
        plan = migration.build_plan(self.root)

        self.assertEqual(plan["operation_count"], 3)
        self.assertEqual(plan["errors"], [])
        migration.apply_migration(self.root, plan["plan_sha256"])

        self.assertFalse(manual.exists())
        self.assertFalse(generated.exists())
        self.assertFalse(comparison.exists())
        self.assertTrue(self._destination("manual").is_file())
        self.assertTrue(self._destination("generated").is_file())
        self.assertEqual(self._destination("comparison").read_text(encoding="utf-8"), "# comparison\n")

    def test_unpaired_or_nonexact_comparison_is_never_moved(self) -> None:
        self._write_track("manual")
        unpaired = self.root / "{0}_comparison.md".format(STEM)
        unpaired.write_text("keep", encoding="utf-8")
        unrelated = self.root / "different_{0}_comparison.md".format(VIDEO_ID)
        unrelated.write_text("keep too", encoding="utf-8")

        plan = migration.build_plan(self.root)
        migration.apply_migration(self.root, plan["plan_sha256"])

        self.assertEqual(unpaired.read_text(encoding="utf-8"), "keep")
        self.assertEqual(unrelated.read_text(encoding="utf-8"), "keep too")

    def test_existing_destination_denies_entire_plan(self) -> None:
        source = self._write_track("generated")
        destination = self._destination("generated")
        destination.parent.mkdir(parents=True)
        destination.write_text("collision", encoding="utf-8")
        plan = migration.build_plan(self.root)

        self.assertTrue(any("destination collision" in error for error in plan["errors"]))
        with self.assertRaises(migration.MigrationError):
            migration.apply_migration(self.root, plan["plan_sha256"])
        self.assertTrue(source.is_file())
        self.assertEqual(destination.read_text(encoding="utf-8"), "collision")

    def test_malformed_or_mismatched_metadata_denies_apply(self) -> None:
        malformed = self._write_track("manual", metadata_source="generated")
        plan = migration.build_plan(self.root)

        self.assertEqual(plan["operation_count"], 0)
        self.assertTrue(any("source does not match" in error for error in plan["errors"]))
        with self.assertRaises(migration.MigrationError):
            migration.apply_migration(self.root, plan["plan_sha256"])
        self.assertTrue(malformed.is_file())

    def test_channel_without_readable_slug_is_denied_instead_of_falling_back(self) -> None:
        source = self._write_track("generated", channel="日本語")
        plan = migration.build_plan(self.root)

        self.assertEqual(plan["operation_count"], 0)
        self.assertTrue(any("no stable slug" in error for error in plan["errors"]))
        self.assertTrue(source.is_file())

    def test_legacy_apostrophe_slug_maps_to_canonical_apostrophe_free_destination(self) -> None:
        title = "DeepSeek's Deleted Paper"
        source = self._write_track("generated", title=title)
        self.assertTrue(source.name.startswith("deepseek-s-deleted-paper_"))

        plan = migration.build_plan(self.root)

        self.assertEqual(plan["errors"], [])
        self.assertIn("deepseeks-deleted-paper_", plan["operations"][0]["destination"])

    def test_reference_manifest_updates_only_matching_paths_and_preserves_semantics(self) -> None:
        source = self._write_track("generated")
        manifest_path, before = self._manifest_path(source, status="fetched")
        plan = migration.build_plan(self.root, manifest_path)

        self.assertEqual(plan["errors"], [])
        self.assertEqual(plan["reference_manifest"]["update_count"], 1)
        self.assertNotEqual(plan["reference_manifest"]["before_sha256"], plan["reference_manifest"]["updated_sha256"])
        migration.apply_migration(
            self.root,
            plan["plan_sha256"],
            reference_manifest=manifest_path,
        )

        after = json.loads(manifest_path.read_text(encoding="utf-8"))
        old_reference = before["entries"][0]["artifacts"][0]["path"]
        new_reference = str(self._destination("generated"))
        self.assertEqual(after["entries"][0]["artifacts"][0]["path"], new_reference)
        self.assertNotIn(old_reference, manifest_path.read_text(encoding="utf-8"))
        after["entries"][0]["artifacts"][0]["path"] = old_reference
        self.assertEqual(after, before)
        self.assertEqual(after["entries"][0]["status"], "fetched")
        self.assertEqual(after["entries"][1]["status"], "reused")
        self.assertEqual(hashlib.sha256(manifest_path.read_bytes()).hexdigest(), plan["reference_manifest"]["updated_sha256"])
        self.assertEqual(migration.build_plan(self.root, manifest_path)["operation_count"], 0)

    def test_manifest_write_failure_restores_manifest_and_all_moves(self) -> None:
        source = self._write_track("generated")
        before_source = source.read_bytes()
        manifest_path, _ = self._manifest_path(source)
        before_manifest = manifest_path.read_bytes()
        plan = migration.build_plan(self.root, manifest_path)

        def write_then_fail(path: Path, data: bytes) -> None:
            migration._atomic_write_bytes(path, data)
            raise OSError("injected manifest write failure")

        with self.assertRaises(migration.MigrationError) as caught:
            migration.apply_migration(
                self.root,
                plan["plan_sha256"],
                reference_manifest=manifest_path,
                manifest_writer=write_then_fail,
            )

        self.assertIn("rolled back", str(caught.exception))
        self.assertEqual(source.read_bytes(), before_source)
        self.assertFalse(self._destination("generated").exists())
        self.assertEqual(manifest_path.read_bytes(), before_manifest)
        self.assertFalse(self.root.joinpath("test-channel").exists())

    def test_manifest_change_after_last_move_is_preserved_while_moves_roll_back(self) -> None:
        source = self._write_track("generated")
        before_source = source.read_bytes()
        manifest_path, before_manifest_value = self._manifest_path(source)
        concurrent_manifest_value = json.loads(json.dumps(before_manifest_value))
        concurrent_manifest_value["concurrent_owner_edit"] = {"preserve": True}
        concurrent_manifest_bytes = (
            json.dumps(concurrent_manifest_value, ensure_ascii=False, indent=2) + "\n"
        ).encode("utf-8")
        plan = migration.build_plan(self.root, manifest_path)
        calls = 0

        def mutate_manifest_after_last_move(
            source_path: str | os.PathLike[str],
            destination_path: str | os.PathLike[str],
        ) -> None:
            nonlocal calls
            calls += 1
            os.replace(source_path, destination_path)
            if calls == plan["operation_count"]:
                manifest_path.write_bytes(concurrent_manifest_bytes)

        with self.assertRaises(migration.MigrationError) as caught:
            migration.apply_migration(
                self.root,
                plan["plan_sha256"],
                reference_manifest=manifest_path,
                mover=mutate_manifest_after_last_move,
            )

        self.assertIn("changed during artifact moves", str(caught.exception))
        self.assertEqual(source.read_bytes(), before_source)
        self.assertFalse(self._destination("generated").exists())
        self.assertEqual(manifest_path.read_bytes(), concurrent_manifest_bytes)
        self.assertFalse(self.root.joinpath("test-channel").exists())

    def test_failure_rolls_back_completed_moves_and_created_directories(self) -> None:
        manual = self._write_track("manual")
        generated = self._write_track("generated")
        before = {manual: manual.read_bytes(), generated: generated.read_bytes()}
        plan = migration.build_plan(self.root)
        calls = 0

        def fail_second(source: str | os.PathLike[str], destination: str | os.PathLike[str]) -> None:
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("injected move failure")
            os.replace(source, destination)

        with self.assertRaises(migration.MigrationError) as caught:
            migration.apply_migration(self.root, plan["plan_sha256"], mover=fail_second)

        self.assertIn("rolled back", str(caught.exception))
        for source, content in before.items():
            self.assertEqual(source.read_bytes(), content)
        self.assertFalse(self.root.joinpath("test-channel").exists())


if __name__ == "__main__":
    unittest.main()
