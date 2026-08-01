"""Static test mixins for mirror."""

from __future__ import annotations

from tests._mirror_target_support import (
    FakeStore,
    KaizenDenied,
    Path,
    _run_git,
    head_sha,
    make_scratch_repo,
    mirror,
    reducers,
    runner_for,
)
class NamingTestPart1:
    def test_node_branch_shape(self):
        self.assertEqual(mirror.node_branch("t123", "nAbc"), "kz/t123/nAbc")
        self.assertEqual(mirror.node_branch("t123", "nAbc", worktree=2), "kz/t123/nAbc/w2")

    def test_node_branch_refuses_invalid_task(self):
        for bad in ("", "  ", "a b", "../etc", "a/b", "a\\b", "-x"):
            with self.assertRaises(KaizenDenied) as ctx:
                mirror.node_branch(bad, "nAbc")
            self.assertEqual(ctx.exception.code, "DENIED_MIRROR_BRANCH_INVALID")
            self.assertEqual(ctx.exception.exit_code, 2)

    def test_branch_scope_key_shape(self):
        self.assertEqual(mirror.branch_scope_key("proj9", "kz/t/nA"), "proj9/kz/t/nA")

class TransportGuardTestPart1:
    def test_local_path_ok(self):
        repo = make_scratch_repo(self.tmpdir())
        mirror.assert_remote_transport_safe(repo)  # existing path
        mirror.assert_remote_transport_safe("relative/path/repo")  # bare relative
        mirror.assert_remote_transport_safe("file:///srv/hub.git")
        mirror.assert_remote_transport_safe("/srv/kaizen-hub.git")

    def test_ssh_forms_ok(self):
        mirror.assert_remote_transport_safe("git@gb10.example.ts.net:kaizen.git")
        mirror.assert_remote_transport_safe("alice@gb10.example.ts.net:team/kaizen.git")
        mirror.assert_remote_transport_safe("ssh://git@host/repo.git")

    def test_malformed_scp_forms_are_refused(self):
        for remote in ("bad user@host:repo.git", "@host:repo.git", "alice@:repo.git", "alice@host:"):
            with self.subTest(remote=remote), self.assertRaises(KaizenDenied) as raised:
                mirror.assert_remote_transport_safe(remote)
            self.assertEqual(raised.exception.code, "DENIED_MIRROR_TRANSPORT")

    def test_https_non_tailnet_refused(self):
        # probe False AND a non-tailnet host => refused.
        with self.assertRaises(KaizenDenied) as ctx:
            mirror.assert_remote_transport_safe(
                "https://github.com/x/y.git", tailnet_probe=lambda: False, suffix_env={"KAIZEN_TAILNET_SUFFIX": ".ts.net"}
            )
        self.assertEqual(ctx.exception.code, "DENIED_MIRROR_TRANSPORT")

    def test_https_tailnet_host_on_tailnet_ok(self):
        mirror.assert_remote_transport_safe(
            "https://gb10.tail1234.ts.net/kaizen.git",
            tailnet_probe=lambda: True,
            suffix_env={"KAIZEN_TAILNET_SUFFIX": ".ts.net"},
        )

    def test_https_tailnet_host_off_tailnet_refused(self):
        # probe False even with a tailnet-suffixed host => refused (plain HTTP only WHEN on the tailnet).
        with self.assertRaises(KaizenDenied) as ctx:
            mirror.assert_remote_transport_safe(
                "https://gb10.tail1234.ts.net/kaizen.git",
                tailnet_probe=lambda: False,
                suffix_env={"KAIZEN_TAILNET_SUFFIX": ".ts.net"},
            )
        self.assertEqual(ctx.exception.code, "DENIED_MIRROR_TRANSPORT")

    def test_other_scheme_refused(self):
        with self.assertRaises(KaizenDenied) as ctx:
            mirror.assert_remote_transport_safe("git://host/repo.git", tailnet_probe=lambda: True)
        self.assertEqual(ctx.exception.code, "DENIED_MIRROR_TRANSPORT")

