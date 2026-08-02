"""Focused safety and closure tests for transcript research readers."""

from __future__ import annotations

import contextlib
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests._harness import IsolatedDBTest
from tests._fixture_isolation import inherited_test_root


REPO_ROOT = Path(__file__).resolve().parents[1]
MODEL_RESEARCH = REPO_ROOT / "AI" / "work" / "extension-v6" / "model-research"
TEST_TEMP_ROOT = inherited_test_root() / "test-temp"
# Same absence as tests/test_yt_transcript_migration.py: MODEL_RESEARCH is under AI/work, which
# `AI/.gitignore` excludes in full, so these two modules are importable in a working checkout and
# missing from every clone. Importing them at module scope aborted lane COLLECTION on CI rather than
# failing a test. `build_output_paths` is a different case -- support_scripts/ is tracked -- so it is
# imported unconditionally and its absence would be a real defect.
RESEARCH_AVAILABLE = MODEL_RESEARCH.is_dir()
transcript_ingest = None
transcript_inventory = None
if RESEARCH_AVAILABLE:
    if str(MODEL_RESEARCH) not in sys.path:
        sys.path.insert(0, str(MODEL_RESEARCH))
    import transcript_ingest  # noqa: E402
    import transcript_inventory  # noqa: E402

from support_scripts.yt_transcript import build_output_paths  # noqa: E402


VIDEO_ID = "abcdefghijk"
VIDEO_URL = f"https://www.youtube.com/watch?v={VIDEO_ID}"
TITLE = "Example transcript"
CHANNEL = "Example Channel"
CHANNEL_ID = "UCexample"


class TranscriptMiningAllocationTest(IsolatedDBTest):
    def test_default_output_uses_one_tracked_ordinary_allocation(self) -> None:
        (self.root / "AI" / "work").mkdir(parents=True, exist_ok=True)
        transcript_root = self.root / "input"
        transcript_root.mkdir()
        (transcript_root / "session.jsonl").write_text(
            json.dumps({"type": "user", "message": {"content": "No, keep the read path pure."}}) + "\n",
            encoding="utf-8",
        )
        environment = dict(os.environ)
        environment["KAIZEN_REPO_ROOT"] = str(self.root)
        process = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "support_scripts" / "mine_transcripts.py"),
                "--dir",
                str(transcript_root),
                "--json",
            ],
            cwd=str(REPO_ROOT),
            env=environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
        self.assertEqual(process.returncode, 0, process.stderr)
        payload = json.loads(process.stdout)
        markdown = Path(payload["markdown"])
        report = Path(payload["json"])
        self.assertTrue(markdown.is_file())
        self.assertTrue(report.is_file())
        self.assertEqual(markdown.parent, report.parent)
        self.assertEqual(markdown.parent.name, "transcript_mining")
        self.assertRegex(markdown.parent.parent.name, r"^\d{8}T\d{12}Z$")
        database_uri = (self.root / "AI" / "db" / "kaizen.db").resolve().as_uri()
        with contextlib.closing(
            sqlite3.connect(f"{database_uri}?mode=ro&immutable=1", uri=True)
        ) as connection:
            row = connection.execute(
                'SELECT run_id, subject, relative_path FROM "temp" WHERE subject = ?',
                ("transcript_mining",),
            ).fetchone()
        self.assertEqual(
            row,
            (
                markdown.parent.parent.name,
                "transcript_mining",
                f"AI/work/{markdown.parent.parent.name}/transcript_mining",
            ),
        )


def transcript_payload(source: str) -> dict:
    return {
        "video_id": VIDEO_ID,
        "video_url": VIDEO_URL,
        "title": TITLE,
        "channel": CHANNEL,
        "channel_id": CHANNEL_ID,
        "source": source,
        "is_generated": source == "generated",
        "language": "English (auto-generated)" if source == "generated" else "English",
        "language_code": "en",
        "snippet_count": 2,
        "snippets": [
            {"text": "First", "start": 0.0, "duration": 0.5},
            {"text": "Second", "start": 1.0, "duration": 0.5},
        ],
    }


@unittest.skipUnless(RESEARCH_AVAILABLE,
    "model-research modules live under gitignored AI/work and are absent from clones")
class TranscriptResearchHelperTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        TEST_TEMP_ROOT.mkdir(parents=True, exist_ok=True)

    def workspace(self) -> tuple[Path, Path]:
        temporary = tempfile.TemporaryDirectory(dir=TEST_TEMP_ROOT)
        self.addCleanup(temporary.cleanup)
        repo = Path(temporary.name) / "repo"
        root = repo / "AI" / "work" / "20260801T000000000000Z" / "transcript_research"
        root.mkdir(parents=True)
        return repo, root

    def write_transcript(self, root: Path, source: str, mutation=None) -> Path:
        value = transcript_payload(source)
        if mutation is not None:
            mutation(value)
        paths = build_output_paths(root, VIDEO_ID, TITLE, CHANNEL, CHANNEL_ID)
        paths["directory"].mkdir(parents=True, exist_ok=True)
        paths[source].write_text(json.dumps(value) + "\n", encoding="utf-8")
        return paths[source]

    def write_comparison(self, root: Path) -> Path:
        path = build_output_paths(root, VIDEO_ID, TITLE, CHANNEL, CHANNEL_ID)["comparison"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# Comparison\n", encoding="utf-8")
        return path

    def inventory(self, repo: Path, root: Path, artifacts: list[dict]) -> tuple[int, str, Path]:
        manifest = repo / "manifest.json"
        index = repo / "index.md"
        manifest.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "requested_count": 1,
                    "valid_count": 1,
                    "failed_count": 0,
                    "entries": [
                        {
                            "index": 1,
                            "video_id": VIDEO_ID,
                            "url": VIDEO_URL,
                            "status": "reused",
                            "artifacts": artifacts,
                        }
                    ],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        output = io.StringIO()
        with (
            mock.patch.object(transcript_inventory, "REPO_ROOT", repo),
            mock.patch.object(transcript_inventory, "TRANSCRIPT_ROOT", root),
            mock.patch.object(transcript_inventory, "MANIFEST", manifest),
            mock.patch.object(transcript_inventory, "INDEX", index),
            mock.patch.object(transcript_inventory, "URLS", (VIDEO_URL,)),
            contextlib.redirect_stdout(output),
        ):
            result = transcript_inventory.main()
        return result, output.getvalue(), index

    def test_inspect_accepts_one_valid_canonical_generated_track(self) -> None:
        repo, root = self.workspace()
        self.write_transcript(root, "generated")

        artifacts, errors = transcript_ingest.inspect_artifacts(repo, root, VIDEO_ID)

        self.assertEqual(errors, [])
        self.assertEqual(len(artifacts), 1)
        self.assertEqual(artifacts[0]["source"], "generated")

    def test_inspect_rejects_invalid_reuse_metadata_and_timing(self) -> None:
        cases = {
            "video_url mismatch": lambda value: value.update(video_url="https://youtu.be/abcdefghijk"),
            "transcript is not English": lambda value: value.update(language_code="fr"),
            "empty title metadata": lambda value: value.update(title=""),
            "empty channel metadata": lambda value: value.update(channel=""),
            "empty language metadata": lambda value: value.update(language=""),
            "is_generated/source mismatch": lambda value: value.update(is_generated=False),
            "invalid or nonmonotonic snippet timing": lambda value: value["snippets"][0].update(start=2.0),
        }
        for expected, mutation in cases.items():
            with self.subTest(expected=expected):
                repo, root = self.workspace()
                self.write_transcript(root, "generated", mutation)

                artifacts, errors = transcript_ingest.inspect_artifacts(repo, root, VIDEO_ID)

                self.assertEqual(artifacts, [])
                self.assertTrue(any(expected in error for error in errors), errors)

    def test_inspect_requires_comparison_if_and_only_if_dual(self) -> None:
        with self.subTest("orphan comparison"):
            repo, root = self.workspace()
            self.write_transcript(root, "generated")
            self.write_comparison(root)
            _, errors = transcript_ingest.inspect_artifacts(repo, root, VIDEO_ID)
            self.assertTrue(any("comparison report present without dual sources" in error for error in errors), errors)

        with self.subTest("missing dual comparison"):
            repo, root = self.workspace()
            self.write_transcript(root, "manual")
            self.write_transcript(root, "generated")
            _, errors = transcript_ingest.inspect_artifacts(repo, root, VIDEO_ID)
            self.assertTrue(any("expected one canonical comparison report" in error for error in errors), errors)

        with self.subTest("complete dual source set"):
            repo, root = self.workspace()
            self.write_transcript(root, "manual")
            self.write_transcript(root, "generated")
            self.write_comparison(root)
            artifacts, errors = transcript_ingest.inspect_artifacts(repo, root, VIDEO_ID)
            self.assertEqual(errors, [])
            self.assertEqual({artifact["source"] for artifact in artifacts}, {"manual", "generated"})

    def test_inspect_rejects_each_legacy_direct_child_shape(self) -> None:
        for kind in ("manual", "generated", "comparison"):
            for prefix in ("example_", ""):
                with self.subTest(kind=kind, prefix=prefix or "bare"):
                    repo, root = self.workspace()
                    suffix = f"{kind}_transcript.json" if kind in {"manual", "generated"} else "comparison.md"
                    legacy = root / f"{prefix}{VIDEO_ID}_{suffix}"
                    legacy.write_text("# Comparison\n" if kind == "comparison" else json.dumps(transcript_payload(kind)) + "\n", encoding="utf-8")

                    artifacts, errors = transcript_ingest.inspect_artifacts(repo, root, VIDEO_ID)

                    self.assertEqual(artifacts, [])
                    self.assertTrue(any(f"legacy direct-child {kind}" in error for error in errors), errors)

    def test_candidate_validation_rejects_escape(self) -> None:
        repo, root = self.workspace()
        outside = repo / f"{VIDEO_ID}.generated.json"
        outside.write_text("{}\n", encoding="utf-8")

        with self.assertRaisesRegex(ValueError, "escapes transcript root"):
            transcript_ingest.validate_candidate_path(root.resolve(), outside)

    def test_inspect_rejects_redirect_root(self) -> None:
        repo, root = self.workspace()
        original = transcript_ingest.is_redirect
        target = root.resolve()

        with mock.patch.object(transcript_ingest, "is_redirect", side_effect=lambda path: Path(path).resolve() == target or original(path)):
            artifacts, errors = transcript_ingest.inspect_artifacts(repo, root, VIDEO_ID)

        self.assertEqual(artifacts, [])
        self.assertTrue(any("transcript root is a redirect" in error for error in errors), errors)

    def test_inspect_rejects_channel_and_video_redirects(self) -> None:
        repo, root = self.workspace()
        artifact = self.write_transcript(root, "generated")
        original = transcript_ingest.is_redirect
        targets = {"channel": artifact.parent.parent.resolve(), "video": artifact.parent.resolve()}
        for label, target in targets.items():
            with self.subTest(label=label):
                with mock.patch.object(transcript_ingest, "is_redirect", side_effect=lambda path: Path(path).resolve() == target or original(path)):
                    _, errors = transcript_ingest.inspect_artifacts(repo, root, VIDEO_ID)
                self.assertTrue(any("redirect" in error for error in errors), errors)

    def test_inventory_accepts_closed_single_source_manifest(self) -> None:
        repo, root = self.workspace()
        self.write_transcript(root, "generated")
        artifacts, errors = transcript_ingest.inspect_artifacts(repo, root, VIDEO_ID)
        self.assertEqual(errors, [])

        result, output, index = self.inventory(repo, root, artifacts)

        self.assertEqual(result, 0, output)
        self.assertTrue(index.is_file())

    def test_inventory_rejects_unmanifested_discovered_source(self) -> None:
        repo, root = self.workspace()
        self.write_transcript(root, "manual")
        self.write_transcript(root, "generated")
        self.write_comparison(root)
        artifacts, errors = transcript_ingest.inspect_artifacts(repo, root, VIDEO_ID)
        self.assertEqual(errors, [])
        generated = [artifact for artifact in artifacts if artifact["source"] == "generated"]

        result, output, index = self.inventory(repo, root, generated)

        self.assertEqual(result, 1)
        self.assertIn("manifest/discovery source-set mismatch", output)
        self.assertFalse(index.exists())

    def test_inventory_rejects_comparison_without_dual_sources(self) -> None:
        repo, root = self.workspace()
        self.write_transcript(root, "generated")
        self.write_comparison(root)
        artifacts, _ = transcript_ingest.inspect_artifacts(repo, root, VIDEO_ID)

        result, output, index = self.inventory(repo, root, artifacts)

        self.assertEqual(result, 1)
        self.assertIn("comparison report present without dual sources", output)
        self.assertFalse(index.exists())


if __name__ == "__main__":
    unittest.main()
