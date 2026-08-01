"""Static test mixins for supervisor."""

from __future__ import annotations

from tests._supervisor_support import (
    Path,
    mock,
    shutil,
    supervisor_module,
    tempfile,
    threading,
)
class CapabilitySnapshotTestPart1:

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="kaizen-cap-snapshot-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.supervisor = supervisor_module.Supervisor(self.root)
        self.addCleanup(self._close)

    def _close(self) -> None:
        self.supervisor._booted = False
        self.supervisor.shutdown()

    @staticmethod
    def _drivable_claude() -> dict:
        return {
            "id": "claude", "label": "Claude", "drivable": True,
            "availability": {"state": "available", "code": None, "message": ""},
            "models": [], "auth_modes": ["subscription"], "permission_modes": ["plan"], "warnings": [],
        }

    def test_persist_writes_non_pending_engines_and_skips_discovering_placeholders(self) -> None:
        # ARC-039 write path: a real (non-discovering) descriptor persists per-engine and is stamped with
        # probed_at; a 'discovering' placeholder is never persisted (it is not a real probe result).
        sup = self.supervisor
        from kaizen_components import capability_snapshots as cap_mod

        descriptors = [
            {"id": "local_llm", "availability": {"state": "available"},
             "platforms": [{"_endpoint_config_hash": "e" * 64}]},
            {"id": "codex", "availability": {"state": "unavailable", "code": "DENIED_ENGINE_UNAVAILABLE"}},
            sup._vendor_pending_capability("claude"),  # discovering placeholder -> skipped
        ]
        calls: list[tuple] = []

        def fake_upsert(workspace_root, engine_id, snapshot, *, endpoint_config_hash=None, test=False):
            calls.append((engine_id, endpoint_config_hash))
            return {"probed_at": "2026-07-22T00:00:00+00:00", "content_hash": "h"}

        with mock.patch.object(cap_mod, "upsert_snapshot", side_effect=fake_upsert):
            sup._persist_capability_snapshots(descriptors)

        persisted = {engine for engine, _ in calls}
        self.assertEqual(persisted, {"local_llm", "codex"})  # claude (discovering) skipped
        self.assertIn(("local_llm", "e" * 64), calls)  # endpoint_config_hash threaded from platform
        self.assertEqual(descriptors[0]["probed_at"], "2026-07-22T00:00:00+00:00")
        self.assertNotIn("probed_at", descriptors[2])

    def test_persist_failure_is_best_effort_and_never_darks_the_catalog(self) -> None:
        sup = self.supervisor
        from kaizen_components import capability_snapshots as cap_mod
        descriptors = [{"id": "local_llm", "availability": {"state": "available"}}]
        with mock.patch.object(cap_mod, "upsert_snapshot", side_effect=RuntimeError("record plane")), \
                mock.patch.object(sup, "log"):
            sup._persist_capability_snapshots(descriptors)  # must not raise
        self.assertNotIn("probed_at", descriptors[0])

    def test_refresh_false_serves_persisted_snapshot_instantly_without_probing(self) -> None:
        # ARC-039 read path: a booted daemon with a MISSING in-memory cache hydrates from the persisted
        # snapshot and NEVER runs a live probe.
        sup = self.supervisor
        from kaizen_components import capability_snapshots as cap_mod
        sup._capabilities = None
        sup._booted = True
        snapshot = {
            "local_llm": {"snapshot": {"id": "local_llm", "drivable": True, "availability": {"state": "available"}},
                          "endpoint_config_hash": "e" * 64, "probed_at": "2026-07-22T01:00:00+00:00"},
            "claude": {"snapshot": self._drivable_claude(), "endpoint_config_hash": "f" * 64,
                       "probed_at": "2026-07-22T02:00:00+00:00"},
        }
        with mock.patch.object(cap_mod, "read_snapshots", return_value=snapshot), \
                mock.patch.object(sup, "_build_capabilities", side_effect=AssertionError("live probe on refresh:false")), \
                mock.patch.object(sup, "_local_llm_startup_capability", return_value={
                    "id": "local_llm", "availability": {"state": "discovering"}, "platforms": [], "models": [],
                    "auth_modes": ["none"], "permission_modes": ["plan"], "warnings": [], "drivable": True,
                }), \
                mock.patch.object(sup, "_persist_capability_snapshots"), \
                mock.patch.object(sup, "log"):
            result = sup._handle_session_capabilities({})

        by_id = {engine["id"]: engine for engine in result["engines"]}
        self.assertEqual(by_id["local_llm"]["probed_at"], "2026-07-22T01:00:00+00:00")
        self.assertEqual(by_id["claude"]["probed_at"], "2026-07-22T02:00:00+00:00")
        # codex had no snapshot -> pending placeholder keeps the catalog complete and truthful.
        self.assertEqual(by_id["codex"]["availability"]["state"], "discovering")

    def test_hydrate_returns_none_when_no_snapshot_exists(self) -> None:
        sup = self.supervisor
        from kaizen_components import capability_snapshots as cap_mod
        with mock.patch.object(cap_mod, "read_snapshots", return_value={}):
            self.assertIsNone(sup._hydrate_capabilities_from_snapshot())

    def test_merge_diff_keeps_unchanged_engines_and_flags_only_changed(self) -> None:
        # ARC-040 per-engine diff: an unchanged engine keeps its served descriptor (probed_at ignored);
        # a changed engine is adopted and reported.
        sup = self.supervisor
        served = [
            {"id": "local_llm", "drivable": True, "availability": {"state": "available"}, "probed_at": "t0"},
            {"id": "claude", "drivable": False, "availability": {"state": "unavailable"}, "probed_at": "t0"},
        ]
        probed = [
            {"id": "local_llm", "drivable": True, "availability": {"state": "available"}, "probed_at": "t1"},
            {"id": "claude", "drivable": True, "availability": {"state": "available"}, "probed_at": "t1"},
        ]
        merged, changed = sup._merge_capability_diff(served, probed)
        self.assertEqual(changed, {"claude"})
        by_id = {engine["id"]: engine for engine in merged}
        # local_llm unchanged -> served descriptor retained (keeps its original probed_at stamp).
        self.assertEqual(by_id["local_llm"]["probed_at"], "t0")
        # claude changed -> fresh descriptor adopted.
        self.assertTrue(by_id["claude"]["drivable"])

    def test_build_capabilities_probes_engines_concurrently(self) -> None:
        # ARC-040: the three engines probe on separate threads, so a slow probe overlaps the others
        # rather than serializing behind them.
        sup = self.supervisor
        barrier = threading.Barrier(3, timeout=3.0)

        def local():
            barrier.wait()  # only returns once all three probes are in flight at once
            return {"id": "local_llm", "availability": {"state": "available"}, "drivable": True}

        def codex():
            barrier.wait()
            return {"id": "codex", "availability": {"state": "unavailable"}, "drivable": False}

        def claude(*, refresh_catalog=False):
            barrier.wait()
            return {"id": "claude", "availability": {"state": "unavailable"}, "drivable": False}

        with mock.patch.object(sup, "_local_llm_capability", side_effect=local), \
                mock.patch.object(sup, "_codex_capability", side_effect=codex), \
                mock.patch.object(sup, "_claude_capability", side_effect=claude), \
                mock.patch.object(sup, "_claude_endpoint_changed", return_value=True), \
                mock.patch.object(sup, "_persist_capability_snapshots"), \
                mock.patch.object(sup, "log"):
            catalog = {item["id"]: item for item in sup._build_capabilities(refresh_claude_catalog=True)}

        # If probing were serial, the barrier (parties=3) would time out and BrokenBarrierError would
        # surface as a failure/unavailable descriptor; reaching all three drivable states proves overlap.
        self.assertEqual(set(catalog), {"local_llm", "codex", "claude"})

    def test_claude_forced_refresh_cut_when_endpoint_unchanged(self) -> None:
        # ARC-039 change 4: an unchanged Claude endpoint fingerprint cuts the forced catalog refresh.
        sup = self.supervisor
        from kaizen_components import capability_snapshots as cap_mod
        target = mock.Mock(fingerprint="f" * 64)
        with mock.patch.object(sup, "_frozen_claude_provider_target", return_value=target), \
                mock.patch.object(cap_mod, "read_snapshots", return_value={
                    "claude": {"snapshot": {}, "endpoint_config_hash": "f" * 64, "probed_at": "t"}}):
            self.assertFalse(sup._claude_endpoint_changed())
        with mock.patch.object(sup, "_frozen_claude_provider_target", return_value=target), \
                mock.patch.object(cap_mod, "read_snapshots", return_value={
                    "claude": {"snapshot": {}, "endpoint_config_hash": "OLD", "probed_at": "t"}}):
            self.assertTrue(sup._claude_endpoint_changed())
        with mock.patch.object(sup, "_frozen_claude_provider_target", return_value=target), \
                mock.patch.object(cap_mod, "read_snapshots", return_value={}):
            self.assertTrue(sup._claude_endpoint_changed())  # no snapshot -> full refresh

    def test_shutdown_completes_promptly_while_a_probe_thread_is_parked(self) -> None:
        # fix glue-shutdown / PART B acceptance: an idle daemon's shutdown() returns WELL under the 20s hard-exit
        # watchdog even while a capability probe thread is parked forever on a barrier. The probe is daemon and
        # the join is bounded, so teardown never waits on it. (Timed in-process; no watchdog is armed here.)
        sup = self.supervisor
        sup._booted = False  # skip the DB-touching quiesce recovery; exercise the teardown/lock path
        parked = threading.Event()
        release = threading.Event()

        def parked_probe() -> None:
            parked.set()
            release.wait(30.0)  # parks until the test tears down; a bounded join must not wait on this

        probe = threading.Thread(target=parked_probe, name="cap-probe-claude", daemon=True)
        probe.start()
        self.addCleanup(release.set)
        self.assertTrue(parked.wait(2.0), "the fake probe thread must be parked before shutdown")

        # A refresh event is live (a follower would park on it); shutdown must set it under a BOUNDED acquire.
        sup._capabilities_refresh_event = threading.Event()

        done = threading.Event()

        def stop() -> None:
            sup.shutdown()
            done.set()

        runner = threading.Thread(target=stop)
        started = supervisor_module.time.monotonic()
        runner.start()
        self.assertTrue(done.wait(5.0), "shutdown() did not return promptly while a probe thread was parked")
        elapsed = supervisor_module.time.monotonic() - started
        self.assertLess(elapsed, supervisor_module._SHUTDOWN_HARD_EXIT_SECONDS,
                        "shutdown must complete well under the hard-exit watchdog budget")
        # The parked daemon probe is still alive -- proving teardown finished WITHOUT joining it.
        self.assertTrue(probe.is_alive())
        runner.join(1.0)

    def test_control_shutdown_never_waits_materially_on_refresh_locks(self) -> None:
        sup = self.supervisor
        sup._capabilities_refresh_lock.acquire()
        sup._local_capabilities_refresh_lock.acquire()
        try:
            started = supervisor_module.time.monotonic()
            with mock.patch.object(sup, "_quiesce_for_shutdown", return_value=True), \
                    mock.patch.object(sup, "_shutdown_proof", return_value={"children_clean": True}):
                reply = sup._route_control({"op": "shutdown", "args": {}})
            elapsed = supervisor_module.time.monotonic() - started
        finally:
            sup._local_capabilities_refresh_lock.release()
            sup._capabilities_refresh_lock.release()
        self.assertEqual(reply["status"], "OK")
        self.assertLess(elapsed, 0.5, "graceful Stop must not queue behind capability-refresh locks")

    def test_driven_shutdown_shares_one_short_join_budget_across_all_turn_threads(self) -> None:
        sup = self.supervisor

        class ParkedThread:
            def __init__(self) -> None:
                self.timeouts: list[float | None] = []

            def join(self, timeout: float | None = None) -> None:
                self.timeouts.append(timeout)
                supervisor_module.time.sleep(timeout or 0.0)

            def is_alive(self) -> bool:
                return True

        sessions = []
        for index in range(3):
            session = mock.Mock()
            session.agent_run_id = f"parked-{index}"
            session.adapter = mock.Mock()
            session.thread = ParkedThread()
            sessions.append(session)
        with sup._driven_lock:
            sup._driven = {session.agent_run_id: session for session in sessions}
        started = supervisor_module.time.monotonic()
        with mock.patch.object(sup, "_kill_adapter_proven", return_value=True):
            clean = sup._shutdown_driven()
        elapsed = supervisor_module.time.monotonic() - started
        self.assertFalse(clean)
        self.assertLess(elapsed, 1.25, "three parked turns must not incur three sequential two-second waits")
        self.assertTrue(all(session.mark_terminal.called and session.deny_all_waiters.called for session in sessions))