class AheadBehindTestPart1:
    def _fork_repos(self):
        """A repo forked into A and B from a common base; returns (repo, base_sha, a_sha, b_sha) where
        the checked-out HEAD is B and A is a divergent branch."""
        repo = make_scratch_repo(self.tmpdir())
        base = head_sha(repo)
        _run_git("-C", repo, "checkout", "-q", "-b", "a")
        (Path(repo) / "a.txt").write_text("a\n", encoding="utf-8")
        _run_git("-C", repo, "add", "-A"); _run_git("-C", repo, "commit", "-qm", "a")
        a_sha = head_sha(repo)
        _run_git("-C", repo, "checkout", "-q", "-b", "b", base)
        (Path(repo) / "b.txt").write_text("b\n", encoding="utf-8")
        _run_git("-C", repo, "add", "-A"); _run_git("-C", repo, "commit", "-qm", "b")
        b_sha = head_sha(repo)
        return repo, base, a_sha, b_sha

    def test_equal(self):
        repo = make_scratch_repo(self.tmpdir())
        git = runner_for(repo)
        self.assertEqual(mirror.ahead_behind(git, head_sha(repo)), (0, 0))

    def test_ahead_only(self):
        repo = make_scratch_repo(self.tmpdir())
        base = head_sha(repo)
        (Path(repo) / "x.txt").write_text("x\n", encoding="utf-8")
        _run_git("-C", repo, "add", "-A"); _run_git("-C", repo, "commit", "-qm", "x")
        git = runner_for(repo)
        # HEAD is 1 ahead of the base watermark, 0 behind.
        self.assertEqual(mirror.ahead_behind(git, base), (1, 0))

    def test_behind_only(self):
        repo = make_scratch_repo(self.tmpdir())
        (Path(repo) / "x.txt").write_text("x\n", encoding="utf-8")
        _run_git("-C", repo, "add", "-A"); _run_git("-C", repo, "commit", "-qm", "x")
        wm = head_sha(repo)
        _run_git("-C", repo, "checkout", "-q", "-b", "old", "HEAD~1")
        git = runner_for(repo)
        # HEAD (old, at base) is 0 ahead, 1 behind the watermark.
        self.assertEqual(mirror.ahead_behind(git, wm), (0, 1))

    def test_forked(self):
        repo, base, a_sha, b_sha = self._fork_repos()  # HEAD == b
        git = runner_for(repo)
        # HEAD (b) is 1 ahead (its own commit) and 1 behind (a's commit) vs the a watermark.
        self.assertEqual(mirror.ahead_behind(git, a_sha), (1, 1))

    def test_classify_taxonomy(self):
        self.assertEqual(mirror.classify(False, 0, 0, False), [])
        self.assertEqual(mirror.classify(True, 0, 0, False), ["DIRTY_NON_HOLDER"])
        self.assertEqual(mirror.classify(True, 0, 0, True), [])  # holder dirty is fine
        self.assertEqual(mirror.classify(False, 0, 2, False), ["BEHIND_WATERMARK"])
        self.assertEqual(mirror.classify(False, 1, 1, False), ["DIVERGED_FORK"])

