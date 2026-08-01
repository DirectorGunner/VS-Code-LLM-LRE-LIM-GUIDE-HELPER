"""Static test mixins for supervisor."""

from __future__ import annotations

from tests._supervisor_support import (
    KAIZEN,
    Path,
    REPO_ROOT,
    engine_module,
    json,
    kaizen,
    mock,
    os,
    shutil,
    subprocess,
    supervisor_module,
    sys,
    tempfile,
)
class OnDemandEngineKeepaliveRegistryTestPart1:

    def test_refcount_exit_rule_lingers_then_exits_when_last_window_drops(self) -> None:
        # register one window, drop it, assert LINGER then exit; a second window keeps the engine alive.
        registry = engine_module.KeepaliveRegistry()
        now = [1000.0]
        policy = engine_module.EngineExitPolicy(
            refcount=registry.count,
            has_active_driven=lambda: False,
            has_owned_child=lambda: False,
            control_in_flight=lambda: False,
            clock=lambda: now[0],
            linger_seconds=engine_module.LINGER_SECONDS,
        )
        closer_a = mock.Mock()
        self.assertIsNone(registry.register("win-A", closer_a))
        self.assertEqual(registry.count(), 1)
        # With a live window the rule never fires no matter how much time passes.
        now[0] += engine_module.LINGER_SECONDS * 3
        self.assertFalse(policy.should_exit())

        # Drop the sole window: the linger starts now and the engine survives until it fully elapses.
        registry.deregister("win-A", closer_a)
        self.assertEqual(registry.count(), 0)
        self.assertFalse(policy.should_exit())  # linger armed on this first idle observation
        now[0] += engine_module.LINGER_SECONDS - 0.001
        self.assertFalse(policy.should_exit())  # still inside the linger window
        now[0] += 0.002
        self.assertTrue(policy.should_exit())  # linger elapsed -> self-quiesce
        closer_a.assert_not_called()  # the exit policy never touches the connection closer

    def test_registration_during_linger_cancels_pending_teardown(self) -> None:
        registry = engine_module.KeepaliveRegistry()
        now = [0.0]
        policy = engine_module.EngineExitPolicy(
            refcount=registry.count,
            has_active_driven=lambda: False,
            has_owned_child=lambda: False,
            control_in_flight=lambda: False,
            clock=lambda: now[0],
        )
        self.assertFalse(policy.should_exit())  # idle from t0; linger armed
        now[0] += engine_module.LINGER_SECONDS - 1.0
        registry.register("win-late", mock.Mock())  # a keepalive arrives inside the window
        self.assertFalse(policy.should_exit())  # refcount>0 cancels the pending teardown
        now[0] += engine_module.LINGER_SECONDS * 2
        self.assertFalse(policy.should_exit())  # still alive while the window is registered
        # Dropping it re-arms a fresh linger from the drop instant, not the original idle instant.
        registry.clear()
        self.assertFalse(policy.should_exit())
        now[0] += engine_module.LINGER_SECONDS + 0.001
        self.assertTrue(policy.should_exit())

    def test_second_window_survives_first_drop(self) -> None:
        registry = engine_module.KeepaliveRegistry()
        now = [500.0]
        policy = engine_module.EngineExitPolicy(
            refcount=registry.count,
            has_active_driven=lambda: False,
            has_owned_child=lambda: False,
            control_in_flight=lambda: False,
            clock=lambda: now[0],
        )
        closer_a, closer_b = mock.Mock(), mock.Mock()
        registry.register("win-A", closer_a)
        registry.register("win-B", closer_b)
        self.assertEqual(registry.count(), 2)
        registry.deregister("win-A", closer_a)  # drop the FIRST while the second stays live
        self.assertEqual(registry.count(), 1)
        now[0] += engine_module.LINGER_SECONDS * 5
        self.assertFalse(policy.should_exit())  # a surviving window forbids exit indefinitely

    def test_same_window_id_replacement_displaces_and_closes_the_old_connection(self) -> None:
        # A new keepalive for an already-registered window_id replaces the registration and returns the
        # displaced closer for the serve loop to run (closing the old parked socket); refcount stays 1.
        registry = engine_module.KeepaliveRegistry()
        first_closer, second_closer = mock.Mock(name="first"), mock.Mock(name="second")
        self.assertIsNone(registry.register("win-dup", first_closer))
        displaced = registry.register("win-dup", second_closer)
        self.assertIs(displaced, first_closer)  # the serve loop closes this to unblock the old parked read
        self.assertEqual(registry.count(), 1)  # replacement, not a second live window
        # The displaced (old) connection must not be able to unregister the successor on its later EOF.
        registry.deregister("win-dup", first_closer)
        self.assertEqual(registry.count(), 1)
        registry.deregister("win-dup", second_closer)
        self.assertEqual(registry.count(), 0)

    def test_control_in_flight_defers_exit_even_when_idle_and_lingered(self) -> None:
        # A keepalive drop during a parked long-poll must not tear the engine down while a control request
        # is still being served; teardown resumes only once the request settles.
        now = [0.0]
        in_flight = [True]
        policy = engine_module.EngineExitPolicy(
            refcount=lambda: 0,
            has_active_driven=lambda: False,
            has_owned_child=lambda: False,
            control_in_flight=lambda: in_flight[0],
            clock=lambda: now[0],
        )
        now[0] += engine_module.LINGER_SECONDS * 10
        self.assertFalse(policy.should_exit())  # request in flight blocks exit regardless of the linger
        self.assertFalse(policy.should_exit(ignore_linger=True))  # even the stdin-EOF fast path defers
        in_flight[0] = False
        self.assertFalse(policy.should_exit())  # first idle observation after settling arms the linger
        now[0] += engine_module.LINGER_SECONDS + 0.001
        self.assertTrue(policy.should_exit())

    def test_active_driven_or_owned_child_forbids_exit(self) -> None:
        for name, driven, child in (("driven", True, False), ("child", False, True)):
            with self.subTest(name=name):
                now = [0.0]
                policy = engine_module.EngineExitPolicy(
                    refcount=lambda: 0,
                    has_active_driven=lambda d=driven: d,
                    has_owned_child=lambda c=child: c,
                    control_in_flight=lambda: False,
                    clock=lambda: now[0],
                )
                now[0] += engine_module.LINGER_SECONDS * 4
                self.assertFalse(policy.should_exit())
                self.assertFalse(policy.should_exit(ignore_linger=True))

