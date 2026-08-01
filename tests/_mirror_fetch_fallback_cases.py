"""Static test mixins for mirror."""

from __future__ import annotations

from tests._mirror_target_support import (
    FakeStore,
    KaizenDenied,
    Path,
    REPO_ROOT,
    _PREAMBLE,
    clone_from,
    json,
    kaizen,
    make_scratch_repo,
    mirror,
    os,
    reducers,
    runner_for,
    shutil,
    subprocess,
    sys,
    tempfile,
)
class FetchFallbackTestPart1:
    def test_dead_hub_live_peer_returns_peer_index(self):
        peer = make_scratch_repo(self.tmpdir())
        clone = clone_from(peer, self.tmpdir())
        dead_hub = os.path.join(self.tmpdir(), "no-such-hub")  # nonexistent path
        res = mirror.fetch_with_fallback(runner_for(clone), dead_hub, [peer])
        self.assertEqual(res["source"], "peer")
        self.assertEqual(res["remote"], "peer[0]")  # INDEX only, never the abs path
        self.assertNotIn(json.dumps(peer)[1:-1], json.dumps(res))  # no absolute path in the return

    def test_live_hub_returns_hub(self):
        hub = clone_from(make_scratch_repo(self.tmpdir()), self.tmpdir())  # a normal (non-bare) hub w/ refs
        clone = clone_from(hub, self.tmpdir())
        res = mirror.fetch_with_fallback(runner_for(clone), hub, [])
        self.assertEqual(res["source"], "hub")
        self.assertEqual(res["remote"], "hub")

    def test_all_dead_refuses(self):
        clone = clone_from(make_scratch_repo(self.tmpdir()), self.tmpdir())
        dead_hub = os.path.join(self.tmpdir(), "dead-hub")
        dead_peer = os.path.join(self.tmpdir(), "dead-peer")
        with self.assertRaises(KaizenDenied) as ctx:
            mirror.fetch_with_fallback(runner_for(clone), dead_hub, [dead_peer])
        self.assertEqual(ctx.exception.code, "DENIED_MIRROR_FETCH_FAILED")

    def test_unsafe_remote_refused_before_fetch(self):
        clone = clone_from(make_scratch_repo(self.tmpdir()), self.tmpdir())
        with self.assertRaises(KaizenDenied) as ctx:
            mirror.fetch_with_fallback(
                runner_for(clone), "https://github.com/x/y.git", [], tailnet_probe=lambda: False,
                suffix_env={"KAIZEN_TAILNET_SUFFIX": ".ts.net"},
            )
        self.assertEqual(ctx.exception.code, "DENIED_MIRROR_TRANSPORT")

class EnforcementTransitionTestPart1:
    def test_records_shadow_to_enforced(self):
        # EXIT CRITERION "shadow->enforced transition recorded".
        store = FakeStore()
        res = mirror.record_enforcement_transition(store, "projX", "shadow", "enforced")
        self.assertEqual(res["transition"], "shadow->enforced")
        rows = store.events_of("resolution", "recorded")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["payload"]["transition"], "shadow->enforced")
        self.assertEqual(rows[0]["payload"]["from"], "shadow")
        self.assertEqual(rows[0]["payload"]["to"], "enforced")

    def test_transition_payload_reflects_actual_direction(self):
        # Audit regression: the payload transition string states the ACTUAL direction passed, not a
        # hardcoded shadow->enforced.
        store = FakeStore()
        res = mirror.record_enforcement_transition(store, "projX", "enforced", "shadow")
        self.assertEqual(res["transition"], "enforced->shadow")
        rows = store.events_of("resolution", "recorded")
        self.assertEqual(rows[-1]["payload"]["transition"], "enforced->shadow")

class ReduceConflictsTestPart1:
    _EVENTS = [
        {"id": "cd1", "created_at": "t1", "event_kind": "conflict", "marker": "detected", "scope_key": "s/a",
         "payload": {"decision": "fork on s/a", "options": mirror.FORK_OPTIONS, "recommendation": "merge-on-holder"}},
        {"id": "cd2", "created_at": "t2", "event_kind": "conflict", "marker": "detected", "scope_key": "s/b",
         "payload": {"decision": "fork on s/b", "options": mirror.FORK_OPTIONS, "recommendation": "merge-on-holder"}},
        {"id": "cr1", "created_at": "t3", "event_kind": "conflict", "marker": "resolved", "scope_key": "s/a",
         "payload": {"source_conflict_id": "cd1", "chosen": "merge-on-holder"}},
        {"id": "noise", "created_at": "t4", "event_kind": "lease", "marker": "granted", "scope_key": "s/c", "epoch": 1, "payload": {}},
    ]

    def test_open_and_resolved(self):
        reduced = reducers.reduce_conflicts(self._EVENTS)
        self.assertEqual([o["id"] for o in reduced["open"]], ["cd2"])  # cd1 closed, cd2 open
        self.assertEqual(reduced["resolved_count"], 1)
        self.assertEqual(reduced["open"][0]["scope_key"], "s/b")
        self.assertEqual(reduced["open"][0]["options"], mirror.FORK_OPTIONS)

    def test_deterministic_under_shuffle_and_duplication(self):
        import random

        ref = reducers.reduce_conflicts(self._EVENTS)
        for seed in range(200):
            rng = random.Random(seed)
            doubled = list(self._EVENTS) + [e for e in self._EVENTS if rng.random() < 0.5]
            rng.shuffle(doubled)
            self.assertEqual(reducers.reduce_conflicts(doubled), ref, f"drift @ seed {seed}")

    def test_resolved_before_detected_still_closes(self):
        # membership, not sequence: a resolved appearing BEFORE its detected still closes the span.
        reordered = [self._EVENTS[2], self._EVENTS[0], self._EVENTS[1]]  # cr1, cd1, cd2
        reduced = reducers.reduce_conflicts(reordered)
        self.assertEqual([o["id"] for o in reduced["open"]], ["cd2"])

