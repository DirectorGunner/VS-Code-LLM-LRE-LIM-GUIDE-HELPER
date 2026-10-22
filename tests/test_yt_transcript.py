"""Focused URL, output-layout, containment, and artifact-transaction tests."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kaizen_components import paths
from kaizen_components.transcriptor.yt_transcript_paths import TranscriptError
from kaizen_components.transcriptor.yt_transcript import _strip_srv3_format
from kaizen_components.transcriptor.yt_transcript import build_transcript
from kaizen_components.transcriptor.yt_transcript_paths import build_output_paths
from kaizen_components.transcriptor.yt_transcript_paths import channel_directory_name
from kaizen_components.transcriptor.yt_transcript_paths import commit_staged_artifacts
from kaizen_components.transcriptor.yt_transcript import ensure_transcript_root
from kaizen_components.transcriptor.yt_transcript import fetch_video_transcripts
from kaizen_components.transcriptor.yt_transcript_paths import prepare_output_paths
from kaizen_components.transcriptor.yt_transcript_paths import stage_artifacts
from kaizen_components.transcriptor.yt_transcript_paths import transcript_artifact_name
from kaizen_components.transcriptor.yt_transcript_paths import transcript_artifact_path
from kaizen_components.transcriptor.yt_transcript_paths import video_directory_name
from kaizen_components.transcriptor.yt_transcript_paths import video_output_dir
from kaizen_components.transcriptor.yt_transcript import main as transcript_main


def make_link(link: Path, target: Path) -> bool:
    """Create a directory link at link, a junction on Windows and a symlink elsewhere; False when unsupported."""
    try:
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(target), str(link))
        else:
            os.symlink(str(target), str(link), target_is_directory=True)
    except (AttributeError, ImportError, NotImplementedError, OSError, ValueError):
        return False
    return True


class StripSrv3FormatTest(unittest.TestCase):
    def test_removes_exact_item_in_every_query_position(self) -> None:
        cases = {
            "https://example.test/timedtext?fmt=srv3&lang=en": "https://example.test/timedtext?lang=en",
            "https://example.test/timedtext?lang=en&fmt=srv3&kind=asr": "https://example.test/timedtext?lang=en&kind=asr",
            "https://example.test/timedtext?lang=en&fmt=srv3": "https://example.test/timedtext?lang=en",
            "https://example.test/timedtext?lang=en&fmt=json3": "https://example.test/timedtext?lang=en&fmt=json3",
        }
        for original, expected in cases.items():
            with self.subTest(original=original):
                self.assertEqual(_strip_srv3_format(original), expected)

    def test_preserves_signed_query_bytes_and_order(self) -> None:
        original = "https://example.test/timedtext?expire=1&sig=A%2FB%2Bc%3D&fmt=srv3&key=yt8&caps=asr"
        self.assertEqual(
            _strip_srv3_format(original),
            "https://example.test/timedtext?expire=1&sig=A%2FB%2Bc%3D&key=yt8&caps=asr",
        )


class TranscriptOutputLayoutTest(unittest.TestCase):
    ROOT = Path("transcripts")

    def test_unreal_sensei_exact_path(self) -> None:
        paths = build_output_paths(
            self.ROOT,
            "Lhj2LutYNjA",
            "How to Use Unreal Engine's New Landscape System - Mesh Terrain Tutorial",
            "Unreal Sensei",
            "UCue7TFlrt9FxXarpsl872Dg",
        )
        expected_dir = (
            self.ROOT
            / "unreal-sensei"
            / "how-to-use-unreal-engines-new-landscape-system-mesh-terrain_Lhj2LutYNjA"
        )
        self.assertEqual(paths["directory"], expected_dir)
        self.assertEqual(paths["generated"], expected_dir / "Lhj2LutYNjA.generated.json")

    def test_two_videos_share_readable_channel_group(self) -> None:
        first = build_output_paths(
            self.ROOT, "abcdefghijk", "First lesson", "Unreal Sensei", "UCchannel"
        )
        second = build_output_paths(
            self.ROOT, "lmnopqrstuv", "Second lesson", "Unreal Sensei", "UCchannel"
        )
        self.assertEqual(first["directory"].parent, self.ROOT / "unreal-sensei")
        self.assertEqual(second["directory"].parent, first["directory"].parent)

    def test_video_id_prevents_same_title_collision(self) -> None:
        first = build_output_paths(
            self.ROOT, "abcdefghijk", "Same title", "Example Channel", "UCchannel"
        )
        second = build_output_paths(
            self.ROOT, "lmnopqrstuv", "Same title", "Example Channel", "UCchannel"
        )
        self.assertNotEqual(first["directory"], second["directory"])
        self.assertEqual(first["directory"].name, "same-title_abcdefghijk")
        self.assertEqual(second["directory"].name, "same-title_lmnopqrstuv")

    def test_unicode_only_channel_uses_stable_id_then_video_id(self) -> None:
        with_channel_id = build_output_paths(
            self.ROOT, "abcdefghijk", "A title", "\u6771\u4eac", "UCabc_123"
        )
        without_channel_id = build_output_paths(
            self.ROOT, "lmnopqrstuv", "A title", "\u6771\u4eac"
        )
        self.assertEqual(with_channel_id["directory"].parent, self.ROOT / "channel-UCabc_123")
        self.assertEqual(without_channel_id["directory"].parent, self.ROOT / "channel-lmnopqrstuv")

    def test_artifact_names_and_no_flat_title_fallback(self) -> None:
        paths = build_output_paths(
            self.ROOT, "abcdefghijk", "\u6771\u4eac", "Example Channel", "UCchannel"
        )
        self.assertEqual(paths["directory"], self.ROOT / "example-channel" / "abcdefghijk")
        self.assertEqual(
            {key: path.name for key, path in paths.items() if key != "directory"},
            {
                "manual": "abcdefghijk.manual.json",
                "generated": "abcdefghijk.generated.json",
                "comparison": "abcdefghijk.comparison.md",
            },
        )
        self.assertEqual(video_directory_name("\u6771\u4eac", "abcdefghijk"), "abcdefghijk")
        self.assertEqual(
            video_output_dir(
                self.ROOT, "Example Channel", "UCchannel", "\u6771\u4eac", "abcdefghijk"
            ),
            paths["directory"],
        )
        self.assertEqual(
            transcript_artifact_name("abcdefghijk", "generated"),
            "abcdefghijk.generated.json",
        )
        self.assertEqual(
            transcript_artifact_path(paths["directory"], "abcdefghijk", "comparison"),
            paths["comparison"],
        )

    def test_layout_rejects_unvalidated_video_id(self) -> None:
        with self.assertRaises(TranscriptError):
            build_output_paths(self.ROOT, "../escape", "Title", "Channel", "UCchannel")
        with self.assertRaises(TranscriptError):
            transcript_artifact_name("abcdefghijk", "unknown")

    def test_channel_directory_helper_applies_fallback_order(self) -> None:
        self.assertEqual(
            channel_directory_name("Unreal Sensei", "UCchannel", "abcdefghijk"),
            "unreal-sensei",
        )
        self.assertEqual(
            channel_directory_name("\u6771\u4eac", "UCchannel", "abcdefghijk"),
            "channel-UCchannel",
        )
        self.assertEqual(
            channel_directory_name("\u6771\u4eac", "", "abcdefghijk"),
            "channel-abcdefghijk",
        )

    def test_transcript_metadata_preserves_channel_id(self) -> None:
        transcript = build_transcript(
            {
                "kind": "asr",
                "languageCode": "en",
                "name": {"runs": [{"text": "English"}]},
            },
            [],
            "abcdefghijk",
            "generated",
            "A title",
            "\u6771\u4eac",
            "UCabc_123",
        )
        self.assertEqual(transcript["channel_id"], "UCabc_123")


class TranscriptOutputSafetyTest(unittest.TestCase):
    VIDEO_ID = "abcdefghijk"

    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.base = Path(self.temporary.name)
        self.root = self.base / "transcripts"

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def prepare(self) -> dict:
        return prepare_output_paths(
            self.root,
            self.VIDEO_ID,
            "A title",
            "Example Channel",
            "UCchannel",
        )

    def make_directory_link_or_skip(self, link: Path, target: Path) -> None:
        """A junction on Windows, a symlink on POSIX: neither needs the privilege a directory symlink does."""
        target.mkdir(parents=True, exist_ok=True)
        if not make_link(link, target):
            self.skipTest("this platform cannot create a directory link without privilege")

    def test_prepares_plain_contained_hierarchy(self) -> None:
        paths = self.prepare()
        self.assertEqual(paths["directory"].parent.parent, self.root.resolve())
        self.assertTrue(paths["directory"].is_dir())

    def test_rejects_non_directory_at_each_authority_level(self) -> None:
        self.root.write_text("not a directory", encoding="utf-8", newline="\n")
        with self.assertRaisesRegex(TranscriptError, "transcript root is not a directory"):
            self.prepare()

        self.root.unlink()
        self.root.mkdir()
        channel = self.root / "example-channel"
        channel.write_text("not a directory", encoding="utf-8", newline="\n")
        with self.assertRaisesRegex(TranscriptError, "channel directory is not a directory"):
            self.prepare()

        channel.unlink()
        channel.mkdir()
        video = channel / "a-title_abcdefghijk"
        video.write_text("not a directory", encoding="utf-8", newline="\n")
        with self.assertRaisesRegex(TranscriptError, "video directory is not a directory"):
            self.prepare()

    def test_rejects_link_as_transcript_root(self) -> None:
        self.make_directory_link_or_skip(self.root, self.base / "outside-root")
        with self.assertRaisesRegex(TranscriptError, "symlink or junction"):
            self.prepare()

    def test_rejects_link_as_channel_directory(self) -> None:
        self.root.mkdir()
        self.make_directory_link_or_skip(
            self.root / "example-channel", self.base / "outside-channel"
        )
        with self.assertRaisesRegex(TranscriptError, "symlink or junction"):
            self.prepare()

    def test_rejects_link_as_video_directory(self) -> None:
        channel = self.root / "example-channel"
        channel.mkdir(parents=True)
        self.make_directory_link_or_skip(
            channel / "a-title_abcdefghijk", self.base / "outside-video"
        )
        with self.assertRaisesRegex(TranscriptError, "symlink or junction"):
            self.prepare()


class TranscriptArtifactTransactionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.base = Path(self.temporary.name)
        self.paths = prepare_output_paths(
            self.base / "transcripts",
            "abcdefghijk",
            "A title",
            "Example Channel",
            "UCchannel",
        )

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def seed_finals(self) -> dict:
        values = {
            "manual": "old manual",
            "generated": "old generated",
            "comparison": "old comparison",
        }
        for label, value in values.items():
            self.paths[label].write_text(value, encoding="utf-8", newline="\n")
        return values

    def assert_no_transaction_temps(self) -> None:
        self.assertEqual(
            list(self.paths["directory"].glob(".yt-transcript-*.tmp")),
            [],
        )

    def test_successful_dual_to_single_commit_removes_stale_artifacts(self) -> None:
        self.seed_finals()
        staged = stage_artifacts(
            self.paths["directory"], {"generated": "new generated"}
        )
        self.assertTrue(all(path.parent == self.paths["directory"] for path in staged.values()))
        commit_staged_artifacts(self.paths, staged)
        self.assertEqual(self.paths["generated"].read_text(encoding="utf-8"), "new generated")
        self.assertFalse(self.paths["manual"].exists())
        self.assertFalse(self.paths["comparison"].exists())
        self.assert_no_transaction_temps()

    def test_injected_commit_failure_restores_every_existing_final(self) -> None:
        expected = self.seed_finals()
        staged = stage_artifacts(
            self.paths["directory"],
            {"manual": "new manual", "generated": "new generated"},
        )
        calls = 0

        def fail_second_replace(source: str, destination: str) -> None:
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("injected replace failure")
            os.replace(source, destination)

        with self.assertRaisesRegex(TranscriptError, "injected replace failure"):
            commit_staged_artifacts(self.paths, staged, replace_func=fail_second_replace)
        for label, value in expected.items():
            self.assertEqual(self.paths[label].read_text(encoding="utf-8"), value)
        self.assert_no_transaction_temps()

    def test_injected_stage_failure_leaves_existing_finals_unchanged(self) -> None:
        expected = self.seed_finals()
        calls = 0

        def fail_second_stage(**kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("injected stage failure")
            return tempfile.mkstemp(**kwargs)

        with self.assertRaisesRegex(TranscriptError, "injected stage failure"):
            stage_artifacts(
                self.paths["directory"],
                {"manual": "new manual", "generated": "new generated"},
                mkstemp_func=fail_second_stage,
            )
        for label, value in expected.items():
            self.assertEqual(self.paths[label].read_text(encoding="utf-8"), value)
        self.assert_no_transaction_temps()

    def test_fetch_failure_before_staging_leaves_existing_finals_unchanged(self) -> None:
        expected = self.seed_finals()
        manual = {"languageCode": "en", "name": {"runs": [{"text": "English"}]}}
        generated = {
            "kind": "asr",
            "languageCode": "en",
            "name": {"runs": [{"text": "English"}]},
        }
        player = {
            "videoDetails": {
                "title": "A title",
                "author": "Example Channel",
                "channelId": "UCchannel",
            }
        }
        snippet = [{"text": "manual", "start": 0.0, "duration": 1.0}]
        with (
            mock.patch("kaizen_components.transcriptor.yt_transcript._build_opener", return_value=(object(), object())),
            mock.patch("kaizen_components.transcriptor.yt_transcript.fetch_watch_html", return_value="html"),
            mock.patch("kaizen_components.transcriptor.yt_transcript.extract_api_key", return_value="key"),
            mock.patch("kaizen_components.transcriptor.yt_transcript.fetch_player", return_value=player),
            mock.patch(
                "kaizen_components.transcriptor.yt_transcript.extract_caption_tracks",
                return_value=[manual, generated],
            ),
            mock.patch(
                "kaizen_components.transcriptor.yt_transcript.fetch_snippets",
                side_effect=[snippet, TranscriptError("injected fetch failure")],
            ),
        ):
            result = transcript_main(
                ["abcdefghijk", "--out-dir", os.fspath(self.base / "transcripts")]
            )
        self.assertEqual(result, 1)
        for label, value in expected.items():
            self.assertEqual(self.paths[label].read_text(encoding="utf-8"), value)
        self.assert_no_transaction_temps()

    def test_build_failure_before_staging_leaves_existing_finals_unchanged(self) -> None:
        expected = self.seed_finals()
        manual = {"languageCode": "en", "name": {"runs": [{"text": "English"}]}}
        generated = {
            "kind": "asr",
            "languageCode": "en",
            "name": {"runs": [{"text": "English"}]},
        }
        player = {
            "videoDetails": {
                "title": "A title",
                "author": "Example Channel",
                "channelId": "UCchannel",
            }
        }
        snippets = [{"text": "text", "start": 0.0, "duration": 1.0}]
        with (
            mock.patch("kaizen_components.transcriptor.yt_transcript._build_opener", return_value=(object(), object())),
            mock.patch("kaizen_components.transcriptor.yt_transcript.fetch_watch_html", return_value="html"),
            mock.patch("kaizen_components.transcriptor.yt_transcript.extract_api_key", return_value="key"),
            mock.patch("kaizen_components.transcriptor.yt_transcript.fetch_player", return_value=player),
            mock.patch(
                "kaizen_components.transcriptor.yt_transcript.extract_caption_tracks",
                return_value=[manual, generated],
            ),
            mock.patch(
                "kaizen_components.transcriptor.yt_transcript.fetch_snippets",
                side_effect=[snippets, snippets],
            ),
            mock.patch(
                "kaizen_components.transcriptor.yt_transcript.build_comparison",
                side_effect=TranscriptError("injected build failure"),
            ),
        ):
            result = transcript_main(
                ["abcdefghijk", "--out-dir", os.fspath(self.base / "transcripts")]
            )
        self.assertEqual(result, 1)
        for label, value in expected.items():
            self.assertEqual(self.paths[label].read_text(encoding="utf-8"), value)
        self.assert_no_transaction_temps()


class TranscriptRootTest(unittest.TestCase):
    def test_default_root_is_created_empty(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "generation" / "transcriptor" / "YT_transcripts"
            with mock.patch("kaizen_components.transcriptor.yt_transcript.YT_TRANSCRIPTS_ROOT", root):
                chosen = ensure_transcript_root()
                ensure_transcript_root()
            self.assertEqual(chosen, root)
            self.assertEqual(list(root.iterdir()), [])

    def test_named_root_is_created(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "elsewhere"
            self.assertEqual(ensure_transcript_root(root), root)
            self.assertTrue(root.is_dir())


class FetchVideoTranscriptsTest(unittest.TestCase):
    def test_returns_every_written_artifact(self) -> None:
        manual = {"languageCode": "en", "name": {"runs": [{"text": "English"}]}}
        generated = {"kind": "asr", "languageCode": "en", "name": {"runs": [{"text": "English"}]}}
        player = {"videoDetails": {"title": "A title", "author": "Example Channel",
                                   "channelId": "UCchannel"}}
        snippets = [{"text": "text", "start": 0.0, "duration": 1.0}]
        with (
            tempfile.TemporaryDirectory() as temporary,
            mock.patch("kaizen_components.transcriptor.yt_transcript._build_opener", return_value=(object(), object())),
            mock.patch("kaizen_components.transcriptor.yt_transcript.fetch_watch_html", return_value="html"),
            mock.patch("kaizen_components.transcriptor.yt_transcript.extract_api_key", return_value="key"),
            mock.patch("kaizen_components.transcriptor.yt_transcript.fetch_player", return_value=player),
            mock.patch("kaizen_components.transcriptor.yt_transcript.extract_caption_tracks",
                       return_value=[manual, generated]),
            mock.patch("kaizen_components.transcriptor.yt_transcript.fetch_snippets",
                       side_effect=[snippets, snippets]),
        ):
            root = Path(temporary) / "transcripts"
            fetched = fetch_video_transcripts("https://youtu.be/abcdefghijk", root)
            expected = build_output_paths(root, "abcdefghijk", "A title", "Example Channel",
                                          "UCchannel")
            self.assertEqual(fetched["video_id"], "abcdefghijk")
            self.assertEqual(fetched["directory"], paths.shown_path(Path(expected["directory"])))
            self.assertEqual([entry["artifact"] for entry in fetched["artifacts"]],
                             ["manual", "generated", "comparison"])
            for entry in fetched["artifacts"]:
                self.assertEqual(entry["path"], paths.shown_path(Path(expected[entry["artifact"]])))
                self.assertTrue(paths.named_join(entry["path"])[1].is_file(), entry["path"])
            self.assertEqual(fetched["artifacts"][0]["snippet_count"], 1)
            self.assertEqual(sorted(fetched["rendered"]), ["comparison", "generated", "manual"])


if __name__ == "__main__":
    unittest.main()


# Registry declaration: subjects derive from this module's own
# imports; refine when the module is next touched.
KAIZEN_TEST_DECLARATIONS = {
    "lane": "platform",
    "subjects": [
        "kaizen_components.transcriptor.yt_transcript",
        "kaizen_components.transcriptor.yt_transcript_paths",
    ],
    "effect": "filesystem",
}