class OnDemandEngineSupervisorKeepaliveTestPart1:

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="kaizen-p1r-keepalive-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.supervisor = supervisor_module.Supervisor(self.root)
        self.addCleanup(self.supervisor.shutdown)

    def test_handler_reply_shape_and_owner_provenance_in_both_modes(self) -> None:
        request = {"window_id": "win-1"}
        self.supervisor._parent_watch = False
        visible = self.supervisor._handle_engine_keepalive(request)
        self.assertEqual(visible, {
            "status": "OK", "op": "engine/keepalive", "window_id": "win-1",
            "owner": engine_module.OWNER_VISIBLE_TERMINAL,
            "accepted_runtime_registrations": [],
            "rejected_runtime_registrations": [],
        })
        self.supervisor._parent_watch = True
        silent = self.supervisor._handle_engine_keepalive(request)
        self.assertEqual(silent["owner"], engine_module.OWNER_EXTENSION_SILENT)
        # status_payload carries the same provenance + a live keepalive_windows count.
        self.assertEqual(self.supervisor.status_payload()["owner"], engine_module.OWNER_EXTENSION_SILENT)
        self.supervisor._parent_watch = False
        self.assertEqual(self.supervisor.status_payload()["owner"], engine_module.OWNER_VISIBLE_TERMINAL)

    def test_handler_rejects_a_malformed_window_id_without_registering(self) -> None:
        for bad in ({}, {"window_id": ""}, {"window_id": "x" * 129}, {"window_id": "a", "extra": 1}):
            with self.subTest(bad=bad):
                reply = self.supervisor._handle_engine_keepalive(bad)
                self.assertEqual(reply["code"], "DENIED_ENGINE_KEEPALIVE_FIELDS_REQUIRED")
        self.assertEqual(self.supervisor._keepalive.count(), 0)

    def test_register_replace_and_deregister_through_serve_loop_callbacks(self) -> None:
        request_a = {"op": "engine/keepalive", "args": {"window_id": "win-A"}, "token": "t"}
        request_b = {"op": "engine/keepalive", "args": {"window_id": "win-B"}, "token": "t"}
        closer_a1, closer_a2, closer_b = mock.Mock(), mock.Mock(), mock.Mock()

        self.assertTrue(self.supervisor._keepalive_register(request_a, closer_a1))
        self.assertTrue(self.supervisor._keepalive_register(request_b, closer_b))
        self.assertEqual(self.supervisor._keepalive.count(), 2)
        self.assertEqual(self.supervisor.status_payload()["keepalive_windows"], 2)

        # A same-window re-register displaces and closes the old connection (serve-loop contract).
        self.assertTrue(self.supervisor._keepalive_register(request_a, closer_a2))
        closer_a1.assert_called_once_with()
        self.assertEqual(self.supervisor._keepalive.count(), 2)

        # The displaced connection's later EOF must not unregister its successor.
        self.supervisor._keepalive_deregister(request_a, closer_a1)
        self.assertEqual(self.supervisor._keepalive.count(), 2)
        self.supervisor._keepalive_deregister(request_a, closer_a2)
        self.supervisor._keepalive_deregister(request_b, closer_b)
        self.assertEqual(self.supervisor._keepalive.count(), 0)

    def test_shutdown_clears_the_registry_and_runs_every_parked_closer(self) -> None:
        closer_a, closer_b = mock.Mock(), mock.Mock()
        self.supervisor._keepalive_register(
            {"op": "engine/keepalive", "args": {"window_id": "win-A"}}, closer_a,
        )
        self.supervisor._keepalive_register(
            {"op": "engine/keepalive", "args": {"window_id": "win-B"}}, closer_b,
        )
        self.assertEqual(self.supervisor._keepalive.count(), 2)
        self.supervisor.shutdown()  # releases every parked keepalive connection
        closer_a.assert_called_once_with()
        closer_b.assert_called_once_with()
        self.assertEqual(self.supervisor._keepalive.count(), 0)

