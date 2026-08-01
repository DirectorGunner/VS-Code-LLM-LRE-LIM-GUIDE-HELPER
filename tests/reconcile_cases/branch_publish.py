"""Static test mixins for reconcile."""

from __future__ import annotations

from tests._reconcile_target_support import (
    FakeStore,
    KaizenDenied,
    Path,
    _git_checked,
    _grant_to,
    _init_scratch_repo,
    _iso_hold,
    _iso_sentinel,
    coordination,
    reconcile,
    shutil,
    tempfile,
)
class IsoBranchTestPart1:
    def test_iso_branch_suffix(self) -> None:
        self.assertEqual(reconcile.iso_branch("taskA", "nNODE00000001"), "kz/taskA/nNODE00000001/iso")
        self.assertEqual(reconcile.iso_branch("taskA", "nNODE00000001", worktree=2), "kz/taskA/nNODE00000001/w2/iso")

    def test_iso_branch_rejects_bad_task(self) -> None:
        with self.assertRaises(KaizenDenied) as ctx:
            reconcile.iso_branch("bad/task", "nNODE")
        self.assertEqual(ctx.exception.code, "DENIED_MIRROR_BRANCH_INVALID")

class MyIsoScopesTestPart1:
    def test_finds_only_this_nodes_iso_scopes(self) -> None:
        store = FakeStore("nSurvivor0001")
        _iso_hold(store, "p/alpha")
        _iso_hold(store, "p/beta")
        # A DIFFERENT node's iso hold (its own sentinel) must NOT be picked up.
        other_sentinel = _iso_sentinel("nOther00000002")
        store.inject("lease", "granted", node_id="nOther00000002", scope_key="p/gamma", epoch=5,
                     payload={"grant_seq": 1, "holder": "nOther00000002", "iso": True, "iso_sentinel": other_sentinel})
        # A plain (non-iso) lease is not an iso scope.
        store.inject("lease", "granted", node_id="nSurvivor0001", scope_key="p/delta", epoch=1,
                     payload={"grant_seq": 1, "holder": "nSurvivor0001"})
        self.assertEqual(reconcile._my_iso_scopes(store), ["p/alpha", "p/beta"])

class OfflineStatusTestPart1:
    def test_unsynced_store_is_pure_local_not_isolated(self) -> None:
        store = FakeStore("nA000000000001", synced=False)
        status = reconcile.offline_status(store)
        self.assertFalse(status["synced"])
        self.assertFalse(status["isolated"])
        self.assertTrue(status["can_work_local"])
        self.assertFalse(status["authoritative_blocked"])

    def test_synced_clean_pull_not_isolated(self) -> None:
        store = FakeStore("nA000000000001", synced=True)  # pull_and_reduce succeeds (no-op)
        status = reconcile.offline_status(store)
        self.assertTrue(status["synced"])
        self.assertFalse(status["isolated"])

    def test_synced_pull_failure_is_isolated_and_authoritative_blocked(self) -> None:
        store = FakeStore("nA000000000001", synced=True)

        def boom(limit=None):  # noqa: ANN001, ARG001
            raise RuntimeError("hub unreachable")

        store.pull_and_reduce = boom  # type: ignore[assignment]
        status = reconcile.offline_status(store)
        self.assertTrue(status["isolated"])
        self.assertTrue(status["authoritative_blocked"])
        self.assertTrue(status["can_work_local"])  # local work never stops

    def test_iso_scopes_surfaced(self) -> None:
        store = FakeStore("nSurvivor0001", synced=False)
        _iso_hold(store, "p/alpha")
        self.assertEqual(reconcile.offline_status(store)["iso_scopes"], ["p/alpha"])

class ReconcilePullFailureTestPart1:
    def test_pull_exception_blocks_and_records_nothing(self) -> None:
        store = FakeStore("nSurvivor0001", synced=True)
        _iso_hold(store, "p/alpha")
        before = len(store.coord_events())

        def boom(limit=None):  # noqa: ANN001, ARG001
            raise RuntimeError("partition")

        store.pull_and_reduce = boom  # type: ignore[assignment]
        result = reconcile.reconcile(store)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertFalse(result["pulled"])
        self.assertEqual(result["reason"], "RuntimeError")
        # Nothing appended -- reconcile without a fresh ledger is not reconcile.
        self.assertEqual(len(store.coord_events()), before)

    def test_structured_pull_denial_surfaces_its_code(self) -> None:
        store = FakeStore("nSurvivor0001", synced=True)

        def denied(limit=None):  # noqa: ANN001, ARG001
            raise KaizenDenied("DENIED_EPOCH_REGRESSION", {"required_action": "rebootstrap"}, exit_code=2)

        store.pull_and_reduce = denied  # type: ignore[assignment]
        result = reconcile.reconcile(store)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["reason"], "DENIED_EPOCH_REGRESSION")

