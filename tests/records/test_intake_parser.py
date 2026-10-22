"""Synthetic transcript/frame validation, fidelity, determinism, and containment checks."""

import copy
import hashlib
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from kaizen_components import intake_source_parser as parser
from kaizen_components.denials import KaizenDenied


class IntakeParserChecks(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=os.environ["KAIZEN_TEST_FIXTURE_ROOT"], prefix="intake-parser-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.bundle = self.root / "generation/transcriptor/YT_transcripts/channel/video_abcdefghijk"
        self.frames = self.bundle / "frames"
        self.frames.mkdir(parents=True)
        self.transcript = self.bundle / "abcdefghijk.generated.json"
        self.manifest = self.frames / "frames.manifest.json"
        self.image = self.frames / "capture.png"
        self.image.write_bytes(b"\x89PNG\r\n\x1a\nsynthetic image fixture")
        self.document = {"video_id": "abcdefghijk", "video_url": "https://www.youtube.com/watch?v=abcdefghijk",
                         "source": "generated", "is_generated": True, "language_code": "en",
                         "snippet_count": 2, "snippets": [
                             {"text": "雪 e\u0301  exact\ntext", "start": 0.125, "duration": 2},
                             {"text": "overlap", "start": 1.5, "duration": 2}]}
        self.frame_document = {"source_url": self.document["video_url"], "frame_count": 1, "frames": [
            {"index": 7, "seconds": 1.5, "frame_file": "capture.png", "label": "Authored label",
             "note": "Authored cue, not verification."}]}
        self.write_sources()
        self.enterContext(patch.object(parser, "DATA_ROOT", self.root))
        self.words = self.enterContext(patch.object(parser, "word", side_effect=lambda key: key))

    def write_sources(self):
        self.transcript.write_text(json.dumps(self.document, ensure_ascii=False), encoding="utf-8")
        self.manifest.write_text(json.dumps(self.frame_document, ensure_ascii=False), encoding="utf-8")

    def load(self, *, frames=True):
        return parser.load_package(self.transcript.relative_to(self.root).as_posix(),
                                   self.manifest.relative_to(self.root).as_posix() if frames else None)

    def denied(self, code="DENIED_INTAKE_SOURCE_INVALID", *, frames=True):
        with self.assertRaises(KaizenDenied) as context:
            self.load(frames=frames)
        self.assertEqual(context.exception.code, code)
        self.assertEqual(context.exception.exit_code, 2)
        self.assertTrue(context.exception.fields["required_action"].startswith("intake.source."))

    def test_exact_unicode_overlap_and_stable_hashes_without_writes(self):
        before = {path: path.read_bytes() for path in self.bundle.rglob("*") if path.is_file()}
        first = self.load()
        self.assertEqual(first, self.load())
        self.assertEqual({path: path.read_bytes() for path in before}, before)
        self.assertEqual(first["source_key"], "youtube/abcdefghijk/generated/en")
        self.assertIsNone(first["title"])
        self.assertIsNone(first["channel"])
        self.assertEqual(first["transcript_bytes"], len(before[self.transcript]))
        self.assertEqual(first["transcript_sha256"], hashlib.sha256(before[self.transcript]).hexdigest())
        first_caption, second_caption, frame = first["units"]
        self.assertEqual(first_caption["text"], self.document["snippets"][0]["text"])
        self.assertEqual(first_caption["text_sha256"], hashlib.sha256("雪 e\u0301  exact\ntext".encode()).hexdigest())
        self.assertEqual((first_caption["end_seconds"], second_caption["start_seconds"]), ("2.125", "1.5"))
        self.assertTrue(first_caption["source_pointer"].endswith("#/snippets/0"))
        self.assertEqual(frame["unit_key"], "frame/7")
        self.assertTrue(frame["source_pointer"].endswith("#/frames/0"))
        self.assertEqual(frame["time_basis"], "declared_capture")
        self.assertIsNone(frame["text"])
        self.assertIsNone(frame["end_seconds"])
        self.assertEqual(frame["note"], self.frame_document["frames"][0]["note"])
        self.assertEqual([asset["kind"] for asset in first["assets"]], ["transcript", "frame_manifest", "frame"])
        self.assertEqual(first["package_sha256"], parser.package_hash(first))

    def test_precise_decimal_addition_beyond_default_context(self):
        raw = self.transcript.read_text(encoding="utf-8").replace('"start": 0.125', '"start": 0.12345678901234567890123456789')
        raw = raw.replace('"duration": 2}', '"duration": 0.00000000000000000000000000001}', 1)
        self.transcript.write_text(raw, encoding="utf-8")
        unit = self.load(frames=False)["units"][0]
        self.assertEqual(unit["start_seconds"], "0.12345678901234567890123456789")
        self.assertEqual(unit["end_seconds"], "0.12345678901234567890123456790")

    def test_manual_track_and_text_changes_have_distinct_identities(self):
        generated = self.load(frames=False)
        self.document.update(source="manual", is_generated=False)
        self.write_sources()
        manual = self.load(frames=False)
        self.assertNotEqual(generated["source_key"], manual["source_key"])
        self.document["snippets"][0]["text"] += " changed"
        self.write_sources()
        changed = self.load(frames=False)
        self.assertNotEqual(manual["package_sha256"], changed["package_sha256"])
        self.assertNotEqual(manual["units"][0]["unit_hash"], changed["units"][0]["unit_hash"])
        self.assertIsNone(changed["frame_manifest_path"])
        self.assertEqual(len(changed["assets"]), 1)

    def test_invalid_caption_timings_are_typed(self):
        original = copy.deepcopy(self.document)
        for field, values in (("start", [True, -1, "1", None, float("inf"), float("nan")]),
                              ("duration", [False, 0, -1, "2", None, float("inf")])):
            for value in values:
                with self.subTest(field=field, value=value):
                    self.document = copy.deepcopy(original)
                    self.document["snippets"][0][field] = value
                    self.write_sources()
                    self.denied()

    def test_metadata_identity_and_counts_are_required(self):
        original = copy.deepcopy(self.document)
        for field, value in (("snippet_count", True), ("snippet_count", 1), ("source", "unknown"),
                             ("is_generated", False), ("is_generated", 1), ("video_id", "invalid"),
                             ("video_url", "https://youtube.com/watch?v=other______"), ("language_code", "../en"),
                             ("title", 99), ("snippets", [])):
            with self.subTest(field=field):
                self.document = copy.deepcopy(original)
                self.document[field] = value
                self.write_sources()
                self.denied()
        for field in ("video_id", "video_url", "source", "is_generated", "language_code", "snippet_count"):
            with self.subTest(missing=field):
                self.document = copy.deepcopy(original)
                del self.document[field]
                self.write_sources()
                self.denied()

    def test_malformed_json_duplicate_keys_and_unicode_are_typed(self):
        for raw in (b"not-json", b"[]", b"\xff", b'{"video_id":"a","video_id":"b"}'):
            with self.subTest(raw=raw):
                self.transcript.write_bytes(raw)
                self.denied()
        self.document["snippets"][0]["text"] = "\ud800"
        self.transcript.write_text(json.dumps(self.document), encoding="utf-8")
        self.denied()

    def test_frame_video_counts_times_indexes_and_paths_are_validated(self):
        original = copy.deepcopy(self.frame_document)
        for field, value in (("source_url", "https://youtu.be/other______"), ("frame_count", True), ("frame_count", 2)):
            with self.subTest(field=field):
                self.frame_document = copy.deepcopy(original)
                self.frame_document[field] = value
                self.write_sources()
                self.denied()
        for field, value in (("seconds", True), ("seconds", -1), ("seconds", float("nan")),
                             ("index", True), ("index", -1), ("note", 9)):
            with self.subTest(frame_field=field):
                self.frame_document = copy.deepcopy(original)
                self.frame_document["frames"][0][field] = value
                self.write_sources()
                self.denied()
        for repeated in ("index", "frame_file"):
            self.frame_document = copy.deepcopy(original)
            extra = dict(original["frames"][0], index=8)
            if repeated == "index":
                extra["index"] = 7
            self.frame_document["frames"].append(extra)
            self.frame_document["frame_count"] = 2
            self.write_sources()
            self.denied()

    def test_frame_reference_escape_is_rejected(self):
        for value in ("../capture.png", "../../other/capture.png", str(self.image), "C:/capture.png", "/capture.png"):
            with self.subTest(path=value):
                self.frame_document["frames"][0]["frame_file"] = value
                self.write_sources()
                self.denied("DENIED_INTAKE_SOURCE_PATH")

    def test_bundle_boundary_missing_asset_and_image_signature(self):
        other = self.root / "generation/transcriptor/YT_transcripts/channel/other"
        other.mkdir()
        outside_manifest = other / "frames.json"
        outside_manifest.write_bytes(self.manifest.read_bytes())
        with self.assertRaises(KaizenDenied) as context:
            parser.load_package(str(self.transcript), str(outside_manifest))
        self.assertEqual(context.exception.code, "DENIED_INTAKE_SOURCE_PATH")
        self.image.write_bytes(b"not a PNG")
        self.denied()
        self.image.unlink()
        self.denied("DENIED_INTAKE_SOURCE_READ")

    def test_reparse_ancestors_are_rejected_without_creating_links(self):
        original = Path.lstat
        for linked in (self.bundle, self.image):
            def marked(path, *args, **kwargs):
                observed = original(path, *args, **kwargs)
                return SimpleNamespace(st_mode=observed.st_mode, st_file_attributes=0x400) if path == linked else observed
            with self.subTest(path=linked), patch.object(Path, "lstat", new=marked):
                self.denied("DENIED_INTAKE_SOURCE_PATH")

    def test_asset_change_during_read_is_rejected(self):
        original = parser._asset
        calls = []
        def changed(path, kind):
            result = original(path, kind)
            if path == self.transcript and not calls:
                calls.append(path)
                self.transcript.write_bytes(b"changed while loading")
            return result
        with patch.object(parser, "_asset", side_effect=changed):
            self.denied("DENIED_INTAKE_SOURCE_CHANGED")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "subjects": ["kaizen_components.intake_source_parser"],
    "effect": "filesystem",
}
