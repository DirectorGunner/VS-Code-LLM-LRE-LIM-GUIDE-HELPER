"""Catalog activation preserves evidence and refuses changed or live authority."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from tests.reprose import campaign_fixture
from tests.reprose.test_monitor_settings import ENGINE
from tests.reprose.test_settings import WORK_ROOT
from kaizen_components import process_identity
from kaizen_components.reprose_engine import campaign_init, serialization, settings
from kaizen_components.reprose_engine.classification import activation, catalog, comparison, snapshots
from kaizen_components.reprose_engine.classification.bounded_regex import ClassificationError
from kaizen_components.reprose_engine.campaign import completion_catalog, configuration, submission
from kaizen_components.reprose_engine.database import controllers, tasks

EXITED = {"state": "unavailable", "reason": process_identity.REASON_EXITED}


class ContentActivationTests(unittest.TestCase):
    def setUp(self):
        existed = WORK_ROOT.exists()
        WORK_ROOT.mkdir(parents=True, exist_ok=True)
        if not existed:
            self.addCleanup(WORK_ROOT.rmdir)
        temporary = tempfile.TemporaryDirectory(prefix="content activation ", dir=WORK_ROOT)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        source = self.root / "source"
        source.mkdir()
        (source / "sample.md").write_bytes(b"```cpp\nint source();\n```\n")
        pair, _ = campaign_fixture.initialize(self, self.root, source)
        self.campaign_id = pair.campaign_id
        self.config = pair.campaign_folder / "campaign.json"
        self.campaign = configuration.load_campaign(self.config)
        self.rel = "fixture/sample.md"

    def join(self, controller_id):
        """Join one controller row to the campaign shard, under the fixture engine settings."""

        with patch.object(settings, "load_settings", return_value=ENGINE):
            controllers.join(controller_id, self.campaign_id, harness="codex", pid=os.getpid(), workers=1)

    def changed_catalog(self):
        files = dict(self.campaign.content_catalog.files)
        files["cpp/encoding.toml"] += "\n# Audited catalog revision.\n"
        return catalog.load_catalog(files=files)

    def test_snapshot_survives_repository_catalog_change(self):
        selected = self.changed_catalog()
        with catalog.using_catalog(selected):
            restored = configuration.load_campaign(self.config)
        self.assertEqual(restored.content_catalog.digest, self.campaign.content_catalog.digest)
        self.assertNotEqual(restored.content_catalog.digest, selected.digest)

    def test_a_completion_bound_to_the_current_catalog_stays_valid_after_engine_drift(self):
        submitted = self.campaign.root / "candidate.json"
        submitted.write_bytes(serialization.canonical_bytes({"patches": []}))
        completed = submission.integrate_submission(self.campaign, self.rel, submitted, None)
        self.assertEqual(completed["content_catalog_sha256"], self.campaign.content_catalog.digest)
        drifted = {name: "f" * 64 for name in self.campaign.tool_hashes}
        with patch.object(configuration.tool_identity, "engine_tool_hashes", return_value=drifted):
            replayed = configuration.load_campaign_for_replay(self.config)
        self.assertEqual(replayed.tool_hashes, drifted)
        valid, invalid = completion_catalog.audit_completions(replayed)
        self.assertEqual((list(valid), invalid), ([self.rel], {}))

    def test_activation_retains_completion_and_baseline(self):
        submitted = self.campaign.root / "candidate.json"
        submitted.write_bytes(serialization.canonical_bytes({"patches": []}))
        completed = submission.integrate_submission(self.campaign, self.rel, submitted, None)
        finished = tasks.get(completed["task_id"])
        assert finished is not None
        selected = self.changed_catalog()
        with patch.object(comparison, "load_catalog", return_value=selected):
            preview = comparison.preview(self.config)
            self.assertTrue(preview["complete"])
            activated = activation.activate(self.config, preview["preview_sha256"])
        self.assertEqual(activated["status"], "ACTIVATED")
        current = configuration.load_campaign(self.config)
        self.assertEqual(tasks.get(completed["task_id"]), finished)
        self.assertEqual(completion_catalog.status_campaign(current)["completed_count"], 1)
        self.assertEqual(current.content_catalog.digest, selected.digest)
        baseline = comparison.baseline_path(current)
        assert baseline is not None
        self.assertTrue(baseline.is_file())
        with patch.object(comparison, "load_catalog", return_value=selected):
            repeat = comparison.preview(self.config)
        self.assertTrue(repeat["complete"])
        self.assertEqual(repeat["changed_files"], 0)

    def test_stale_preview_cannot_change_configuration(self):
        before = self.config.read_bytes()
        with self.assertRaisesRegex(ClassificationError, "preview changed"):
            activation.activate(self.config, "0" * 64)
        self.assertEqual(self.config.read_bytes(), before)

    def test_live_controller_row_refuses_before_mutation(self):
        self.join("codex-1")
        before = self.config.read_bytes()
        with patch.object(settings, "load_settings", return_value=ENGINE):
            with self.assertRaisesRegex(ClassificationError, r"no live controller .*codex-1"):
                activation.activate(self.config, "0" * 64)
        self.assertEqual(self.config.read_bytes(), before)

    def test_ended_rows_and_rows_whose_process_exited_do_not_block_activation(self):
        self.join("codex-1")
        controllers.end("codex-1", "complete")
        self.join("claude-2")
        preview = comparison.preview(self.config)
        with patch.object(settings, "load_settings", return_value=ENGINE), \
                patch.object(process_identity, "capture_identity", return_value=EXITED) as capture:
            result = activation.activate(self.config, preview["preview_sha256"])
        self.assertEqual(result["status"], "ACTIVATED")
        capture.assert_called_once_with(os.getpid(), query_only=True)

    def test_failed_final_validation_restores_configuration(self):
        before = self.config.read_bytes()
        selected = self.changed_catalog()
        with patch.object(comparison, "load_catalog", return_value=selected):
            preview = comparison.preview(self.config)
            with patch.object(configuration, "load_campaign", side_effect=configuration.PipelineError("injected validation failure")):
                with self.assertRaisesRegex(configuration.PipelineError, "injected"):
                    activation.activate(self.config, preview["preview_sha256"])
        self.assertEqual(self.config.read_bytes(), before)
        self.assertEqual(configuration.load_campaign(self.config).content_catalog.digest, self.campaign.content_catalog.digest)

    def test_corrupt_snapshot_is_not_accepted(self):
        path = self.campaign.report_root / snapshots.relative_path(self.campaign.content_catalog.digest)
        data = json.loads(path.read_text(encoding="utf-8"))
        data["files"]["cpp/encoding.toml"] += "\n# changed bytes\n"
        path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(ClassificationError, "identity mismatch"):
            configuration.load_campaign(self.config)

    def test_retained_catalog_rollback_and_interrupted_retry(self):
        previous = self.campaign.content_catalog
        selected = self.changed_catalog()
        preview = comparison.preview(self.config, selected=selected)
        with patch.object(campaign_init, "_replace_file", side_effect=OSError("interrupted before replace")):
            with self.assertRaisesRegex(OSError, "interrupted"):
                activation.activate(self.config, preview["preview_sha256"], selected=selected)
        self.assertEqual(configuration.load_campaign(self.config).content_catalog.digest, previous.digest)
        activation.activate(self.config, preview["preview_sha256"], selected=selected)
        retained = snapshots.retained_catalog(self.config, previous.digest)
        rollback = comparison.preview(self.config, selected=retained)
        activation.activate(self.config, rollback["preview_sha256"], selected=retained)
        self.assertEqual(configuration.load_campaign(self.config).content_catalog.digest, previous.digest)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.campaign.completion_catalog",
        "kaizen_components.reprose_engine.campaign.configuration",
        "kaizen_components.reprose_engine.campaign.submission",
        "kaizen_components.reprose_engine.campaign_init",
        "kaizen_components.reprose_engine.classification.activation",
        "kaizen_components.reprose_engine.classification.bounded_regex",
        "kaizen_components.reprose_engine.classification.catalog",
        "kaizen_components.reprose_engine.classification.comparison",
        "kaizen_components.reprose_engine.classification.snapshots",
        "kaizen_components.reprose_engine.serialization",
    ],
}


if __name__ == "__main__":
    unittest.main()