class OnDemandEngineParentWatchTestPart1:

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="kaizen-p1r-parent-watch-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        rc, _ = kaizen(self.root, "K1")
        self.assertEqual(rc, 0)

    def _spawn(self, *extra: str) -> subprocess.Popen:
        """Spawn ``kaizen.py daemon run`` on the isolated plane with a piped stdin, returning the Popen."""
        env = dict(os.environ)
        env["KAIZEN_REPO_ROOT"] = str(self.root)
        proc = subprocess.Popen(
            [sys.executable, str(KAIZEN), "daemon", "run", "--json", *extra],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", cwd=str(REPO_ROOT), env=env,
        )
        self.addCleanup(self._reap, proc)
        return proc

    @staticmethod
    def _reap(proc: subprocess.Popen) -> None:
        """Force-clean a leaked test daemon so a hung spawn never blocks the suite."""
        if proc.poll() is None:
            proc.kill()
            try:
                proc.communicate(timeout=15)
            except subprocess.TimeoutExpired:
                pass

    def test_parent_watch_stdin_eof_quiesces_with_clean_proof(self) -> None:
        # Close stdin on a --parent-watch daemon with no keepalives: it must self-quiesce immediately via the
        # existing graceful shutdown path and emit the clean OK/stopped proof, exit 0.
        proc = self._spawn("--parent-watch")
        proc.stdin.close()  # EOF -> immediate exit-rule evaluation (idle => quiesce without the full linger)
        stdout, stderr = proc.communicate(timeout=90)
        self.assertEqual(proc.returncode, 0, stderr)
        payload = json.loads(stdout[stdout.index("{"):])
        self.assertEqual(payload, {"status": "OK", "stopped": True})
        self.assertIn("stdin EOF", stderr)  # the watch thread logged the parent-gone signal

    def test_parent_watch_owner_pid_death_quiesces_within_linger(self) -> None:
        # fix daemon-lifecycle: --parent-watch <owner_pid> tracks the OWNING pid, not the construction-time
        # ppid. Start a throwaway "owner" process, hand its pid to the daemon, then kill the owner. The
        # daemon must self-quiesce (owner gone) even though its real parent (this test) stays alive AND its
        # stdin is held open the whole time (so ONLY the owner-pid poll — not stdin-EOF — can quiesce it).
        owner = subprocess.Popen(
            [sys.executable, "-c", "import sys; sys.stdin.read()"],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self.addCleanup(self._reap, owner)
        proc = self._spawn("--parent-watch", str(owner.pid))
        # Give the daemon a moment to boot and record the owner pid, then kill the owner it watches.
        deadline = supervisor_module.time.monotonic() + 30.0
        while supervisor_module.time.monotonic() < deadline:
            status = supervisor_module.send_control(op="status", args={}, repo_root=self.root, timeout=3.0)
            if status.get("running"):
                break
            supervisor_module.time.sleep(0.2)
        self.assertTrue(status.get("running"), "the parent-watch daemon must boot before we kill its owner")
        owner.kill()
        owner.communicate(timeout=15)
        # The heartbeat parent poll (min(_HEARTBEAT_SECONDS, 1.0) cadence) must observe the owner death and
        # self-quiesce. Wait for exit WITHOUT closing the daemon's stdin (proc.communicate would send EOF and
        # let the stdin-watch quiesce instead), so a clean exit here proves the owner-pid poll fired.
        try:
            proc.wait(timeout=60)
        except subprocess.TimeoutExpired:  # pragma: no cover - only on a regression
            proc.kill()
            self.fail("the parent-watch daemon did not self-quiesce after its owner pid died")
        stdout = proc.stdout.read() if proc.stdout else ""
        stderr = proc.stderr.read() if proc.stderr else ""
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            if stream is not None:
                stream.close()
        self.assertEqual(proc.returncode, 0, stderr)
        payload = json.loads(stdout[stdout.index("{"):])
        self.assertEqual(payload, {"status": "OK", "stopped": True})
        self.assertIn("parent process gone", stderr)
        self.assertNotIn("stdin EOF", stderr, "the owner-pid poll (not stdin-EOF) must have driven the quiesce")

    def test_no_parent_watch_daemon_never_self_exits_on_zero_keepalives(self) -> None:
        # Without --parent-watch the engine is a visible terminal daemon: stdin EOF and a zero keepalive
        # refcount must NOT trigger the exit rule. Prove it stays up, report owner=visible-terminal over
        # loopback, then require an explicit shutdown to stop it.
        proc = self._spawn()
        proc.stdin.close()  # a visible daemon ignores stdin EOF for exit purposes
        deadline = supervisor_module.time.monotonic() + 60.0
        status: dict[str, Any] = {}
        while supervisor_module.time.monotonic() < deadline:
            self.assertIsNone(proc.poll(), "visible daemon exited without an explicit shutdown")
            status = supervisor_module.send_control(op="status", args={}, repo_root=self.root, timeout=3.0)
            if status.get("running"):
                break
            supervisor_module.time.sleep(0.2)
        self.assertTrue(status.get("running"), status)
        self.assertEqual(status["owner"], engine_module.OWNER_VISIBLE_TERMINAL)
        self.assertEqual(status["keepalive_windows"], 0)
        # It is still alive a moment later (never self-quiesced on the zero refcount).
        supervisor_module.time.sleep(0.5)
        self.assertIsNone(proc.poll())
        shutdown = supervisor_module.send_control(op="shutdown", args={}, repo_root=self.root, timeout=10.0)
        self.assertEqual(shutdown["status"], "OK")
        proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 0)