class ReconcileAutoAdoptTestPart1:
    def test_no_overlap_adopts_scope_records_request_and_resolution(self) -> None:
        # EXIT (plan §5.3 M15): "offline work reconciles".
        store = FakeStore("nSurvivor0001", synced=False)  # pure-local lab reconciles its own ledger
        _iso_hold(store, "p/alpha")
        result = reconcile.reconcile(store)
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["pulled"], "local")  # unsynced structured no-op
        self.assertEqual(result["adopted"], ["p/alpha"])
        self.assertEqual(result["conflicts"], [])
        # A lease/requested (the adoption request) was appended.
        requests = [e for e in store.coord_events() if e["event_kind"] == "lease" and e["marker"] == "requested" and e["scope_key"] == "p/alpha"]
        self.assertEqual(len(requests), 1)
        # A resolution/recorded {iso_adopted} durable record was appended.
        adopts = [e for e in store.coord_events() if e["event_kind"] == "resolution" and e["marker"] == "recorded" and (e.get("payload") or {}).get("iso_adopted")]
        self.assertEqual(len(adopts), 1)
        self.assertEqual(adopts[0]["payload"]["scope_key"], "p/alpha")
        self.assertEqual(adopts[0]["payload"]["iso_sentinel"], _iso_sentinel("nSurvivor0001"))

    def test_synced_clean_pull_marks_pulled_true(self) -> None:
        store = FakeStore("nSurvivor0001", synced=True)
        _iso_hold(store, "p/alpha")
        result = reconcile.reconcile(store)
        self.assertEqual(result["status"], "OK")
        self.assertTrue(result["pulled"] is True)
        self.assertEqual(result["adopted"], ["p/alpha"])

    def test_no_iso_scopes_adopts_nothing(self) -> None:
        store = FakeStore("nSurvivor0001", synced=False)
        result = reconcile.reconcile(store)
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["adopted"], [])
        self.assertEqual(result["conflicts"], [])

class ReconcileOverlapTestPart1:
    def test_other_node_holds_scope_surfaces_conflict_then_refuses(self) -> None:
        # EXIT (plan §5.3 M15): "overlap => surfaced never merged".
        store = FakeStore("nSurvivor0001", synced=False)
        _iso_hold(store, "p/alpha", epoch=5)
        # A DIFFERENT node authoritatively holds p/alpha in the fresh ledger at a WINNING higher epoch.
        _grant_to(store, "p/alpha", "nOther00000002", grantor="nOther00000002", epoch=9, seq=1)
        before = len(store.coord_events())
        with self.assertRaises(KaizenDenied) as ctx:
            reconcile.reconcile(store)
        self.assertEqual(ctx.exception.code, "DENIED_ISO_CONFLICT")
        self.assertEqual(ctx.exception.exit_code, 2)
        self.assertIn("p/alpha", ctx.exception.fields["scopes"])
        self.assertEqual(len(ctx.exception.fields["conflict_event_ids"]), 1)
        # A conflict/detected (the surface-and-confirm fork menu) was recorded PER overlap.
        conflicts = [e for e in store.coord_events() if e["event_kind"] == "conflict" and e["marker"] == "detected"]
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["payload"]["iso"], True)
        self.assertEqual(conflicts[0]["payload"]["other_node"], "nOther00000002")
        self.assertIn("options", conflicts[0]["payload"])  # the fork menu
        # NEVER adopts on conflict: no lease/requested, no resolution/recorded were appended.
        self.assertFalse([e for e in store.coord_events() if e["event_kind"] == "lease" and e["marker"] == "requested"])
        self.assertFalse([e for e in store.coord_events() if e["event_kind"] == "resolution"])
        # Exactly the conflict event was added (nothing else).
        self.assertEqual(len(store.coord_events()), before + 1)

    def test_repeated_unresolved_overlap_reuses_one_conflict_record(self) -> None:
        store = FakeStore("nSurvivor0001", synced=False)
        _iso_hold(store, "p/alpha", epoch=5)
        _grant_to(store, "p/alpha", "nOther00000002", grantor="nOther00000002", epoch=9)
        conflict_ids: list[str] = []
        for _ in range(2):
            with self.assertRaises(KaizenDenied) as raised:
                reconcile.reconcile(store)
            self.assertEqual(raised.exception.code, "DENIED_ISO_CONFLICT")
            self.assertEqual(len(raised.exception.fields["conflict_event_ids"]), 1)
            conflict_ids.extend(raised.exception.fields["conflict_event_ids"])
        conflicts = [event for event in store.coord_events() if event["event_kind"] == "conflict" and event["marker"] == "detected"]
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflict_ids, [conflicts[0]["id"], conflicts[0]["id"]])

    def test_multiple_overlaps_each_recorded_then_one_refusal(self) -> None:
        store = FakeStore("nSurvivor0001", synced=False)
        _iso_hold(store, "p/alpha", epoch=5)
        _iso_hold(store, "p/beta", epoch=5)
        _grant_to(store, "p/alpha", "nOther00000002", grantor="nOther00000002", epoch=9)
        _grant_to(store, "p/beta", "nThird000000003", grantor="nThird000000003", epoch=9)
        with self.assertRaises(KaizenDenied) as ctx:
            reconcile.reconcile(store)
        self.assertEqual(ctx.exception.code, "DENIED_ISO_CONFLICT")
        self.assertEqual(sorted(ctx.exception.fields["scopes"]), ["p/alpha", "p/beta"])
        self.assertEqual(len(ctx.exception.fields["conflict_event_ids"]), 2)
        conflicts = [e for e in store.coord_events() if e["event_kind"] == "conflict" and e["marker"] == "detected"]
        self.assertEqual(len(conflicts), 2)

    def test_concurrent_dispatch_after_iso_claim_is_overlap(self) -> None:
        store = FakeStore("nSurvivor0001", synced=False)
        _iso_hold(store, "p/alpha", epoch=5)  # iso events at created_at ~ :NN
        # Another node's dispatch on the scope created LATER (a far-future timestamp) => overlap.
        store.inject("dispatch", "requested", node_id="nOther00000002", scope_key="p/alpha",
                     payload={"dispatch_id": "d1", "target_node": "nX"}, created_at="2099-01-01T00:00:00+00:00")
        with self.assertRaises(KaizenDenied) as ctx:
            reconcile.reconcile(store)
        self.assertEqual(ctx.exception.code, "DENIED_ISO_CONFLICT")

