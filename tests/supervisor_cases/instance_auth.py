"""Static test mixins for supervisor."""

from __future__ import annotations

from tests._supervisor_support import (
    Path,
    WorkspacePathAuthority,
    WorkspacePathError,
    WorkspaceWriterLease,
    _open_run,
    _runtime_dir,
    json,
    kaizen,
    loopback,
    mock,
    os,
    run,
    shutil,
    supervisor_module,
    sys,
    tempfile,
    threading,
)
class SingleInstanceTestPart1:

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="kaizen-m1-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        rc, _ = kaizen(self.root, "K1")
        self.assertEqual(rc, 0)

    def test_second_daemon_refuses(self) -> None:
        pidfile = _runtime_dir(self.root) / "supervisor.pid"
        pidfile.write_text(
            json.dumps({"pid": os.getpid(), "nonce": "livenonce", "started_at": "now"}),
            encoding="utf-8",
        )
        proc = run(self.root, "daemon", "run", "--exit-after-boot", "--json")
        self.assertEqual(proc.returncode, 2, proc.stdout)
        payload = json.loads(proc.stderr)
        self.assertEqual(payload["code"], "DENIED_DAEMON_ALREADY_RUNNING")

    def test_stale_pidfile_is_reclaimed(self) -> None:
        # A pidfile naming a DEAD pid must not block a fresh boot.
        pidfile = _runtime_dir(self.root) / "supervisor.pid"
        pidfile.write_text(
            json.dumps({"pid": 999999, "nonce": "deadnonce", "started_at": "old"}),
            encoding="utf-8",
        )
        proc = run(self.root, "daemon", "run", "--exit-after-boot", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_supervisor_refuses_cross_process_while_os_lock_is_held(self) -> None:
        relative = "AI/work/orchestration/runtime/supervisor.lock"
        with WorkspacePathAuthority(self.root) as authority:
            authority.ensure_directory("AI/work/orchestration/runtime")
            held = authority.acquire_process_lock(relative)
            try:
                proc = run(self.root, "daemon", "run", "--exit-after-boot", "--json")
                self.assertEqual(proc.returncode, 2, proc.stdout)
                self.assertEqual(json.loads(proc.stderr)["code"], "DENIED_DAEMON_ALREADY_RUNNING")
            finally:
                held.close()
        warm = run(self.root, "daemon", "run", "--exit-after-boot", "--json")
        self.assertEqual(warm.returncode, 0, warm.stderr)

    def test_direct_boot_failure_releases_lifetime_lock_and_root_authority(self) -> None:
        first = supervisor_module.Supervisor(self.root)
        with mock.patch.object(first, "orphan_sweep", side_effect=RuntimeError("injected boot failure")):
            with self.assertRaisesRegex(RuntimeError, "injected boot failure"):
                first.boot()
        second = supervisor_module.Supervisor(self.root)
        try:
            second._claim_single_instance()
        finally:
            second.shutdown()

    def test_direct_boot_conflict_closes_the_denied_supervisor_authority(self) -> None:
        first = supervisor_module.Supervisor(self.root)
        denied = supervisor_module.Supervisor(self.root)
        first._claim_single_instance()
        try:
            with self.assertRaises(supervisor_module.SingleInstanceError):
                denied.boot()
        finally:
            first.shutdown()
        # Windows: a successful roundtrip rename proves the denied supervisor released its root handle.
        moved = self.root.with_name(self.root.name + "-moved")
        self.root.rename(moved)
        moved.rename(self.root)

    def test_lock_conflict_with_unsafe_pidfile_is_a_locked_single_instance_denial(self) -> None:
        supervisor = supervisor_module.Supervisor(self.root)
        try:
            with mock.patch.object(
                supervisor._ownership_registry.authority,
                "acquire_process_lock",
                side_effect=WorkspacePathError("unsafe lock"),
            ), mock.patch.object(
                supervisor,
                "_read_pidfile",
                side_effect=WorkspacePathError("unsafe pidfile"),
            ):
                with self.assertRaises(supervisor_module.SingleInstanceError) as raised:
                    supervisor._claim_single_instance()
            self.assertEqual((raised.exception.pid, raised.exception.nonce), (0, "locked"))
        finally:
            supervisor.shutdown()

    def test_acquired_lock_with_unsafe_pidfile_is_a_locked_single_instance_denial(self) -> None:
        supervisor = supervisor_module.Supervisor(self.root)
        instance_lock = mock.Mock()
        try:
            with mock.patch.object(
                supervisor._ownership_registry.authority,
                "acquire_process_lock",
                return_value=instance_lock,
            ), mock.patch.object(
                supervisor,
                "_read_pidfile",
                side_effect=WorkspacePathError("unsafe pidfile"),
            ):
                with self.assertRaises(supervisor_module.SingleInstanceError) as raised:
                    supervisor._claim_single_instance()
            self.assertEqual((raised.exception.pid, raised.exception.nonce), (0, "locked"))
            instance_lock.close.assert_called_once_with()
        finally:
            supervisor.shutdown()

    def test_constructor_failure_releases_root_authority(self) -> None:
        candidate = self.root / "constructor-failure"
        candidate.mkdir()
        with mock.patch.object(
            supervisor_module, "DiffSnapshotManager", side_effect=RuntimeError("constructor failure"),
        ):
            with self.assertRaisesRegex(RuntimeError, "constructor failure"):
                supervisor_module.Supervisor(candidate)
        # Windows: a successful roundtrip rename proves constructor failure released its root handle.
        moved = self.root / "constructor-failure-moved"
        candidate.rename(moved)
        moved.rename(candidate)

    def test_approval_reconcile_failure_preserves_writer_marker_and_denies_new_claim(self) -> None:
        supervisor = supervisor_module.Supervisor(self.root)
        prior = WorkspaceWriterLease(
            supervisor._ownership_registry,
            pid=111,
            nonce="prior",
            clock=lambda: "t0",
            workspace_root=self.root,
        )
        claim, denial = prior.acquire("ask")
        self.assertIsNone(denial)
        before = supervisor._ownership_registry.writer_marker()
        engine = mock.Mock(protected_paths=(), rules=())
        try:
            with mock.patch.object(supervisor, "orphan_sweep", return_value={}), \
                    mock.patch.object(supervisor, "_reconcile_approval_orphans", return_value=False), \
                    mock.patch.object(supervisor._artifact_cache, "cleanup"), \
                    mock.patch.object(supervisor_module.policy, "build_engine_from_db", return_value=engine), \
                    mock.patch.object(supervisor, "_build_startup_capabilities", return_value=[]), \
                    mock.patch.object(supervisor, "_boot_fleet"), \
                    mock.patch.object(supervisor, "_start_loopback"), \
                    mock.patch.object(supervisor, "_start_control", return_value=None), \
                    mock.patch.object(supervisor, "log"), \
                    mock.patch.object(supervisor_module.children, "pid_alive", return_value=False):
                result = supervisor._boot_claimed()
            self.assertFalse(result["approvals_reconciled"])
            self.assertFalse(result["writer_reconciled"])
            after = supervisor._ownership_registry.writer_marker()
            # The prior writer's evidence -- its claim, pid, nonce, children, cleanup paths, apply
            # journal -- must survive a failed reconciliation untouched, which is what this case is
            # named for. The refusal itself is now DURABLE rather than in-memory only, so the marker
            # additionally carries the recovery requirement and its reason; that is the only difference
            # allowed, and it is asserted rather than tolerated.
            skip = ("recovery_required", "recovery_reason")
            self.assertEqual({k: v for k, v in after.items() if k not in skip},
                             {k: v for k, v in before.items() if k not in skip})
            self.assertFalse(before["recovery_required"])
            self.assertTrue(after["recovery_required"])
            self.assertEqual(after["recovery_reason"], "approval orphan reconciliation did not commit")
            new_claim, denied = supervisor._writer_lease.acquire("ask")
            self.assertIsNone(new_claim)
            self.assertEqual(denied["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
            self.assertEqual(supervisor._ownership_registry.writer_marker()["claim_id"], claim.claim_id)
        finally:
            supervisor.shutdown()

    def test_pid_token_and_log_reparse_targets_never_receive_runtime_writes(self) -> None:
        outside = self.root / "outside-runtime-target.txt"
        outside.write_text("outside", encoding="utf-8")
        probe_root = self.root / "reparse-probe"
        runtime = _runtime_dir(probe_root)
        probe = runtime / "supervisor.pid"
        try:
            os.symlink(outside, probe, target_is_directory=False)
        except OSError as error:
            self.skipTest(f"real reparse/symlink fixture unavailable: {error}")
        probe.unlink()

        for filename, action in (
            ("supervisor.pid", "claim"),
            ("control.token", "claim"),
            ("supervisor.log", "log"),
        ):
            with self.subTest(filename=filename):
                root = self.root / ("reparse-" + filename.replace(".", "-"))
                runtime = _runtime_dir(root)
                os.symlink(outside, runtime / filename, target_is_directory=False)
                supervisor = supervisor_module.Supervisor(root)
                try:
                    if action == "claim":
                        expected_error = (
                            supervisor_module.SingleInstanceError
                            if filename == "supervisor.pid"
                            else WorkspacePathError
                        )
                        with self.assertRaises(expected_error):
                            supervisor._claim_single_instance()
                    else:
                        supervisor.log("must not reach redirected log")
                    self.assertEqual(outside.read_text(encoding="utf-8"), "outside")
                    if filename == "control.token":
                        status = supervisor_module.send_control(
                            op="status", args={}, repo_root=root, timeout=0.1,
                        )
                        self.assertEqual(status["code"], "DENIED_WORKSPACE_PATH_AUTHORITY")
                        self.assertEqual(outside.read_text(encoding="utf-8"), "outside")
                finally:
                    supervisor.shutdown()

    def test_supervisor_log_is_bounded_and_rotates_via_authority(self) -> None:
        supervisor = supervisor_module.Supervisor(self.root)
        try:
            with mock.patch.object(supervisor_module, "_LOGFILE_MAX_BYTES", 128):
                supervisor.log("x" * 200)
                supervisor.log("y" * 200)
                supervisor.log("z" * 200)
                stable = supervisor._ownership_registry.authority.read(
                    supervisor._logfile_relative, 128,
                )
            self.assertLessEqual(stable.size, 128)
            self.assertIn(supervisor_module._LOG_TRUNCATION_MARKER, stable.data)
            self.assertIn(b"z", stable.data)
        finally:
            supervisor.shutdown()

class StatusClientTestPart1:
    def test_status_reports_not_running_cleanly(self) -> None:
        # `daemon status` is a loopback client; with no daemon up it reports a clean
        # not-running result (never a traceback).
        root = Path(tempfile.mkdtemp(prefix="kaizen-m1-"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        proc = run(root, "daemon", "status", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertFalse(payload["running"])

class Cp1252RegressionTestPart1:

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="kaizen-m1-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        rc, _ = kaizen(self.root, "K1")
        self.assertEqual(rc, 0)

    def test_non_ascii_json_emit_under_cp1252(self) -> None:
        run_id = _open_run(self.root, summary="cp1252 run")
        # A non-ASCII summary (em dash, accented chars) through T6, emitted --json.
        proc = run(
            self.root, "T6", "--agent-run-id", run_id, "--payload-json",
            '{"event_kind":"turn","marker":"open","correlation_id":"t1"}',
            "--summary", "café — naïve résumé", "--json",
            env={"PYTHONIOENCODING": "cp1252"},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)  # must be valid JSON despite the cp1252 stream
        self.assertEqual(payload["status"], "OK")

class EnvCompositionTestPart1:

    def test_child_env_stripped_and_utf8_forced(self) -> None:
        # Exercise the pure composer AND the real spawn path (children.spawn_owned).
        from kaizen_components.orchestration import children

        parent = {
            "ANTHROPIC_API_KEY": "sk-should-not-propagate",
            "ANTHROPIC_AUTH_TOKEN": "tok-should-not-propagate",
            "PYTHONIOENCODING": "cp1252",
            "KEEP_ME": "yes",
        }
        composed = children.compose_child_env(parent)
        self.assertNotIn("ANTHROPIC_API_KEY", composed)
        self.assertNotIn("ANTHROPIC_AUTH_TOKEN", composed)
        self.assertEqual(composed["PYTHONUTF8"], "1")
        self.assertEqual(composed["PYTHONIOENCODING"], "utf-8")
        self.assertEqual(composed["KEEP_ME"], "yes")

    def test_spawned_child_sees_composed_env(self) -> None:
        from kaizen_components.orchestration import children

        os.environ["ANTHROPIC_API_KEY"] = "sk-leak"
        os.environ["ANTHROPIC_AUTH_TOKEN"] = "tok-leak"
        self.addCleanup(os.environ.pop, "ANTHROPIC_API_KEY", None)
        self.addCleanup(os.environ.pop, "ANTHROPIC_AUTH_TOKEN", None)
        script = (
            "import os, json, sys;"
            "sys.stdout.write(json.dumps({"
            "'api': os.environ.get('ANTHROPIC_API_KEY'),"
            "'auth': os.environ.get('ANTHROPIC_AUTH_TOKEN'),"
            "'utf8': os.environ.get('PYTHONUTF8'),"
            "}))"
        )
        child = children.spawn_owned([sys.executable, "-c", script])
        out, _ = child.process.communicate(timeout=30)
        child.release()
        echoed = json.loads(out)
        self.assertIsNone(echoed["api"])
        self.assertIsNone(echoed["auth"])
        self.assertEqual(echoed["utf8"], "1")

class LoopbackAuthTestPart1:

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="kaizen-m1-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.runtime = _runtime_dir(self.root)
        self.server = loopback.LoopbackServer(
            self.root, self.runtime, "secret-token", self._handler
        )
        self.server.start()
        self.addCleanup(self.server.stop)

    @staticmethod
    def _handler(request: dict) -> dict:
        return {"status": "OK", "op": request.get("op")}

    def test_correct_token_accepted(self) -> None:
        resp = loopback.send_request(
            self.root, self.runtime, {"op": "ping", "token": "secret-token"}, timeout=3
        )
        self.assertEqual(resp["status"], "OK")

    def test_wrong_token_rejected(self) -> None:
        resp = loopback.send_request(
            self.root, self.runtime, {"op": "ping", "token": "WRONG"}, timeout=3
        )
        self.assertEqual(resp["code"], "DENIED_LOOPBACK_AUTH")

    def test_fast_request_succeeds_while_long_poll_is_parked(self) -> None:
        # 2026-07-10 fix: the pipe server keeps a spare instance and serves each connection on its
        # own worker thread (socket-path parity). Before it, a parked session/events long-poll (the
        # idle chat pump long-polls back-to-back for up to 25s) held the ONLY pipe instance, so every
        # status/observed/timeline poll flapped DAEMON_UNREACHABLE ("no loopback transport present").
        slow_started = threading.Event()
        release_slow = threading.Event()
        self.addCleanup(release_slow.set)
        base_handler = self._handler

        def handler(request: dict) -> dict:
            if request.get("op") == "slow":
                slow_started.set()
                release_slow.wait(timeout=30.0)  # a parked long-poll
            return base_handler(request)

        self.server.handler = handler
        results: dict[str, dict] = {}

        def call_slow() -> None:
            results["slow"] = loopback.send_request(
                self.root, self.runtime, {"op": "slow", "token": "secret-token"}, timeout=30
            )

        slow_thread = threading.Thread(target=call_slow, daemon=True)
        slow_thread.start()
        self.assertTrue(slow_started.wait(timeout=10.0), "slow request never reached the handler")
        # While the slow handler is PARKED, a second client must still get through immediately.
        fast = loopback.send_request(
            self.root, self.runtime, {"op": "fast", "token": "secret-token"}, timeout=5
        )
        self.assertEqual(fast["status"], "OK")
        self.assertEqual(fast["op"], "fast")
        release_slow.set()
        slow_thread.join(timeout=10.0)
        self.assertFalse(slow_thread.is_alive())
        self.assertEqual(results["slow"]["status"], "OK")

    def test_missing_token_rejected(self) -> None:
        resp = loopback.send_request(
            self.root, self.runtime, {"op": "ping"}, timeout=3
        )
        self.assertEqual(resp["code"], "DENIED_LOOPBACK_AUTH")