class OnDemandEngineShutdownHardExitTestPart1:

    def test_clean_shutdown_never_triggers_the_hard_exit_watchdog(self) -> None:
        # An in-process fast shutdown: the watchdog is armed with a short budget but a prompt shutdown must
        # cancel it so the process is not force-exited. (If it fired, this test process would be killed.)
        supervisor = supervisor_module.Supervisor.__new__(supervisor_module.Supervisor)
        calls = {"n": 0}

        def _fast_shutdown() -> None:
            calls["n"] += 1

        supervisor.shutdown = _fast_shutdown  # type: ignore[method-assign]
        supervisor.log = lambda *_a, **_k: None  # type: ignore[method-assign]
        supervisor._shutdown_with_hard_exit_fallback(timeout=2.0)
        self.assertEqual(calls["n"], 1, "graceful shutdown ran exactly once")
        # Survive past the (short) budget: a clean shutdown must have cancelled the watchdog, so we are
        # still alive here. Reaching this line at all is the assertion.
        supervisor_module.time.sleep(2.2)
        self.assertTrue(True)

    def test_wedged_shutdown_force_exits_within_the_bounded_budget(self) -> None:
        program = (
            "import sys, threading\n"
            f"sys.path.insert(0, {str(REPO_ROOT)!r})\n"
            "from kaizen_components.orchestration import supervisor as s\n"
            "sup = s.Supervisor.__new__(s.Supervisor)\n"
            "sup.shutdown = lambda: threading.Event().wait()  # block forever\n"
            "sup.log = lambda *a, **k: None\n"
            "sup._shutdown_with_hard_exit_fallback(timeout=1.0)\n"
            "print('UNREACHABLE')\n"  # os._exit(0) must fire before this line runs
        )
        proc = subprocess.run(
            [sys.executable, "-c", program],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("UNREACHABLE", proc.stdout, "the wedged shutdown must be escaped by os._exit before returning")
