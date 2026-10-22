"""Current conformance uses the same campaign and protects authored and independently edited bytes."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "filesystem", "subjects": [
    "kaizen_components.reprose_engine.conformance.current_state",
    "kaizen_components.reprose_engine.database.conformance_state",
    "kaizen_components.reprose_engine.conformance.service",
    "kaizen_components.reprose_engine.conformance.pipeline"]}

import copy
import sys
import unittest
from typing import Any
from unittest import mock

from kaizen_components.reprose_engine.conformance import identity, inventory, pipeline, service
from kaizen_components.reprose_engine.conformance.contracts import Failure, seal
from kaizen_components.reprose_engine.database import campaigns, tasks
from kaizen_components.reprose_engine.coordination.scheduler import ReproseScheduler
from kaizen_components.reprose_engine.coordination.scheduler_settings import SchedulerSettings
from tests.reprose import conformance_fixture as fx
from tests.reprose.test_conformance_campaign import Idle

PAGE = "references/queues/reading-items.md"
FILES = {
    "SKILL.md": "---\nname: fixture\ndescription: Use when working with queues.\n---\n\nRead the queue guide.\n",
    "README.md": "## Sources and license\n\n[Source](https://example.com/docs). AGPL-3.0; see LICENSE.\n",
    "LICENSE": "Owner-selected license text.\n",
    PAGE: "The worker reads each queued item before releasing it.\n",
}
UPDATED = "a" * 64


class CurrentConformance(unittest.TestCase):
    def prepared(self, caller=None):
        campaign = fx.Campaign(self, FILES)
        campaign.start()
        campaign.drive(caller or fx.Scripted())
        self.assertEqual(campaign.stage(), "review")
        return campaign

    def test_engine_change_revalidates_placement_and_reviews_in_the_same_campaign(self):
        campaign = self.prepared()
        identifier = campaign.campaign_id
        task_ids = {(row.kind, row.subject): row.task_id for row in campaign.tasks()}
        caller = fx.Scripted()
        with mock.patch.object(identity, "current", return_value=UPDATED):
            result = campaign.start()
            self.assertEqual(campaign.stage(), "conforming")
            self.assertTrue(result.get("adjusted"))
            campaign.drive(caller)
            self.assertEqual(campaign.read("verification.json")["implementation"], UPDATED)
            self.assertEqual(campaign.read("review.json")["condition"], "verified")
        self.assertEqual(campaign.campaign_id, identifier)
        self.assertEqual(len(campaigns.registered(path=campaign.database)), 1)
        self.assertFalse(caller.requests("decompose"))
        self.assertTrue(caller.requests("review"))
        self.assertEqual(campaign.stage(), "review")
        for row in campaign.tasks():
            if (row.kind, row.subject) in task_ids:
                self.assertEqual(row.task_id, task_ids[row.kind, row.subject])
        self.assertEqual((campaign.folder / "candidate/README.md").read_text(encoding="utf-8"), FILES["README.md"])
        self.assertEqual((campaign.source / PAGE).read_text(encoding="utf-8"), FILES[PAGE])

    def test_start_of_a_current_accepted_candidate_makes_no_new_work(self):
        campaign = self.prepared()
        before = [(row.task_id, row.state) for row in campaign.tasks()]
        result = campaign.start()
        self.assertFalse(result.get("adjusted"))
        self.assertEqual([(row.task_id, row.state) for row in campaign.tasks()], before)
        self.assertEqual(campaign.stage(), "review")

    def test_a_rejected_candidate_can_continue_within_its_campaign(self):
        def reject(request):
            answer = fx.accept(request)
            for decision in answer["decisions"]:
                decision["result"] = "rejected"
            return answer

        campaign = self.prepared(fx.Scripted(review=reject))
        self.assertEqual(campaign.read("review.json")["condition"], "review_required")
        self.assertTrue(campaign.start().get("adjusted"))
        caller = fx.Scripted()
        campaign.drive(caller)
        self.assertEqual(campaign.read("review.json")["condition"], "verified")
        self.assertFalse(caller.requests("decompose"))

    def test_refresh_is_idempotent_while_its_prepare_is_waiting(self):
        campaign = self.prepared()
        with mock.patch.object(identity, "current", return_value=UPDATED):
            campaign.start()
            before = [(row.task_id, row.state, row.detail) for row in campaign.tasks()]
            campaign.start()
            self.assertEqual([(row.task_id, row.state, row.detail) for row in campaign.tasks()], before)

    def test_a_claim_blocks_adjustment_without_resetting_any_task(self):
        campaign = self.prepared()
        tasks.reprocess(campaign.campaign_id, "stage", kind="stage", path=campaign.database)
        held = tasks.claim(campaign.campaign_id, "fixture-held/0", lease_seconds=fx.LEASE,
                           kinds=pipeline.STEP_KINDS, path=campaign.database)
        assert held is not None
        before = [(row.task_id, row.state) for row in campaign.tasks()]
        with mock.patch.object(identity, "current", return_value=UPDATED):
            with self.assertRaises(Failure) as caught:
                service.start(campaign.campaign_id, path=campaign.database)
        self.assertEqual(caught.exception.code, "work_active")
        self.assertEqual([(row.task_id, row.state) for row in campaign.tasks()], before)

    def test_an_independently_edited_candidate_is_preserved(self):
        campaign = self.prepared()
        changed = campaign.folder / "candidate" / PAGE
        raw = b"The owner edited the staged candidate.\n"
        changed.write_bytes(raw)
        with mock.patch.object(identity, "current", return_value=UPDATED):
            with self.assertRaises(Failure) as caught:
                campaign.start()
        self.assertEqual(caught.exception.code, "staged_changed")
        self.assertEqual(changed.read_bytes(), raw)
        self.assertEqual(campaign.stage(), "review")

    def test_changed_unit_topology_regenerates_placement_without_a_new_campaign(self):
        campaign = self.prepared()
        build = inventory.build

        def changed(*args, **kwargs):
            value = copy.deepcopy(build(*args, **kwargs))
            value["sources"][0]["units"][0]["id"] = "u999999"
            body = {key: item for key, item in value.items()
                    if key not in ("schema_version", "kind", "implementation", "digest")}
            return seal("inventory", **body)

        caller = fx.Scripted()
        with mock.patch.object(identity, "current", return_value=UPDATED), \
                mock.patch.object(inventory, "build", side_effect=changed):
            campaign.start()
            campaign.drive(caller)
        self.assertTrue(caller.requests("decompose"))
        self.assertEqual(campaign.stage(), "review")
        self.assertEqual(campaign.read("review.json")["condition"], "verified")
        self.assertEqual(len(campaigns.registered(path=campaign.database)), 1)

    def test_engine_edit_during_inference_releases_the_step(self):
        campaign = fx.Campaign(self, FILES)
        campaign.start()
        change = mock.patch.object(identity, "_files", return_value={"changed.py": "changed"})
        self.addCleanup(change.stop)
        placing = fx.place()

        def edited(request):
            answer = placing(request)
            change.start()
            return answer

        caller = fx.Scripted(decompose=edited)
        holder = "fixture-change/0"
        observed = None
        for _ in range(10):
            task = tasks.claim(campaign.campaign_id, holder, lease_seconds=fx.LEASE,
                               kinds=pipeline.STEP_KINDS, path=campaign.database)
            assert task is not None
            result = pipeline.run(task, holder, caller, path=campaign.database)
            if task.kind == "decompose":
                observed = result
                break
        self.assertIsNotNone(observed)
        assert observed is not None
        self.assertEqual((observed["outcome"], observed.get("code")), ("released", "engine_changed"))
        self.assertFalse((campaign.folder / "decompose/round-1/batch-01.json").exists())

    def test_scheduler_drains_provider_failure_without_reclaim_or_backoff(self):
        campaign = fx.Campaign(self, FILES)
        campaign.start()

        def unavailable(request):
            raise RuntimeError("The provider cannot serve this request")

        caller = fx.Scripted(decompose=unavailable)
        idle: Any = Idle
        scheduler = ReproseScheduler(
            campaign.pair.work_folder, [sys.executable], controller_id="fixture-unavailable",
            settings=SchedulerSettings(workers=1), client_factory=idle, database=campaign.database,
            caller_factory=lambda: caller)
        result = scheduler.run()
        self.assertEqual(result["stop_reason"], "blocked")
        self.assertEqual((result["restarts"], result["backoffs"]), (0, 0))
        self.assertEqual(len(caller.requests("decompose")), 1)
        self.assertTrue(scheduler.cleanup_proven)
        self.assertEqual(campaign.tasks(kinds=("decompose",))[0].state, "ready")

    def test_scheduler_drains_a_mid_call_engine_change(self):
        campaign = fx.Campaign(self, FILES)
        campaign.start()
        change = mock.patch.object(identity, "_files", return_value={"changed.py": "changed"})
        self.addCleanup(change.stop)
        placing = fx.place()

        def edited(request):
            answer = placing(request)
            change.start()
            return answer

        caller = fx.Scripted(decompose=edited)
        idle: Any = Idle
        scheduler = ReproseScheduler(
            campaign.pair.work_folder, [sys.executable], controller_id="fixture-updated",
            settings=SchedulerSettings(workers=1), client_factory=idle, database=campaign.database,
            caller_factory=lambda: caller)
        result = scheduler.run()
        self.assertEqual(result["stop_reason"], "blocked")
        self.assertEqual((result["restarts"], result["backoffs"]), (0, 0))
        self.assertEqual(len(caller.requests("decompose")), 1)
        self.assertTrue(scheduler.cleanup_proven)