class OverlapRankBlindRegressionTestPart1:

    def test_iso_out_ranking_other_grant_still_surfaces_conflict(self) -> None:
        # THE hole: iso hold at epoch 9 WINS the reduction over the other node's later grant at epoch 3.
        # Pre-fix: leg (a) sees self as winner, no handoff/dispatch => silent auto-adopt.
        store = FakeStore("nSurvivor0001", synced=False)
        _iso_hold(store, "p/alpha", epoch=9)
        _grant_to(store, "p/alpha", "nOther00000002", grantor="nOther00000002", epoch=3)  # later clock
        with self.assertRaises(KaizenDenied) as ctx:
            reconcile.reconcile(store)
        self.assertEqual(ctx.exception.code, "DENIED_ISO_CONFLICT")
        conflicts = [e for e in store.coord_events() if e["event_kind"] == "conflict" and e["marker"] == "detected"]
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["payload"]["other_node"], "nOther00000002")
        self.assertEqual(conflicts[0]["payload"]["overlap_kind"], "lease_granted_concurrent")
        # NEVER adopted.
        self.assertFalse([e for e in store.coord_events() if e["event_kind"] == "resolution"])

    def test_same_epoch_grant_flagged_despite_earlier_clock(self) -> None:
        # Fence leg (a3): a split-brain grant at the SAME epoch as the iso hold whose clock is EARLIER
        # (skewed) than the iso claim. Clock leg (a2) misses it; the epoch fence catches it.
        store = FakeStore("nSurvivor0001", synced=False)
        _iso_hold(store, "p/alpha", epoch=9)  # seq clock 2026-07-09T00:00:NN
        store.inject(
            "lease", "granted", node_id="nOther00000002", scope_key="p/alpha", epoch=9,
            payload={"grant_seq": 1, "holder": "nOther00000002", "expires_at": "2099-01-01T00:00:00+00:00"},
            created_at="2026-07-08T00:00:00+00:00",  # BEFORE the iso claim by clock
        )
        with self.assertRaises(KaizenDenied) as ctx:
            reconcile.reconcile(store)
        self.assertEqual(ctx.exception.code, "DENIED_ISO_CONFLICT")

    def test_concurrent_grant_later_released_still_surfaces(self) -> None:
        # A grant taken while we were isolated and RELEASED before we reconciled was still concurrent
        # work -- surfaced, never silently absorbed.
        store = FakeStore("nSurvivor0001", synced=False)
        _iso_hold(store, "p/alpha", epoch=5)
        store.inject("lease", "granted", node_id="nOther00000002", scope_key="p/alpha", epoch=1,
                     payload={"grant_seq": 1, "holder": "nOther00000002"}, created_at="2099-01-01T00:00:00+00:00")
        store.inject("lease", "released", node_id="nOther00000002", scope_key="p/alpha", epoch=1,
                     payload={"grant_seq": 1}, created_at="2099-01-01T00:00:01+00:00")
        with self.assertRaises(KaizenDenied) as ctx:
            reconcile.reconcile(store)
        self.assertEqual(ctx.exception.code, "DENIED_ISO_CONFLICT")

    def test_pre_claim_lower_epoch_hold_is_advisory_coexistence(self) -> None:
        # Deliberate boundary: an other-node hold BOTH pre-claim by clock AND below the iso epoch was
        # VISIBLE before the iso claim -- M10a advisory coexistence (branch-per-node), not a partition
        # race. Reconcile adopts.
        store = FakeStore("nSurvivor0001", synced=False)
        store.inject(  # other node's old, still-held advisory grant -- injected FIRST (earlier clock)
            "lease", "granted", node_id="nOther00000002", scope_key="p/alpha", epoch=1,
            payload={"grant_seq": 1, "holder": "nOther00000002", "expires_at": "2099-01-01T00:00:00+00:00"},
        )
        _iso_hold(store, "p/alpha", epoch=5)
        result = reconcile.reconcile(store)
        self.assertEqual(result["adopted"], ["p/alpha"])
        self.assertEqual(result["conflicts"], [])

