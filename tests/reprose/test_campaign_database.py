"""The campaign database: every controller and worker of a campaign coordinates through its short transactions.

Claims from threads and from separate processes never overlap, lapsed leases return their tasks, the worker budget
refuses with its holders named, stop requests drain, set-aside tasks come back once when nothing else remains, purge
and delete refuse while work is live or unfinished, and a test's anchors keep it away from the real database.
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from kaizen_components import paths
from kaizen_components.reprose_engine import campaign_layout
from kaizen_components.reprose_engine.database import campaigns, connection, controllers, records, status, tasks

CAMPAIGN = "202610140000_alpha_beta_gamma"
OTHER = "202610140001_delta_epsilon_zeta"
LEASE = 600.0
CHILD = """import json
import sys

from kaizen_components.reprose_engine.database import tasks

path, campaign, holder = sys.argv[1:4]
claimed = []
while True:
    task = tasks.claim(campaign, holder, lease_seconds=600.0, path=path)
    if task is None:
        break
    claimed.append(task.task_id)
    tasks.finish(task.task_id, holder, {"by": holder}, path=path)
print(json.dumps(claimed))
"""


class DatabaseFixture(unittest.TestCase):
    """Both campaign anchors, and so the campaign database, inside this test's own folder."""

    def setUp(self) -> None:
        parent = Path(os.environ.get("KAIZEN_TEST_FIXTURE_ROOT") or tempfile.gettempdir())
        parent.mkdir(parents=True, exist_ok=True)
        scratch = tempfile.TemporaryDirectory(dir=parent, prefix="campaign-database-")
        self.addCleanup(scratch.cleanup)
        self.base = Path(scratch.name).resolve()
        self.real = connection.database_path()
        for name, value in (("CAMPAIGNS_ROOT", self.base / "generation" / "reprose" / "campaigns"),
                            ("WORK_ROOT", self.base / "work")):
            patcher = patch.object(campaign_layout, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        discovery = patch.object(campaigns, "_discovered", return_value={})
        discovery.start()
        self.addCleanup(discovery.stop)
        self.path = connection.database_path()

    def register(self, campaign_id: str = CAMPAIGN, files: int = 4, shards: int | None = None) -> dict:
        count = shards or 1
        rows = [(index % count, f"skill/file-{index:02d}.md", None) for index in range(files)]
        return campaigns.register(campaign_id, "alpha beta", "fixture", shards, rows)

    def join(self, controller_id: str, workers: int = 1, *, budget: int = 8, campaign_id: str = CAMPAIGN,
             shard: int = 0) -> dict:
        return controllers.join(controller_id, campaign_id, harness=controller_id.split("-")[0], pid=1000,
                                workers=workers, shard=shard, max_total_workers=budget, stale_seconds=LEASE)

    def claim(self, holder: str, *, shard: int = 0, kinds=("author",)) -> tasks.Task | None:
        return tasks.claim(CAMPAIGN, holder, lease_seconds=LEASE, shard=shard, kinds=kinds)

    def task(self, task_id: int) -> tasks.Task:
        found = tasks.get(task_id)
        assert found is not None, task_id
        return found

    def controller(self, controller_id: str) -> dict:
        found = controllers.get(controller_id)
        assert found is not None, controller_id
        return found


class LocationTests(DatabaseFixture):
    def test_anchors_inside_the_test_keep_the_real_database_untouched(self) -> None:
        before = self.real.stat().st_mtime_ns if self.real.exists() else None
        self.assertEqual(self.path, self.base / "db" / "reprose.db")
        self.register()
        self.assertTrue(self.path.is_file())
        self.assertEqual(before, self.real.stat().st_mtime_ns if self.real.exists() else None)

    def test_a_tool_root_names_its_own_database(self) -> None:
        self.assertEqual(connection.database_path(self.base / "elsewhere"),
                         self.base / "elsewhere" / "db" / "reprose.db")

    def test_reading_a_missing_database_creates_nothing(self) -> None:
        self.assertEqual(campaigns.registered(), {})
        self.assertIsNone(status.campaign_status(CAMPAIGN))
        self.assertFalse(self.path.exists())

    def test_connections_use_wal_foreign_keys_and_version_one(self) -> None:
        self.register()
        with connection.reading() as read:
            self.assertEqual(read.execute("PRAGMA journal_mode").fetchone()[0], "wal")
            self.assertEqual(read.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            self.assertEqual(read.execute("PRAGMA user_version").fetchone()[0], 1)

    def test_another_schema_version_refuses(self) -> None:
        self.register()
        raw = sqlite3.connect(self.path)
        raw.execute("PRAGMA user_version = 2")
        raw.close()
        with self.assertRaisesRegex(connection.DatabaseError, "schema version 2"):
            campaigns.registered()

    def test_a_failed_block_rolls_its_transaction_back(self) -> None:
        self.register()
        with self.assertRaises(KeyError):
            with connection.transaction() as write:
                write.execute("UPDATE campaigns SET name = 'changed'")
                raise KeyError("stop")
        self.assertEqual(campaigns.name_of(CAMPAIGN), "alpha beta")


class CampaignTests(DatabaseFixture):
    def test_registering_creates_ready_author_tasks_in_manifest_order_per_shard(self) -> None:
        self.register(files=5, shards=2)
        listed = tasks.listing(CAMPAIGN)
        self.assertEqual([(task.shard, task.subject, task.position) for task in listed], [
            (0, "skill/file-00.md", 0), (0, "skill/file-02.md", 1), (0, "skill/file-04.md", 2),
            (1, "skill/file-01.md", 0), (1, "skill/file-03.md", 1)])
        self.assertTrue(all(task.state == "ready" and task.kind == "author" for task in listed))
        entry = campaigns.known()[0]
        self.assertEqual((entry["id"], entry["stage"], entry["registered"], entry["tasks"]["ready"]),
                         (CAMPAIGN, "authoring", True, 5))
        self.assertEqual(entry["tasks"], {"ready": 5, "claimed": 0, "done": 0, "set_aside": 0, "skipped": 0})

    def test_registration_refusals_write_nothing(self) -> None:
        self.register()
        cases = (
            (lambda: self.register(), "registered"),
            (lambda: campaigns.register("not an id", "n", "s", None, []), "identifier"),
            (lambda: campaigns.register(OTHER, "n", "s", 2, [(2, "a.md", None)]), "shard"),
            (lambda: campaigns.register(OTHER, "n", "s", None, [(0, "a.md", None), (0, "a.md", None)]), "subject"),
        )
        for call, reason in cases:
            with self.subTest(reason=reason), self.assertRaises(campaigns.CampaignRefused) as refused:
                call()
            self.assertEqual(refused.exception.reason, reason)
        self.assertEqual(list(campaigns.registered()), [CAMPAIGN])

    def test_rename_search_stage_and_approval(self) -> None:
        self.register()
        renamed = campaigns.rename(CAMPAIGN, "delta epsilon")
        self.assertEqual((renamed["name"], renamed["previous_name"]), ("delta epsilon", "alpha beta"))
        self.assertEqual([entry["id"] for entry in campaigns.search(["DELTA", "fixture"])], [CAMPAIGN])
        self.assertEqual(campaigns.search(["absent"]), [])
        with connection.transaction() as write:
            campaigns.set_stage(write, CAMPAIGN, "conforming")
        approved = campaigns.approve(CAMPAIGN, {"words": "yes", "candidate_sha256": "a" * 64})
        self.assertEqual((approved["stage"], approved["approval"]["words"]), ("conforming", "yes"))
        with self.assertRaises(campaigns.CampaignRefused):
            with connection.transaction() as write:
                campaigns.set_stage(write, CAMPAIGN, "paused")

    def test_unregistered_folders_found_by_discovery_are_listed(self) -> None:
        self.register()
        with patch.object(campaigns, "_discovered", return_value={OTHER: "found"}):
            entries = {entry["id"]: entry for entry in campaigns.known()}
        self.assertEqual((entries[OTHER]["registered"], entries[OTHER]["skill"], entries[OTHER]["stage"]),
                         (False, "found", ""))
        self.assertTrue(entries[CAMPAIGN]["missing"])

    def test_purge_refuses_live_controllers_and_unfinished_tasks_then_removes_every_row(self) -> None:
        self.register(files=2)
        self.join("codex-1")
        with self.assertRaises(campaigns.CampaignRefused) as live:
            campaigns.purge(CAMPAIGN, stale_seconds=LEASE)
        self.assertEqual((live.exception.reason, live.exception.detail["controllers"]), ("live", ["codex-1"]))
        controllers.end("codex-1", "complete")
        with self.assertRaises(campaigns.CampaignRefused) as unfinished:
            campaigns.purge(CAMPAIGN, stale_seconds=LEASE)
        self.assertEqual((unfinished.exception.reason, unfinished.exception.detail["unfinished"]),
                         ("unfinished", {"ready": 2}))
        holder = tasks.holder_for("codex-1", 0)
        for _ in range(2):
            task = self.claim(holder)
            assert task is not None
            tasks.finish(task.task_id, holder, {"ok": True})
        with self.assertRaises(campaigns.CampaignRefused) as audit_left:
            campaigns.purge(CAMPAIGN, stale_seconds=LEASE)
        self.assertEqual(audit_left.exception.detail["unfinished"], {"ready": 1})
        audit = self.claim(holder, kinds=("audit",))
        assert audit is not None
        tasks.finish(audit.task_id, holder, {"ok": True})
        records.add_call(None, CAMPAIGN, "runner", outcome="completed", seconds=1.0)
        purged = campaigns.purge(CAMPAIGN, stale_seconds=LEASE)
        self.assertEqual(purged["tasks_removed"], 3)
        with connection.reading() as read:
            for table in ("campaigns", "tasks", "controllers", "events", "calls"):
                self.assertEqual(read.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0, table)

    def test_delete_refuses_a_live_controller_and_cascades_otherwise(self) -> None:
        self.register()
        self.join("claude-2")
        with self.assertRaises(campaigns.CampaignRefused):
            campaigns.delete(CAMPAIGN, stale_seconds=LEASE)
        controllers.end("claude-2", "stopped")
        self.assertEqual(campaigns.delete(CAMPAIGN, stale_seconds=LEASE)["tasks_removed"], 4)
        self.assertIsNone(campaigns.get(CAMPAIGN))
        self.assertEqual(tasks.listing(CAMPAIGN), [])


class ClaimTests(DatabaseFixture):
    def test_threads_never_claim_the_same_task(self) -> None:
        self.register(files=60)
        claimed: dict[str, list[int]] = {}

        def work(holder: str) -> None:
            mine = claimed.setdefault(holder, [])
            while (task := self.claim(holder)) is not None:
                mine.append(task.task_id)
                tasks.finish(task.task_id, holder, {"by": holder})

        threads = [threading.Thread(target=work, args=(tasks.holder_for("codex-7", index),)) for index in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(120)
        every = [task_id for ids in claimed.values() for task_id in ids]
        self.assertEqual(len(every), 60)
        self.assertEqual(len(set(every)), 60)
        self.assertEqual(tasks.counts(CAMPAIGN)["by_state"]["done"], 60)

    def test_separate_processes_never_claim_the_same_task(self) -> None:
        self.register(files=40)
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        children = [subprocess.Popen(
            [sys.executable, "-c", CHILD, str(self.path), CAMPAIGN, tasks.holder_for(f"claude-{index}", 0)],
            env=paths.child_environment(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            creationflags=flags) for index in range(4)]
        claimed: list[int] = []
        for child in children:
            out, err = child.communicate(timeout=180)
            self.assertEqual(child.returncode, 0, err)
            claimed.extend(json.loads(out))
        self.assertEqual(sorted(claimed), sorted(task.task_id for task in tasks.listing(CAMPAIGN, kinds=("author",))))
        self.assertEqual(len(set(claimed)), 40)

    def test_fresh_work_comes_before_rejected_work_then_manifest_order(self) -> None:
        self.register(files=3)
        holder = tasks.holder_for("codex-1", 0)
        first = self.claim(holder)
        assert first is not None
        self.assertEqual(first.subject, "skill/file-00.md")
        tasks.reject(first.task_id, holder, {"codes": ["X"]})
        order = []
        while (task := self.claim(holder)) is not None:
            order.append(task.subject)
            tasks.finish(task.task_id, holder, {})
        self.assertEqual(order, ["skill/file-01.md", "skill/file-02.md", "skill/file-00.md"])

    def test_author_tasks_stay_in_their_shard_and_other_kinds_span_the_campaign(self) -> None:
        self.register(files=2, shards=2)
        with connection.transaction() as write:
            tasks.insert(write, CAMPAIGN, "audit", [(0, "audit", 0, None)])
        holder = tasks.holder_for("codex-1", 0)
        shard_one = tasks.claim(CAMPAIGN, holder, lease_seconds=LEASE, shard=1, kinds=("author", "audit"))
        assert shard_one is not None
        self.assertEqual((shard_one.shard, shard_one.subject), (1, "skill/file-01.md"))
        audit = tasks.claim(CAMPAIGN, tasks.holder_for("codex-1", 1), lease_seconds=LEASE, shard=1, kinds=("audit",))
        assert audit is not None
        self.assertEqual(audit.kind, "audit")

    def test_a_lapsed_lease_returns_the_task_as_an_environment_failure(self) -> None:
        self.register(files=1)
        stale_holder, fresh_holder = tasks.holder_for("codex-1", 0), tasks.holder_for("codex-2", 0)
        task = self.claim(stale_holder)
        assert task is not None
        later = connection.now() + LEASE + 1
        with patch.object(tasks, "now", return_value=later):
            again = self.claim(fresh_holder)
        assert again is not None
        self.assertEqual((again.task_id, again.holder, again.environment_failures),
                         (task.task_id, fresh_holder, 1))
        with self.assertRaises(tasks.TaskRefused) as lost:
            tasks.finish(task.task_id, stale_holder, {})
        self.assertEqual(lost.exception.reason, "lost")
        self.assertEqual(records.recent_events(CAMPAIGN, kinds=["lease-expired"])[0]["controller_id"], "codex-1")

    def test_two_verdicts_set_a_task_aside_and_it_stays_aside_until_reprocessed(self) -> None:
        self.register(files=2)
        holder = tasks.holder_for("codex-1", 0)
        failing = self.claim(holder)
        assert failing is not None
        tasks.reject(failing.task_id, holder, {"codes": ["A"]})
        other = self.claim(holder)
        assert other is not None and other.task_id != failing.task_id
        held = self.claim(tasks.holder_for("codex-1", 1))
        assert held is not None and held.task_id == failing.task_id
        aside = tasks.reject(held.task_id, tasks.holder_for("codex-1", 1), {"codes": ["B"]})
        self.assertEqual((aside.state, aside.verdicts), ("set_aside", 2))
        self.assertIsNone(self.claim(holder), "nothing else is ready")
        tasks.finish(other.task_id, holder, {})
        self.assertIsNone(self.claim(holder), "a set-aside task is never offered again")
        self.assertEqual(self.task(failing.task_id).state, "set_aside")
        self.assertEqual(records.recent_events(CAMPAIGN, kinds=("task-offered-again",)), [])
        returned = tasks.reprocess(CAMPAIGN, failing.subject, reason="template fixed")
        self.assertEqual(returned["previous"]["state"], "set_aside")
        self.assertEqual(self.task(failing.task_id).state, "ready")

    def test_an_unbuildable_packet_sets_its_task_aside_at_once(self) -> None:
        self.register(files=1)
        holder = tasks.holder_for("codex-1", 0)
        task = self.claim(holder)
        assert task is not None
        aside = tasks.set_aside(task.task_id, holder, {"outcome": "claim-failed"})
        self.assertEqual((aside.state, aside.verdicts), ("set_aside", 2))

    def test_releases_count_environment_failures_unless_clean(self) -> None:
        self.register(files=1)
        holder = tasks.holder_for("codex-1", 0)
        for environment, failures in ((True, 1), (False, 1)):
            task = self.claim(holder)
            assert task is not None
            released = tasks.release(task.task_id, holder, environment=environment, reason="runner died")
            self.assertEqual((released.state, released.environment_failures), ("ready", failures))

    def test_finishing_writes_the_output_in_the_transaction_and_a_lost_holder_writes_nothing(self) -> None:
        self.register(files=1)
        holder = tasks.holder_for("codex-1", 0)
        task = self.claim(holder)
        assert task is not None
        output = self.base / "work" / CAMPAIGN / "working" / "file-00.md"
        with self.assertRaises(tasks.TaskRefused):
            tasks.finish(task.task_id, tasks.holder_for("codex-9", 0), {}, output=(output, b"wrong\n"))
        self.assertFalse(output.exists())
        blocked = self.base / "blocked"
        blocked.mkdir()
        with self.assertRaises(OSError):
            tasks.finish(task.task_id, holder, {}, output=(blocked, b"text\n"))
        self.assertEqual(self.task(task.task_id).state, "claimed")
        record = {"rendered_sha256": sha256(b"text\n").hexdigest(), "rendered_bytes": 5}
        done = tasks.finish(task.task_id, holder, record, patches=[{"id": "1"}], output=(output, b"text\n"))
        self.assertEqual((done.state, done.patches, output.read_bytes()), ("done", [{"id": "1"}], b"text\n"))

    def test_reprocess_returns_a_finished_task_and_keeps_its_previous_result(self) -> None:
        self.register(files=1)
        holder = tasks.holder_for("codex-1", 0)
        task = self.claim(holder)
        assert task is not None
        with self.assertRaises(tasks.TaskRefused) as claimed:
            tasks.reprocess(CAMPAIGN, task.subject)
        self.assertEqual(claimed.exception.reason, "state")
        tasks.finish(task.task_id, holder, {"rendered_sha256": "b" * 64})
        tasks.reprocess(CAMPAIGN, task.subject, reason="damaged")
        fresh = self.task(task.task_id)
        self.assertEqual((fresh.state, fresh.result, fresh.patches), ("ready", None, None))
        event = records.recent_events(CAMPAIGN, kinds=["task-reprocessed"])[0]
        self.assertEqual(event["detail"]["previous"]["result"], {"rendered_sha256": "b" * 64})

    def test_finishing_a_named_task_outside_a_worker(self) -> None:
        self.register(files=3)
        command = tasks.holder_for("integrate-1", 0)
        output = self.base / "work" / CAMPAIGN / "working" / "file-00.md"
        done = tasks.finish_subject(CAMPAIGN, "skill/file-00.md", command, {"ok": True}, patches=[],
                                    output=(output, b"done\n"))
        self.assertEqual((done.state, done.result, output.read_bytes()), ("done", {"ok": True}, b"done\n"))
        with self.assertRaises(tasks.TaskRefused) as finished:
            tasks.finish_subject(CAMPAIGN, "skill/file-00.md", command, {})
        self.assertEqual(finished.exception.reason, "state")
        worker = tasks.holder_for("codex-1", 0)
        held = self.claim(worker)
        assert held is not None and held.subject == "skill/file-01.md"
        other = self.base / "work" / CAMPAIGN / "working" / "file-01.md"
        with self.assertRaises(tasks.TaskRefused) as claimed:
            tasks.finish_subject(CAMPAIGN, held.subject, command, {}, output=(other, b"x\n"))
        self.assertEqual((claimed.exception.reason, other.exists()), ("state", False))
        with patch.object(tasks, "now", return_value=connection.now() + LEASE + 1):
            lapsed = tasks.finish_subject(CAMPAIGN, held.subject, command, {"late": True})
        self.assertEqual((lapsed.state, lapsed.environment_failures), ("done", 1))
        with self.assertRaises(tasks.TaskRefused) as unknown:
            tasks.finish_subject(CAMPAIGN, "skill/absent.md", command, {})
        self.assertEqual(unknown.exception.reason, "unknown")

    def test_skipping_leaves_claimed_tasks_to_their_holders(self) -> None:
        self.register(files=3)
        holder = tasks.holder_for("codex-1", 0)
        held = self.claim(holder)
        assert held is not None
        with connection.transaction() as write:
            self.assertEqual(tasks.skip(write, CAMPAIGN, reason="conformance started"), 2)
        self.assertEqual(self.task(held.task_id).state, "claimed")


class ControllerTests(DatabaseFixture):
    def test_the_budget_refusal_names_the_holders_and_stale_controllers_do_not_count(self) -> None:
        self.register()
        campaigns.register(OTHER, "other", "fixture", None, [(0, "a.md", None)])
        self.join("codex-1", 2, budget=3)
        with self.assertRaises(controllers.BudgetDenied) as denied:
            self.join("claude-2", 2, budget=3, campaign_id=OTHER)
        detail = denied.exception.detail
        self.assertEqual((detail["budget"], detail["requested"], detail["held"], detail["available"]), (3, 2, 2, 1))
        self.assertEqual(detail["holders"], [{"owner": "codex-1", "workers": 2, "campaign_id": CAMPAIGN}])
        self.assertTrue(detail["required_action"])
        with patch.object(controllers, "now", return_value=connection.now() + LEASE + 1):
            joined = self.join("claude-2", 2, budget=3, campaign_id=OTHER)
        self.assertEqual(joined["held"], 2)

    def test_joining_an_unregistered_campaign_refuses(self) -> None:
        with self.assertRaises(controllers.ControllerRefused) as refused:
            self.join("codex-1")
        self.assertEqual(refused.exception.reason, "unregistered")

    def test_a_recycled_controller_id_returns_the_earlier_process_tasks_first(self) -> None:
        self.register(files=2)
        self.join("codex-5")
        holder = tasks.holder_for("codex-5", 0)
        task = self.claim(holder)
        assert task is not None
        self.join("codex-5")
        returned = self.task(task.task_id)
        self.assertEqual((returned.state, returned.environment_failures), ("ready", 1))
        with self.assertRaises(tasks.TaskRefused):
            tasks.finish(task.task_id, holder, {})

    def test_an_end_naming_its_row_leaves_a_row_joined_since(self) -> None:
        self.register(files=1)
        earlier = self.join("codex-6")
        with patch.object(controllers, "now", return_value=connection.now() + 1):
            later = self.join("codex-6")
        self.assertNotEqual(earlier["started_at"], later["started_at"])
        self.assertIsNone(controllers.end("codex-6", "terminated", started_at=earlier["started_at"]))
        self.assertEqual(self.controller("codex-6")["state"], "running")
        ended = controllers.end("codex-6", "terminated", environment=True, started_at=later["started_at"])
        assert ended is not None
        self.assertEqual((ended["state"], ended["stop_reason"]), ("ended", "terminated"))

    def test_a_join_keeps_its_launch_binding_and_a_rejoin_replaces_it(self) -> None:
        self.register(files=1)
        binding = {"launch_id": "20261014T000000-" + "a" * 32, "index": 1, "token": "b" * 32,
                   "root_identity": {"state": "ok", "pid": 7}, "controller_identity": {"state": "ok", "pid": 8},
                   "relationship": "parent"}
        joined = controllers.join("codex-8", CAMPAIGN, harness="codex", pid=8, workers=1, launcher_binding=binding,
                                  max_total_workers=8, stale_seconds=LEASE)
        self.assertEqual(joined["launcher_binding"], binding)
        self.assertEqual(self.controller("codex-8")["launcher_binding"], binding)
        self.assertEqual(controllers.listing(CAMPAIGN)[0]["launcher_binding"], binding)
        self.assertIsNone(self.join("codex-9")["launcher_binding"])
        self.join("codex-8")
        self.assertIsNone(self.controller("codex-8")["launcher_binding"])

    def test_heartbeats_renew_leases_and_carry_stop_requests(self) -> None:
        self.register(files=2)
        self.join("codex-1")
        holder = tasks.holder_for("codex-1", 0)
        task = self.claim(holder)
        assert task is not None
        later = connection.now() + 100
        with patch.object(controllers, "now", return_value=later):
            beat = controllers.heartbeat("codex-1", lease_seconds=LEASE)
        self.assertEqual((beat["state"], beat["stop_requested"], beat["renewed"]), ("running", False, 1))
        expires = self.task(task.task_id).lease_expires
        assert expires is not None
        self.assertAlmostEqual(expires, later + LEASE, places=3)
        self.assertEqual(controllers.request_stop(campaign_id=CAMPAIGN, reason="shutdown"), ["codex-1"])
        self.assertTrue(controllers.heartbeat("codex-1", lease_seconds=LEASE)["stop_requested"])
        ended = controllers.end("codex-1", "stopped", environment=True)
        assert ended is not None
        self.assertEqual((ended["state"], ended["stop_reason"]), ("ended", "stopped"))
        self.assertEqual(self.task(task.task_id).state, "ready")
        self.assertEqual(controllers.heartbeat("codex-1", lease_seconds=LEASE),
                         {"state": "ended", "stop_requested": True, "renewed": 0})
        self.assertIsNone(controllers.end("codex-1", "again"))

    def test_a_stop_request_drains_working_threads(self) -> None:
        self.register(files=200)
        self.join("codex-3", 4)
        started = threading.Barrier(5)
        done: list[int] = []

        def work(index: int) -> None:
            holder = tasks.holder_for("codex-3", index)
            started.wait(30)
            while not controllers.heartbeat("codex-3", lease_seconds=LEASE)["stop_requested"]:
                task = self.claim(holder)
                if task is None:
                    return
                tasks.finish(task.task_id, holder, {})
                done.append(task.task_id)

        threads = [threading.Thread(target=work, args=(index,)) for index in range(4)]
        for thread in threads:
            thread.start()
        started.wait(30)
        controllers.request_stop(campaign_id=CAMPAIGN, reason="shutdown")
        for thread in threads:
            thread.join(120)
        self.assertFalse(any(thread.is_alive() for thread in threads))
        counts = tasks.counts(CAMPAIGN)["by_state"]
        self.assertEqual(counts["claimed"], 0)
        self.assertEqual(counts["done"], len(done))
        self.assertLess(len(done), 200)


class StatusTests(DatabaseFixture):
    def test_status_is_one_snapshot_of_counts_controllers_held_work_results_and_usage(self) -> None:
        self.register(files=3, shards=2)
        self.join("codex-1", 2, shard=1)
        holder = tasks.holder_for("codex-1", 0)
        task = self.claim(holder, shard=1)
        assert task is not None
        tasks.progress(task.task_id, holder, {"spans_processed": 1, "spans_total": 4})
        records.add_call(None, CAMPAIGN, "supervisor", outcome="continue", seconds=2.5,
                         usage={"input_tokens": 10, "output_tokens": 5}, cost=0.25)
        shown = status.campaign_status(CAMPAIGN, shard=1, stale_seconds=LEASE)
        assert shown is not None
        self.assertEqual(shown["authoring"], {"total": 1, "done": 0, "skipped": 0, "set_aside": 0, "claimed": 1,
                                              "ready": 0, "remaining": 1})
        self.assertEqual(shown["live_controllers"], 1)
        self.assertEqual(shown["controllers"][0]["held"][0]["progress"], {"spans_processed": 1, "spans_total": 4})
        self.assertEqual(shown["usage"]["runner"]["calls"], 0)
        supervisor = shown["usage"]["supervisor"]
        self.assertEqual((supervisor["input_tokens"], supervisor["cost"]), (10, 0.25))
        records.add_call(None, CAMPAIGN, "runner", outcome="completed", controller_id="codex-1", task_id=task.task_id,
                         model="m", seconds=4.0, usage={"input_tokens": 7, "cache_read_tokens": 3}, cost=0.1)
        tasks.finish(task.task_id, holder, {})
        shown = status.campaign_status(CAMPAIGN, shard=1, stale_seconds=LEASE)
        assert shown is not None
        runner = shown["usage"]["runner"]
        self.assertEqual((runner["calls"], runner["seconds"], runner["input_tokens"], runner["cache_read_tokens"],
                          runner["cost"]), (1, 4.0, 7, 3, 0.1))
        self.assertNotIn("in_flight", runner)
        self.assertEqual(shown["recent_results"][0]["kind"], "task-done")
        self.assertEqual(shown["authoring"]["done"], 1)

    def test_the_audit_checks_finished_rows_against_their_files(self) -> None:
        self.register(files=2)
        holder = tasks.holder_for("codex-1", 0)
        outputs = {}
        while (task := self.claim(holder)) is not None:
            output = self.base / "work" / CAMPAIGN / "working" / Path(task.subject).name
            raw = f"{task.subject}\n".encode()
            tasks.finish(task.task_id, holder, {"rendered_sha256": sha256(raw).hexdigest(), "rendered_bytes": len(raw)},
                         output=(output, raw))
            outputs[task.task_id] = output
        locate = lambda task: outputs[task.task_id]
        clean = status.audit(CAMPAIGN, locate)
        self.assertEqual((clean["checked"], clean["valid"], clean["invalid"]), (2, 2, []))
        first = sorted(outputs)[0]
        outputs[first].write_bytes(b"changed\n")
        audited = status.audit(CAMPAIGN, locate,
                               accept=lambda task: ["pins superseded twice"] if task.task_id == first else [])
        self.assertEqual(audited["valid"], 1)
        self.assertEqual(audited["invalid"][0]["problems"], [
            "working file bytes differ from the completion record",
            "working file size differs from the completion record", "pins superseded twice"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": [
        "kaizen_components.reprose_engine.database.campaigns",
        "kaizen_components.reprose_engine.database.connection",
        "kaizen_components.reprose_engine.database.controllers",
        "kaizen_components.reprose_engine.database.records",
        "kaizen_components.reprose_engine.database.status",
        "kaizen_components.reprose_engine.database.tasks",
    ],
}


if __name__ == "__main__":
    unittest.main()