class AcquireScopeTestPart1:
    def test_no_silent_divergence_ff_moves_to_watermark(self):
        # EXIT CRITERION "node hands off with no silent divergence" (git leg):
        # a replica behind the pushed watermark FF-moves cleanly, ZERO divergence events, HEAD==watermark.
        repo = make_scratch_repo(self.tmpdir())
        (Path(repo) / "n.txt").write_text("newer\n", encoding="utf-8")
        _run_git("-C", repo, "add", "-A"); _run_git("-C", repo, "commit", "-qm", "newer")
        watermark = head_sha(repo)
        _run_git("-C", repo, "checkout", "-q", "-b", "replica", "HEAD~1")  # behind by 1
        store = FakeStore()
        res = mirror.acquire_scope(store, runner_for(repo), "proj/kz/t/nA", watermark_sha=watermark, enforce=True)
        self.assertEqual(res["action"], "ff-moved")
        self.assertEqual(head_sha(repo), watermark)  # HEAD advanced to the watermark
        self.assertEqual(store.events_of("divergence", "detected"), [])  # ZERO divergence

    def test_clean_resume_when_head_is_watermark(self):
        repo = make_scratch_repo(self.tmpdir())
        wm = head_sha(repo)
        store = FakeStore()
        res = mirror.acquire_scope(store, runner_for(repo), "proj/s", watermark_sha=wm, enforce=True)
        self.assertEqual(res["action"], "resume")
        self.assertEqual(store.events_of("divergence", "detected"), [])

    def test_fresh_scope_no_watermark(self):
        repo = make_scratch_repo(self.tmpdir())
        store = FakeStore()
        res = mirror.acquire_scope(store, runner_for(repo), "proj/fresh", watermark_sha=None, enforce=True)
        self.assertEqual(res["action"], "fresh")

    def _build_fork(self, repo):
        """Build a real fork off ``main``: HEAD ends on branch 'mine' (ahead 1), watermark = branch
        'theirs' tip (a divergent 1 commit). Returns (mine_sha, watermark)."""
        base = head_sha(repo)
        _run_git("-C", repo, "checkout", "-q", "-b", "mine")
        (Path(repo) / "mine.txt").write_text("mine\n", encoding="utf-8")
        _run_git("-C", repo, "add", "-A"); _run_git("-C", repo, "commit", "-qm", "mine")
        mine_sha = head_sha(repo)
        _run_git("-C", repo, "checkout", "-q", "-b", "theirs", base)
        (Path(repo) / "theirs.txt").write_text("theirs\n", encoding="utf-8")
        _run_git("-C", repo, "add", "-A"); _run_git("-C", repo, "commit", "-qm", "theirs")
        watermark = head_sha(repo)
        _run_git("-C", repo, "checkout", "-q", "mine")  # HEAD on the ahead side, forked vs watermark
        return mine_sha, watermark

    def test_fork_enforce_raises_and_records_decision_prompt(self):
        # EXIT CRITERION "fork => Decision prompt recorded": a real fork; enforce=True raises
        # DENIED_COORD_DIVERGED AND a conflict/detected exists with the EXACT fork menu.
        repo = make_scratch_repo(self.tmpdir())
        mine_sha, watermark = self._build_fork(repo)
        store = FakeStore()
        with self.assertRaises(KaizenDenied) as ctx:
            mirror.acquire_scope(store, runner_for(repo), "proj/fork", watermark_sha=watermark, enforce=True)
        self.assertEqual(ctx.exception.code, "DENIED_COORD_DIVERGED")
        forks = store.events_of("conflict", "detected")
        self.assertEqual(len(forks), 1)
        p = forks[0]["payload"]
        self.assertEqual(p["options"], ["rebase", "merge-on-holder", "parallel-apply-fan-in", "discard-one"])
        self.assertEqual(p["recommendation"], "merge-on-holder")
        self.assertEqual(p["confirmation"], "pending")
        # tree NOT moved (fork never auto-moves): HEAD still on the 'mine' tip.
        self.assertEqual(head_sha(repo), mine_sha)
        self.assertNoAbsPathInPayloads(store, repo)

    def test_fork_shadow_returns_nonblocking_with_same_recording(self):
        # enforce=False => non-blocking RECORDED with the SAME conflict/detected prompt (shadow parity).
        repo = make_scratch_repo(self.tmpdir())
        mine_sha, watermark = self._build_fork(repo)
        store = FakeStore()
        res = mirror.acquire_scope(store, runner_for(repo), "proj/fork", watermark_sha=watermark, enforce=False)
        self.assertEqual(res["status"], "RECORDED")
        self.assertEqual(res["action"], "fork")
        self.assertEqual(head_sha(repo), mine_sha)  # shadow: tree untouched too
        forks = store.events_of("conflict", "detected")
        self.assertEqual(len(forks), 1)
        self.assertEqual(forks[0]["payload"]["options"], ["rebase", "merge-on-holder", "parallel-apply-fan-in", "discard-one"])

    def test_dirty_non_holder_refused(self):
        # EXIT CRITERION "dirty-non-holder refused".
        repo = make_scratch_repo(self.tmpdir())
        wm = head_sha(repo)
        (Path(repo) / "dirty.txt").write_text("uncommitted\n", encoding="utf-8")  # dirty tree
        store = FakeStore()
        with self.assertRaises(KaizenDenied) as ctx:
            mirror.acquire_scope(store, runner_for(repo), "proj/s", watermark_sha=wm, enforce=True, was_prior_holder=False)
        self.assertEqual(ctx.exception.code, "DENIED_COORD_DIVERGED")
        divs = store.events_of("divergence", "detected")
        self.assertEqual(len(divs), 1)
        self.assertIn("DIRTY_NON_HOLDER", divs[0]["payload"]["reasons"])

    def test_dirty_prior_holder_clean_resume_unaffected(self):
        # was_prior_holder=True + HEAD==watermark => clean resume even with a dirty tree.
        repo = make_scratch_repo(self.tmpdir())
        wm = head_sha(repo)
        (Path(repo) / "dirty.txt").write_text("wip\n", encoding="utf-8")
        store = FakeStore()
        res = mirror.acquire_scope(store, runner_for(repo), "proj/s", watermark_sha=wm, enforce=True, was_prior_holder=True)
        self.assertEqual(res["action"], "resume")
        self.assertEqual(store.events_of("divergence", "detected"), [])

    def test_ff_only_forked_never_moves_tree(self):
        # FF-only: forked HEAD is NEVER moved after the refusal (tree unchanged).
        repo = make_scratch_repo(self.tmpdir())
        mine_sha, watermark = self._build_fork(repo)
        store = FakeStore()
        with self.assertRaises(KaizenDenied):
            mirror.acquire_scope(store, runner_for(repo), "proj/fork", watermark_sha=watermark, enforce=True)
        self.assertEqual(head_sha(repo), mine_sha)  # unchanged

    def test_stale_replica_epoch_refused(self):
        # stale-replica-epoch: the reduced ledger epoch is BELOW the node's un-synced watermark => the
        # replica has not pulled. Monkeypatch-free: FakeStore.watermark returns a HIGH value while the
        # ledger carries a low epoch. (We seed a low-epoch event so the reduced max_epoch < watermark.)
        repo = make_scratch_repo(self.tmpdir())
        wm = head_sha(repo)
        store = FakeStore(watermark=50)
        store.append_coord_event("coordinator", "granted", summary="low", epoch=2)  # ledger epoch 2 < 50
        with self.assertRaises(KaizenDenied) as ctx:
            mirror.acquire_scope(store, runner_for(repo), "proj/s", watermark_sha=wm, enforce=True)
        self.assertEqual(ctx.exception.code, "DENIED_COORD_DIVERGED")
        divs = store.events_of("divergence", "detected")
        self.assertIn("STALE_REPLICA_EPOCH", divs[-1]["payload"]["reasons"])

