"""Existing campaigns resume under current engine checks without retaining stale acceptance."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "filesystem", "subjects": [
    "kaizen_components.reprose_engine.campaign.current_engine",
    "kaizen_components.reprose_engine.coordination.scheduler"]}

import json
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from types import SimpleNamespace
import unittest
from unittest import mock

from kaizen_components.reprose_engine.campaign import configuration
from kaizen_components.reprose_engine.coordination.scheduler import ReproseScheduler
from kaizen_components.reprose_engine.database import campaigns, records, tasks
from tests.reprose import conformance_fixture as fx
from tests.reprose.test_conformance_campaign import Idle

PAGE = "references/guides/reading-items.md"
FILES = {PAGE: "The worker reads every queued item before releasing the item.\n"}


class CurrentCampaign(unittest.TestCase):
    def fixture(self, *, authored=False):
        campaign = fx.Campaign(self, FILES, authored=FILES if authored else None)
        self.config = campaign.pair.campaign_folder / "campaign.json"
        raw = json.loads(self.config.read_bytes())
        raw["verifier_sha256"] = "0" * 64
        self.config.write_text(json.dumps(raw), encoding="utf-8", newline="\n")
        return campaign

    def adjust(self, campaign):
        from kaizen_components.reprose_engine.campaign import current_engine
        return current_engine.adjust(self.config, database=campaign.database)

    def test_same_campaign_requeues_acceptance_with_current_binding_and_no_added_history(self):
        campaign = self.fixture(authored=True)
        before = campaign.tasks(kinds=("author",))[0]
        result = self.adjust(campaign)
        after = tasks.get(before.task_id, path=campaign.database)
        self.assertTrue(result["adjusted"])
        self.assertEqual(result["queued"], 1)
        self.assertIsNotNone(after)
        assert after is not None
        self.assertEqual(after.state, "ready")
        self.assertIsNone(after.result)
        self.assertEqual(campaign.stage(), "authoring")
        self.assertEqual(len(campaigns.registered(path=campaign.database)), 1)
        self.assertEqual((campaign.source / PAGE).read_text(encoding="utf-8"), FILES[PAGE])
        loaded = configuration.load_campaign(self.config)
        self.assertNotEqual(loaded.tool_hashes["verifier"], "0" * 64)
        self.assertFalse(loaded.raw.get("superseded_tool_hashes"))
        self.assertFalse(loaded.raw.get("content_catalog_history"))
        self.assertGreaterEqual(result["seconds"], 0)
        self.assertFalse(self.adjust(campaign)["adjusted"])
        self.assertEqual(tasks.get(before.task_id, path=campaign.database), after)

    def test_scheduler_join_adjusts_before_strict_loading(self):
        campaign = self.fixture()
        scheduler = ReproseScheduler(campaign.pair.work_folder, (), controller_id="fixture-current",
                                     database=campaign.database, client_factory=mock.Mock(side_effect=Idle))
        self.assertEqual(scheduler.campaign_id, campaign.campaign_id)
        configuration.load_campaign(self.config)

    def test_claim_prevents_any_configuration_or_task_mutation(self):
        campaign = self.fixture()
        claimed = tasks.claim(campaign.campaign_id, "active/0", lease_seconds=60, path=campaign.database)
        before = self.config.read_bytes()
        with self.assertRaisesRegex(Exception, "active|claimed"):
            self.adjust(campaign)
        self.assertEqual(self.config.read_bytes(), before)
        self.assertEqual(campaign.tasks(kinds=("author",))[0], claimed)

    def test_independently_edited_working_output_is_preserved(self):
        campaign = self.fixture(authored=True)
        output = campaign.pair.work_folder / "working" / PAGE
        output.write_text("Owner edit.\n", encoding="utf-8")
        before = self.config.read_bytes()
        with self.assertRaisesRegex(Exception, "changed|edited"):
            self.adjust(campaign)
        self.assertEqual(output.read_text(encoding="utf-8"), "Owner edit.\n")
        self.assertEqual(self.config.read_bytes(), before)
        self.assertEqual(campaign.tasks(kinds=("author",))[0].state, "done")

    def test_pending_adjustment_recovers_after_pins_already_changed(self):
        from kaizen_components.reprose_engine.campaign import current_engine
        campaign = self.fixture(authored=True)
        self.adjust(campaign)
        campaign.author(PAGE, FILES[PAGE])
        loaded = configuration.load_campaign(self.config)
        marker = loaded.report_root / current_engine.PENDING
        marker.write_text("{}\n", encoding="utf-8")
        self.assertTrue(self.adjust(campaign)["adjusted"])
        self.assertEqual(campaign.tasks(kinds=("author",))[0].state, "ready")
        self.assertFalse(marker.exists())

    def test_configuration_write_failure_rolls_back_task_state(self):
        from kaizen_components.reprose_engine import campaign_init
        campaign = self.fixture(authored=True)
        before, original = campaign.tasks(), self.config.read_bytes()
        with mock.patch.object(campaign_init, "_replace_file", side_effect=OSError("fixture write failed")):
            with self.assertRaisesRegex(OSError, "fixture write failed"):
                self.adjust(campaign)
        self.assertEqual(campaign.tasks(), before)
        self.assertEqual(self.config.read_bytes(), original)

    def test_skipped_conformance_only_files_stay_skipped_and_reuse_the_audit_id(self):
        campaign = self.fixture()
        campaign.start()
        before = campaign.tasks(kinds=("audit",))[0].task_id
        result = self.adjust(campaign)
        self.assertEqual(result["queued"], 0)
        self.assertEqual(campaign.tasks(kinds=("author",))[0].state, "skipped")
        self.assertEqual(campaign.tasks(kinds=("audit",))[0].task_id, before)
        self.assertEqual(campaign.tasks(kinds=("audit",))[0].state, "ready")

    def saved_scheduler(self):
        campaign = self.fixture()
        self.adjust(campaign)
        initial = ReproseScheduler(campaign.pair.work_folder, (), controller_id="seed-current",
                                   database=campaign.database, client_factory=mock.Mock(side_effect=Idle))
        task = campaign.tasks(kinds=("author",))[0]
        packet = initial._packet_for(task.subject)
        patches = [{"span_id": span["span_id"],
                    "replacement_text": "Before release, each queued item is read by the worker."}
                   for span in packet["spans"]]
        output = campaign.pair.work_folder / "working" / PAGE
        raw = FILES[PAGE].encode()
        tasks.finish_subject(campaign.campaign_id, task.subject, "seed/0",
                             {"working_path": "working/" + PAGE, "rendered_sha256": sha256(raw).hexdigest()},
                             patches=patches, output=(output, raw), path=campaign.database)
        config = json.loads(self.config.read_bytes())
        config["verifier_sha256"] = "0" * 64
        self.config.write_text(json.dumps(config), encoding="utf-8")
        scheduler = ReproseScheduler(campaign.pair.work_folder, (), controller_id="review-current",
                                     database=campaign.database, client_factory=mock.Mock(side_effect=Idle))
        return campaign, task, packet, scheduler

    def test_saved_complete_patches_require_current_semantic_review_without_author_call(self):
        from kaizen_components.reprose_engine.verification import fidelity_review
        campaign, task, _packet, scheduler = self.saved_scheduler()
        with mock.patch.object(fidelity_review, "review", return_value=({"current": True}, [])) as reviewer:
            result = scheduler.run(max_files=1)
        self.assertEqual(result["completed"], 1)
        self.assertEqual(reviewer.call_count, 1)
        current = tasks.get(task.task_id, path=campaign.database)
        assert current is not None
        self.assertEqual(current.result["fidelity"], {"current": True})
        events = records.recent_events(campaign.campaign_id, kinds=("campaign-adjusted",),
                                       path=campaign.database)
        self.assertTrue(events)

    def test_saved_patches_rejected_by_current_semantic_review_are_not_accepted(self):
        from kaizen_components.reprose_engine.verification import fidelity_review
        campaign, task, packet, scheduler = self.saved_scheduler()
        findings = [{"span_id": packet["spans"][0]["span_id"], "code": "SEMANTIC_CHANGED",
                     "message": "The candidate changed a condition."}]
        with mock.patch.object(fidelity_review, "review", return_value=({}, findings)) as reviewer:
            result = scheduler.run(max_files=1)
        self.assertEqual(result["completed"], 0)
        self.assertEqual(reviewer.call_count, 1)
        current = tasks.get(task.task_id, path=campaign.database)
        assert current is not None
        self.assertEqual(current.state, "ready")
        self.assertEqual(current.detail["pass"], 2)
        self.assertIsNone(current.result)

    def test_engine_change_during_semantic_review_cannot_commit_or_retry(self):
        from kaizen_components.reprose_engine.campaign import current_engine
        from kaizen_components.reprose_engine.verification import fidelity_review
        campaign, task, _packet, scheduler = self.saved_scheduler()

        def change(*arguments, **options):
            changed = mock.patch.object(current_engine, "_engine_bytes", return_value="changed")
            changed.start()
            self.addCleanup(changed.stop)
            return {"current": True}, []

        with mock.patch.object(fidelity_review, "review", side_effect=change) as reviewer:
            result = scheduler.run(max_files=2)
        self.assertEqual(result["completed"], 0)
        self.assertEqual(result["stop_reason"], "blocked")
        self.assertEqual(reviewer.call_count, 1)
        current = tasks.get(task.task_id, path=campaign.database)
        assert current is not None
        self.assertEqual(current.state, "ready")
        self.assertIsNone(current.result)

    def test_partial_or_malformed_saved_patches_use_normal_authoring(self):
        from kaizen_components.reprose_engine.campaign import current_engine
        packet = {"spans": [{"span_id": "a"}, {"span_id": "b"}]}
        for patches in ([{"span_id": "a"}], [{"span_id": []}], [{"span_id": "a"}, {"span_id": "a"}]):
            with self.subTest(patches=patches):
                record = SimpleNamespace(detail={"current_engine": "current"}, patches=patches)
                self.assertIsNone(current_engine.saved_patches(record, packet))

    def test_concurrent_joins_adjust_once_without_recursive_locking(self):
        campaign = self.fixture(authored=True)
        with ThreadPoolExecutor(max_workers=2) as pool:
            pending = [pool.submit(self.adjust, campaign) for _index in range(2)]
            results = [future.result(timeout=15) for future in pending]
        self.assertEqual(sum(result["adjusted"] for result in results), 1)
        self.assertEqual(campaign.tasks(kinds=("author",))[0].state, "ready")


if __name__ == "__main__":
    unittest.main()