class ReconcileOverlapTreeUntouchedTestPart1:
    def test_overlap_with_git_runner_never_touches_tree(self) -> None:
        # With a git_runner + hub attached, an overlap still records-then-refuses and NEVER merges: the
        # scratch tree/HEAD is unchanged.
        repo = _init_scratch_repo(self, "kz-recon-repo-")
        head_before = _git_checked("-C", repo, "rev-parse", "HEAD").stdout.strip()
        # A real bare hub cloned from repo so the reconcile git-fetch leg SUCCEEDS (the fetch runs before
        # overlap detection); the point of this test is that overlap still record-then-refuses without
        # touching the tree.
        hub = tempfile.mkdtemp(prefix="kz-recon-ovl-hub-")
        self.addCleanup(shutil.rmtree, hub, ignore_errors=True)
        shutil.rmtree(hub)
        _git_checked("clone", "--bare", "-q", repo, hub)

        store = FakeStore("nSurvivor0001", synced=False)
        _iso_hold(store, "p/alpha", epoch=5)
        _grant_to(store, "p/alpha", "nOther00000002", grantor="nOther00000002", epoch=9)
        runner = coordination._default_git_runner(repo)
        with self.assertRaises(KaizenDenied) as ctx:
            reconcile.reconcile(store, runner, hub_remote=hub)
        self.assertEqual(ctx.exception.code, "DENIED_ISO_CONFLICT")
        head_after = _git_checked("-C", repo, "rev-parse", "HEAD").stdout.strip()
        self.assertEqual(head_before, head_after)  # tree/HEAD untouched
        status = _git_checked("-C", repo, "status", "--porcelain").stdout
        self.assertEqual(status.strip(), "")  # clean