class MergeConflictTestPart1:
    def _conflicting_repo(self):
        """A repo where 'other' conflicts with HEAD on the same file."""
        repo = make_scratch_repo(self.tmpdir())
        (Path(repo) / "c.txt").write_text("original\n", encoding="utf-8")
        _run_git("-C", repo, "add", "-A"); _run_git("-C", repo, "commit", "-qm", "orig")
        _run_git("-C", repo, "checkout", "-q", "-b", "other")
        (Path(repo) / "c.txt").write_text("OTHER-SIDE\n", encoding="utf-8")
        _run_git("-C", repo, "add", "-A"); _run_git("-C", repo, "commit", "-qm", "other")
        _run_git("-C", repo, "checkout", "-q", "main")
        (Path(repo) / "c.txt").write_text("HOLDER-SIDE\n", encoding="utf-8")
        _run_git("-C", repo, "add", "-A"); _run_git("-C", repo, "commit", "-qm", "holder")
        return repo

    def test_merge_conflict_blocks_restores_and_opens_span_then_resolve_closes(self):
        # EXIT CRITERION "merge conflict": DENIED_MIRROR_MERGE_CONFLICT, tree restored clean,
        # conflict/detected open span; reduce_conflicts shows it open; resolve_conflict closes it.
        repo = self._conflicting_repo()
        store = FakeStore()
        store.grant_self("proj/main")  # this node is the active holder
        with self.assertRaises(KaizenDenied) as ctx:
            mirror.attempt_holder_merge(store, runner_for(repo), "proj/main", "other")
        self.assertEqual(ctx.exception.code, "DENIED_MIRROR_MERGE_CONFLICT")
        # tree restored clean (merge --abort ran).
        self.assertEqual(_run_git("-C", repo, "status", "--porcelain").stdout.strip(), "")
        conflict_id = ctx.exception.fields["conflict_event_id"]
        reduced = reducers.reduce_conflicts(store.coord_events())
        self.assertEqual(len(reduced["open"]), 1)
        self.assertEqual(reduced["open"][0]["id"], conflict_id)
        # resolve closes it.
        mirror.resolve_conflict(store, conflict_id, "proj/main", "merged by hand", "merge-on-holder")
        reduced2 = reducers.reduce_conflicts(store.coord_events())
        self.assertEqual(reduced2["open"], [])
        self.assertEqual(reduced2["resolved_count"], 1)
        self.assertNoAbsPathInPayloads(store, repo)

    def test_non_holder_merge_refused(self):
        repo = self._conflicting_repo()
        store = FakeStore()  # holds nothing
        with self.assertRaises(KaizenDenied) as ctx:
            mirror.attempt_holder_merge(store, runner_for(repo), "proj/main", "other")
        self.assertEqual(ctx.exception.code, "DENIED_MIRROR_NOT_HOLDER")

    def test_non_conflict_merge_failure_opens_no_span(self):
        # Audit regression: a merge that fails WITHOUT unmerged paths (unknown branch) must refuse but
        # NOT open a conflict/detected blocking span -- a false span would pollute the digest.
        repo = make_scratch_repo(self.tmpdir())
        store = FakeStore()
        store.grant_self("proj/main")
        with self.assertRaises(KaizenDenied) as ctx:
            mirror.attempt_holder_merge(store, runner_for(repo), "proj/main", "no-such-branch")
        self.assertEqual(ctx.exception.code, "DENIED_MIRROR_MERGE_CONFLICT")
        self.assertFalse(ctx.exception.fields["conflicted"])
        self.assertNotIn("conflict_event_id", ctx.exception.fields)
        self.assertEqual(store.events_of("conflict", "detected"), [])

    def test_clean_merge_on_holder_returns_sha(self):
        # A non-conflicting merge on the holder returns the merge sha.
        repo = make_scratch_repo(self.tmpdir())
        _run_git("-C", repo, "checkout", "-q", "-b", "other")
        (Path(repo) / "new.txt").write_text("new\n", encoding="utf-8")
        _run_git("-C", repo, "add", "-A"); _run_git("-C", repo, "commit", "-qm", "other")
        _run_git("-C", repo, "checkout", "-q", "main")
        store = FakeStore()
        store.grant_self("proj/main")
        res = mirror.attempt_holder_merge(store, runner_for(repo), "proj/main", "other")
        self.assertEqual(res["status"], "OK")
        self.assertTrue(res["merge_sha"])

