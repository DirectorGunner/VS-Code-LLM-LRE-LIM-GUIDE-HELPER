"""Static test mixins for supervisor."""

from __future__ import annotations

from tests._supervisor_support import (
    OwnershipRegistry,
    Path,
    WorkspaceProposalExecutor,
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
class OwnershipRegistryAtomicityTestPart3:

    def test_registry_and_executor_concurrency_has_one_authority_first_lock_order(self) -> None:
        root = self.root / "lock-order"
        root.mkdir()
        registry = OwnershipRegistry(_runtime_dir(root) / "owned_runs.json", workspace_root=root)
        lease = WorkspaceWriterLease(
            registry, pid=os.getpid(), nonce="first", clock=lambda: "t1", workspace_root=root,
        )
        claim, _ = lease.acquire("plan")
        executor = WorkspaceProposalExecutor(
            root,
            recovery_callback=lambda state: lease.set_apply_recovery(claim.claim_id, state),
            path_authority=registry.authority,
        )
        barrier = threading.Barrier(3)
        errors: list[BaseException] = []

        def apply() -> None:
            try:
                barrier.wait()
                proposal = {"changes": [
                    {"kind": "create", "path": "target.txt", "content": "final"},
                ]}
                result = executor.prepare(proposal).apply(proposal)
                if result.get("status") != "OK":
                    raise AssertionError(result)
            except BaseException as error:  # noqa: BLE001 -- thread failures reach the test
                errors.append(error)

        def update_registry() -> None:
            try:
                barrier.wait()
                for index in range(20):
                    registry.record_run(f"parallel-{index}", pid=9000 + index, nonce="n")
            except BaseException as error:  # noqa: BLE001 -- thread failures reach the test
                errors.append(error)

        threads = [threading.Thread(target=apply), threading.Thread(target=update_registry)]
        for thread in threads:
            thread.start()
        barrier.wait()
        for thread in threads:
            thread.join(timeout=10)
        try:
            self.assertTrue(all(not thread.is_alive() for thread in threads), "authority lock deadlock")
            self.assertEqual(errors, [])
        finally:
            executor.close()
            registry.close()

class BoundedResponseProducerTestPart1:

    @staticmethod
    def _event(sequence_no: int, body: str) -> dict:
        return {
            "sequence_no": sequence_no, "event_kind": "chat_message", "marker": "point",
            "summary": "message", "correlation_id": None, "code": None, "body": body,
        }

    def test_single_legacy_oversize_event_advances_with_omitted_body(self) -> None:
        from kaizen_components.orchestration.supervisor import Supervisor

        sup = Supervisor()
        payload = sup._events_payload(
            "ar_legacy", [self._event(1, "x" * loopback._MAX_LINE_BYTES)], 0,
            False, None, controller="observed",
        )
        self.assertLessEqual(sup._response_bytes(payload), loopback._MAX_LINE_BYTES - 4096)
        self.assertEqual(payload["cursor"], 1)
        self.assertTrue(payload["events"][0]["body_omitted"])
        self.assertEqual(payload["events"][0]["body_omission_code"], "PAYLOAD_TOO_LARGE")

    def test_many_events_batch_gaplessly_below_frame(self) -> None:
        from kaizen_components.orchestration.supervisor import Supervisor

        sup = Supervisor()
        events = [self._event(index, "x" * 100_000) for index in range(1, 21)]
        first = sup._events_payload("ar_many", events, 0, False, None, controller="observed")
        self.assertLessEqual(sup._response_bytes(first), loopback._MAX_LINE_BYTES - 4096)
        self.assertTrue(first["truncated"])
        self.assertEqual(
            [event["sequence_no"] for event in first["events"]],
            list(range(1, first["cursor"] + 1)),
        )
        remaining = [event for event in events if event["sequence_no"] > first["cursor"]]
        second = sup._events_payload(
            "ar_many", remaining, first["cursor"], False, None, controller="observed",
        )
        self.assertEqual(second["events"][0]["sequence_no"], first["cursor"] + 1)
        self.assertLessEqual(sup._response_bytes(second), loopback._MAX_LINE_BYTES - 4096)

class DrivenShutdownRecoveryTestPart1:

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="kaizen-shutdown-recovery-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def test_unproved_driven_child_is_retained_and_counted_until_retry(self) -> None:
        from kaizen_components.orchestration.session_drive import DrivenSession

        supervisor = supervisor_module.Supervisor(self.root)
        session = DrivenSession("session-retained", "run-retained", object(), "claude", 30.0, permission_mode="ask")
        claim, denial = supervisor._acquire_writer_claim("ask", session_id=session.session_id, agent_run_id=session.agent_run_id)
        self.assertIsNone(denial)
        self.assertIsNotNone(claim)
        session.set_writer_claim(claim.claim_id)
        supervisor._driven[session.agent_run_id] = session
        supervisor._record_ownership(session.agent_run_id)
        try:
            with mock.patch.object(supervisor, "_kill_adapter_proven", side_effect=(False, True)), mock.patch.object(supervisor, "_safe_reduce", return_value={"terminal": True}), mock.patch.object(supervisor, "_reconcile_approval_orphans", return_value=True), mock.patch.object(supervisor, "_cleanup_vendor_runtime") as cleanup, mock.patch.object(supervisor, "_unregister_session_policy_gate") as unregister, mock.patch("kaizen_components.db.fetch_one", return_value=(0, 0, 0)):
                self.assertFalse(supervisor._shutdown_driven())
                self.assertIs(supervisor._get_driven(session.agent_run_id), session)
                self.assertTrue(supervisor._writer_lease.active)
                self.assertIn(session.agent_run_id, supervisor._ownership_registry.runs())
                cleanup.assert_not_called()
                unregister.assert_not_called()
                retained = supervisor._shutdown_proof(cleanup_proven=False)
                self.assertEqual(retained["owned_children"], 1)
                self.assertFalse(retained["children_clean"])

                self.assertTrue(supervisor._shutdown_driven())
                self.assertIsNone(supervisor._get_driven(session.agent_run_id))
                self.assertFalse(supervisor._writer_lease.active)
                self.assertNotIn(session.agent_run_id, supervisor._ownership_registry.runs())
                cleanup.assert_called_once_with(session.adapter)
                unregister.assert_called_once_with(session.agent_run_id)
                cleared = supervisor._shutdown_proof(cleanup_proven=True)
                self.assertEqual(cleared["owned_children"], 0)
                self.assertTrue(cleared["children_clean"])
        finally:
            supervisor._ownership_registry.close()

class CrashSweepTestPart1:

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="kaizen-m1-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        rc, _ = kaizen(self.root, "K1")
        self.assertEqual(rc, 0)

    def test_dead_owner_run_force_finalized(self) -> None:
        run_id = _open_run(self.root)
        # A dangling child span must be force-closed over immutable history.
        rc, _ = kaizen(self.root, "T6", "--agent-run-id", run_id, "--payload-json",
                       '{"event_kind":"subagent","marker":"open","correlation_id":"child1"}',
                       "--summary", "spawn child")
        self.assertEqual(rc, 0)
        # Record a dead owner (pid absent + nonce that is not the booting daemon's).
        ownership = _runtime_dir(self.root) / "owned_runs.json"
        ownership.write_text(
            json.dumps({run_id: {"pid": 999999, "nonce": "deadnonce000"}}), encoding="utf-8"
        )
        proc = run(self.root, "daemon", "run", "--exit-after-boot", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertIn(run_id, payload["swept"]["finalized"])
        # T7 now reports a terminal run whose immutable history still holds the dangling child.
        rc, inspect = kaizen(self.root, "T7", "--agent-run-id", run_id)
        self.assertEqual(rc, 0)
        state = inspect["state"]
        self.assertTrue(state["terminal"])
        self.assertEqual(state["terminal_state"], "failure")  # canceled is a non-success finalize
        self.assertEqual(state["open_children"], ["child1"])

    def test_live_owner_not_swept(self) -> None:
        # False-orphan guard (ledger #10): an owner whose pid is THIS live process (and a
        # nonce that is not the daemon's) must not be swept while alive.
        run_id = _open_run(self.root)
        ownership = _runtime_dir(self.root) / "owned_runs.json"
        ownership.write_text(
            json.dumps({run_id: {"pid": os.getpid(), "nonce": "someothernonce"}}), encoding="utf-8"
        )
        proc = run(self.root, "daemon", "run", "--exit-after-boot", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertNotIn(run_id, payload["swept"]["finalized"])
        rc, inspect = kaizen(self.root, "T7", "--agent-run-id", run_id)
        self.assertFalse(inspect["state"]["terminal"])

    def test_boot_surface_has_no_git_worktree_mutation(self) -> None:
        sentinel_dir = self.root / "git-sentinel"
        sentinel_dir.mkdir()
        invoked = sentinel_dir / "git-invoked.txt"
        posix_git = sentinel_dir / "git"
        posix_git.write_text(
            f"#!{sys.executable}\nfrom pathlib import Path\nPath(__file__).with_name('git-invoked.txt').write_text('invoked', encoding='utf-8')\nraise SystemExit(97)\n",
            encoding="utf-8",
        )
        posix_git.chmod(0o700)
        (sentinel_dir / "git.cmd").write_text(
            '@echo off\r\necho invoked>"%~dp0git-invoked.txt"\r\nexit /b 97\r\n',
            encoding="utf-8",
        )
        traces = (self.root / "git.trace", self.root / "git-trace2.jsonl")
        proc = run(
            self.root, "daemon", "run", "--exit-after-boot", "--json",
            env={
                "PATH": str(sentinel_dir) + os.pathsep + os.environ.get("PATH", ""),
                "GIT_TRACE": str(traces[0]),
                "GIT_TRACE2_EVENT": str(traces[1]),
            },
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse(invoked.exists(), invoked.read_text(encoding="utf-8", errors="replace") if invoked.exists() else "")
        self.assertFalse(any(path.exists() for path in traces), {path.name: path.read_text(encoding="utf-8", errors="replace") for path in traces if path.exists()})

    def test_invalid_daemon_workspace_root_is_structured_and_creates_no_target_runtime(self) -> None:
        missing = self.root / "missing-workspace"
        proc = run(
            self.root, "daemon", "run", "--workspace-root", str(missing),
            "--exit-after-boot", "--json",
        )
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertEqual(json.loads(proc.stderr)["code"], "DENIED_WORKSPACE_ROOT_INVALID")
        self.assertFalse(missing.exists())

        relative = run(
            self.root, "daemon", "run", "--workspace-root", "relative-workspace",
            "--exit-after-boot", "--json",
        )
        self.assertEqual(relative.returncode, 2, relative.stderr)
        self.assertEqual(json.loads(relative.stderr)["code"], "DENIED_WORKSPACE_ROOT_INVALID")

class ConfiguredMasterLifecycleTestPart1:

    def test_positive_start_echo_and_shutdown_release_distinct_roots(self) -> None:
        out = self.drive(
            "from pathlib import Path\n"
            "base=Path(os.environ['KAIZEN_REPO_ROOT']).resolve()/'configured-master-lifecycle'; base.mkdir(); master=base/'master'; workspace=base/'workspace'; master.mkdir(); workspace.mkdir()\n"
            "sup=Supervisor(repo_root=master,workspace_root=workspace); install_factory(sup,scripted_provider([final_reply('done')]))\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'hi','workspace_root':str(workspace.resolve())}}); idle=wait_idle(sup,start['agent_run_id']) is not None; close=sup._handle_control({'op':'session/close','args':{'agent_run_id':start['agent_run_id']}}); sup.shutdown()\n"
            "master_moved=base/'master-moved'; workspace_moved=base/'workspace-moved'; master.rename(master_moved); master_moved.rename(master); workspace.rename(workspace_moved); workspace_moved.rename(workspace)\n"
            "out={'status':start['status'],'echo':start['workspace_root'],'expected':str(workspace.resolve()),'idle':idle,'close':close['status'],'roundtrips':[master.is_dir(),workspace.is_dir()]}\n"
        )
        self.assertEqual(out["status"], "OK")
        self.assertEqual(out["echo"], out["expected"])
        self.assertTrue(out["idle"])
        self.assertEqual(out["close"], "OK")
        self.assertEqual(out["roundtrips"], [True, True])