class ReconcilePublishTestPart1:

    def _repo_and_hub(self, branch: str) -> tuple[str, str]:
        repo = _init_scratch_repo(self, "kz-recon-pub-", branch=branch)
        # A LIVE bare hub cloned from repo -> git fetch <hub> succeeds. Delete the iso branch off the hub
        # so the allow_publish push is a real new-ref push (confirmable), not a no-op.
        hub = tempfile.mkdtemp(prefix="kz-recon-hub-")
        self.addCleanup(shutil.rmtree, hub, ignore_errors=True)
        shutil.rmtree(hub)
        _git_checked("clone", "--bare", "-q", repo, hub)
        _git_checked("-C", hub, "branch", "-D", branch)
        return repo, hub

    def test_default_would_publish_no_push(self) -> None:
        branch = reconcile.iso_branch("alpha", "nSurvivor0001")
        repo, hub = self._repo_and_hub(branch)
        store = FakeStore("nSurvivor0001", synced=False)
        # iso hold on a scope whose branch name matches the branch we adopt (adopted scope == branch).
        _iso_hold(store, branch, epoch=5)
        runner = coordination._default_git_runner(repo)
        result = reconcile.reconcile(store, runner, hub_remote=hub, allow_publish=False)
        self.assertEqual(result["status"], "OK")
        self.assertNotIn("published", result)
        self.assertEqual(result["would_publish"], [{"branch": branch, "reason": "publish not enabled (owner-gated)"}])
        # The iso branch is NOT on the hub (nothing pushed).
        ls = _git_checked("ls-remote", hub, branch).stdout.strip()
        self.assertEqual(ls, "")

    def test_allow_publish_pushes_and_confirms(self) -> None:
        branch = reconcile.iso_branch("alpha", "nSurvivor0001")
        repo, hub = self._repo_and_hub(branch)
        store = FakeStore("nSurvivor0001", synced=False)
        _iso_hold(store, branch, epoch=5)
        runner = coordination._default_git_runner(repo)
        result = reconcile.reconcile(store, runner, hub_remote=hub, allow_publish=True)
        self.assertEqual(result.get("published"), [branch])
        self.assertNotIn("would_publish", result)
        # The branch now exists on the hub (confirmed by ls-remote -- "published" means confirmed).
        ls = _git_checked("ls-remote", hub, branch).stdout.strip()
        self.assertIn(branch, ls)

class ReconcileIdempotencyRegressionTestPart1:
    def test_second_reconcile_does_not_readopt(self) -> None:
        # Audit regression: iso events persist forever in the append-only ledger, so WITHOUT the
        # adopted-scopes guard a second reconcile would re-adopt (duplicate lease/requested +
        # resolution/recorded). The guard makes reconcile idempotent per scope.
        store = FakeStore("nSurvivor0001", synced=False)
        _iso_hold(store, "p/alpha")
        first = reconcile.reconcile(store)
        self.assertEqual(first["adopted"], ["p/alpha"])
        before = len(store.coord_events())
        second = reconcile.reconcile(store)
        self.assertEqual(second["status"], "OK")
        self.assertEqual(second["adopted"], [])  # already adopted -> not re-adopted
        self.assertEqual(len(store.coord_events()), before)  # zero new events

class PublishScopeKeyDerivationRegressionTestPart1:
    def test_project_prefixed_scope_publishes_the_stripped_branch(self) -> None:
        # Audit regression: a PRODUCTION scope is <project_id>/<branch> (mirror.branch_scope_key), so the
        # branch name is the project-stripped tail -- publish must derive it, not rev-parse the raw scope.
        branch = reconcile.iso_branch("alpha", "nSurvivor0001")
        repo, hub = self._repo_and_hub(branch)
        store = FakeStore("nSurvivor0001", synced=False)
        scope = f"projdeadbeef1234/{branch}"  # branch_scope_key shape
        _iso_hold(store, scope, epoch=5)
        runner = coordination._default_git_runner(repo)
        result = reconcile.reconcile(store, runner, hub_remote=hub, allow_publish=True)
        self.assertEqual(result.get("published"), [branch])  # the STRIPPED tail was pushed + confirmed
        ls = _git_checked("ls-remote", hub, branch).stdout.strip()
        self.assertIn(branch, ls)

class PublishIsoBranchesUnitTestPart1:

    def _repo_with_branch(self, branch: str) -> str:
        return _init_scratch_repo(self, "kz-recon-pub-u-", branch=branch)

    def test_push_to_dead_hub_is_push_failed(self) -> None:
        branch = reconcile.iso_branch("alpha", "nX00000000001")
        repo = self._repo_with_branch(branch)
        dead_hub = str(Path(tempfile.mkdtemp(prefix="kz-recon-dead-")) / "no-such-bare")  # nonexistent
        self.addCleanup(shutil.rmtree, str(Path(dead_hub).parent), ignore_errors=True)
        runner = coordination._default_git_runner(repo)
        published, would = reconcile._publish_iso_branches(runner, dead_hub, [branch], allow_publish=True)
        self.assertEqual(published, [])
        self.assertEqual(would, [{"branch": branch, "push_failed": True}])

    def test_nonexistent_branch_is_skipped(self) -> None:
        repo = self._repo_with_branch("kz/other/nX/iso")  # a DIFFERENT branch exists
        runner = coordination._default_git_runner(repo)
        published, would = reconcile._publish_iso_branches(runner, "irrelevant-hub", ["p/alpha"], allow_publish=False)
        # "p/alpha" has no matching local branch -> skipped entirely (nothing to publish).
        self.assertEqual(published, [])
        self.assertEqual(would, [])