class FanInTestPart1:
    def _multi_branch_repo(self):
        repo = make_scratch_repo(self.tmpdir())
        for name, fname in (("na", "na.txt"), ("nb", "nb.txt")):
            _run_git("-C", repo, "checkout", "-q", "-b", f"kz/t/{name}", "main")
            (Path(repo) / fname).write_text(f"{name}\n", encoding="utf-8")
            _run_git("-C", repo, "add", "-A"); _run_git("-C", repo, "commit", "-qm", name)
            _run_git("-C", repo, "checkout", "-q", "main")
        return repo, "main"

    def test_fan_in_compare_read_only(self):
        repo, base = self._multi_branch_repo()
        before = head_sha(repo)
        res = mirror.fan_in_compare(runner_for(repo), base, ["kz/t/na", "kz/t/nb"])
        # read-only: HEAD unchanged, tree clean.
        self.assertEqual(head_sha(repo), before)
        self.assertEqual(_run_git("-C", repo, "status", "--porcelain").stdout.strip(), "")
        self.assertEqual(res["branches"]["kz/t/na"]["ahead"], 1)
        self.assertEqual(res["branches"]["kz/t/na"]["behind"], 0)
        self.assertIn("na.txt", res["branches"]["kz/t/na"]["diffstat"])

    def test_fan_in_integrate_on_holder_merges(self):
        repo, base = self._multi_branch_repo()
        store = FakeStore()
        scope = mirror.branch_scope_key("projX", base)
        store.grant_self(scope)  # hold the integration lease for the base branch
        res = mirror.fan_in_integrate(store, runner_for(repo), "projX", base, "kz/t/na")
        self.assertEqual(res["status"], "OK")
        self.assertTrue(res["merge_sha"])
        self.assertEqual(res["chosen_branch"], "kz/t/na")

    def test_fan_in_integrate_non_holder_refused(self):
        repo, base = self._multi_branch_repo()
        store = FakeStore()  # holds nothing
        with self.assertRaises(KaizenDenied) as ctx:
            mirror.fan_in_integrate(store, runner_for(repo), "projX", base, "kz/t/na")
        self.assertEqual(ctx.exception.code, "DENIED_MIRROR_NOT_HOLDER")
