"""Current-engine adjustment preserves campaign scope, selected profiles and paid-call boundaries."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "filesystem", "subjects": [
    "kaizen_components.reprose_engine.campaign.current_engine",
    "kaizen_components.reprose_engine.coordination.scheduler"]}

from hashlib import sha256
import json
from types import SimpleNamespace
import unittest
from unittest import mock

from kaizen_components.reprose_engine import campaign_init, campaign_layout
from kaizen_components.reprose_engine.campaign import configuration, current_engine
from kaizen_components.reprose_engine.classification.catalog import load_catalog, using_catalog
from kaizen_components.reprose_engine.coordination.scheduler import ReproseScheduler
from kaizen_components.reprose_engine.database import campaigns, connection, tasks
from tests.reprose import campaign_fixture, conformance_fixture as fx
from tests.reprose.test_conformance_campaign import Idle

PAGE = "references/guides/reading.md"
FILES = {PAGE: "A worker reads every item before releasing it.\n"}


def drift(config):
    raw = json.loads(config.read_bytes())
    raw["engine_sha256"] = "0" * 64
    config.write_text(json.dumps(raw), encoding="utf-8", newline="\n")


class AdjustmentBoundaries(unittest.TestCase):
    def sharded(self):
        base = fx.scratch(self, "adjust-shards-")
        source = base / "source"
        fx.write(source, {**FILES, "references/guides/writing.md": "A producer writes a complete item.\n"})
        pair = campaign_fixture.allocate(self, base)
        result = campaign_init.initialize_shards(source, "fixture", pair.campaign_folder, pair.work_folder, 2)
        database = connection.database_path()
        campaigns.register(pair.campaign_id, "fixture_campaign_run", "fixture", 2,
                           campaign_init._author_files(result), path=database)
        configs = campaign_layout.config_paths(pair.campaign_id, 2)
        for row in tasks.listing(pair.campaign_id, kinds=("author",), path=database):
            rel = row.subject.split("/", 1)[1]
            data = (source / rel).read_bytes()
            target = pair.work_folder / f"shard-{row.shard}" / "working" / rel
            tasks.finish_subject(pair.campaign_id, row.subject, "fixture/0", shard=row.shard,
                                 result={"working_path": "working/" + rel,
                                         "rendered_sha256": sha256(data).hexdigest()},
                                 output=(target, data), path=database)
        for config in configs:
            drift(config)
        return SimpleNamespace(pair=pair, database=database, configs=configs)

    def test_selected_profile_survives_a_different_session_default(self):
        with using_catalog(load_catalog(profile="common")):
            campaign = fx.Campaign(self, FILES)
        config = campaign.pair.campaign_folder / "campaign.json"
        drift(config)
        with using_catalog(load_catalog(profile="cpp-api")):
            current_engine.adjust(config, database=campaign.database)
        self.assertEqual(configuration.load_campaign(config).raw["content_profile"], "common")

    def test_adjusting_one_shard_requeues_all_and_keeps_task_ids(self):
        case = self.sharded()
        before = tasks.listing(case.pair.campaign_id, kinds=("author",), path=case.database)
        result = current_engine.adjust(case.configs[0], database=case.database)
        after = tasks.listing(case.pair.campaign_id, kinds=("author",), path=case.database)
        self.assertEqual(result["queued"], 2)
        self.assertEqual([row.task_id for row in before], [row.task_id for row in after])
        self.assertEqual([row.state for row in after], ["ready", "ready"])
        self.assertTrue(all(configuration.load_campaign(config).raw["engine_sha256"] ==
                            current_engine._PROCESS_ENGINE for config in case.configs))
        self.assertFalse(current_engine.adjust(case.configs[1], database=case.database)["adjusted"])

    def test_other_shard_owner_edit_prevents_any_adjustment(self):
        case = self.sharded()
        peer = next(row for row in tasks.listing(case.pair.campaign_id, kinds=("author",), path=case.database)
                    if row.shard == 1)
        target = case.pair.work_folder / "shard-1/working" / peer.subject.split("/", 1)[1]
        target.write_text("Owner edit.\n", encoding="utf-8")
        before = [config.read_bytes() for config in case.configs]
        with self.assertRaisesRegex(Exception, "changed|edited"):
            current_engine.adjust(case.configs[0], database=case.database)
        self.assertEqual([config.read_bytes() for config in case.configs], before)
        self.assertTrue(all(row.state == "done" for row in
                            tasks.listing(case.pair.campaign_id, kinds=("author",), path=case.database)))
        self.assertEqual(target.read_text(encoding="utf-8"), "Owner edit.\n")

    def test_second_config_failure_restores_all_configurations_and_rows(self):
        case = self.sharded()
        before = [config.read_bytes() for config in case.configs]
        rows = tasks.listing(case.pair.campaign_id, path=case.database)
        original = campaign_init._replace_file

        def fail_second(path, data):
            if path == case.configs[1]:
                raise OSError("second shard write failed")
            return original(path, data)

        with mock.patch.object(campaign_init, "_replace_file", side_effect=fail_second):
            with self.assertRaisesRegex(OSError, "second shard"):
                current_engine.adjust(case.configs[0], database=case.database)
        self.assertEqual([config.read_bytes() for config in case.configs], before)
        self.assertEqual(tasks.listing(case.pair.campaign_id, path=case.database), rows)
        self.assertTrue(current_engine.adjust(case.configs[1], database=case.database)["adjusted"])

    def scheduler(self):
        campaign = fx.Campaign(self, FILES)
        scheduler = ReproseScheduler(campaign.pair.work_folder, (), controller_id="boundary-current",
                                     database=campaign.database, client_factory=mock.Mock(side_effect=Idle))
        return campaign, scheduler

    def test_authority_drift_during_claim_releases_without_content_rejection(self):
        campaign, scheduler = self.scheduler()
        original = tasks.claim

        def changed(*args, **kwargs):
            row = original(*args, **kwargs)
            drift(campaign.pair.campaign_folder / "campaign.json")
            return row

        with mock.patch.object(tasks, "claim", side_effect=changed):
            self.assertIsNone(scheduler._claim_next("0", "boundary-current/0"))
        row = campaign.tasks(kinds=("author",))[0]
        self.assertEqual((row.state, row.verdicts), ("ready", 0))
        self.assertEqual(scheduler.stop_reason, "blocked")

    def test_authority_drift_after_packet_prevents_inference(self):
        campaign, scheduler = self.scheduler()
        task = scheduler._claim_next("0", "boundary-current/0")
        assert task is not None and not isinstance(task, str)
        drift(campaign.pair.campaign_folder / "campaign.json")
        with mock.patch.object(scheduler, "_exchange", return_value={"type": "task/completed", "patches": []}) as call:
            scheduler._run_task(mock.Mock(), task)
        call.assert_not_called()
        row = campaign.tasks(kinds=("author",))[0]
        self.assertEqual((row.state, row.verdicts), ("ready", 0))
        self.assertEqual(scheduler.stop_reason, "blocked")


if __name__ == "__main__":
    unittest.main()