class HandoffToAcquireExitCriterionTestPart1:

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="kaizen-mirror-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        rc, payload = kaizen(self.root, "K1")
        self.assertEqual(rc, 0, f"K1 init failed: {payload}")

    def plane(self, body: str) -> dict:
        script = "BODY = " + repr(body) + "\n" + _PREAMBLE
        env = dict(os.environ)
        env["KAIZEN_REPO_ROOT"] = str(self.root)
        proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, cwd=str(REPO_ROOT), env=env, timeout=120)
        self.assertEqual(proc.returncode, 0, f"scratch plane exited {proc.returncode}; stdout={proc.stdout!r}; stderr={proc.stderr!r}")
        for line in proc.stdout.splitlines():
            if line.startswith("RESULT "):
                return json.loads(line[len("RESULT "):])
        self.fail(f"no RESULT.\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}")

    def test_handoff_push_confirm_then_acquire_ff_no_divergence(self):
        out = self.plane(
            "hub = make_bare()\n"
            "# seed the hub main from a source repo.\n"
            "srcA = make_repo()\n"
            "git('-C', srcA, 'push', '-q', hub, 'main')\n"
            "# clone A off the hub, branch off main, commit, HandoffEngine push+confirm.\n"
            "cloneA = clone_cfg(hub)\n"
            "branch = mirror.node_branch('t1', 'na')\n"
            "git('-C', cloneA, 'checkout', '-q', '-b', branch)\n"
            "open(os.path.join(cloneA, 'a.txt'), 'w').write('A work\\n')\n"
            "s = FleetStore(); co.claim_coordinator(s, summary='c')\n"
            "co.grant_lease(s, 'proj/'+branch, s.node_id, summary='g', assumed_epoch=co.current_coordinator(s)['epoch'])\n"
            "rec = co.HandoffEngine(s, cloneA, hub_remote=hub, allow_wip_commit=True, allow_push=True).shadow_handoff('proj/'+branch)\n"
            "pushed = [r for r in s.coord_events() if r['event_kind']=='handoff' and r['marker']=='pushed']\n"
            "pushed_sha = pushed[0]['payload']['sha'] if pushed else None\n"
            "aHead = head(cloneA)\n"
            "# clone B fetches the hub branch, starts one behind (origin/main), then FF to the pushed sha.\n"
            "cloneB = clone_cfg(hub)\n"
            "git('-C', cloneB, 'fetch', '-q', hub, branch)\n"
            "git('-C', cloneB, 'checkout', '-q', '-b', branch, 'origin/main')\n"
            "before_divs = len([r for r in s.coord_events() if r['event_kind']=='divergence'])\n"
            "res = mirror.acquire_scope(s, co._default_git_runner(cloneB), 'proj/'+branch, watermark_sha=pushed_sha, enforce=True)\n"
            "after_divs = len([r for r in s.coord_events() if r['event_kind']=='divergence'])\n"
            "bHead = head(cloneB)\n"
            "out = {'pushed_sha': pushed_sha, 'a_head': aHead, 'action': res['action'], 'b_head': bHead,\n"
            "       'sha_match_a': pushed_sha == aHead, 'sha_match_b': bHead == pushed_sha,\n"
            "       'new_divs': after_divs - before_divs}\n"
            "s.close(); shutil.rmtree(hub, ignore_errors=True); shutil.rmtree(srcA, ignore_errors=True)\n"
            "shutil.rmtree(cloneA, ignore_errors=True); shutil.rmtree(cloneB, ignore_errors=True)\n"
        )
        self.assertNotIn("_denied", out, f"unexpected denial: {out}")
        self.assertTrue(out["pushed_sha"], "handoff must emit a confirmed pushed sha")
        self.assertTrue(out["sha_match_a"], "pushed sha must equal A HEAD")
        self.assertIn(out["action"], ("ff-moved", "resume"))
        self.assertTrue(out["sha_match_b"], "B HEAD must equal the pushed watermark after acquire")
        self.assertEqual(out["new_divs"], 0, "ZERO divergence events on a clean handoff+acquire")

    def test_digest_surfaces_open_conflict_span(self):
        # digest()["conflicts"]["open_count"] reflects an open merge-conflict span, then 0 after resolve.
        out = self.plane(
            "s = FleetStore()\n"
            "# record an open fork/conflict directly through mirror, then resolve it.\n"
            "d = mirror.record_fork_decision(s, 'proj/main', {'ahead': 1, 'behind': 1, 'head_sha': 'abc', 'watermark_sha': 'def'})\n"
            "open_before = s.digest()['conflicts']['open_count']\n"
            "mirror.resolve_conflict(s, d['id'], 'proj/main', 'resolved', 'merge-on-holder')\n"
            "open_after = s.digest()['conflicts']['open_count']\n"
            "has_key = 'conflicts' in s.digest()\n"
            "out = {'open_before': open_before, 'open_after': open_after, 'has_key': has_key}\n"
            "s.close()\n"
        )
        self.assertNotIn("_denied", out, f"unexpected denial: {out}")
        self.assertTrue(out["has_key"])
        self.assertEqual(out["open_before"], 1)
        self.assertEqual(out["open_after"], 0)
