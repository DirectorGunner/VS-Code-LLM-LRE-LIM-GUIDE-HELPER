"""Static test mixins for codex_adapter."""

from __future__ import annotations

from tests._codex_adapter_support import (
    C,
    FAKE_APPROVAL_CMD,
    Path,
    REPO_ROOT,
    allow_all_exec,
    engine,
    exact_allow_for,
    fake_cmd,
    json,
    make_adapter,
    markers,
    mock,
    os,
    policy,
    shutil,
    snapshot,
    tempfile,
    threading,
    wait_for,
)
from kaizen_components.orchestration.adapters.codex_runtime import turns as codex_turns
from tests._fixture_isolation import inherited_test_root
from kaizen_components.workspace_allocation import TEST_RUN_ID_ENV, TEST_TEMP_ROOT_ENV


class VersionGateTestPart1:

    def test_at_floor_orchestrates(self):
        adapter = make_adapter(allow_all_exec(), version="0.130.0")
        try:
            ref = adapter.start_session(cwd=str(REPO_ROOT))
            self.assertFalse(ref["observe_only"], ref)
            self.assertEqual(adapter.server_version, (0, 130, 0))
            self.assertTrue(adapter.capabilities()["orchestrate"])
            # An orchestrate verb succeeds (thread starts).
            out = adapter.start_thread(cwd=str(REPO_ROOT))
            self.assertEqual(out["status"], "OK")
            self.assertTrue(out["thread_id"])
        finally:
            adapter.kill()

    def test_below_floor_is_observe_only_and_refuses_orchestrate(self):
        adapter = make_adapter(engine(), version="0.129.0")
        try:
            ref = adapter.start_session()
            self.assertTrue(ref["observe_only"], ref)
            self.assertFalse(adapter.capabilities()["orchestrate"])
            # Observe API still works.
            caps = adapter.capabilities()
            self.assertEqual(caps["engine"], "codex")
            # Every orchestrate verb refuses with DENIED_CODEX_VERSION.
            for call in (
                lambda: adapter.start_thread(),
                lambda: adapter.start_turn("hi"),
                lambda: adapter.interrupt("t"),
                lambda: adapter.exec_wrapped(["echo", "x"], sandbox_policy={"type": "read-only"}),
                lambda: adapter.resume("thread-x"),
            ):
                with self.assertRaises(C.CodexAdapterError) as ctx:
                    call()
                self.assertEqual(ctx.exception.code, C.DENIED_CODEX_VERSION)
        finally:
            adapter.kill()

    def test_unparseable_user_agent_is_observe_only(self):
        # An empty/garbage version string -> no semver parse -> observe-only.
        self.assertIsNone(C.parse_user_agent_version("no-version-here"))
        self.assertIsNone(C.parse_user_agent_version(None))
        self.assertEqual(C.parse_user_agent_version("x/0.130.0 y"), (0, 130, 0))

class MethodSurfaceTestPart1:

    def test_present_surface_passes(self):
        surface = C.probe_method_surface({"methods": [{"method": m} for m in C.REQUIRED_METHODS]})
        self.assertEqual(surface, set(C.REQUIRED_METHODS))
        C.assert_required_methods(surface)  # no raise

    def test_missing_method_fails(self):
        partial = set(C.REQUIRED_METHODS) - {"thread/shellCommand"}
        surface = C.probe_method_surface({"methods": [{"method": m} for m in partial]})
        with self.assertRaises(C.CodexCapabilityError) as ctx:
            C.assert_required_methods(surface)
        self.assertIn("thread/shellCommand", ctx.exception.missing)

    def test_probe_surface_bare_mapping_shape(self):
        # A bare {method-name: spec} mapping is also parsed.
        surface = C.probe_method_surface({m: {} for m in C.REQUIRED_METHODS})
        self.assertEqual(surface, set(C.REQUIRED_METHODS))

class ApprovalInterceptionTestPart1:

    def _run_turn_and_wait(self, adapter: C.CodexAdapter):
        adapter.start_session(cwd=str(REPO_ROOT))
        adapter.start_thread(cwd=str(REPO_ROOT))
        adapter.start_turn("do the thing")
        # Wait until the turn closes (approval answered -> item/completed -> turn/completed).
        self.assertTrue(wait_for(
            lambda: any(e["event_kind"] == "turn" and e["marker"] in ("close_ok", "close_fail")
                        for e in adapter.test_events),
        ), "turn did not complete")

    def _wire_echo(self, adapter: C.CodexAdapter) -> dict:
        """The fake echoes the WIRE decision it received into the item payload; the adapter's item-close
        event carries it through. This is the wire-vocabulary regression guard: the live server rejects
        approved/denied (P-B), so the fake fails the item unless accept/decline arrived."""
        closes = [e for e in adapter.test_events
                  if e["event_kind"] == "subagent" and e["marker"].startswith("close")]
        self.assertTrue(closes, "an item close event was recorded")
        return closes[-1]["payload"]

    @staticmethod
    def _busy(_action):
        return {
            "status": "DENIED",
            "code": "DENIED_WORKSPACE_WRITER_BUSY",
            "retryable": True,
            "required_action": "wait for the current writer",
        }

    def test_allow_rule_yields_approved(self):
        adapter = make_adapter(exact_allow_for(FAKE_APPROVAL_CMD), scenario="approval")
        try:
            self._run_turn_and_wait(adapter)
        finally:
            adapter.kill()
        appr = [e for e in adapter.test_events if e["event_kind"] == "approval"]
        self.assertTrue(appr, "an approval event was recorded")
        self.assertEqual(appr[0]["marker"], "resolved")
        self.assertEqual(appr[0]["payload"]["decision"], C.DECISION_APPROVED)
        self.assertEqual(appr[0]["payload"]["rule_id"], "r_exact_allow")
        echo = self._wire_echo(adapter)
        self.assertEqual(echo["received_decision"], C.WIRE_ACCEPT)  # vendor verb on the wire
        self.assertTrue(echo["command_run"])

    def test_default_ask_resolved_deny_via_callback(self):
        # Default engine (no rule) => ask; the on_approval resolver returns deny => fake receives decline.
        adapter = make_adapter(engine(), scenario="approval")
        adapter.on_approval(lambda _req: C.DECISION_DENIED)
        try:
            self._run_turn_and_wait(adapter)
        finally:
            adapter.kill()
        appr = [e for e in adapter.test_events if e["event_kind"] == "approval"]
        self.assertTrue(appr)
        self.assertEqual(appr[-1]["marker"], "declined")
        self.assertEqual(appr[-1]["payload"]["decision"], C.DECISION_DENIED)
        echo = self._wire_echo(adapter)
        self.assertEqual(echo["received_decision"], C.WIRE_DECLINE)  # vendor verb on the wire
        self.assertFalse(echo["command_run"])

    def test_default_ask_resolved_approve_via_callback(self):
        adapter = make_adapter(engine(), scenario="approval")
        adapter.on_approval(lambda _req: C.DECISION_APPROVED)
        try:
            self._run_turn_and_wait(adapter)
        finally:
            adapter.kill()
        appr = [e for e in adapter.test_events if e["event_kind"] == "approval"]
        self.assertTrue(appr)
        self.assertEqual(appr[-1]["payload"]["decision"], C.DECISION_APPROVED)

    def test_broker_delegation_is_single_authority_without_adapter_approval_events(self):
        adapter = make_adapter(engine(), scenario="approval")
        direct_c4 = mock.Mock(side_effect=AssertionError("record_ask must be broker-owned"))
        legacy = mock.Mock(side_effect=AssertionError("legacy resolver must be skipped"))
        broker = mock.Mock(return_value=C.DECISION_APPROVED)
        adapter.policy_engine.record_ask = direct_c4
        adapter.on_approval(legacy)
        adapter.set_approval_broker(broker)
        try:
            self._run_turn_and_wait(adapter)
        finally:
            adapter.kill()

        broker.assert_called_once()
        direct_c4.assert_not_called()
        legacy.assert_not_called()
        self.assertFalse(any(event["event_kind"] == "approval" for event in adapter.test_events))
        echo = self._wire_echo(adapter)
        self.assertEqual(echo["received_decision"], C.WIRE_ACCEPT)

    def test_malformed_broker_result_denies_fail_closed(self):
        adapter = make_adapter(engine(), scenario="approval")
        adapter.set_approval_broker(lambda _request: {"decision": C.DECISION_APPROVED})  # type: ignore[arg-type]
        try:
            self._run_turn_and_wait(adapter)
        finally:
            adapter.kill()

        self.assertFalse(any(event["event_kind"] == "approval" for event in adapter.test_events))
        self.assertEqual(self._wire_echo(adapter)["received_decision"], C.WIRE_DECLINE)

    def test_policy_allow_then_guard_denial_returns_vendor_decline(self):
        actions: list[policy.RequestedAction] = []
        adapter = make_adapter(exact_allow_for(FAKE_APPROVAL_CMD), scenario="approval")

        def guard(action):
            actions.append(action)
            return self._busy(action)

        adapter.set_mutation_guard(guard)
        try:
            self._run_turn_and_wait(adapter)
        finally:
            adapter.kill()

        self.assertEqual(len(actions), 1)
        self.assertEqual(actions[0].verb, "exec")
        echo = self._wire_echo(adapter)
        self.assertEqual(echo["received_decision"], C.WIRE_DECLINE)
        self.assertFalse(echo["command_run"])
        declined = [e for e in adapter.test_events
                    if e["event_kind"] == "approval" and e["marker"] == "declined"]
        failed = [e for e in adapter.test_events
                  if e["event_kind"] == "tool_call" and e["marker"] == "close_fail"]
        self.assertEqual(declined[-1]["code"], "DENIED_WORKSPACE_WRITER_BUSY")
        self.assertEqual(failed[-1]["code"], "DENIED_WORKSPACE_WRITER_BUSY")

    def test_human_approval_precedes_single_guard_pass(self):
        order: list[str] = []
        adapter = make_adapter(engine(), scenario="approval")
        adapter.on_approval(lambda _request: order.append("human") or C.DECISION_APPROVED)
        adapter.set_mutation_guard(lambda _action: order.append("guard") or None)
        try:
            self._run_turn_and_wait(adapter)
        finally:
            adapter.kill()

        self.assertEqual(order, ["human", "guard"])
        echo = self._wire_echo(adapter)
        self.assertEqual(echo["received_decision"], C.WIRE_ACCEPT)
        self.assertTrue(echo["command_run"])

    def test_policy_deny_git_push_yields_denied_with_invariant(self):
        # The 'deny' scenario carries a git-push command in the approval params -> INV_GIT_PUSH.
        calls: list[str] = []
        adapter = make_adapter(engine(), scenario="deny")
        adapter.set_mutation_guard(lambda _action: calls.append("guard") or None)
        try:
            self._run_turn_and_wait(adapter)
        finally:
            adapter.kill()
        appr = [e for e in adapter.test_events if e["event_kind"] == "approval"]
        self.assertTrue(appr)
        self.assertEqual(appr[0]["marker"], "declined")
        self.assertEqual(appr[0]["payload"]["decision"], C.DECISION_DENIED)
        self.assertEqual(appr[0]["payload"]["invariant_id"], policy.INV_GIT_PUSH)
        echo = self._wire_echo(adapter)
        self.assertEqual(echo["received_decision"], C.WIRE_DECLINE)
        self.assertFalse(echo["command_run"])
        self.assertEqual(calls, [])

    def test_no_approval_callback_fails_closed_to_deny(self):
        # ask with no on_approval resolver registered => fail-closed deny.
        adapter = make_adapter(engine(), scenario="approval")
        try:
            self._run_turn_and_wait(adapter)
        finally:
            adapter.kill()
        appr = [e for e in adapter.test_events if e["event_kind"] == "approval"]
        self.assertTrue(appr)
        self.assertEqual(appr[-1]["payload"]["decision"], C.DECISION_DENIED)

    def test_two_items_two_independent_decisions(self):
        # Two approval items in one turn => two independent decide() calls. Drive two RequestedActions
        # directly through the engine and assert distinct dedupe keys + independent Decision objects
        # (per-item gating; the fake raises one approval per turn, so the multiplicity is proven at the
        # chokepoint the adapter funnels through).
        eng = engine()
        a1 = policy.RequestedAction(policy.Actor("codex", "s", 1, "tt"), "exec",
                                    command="powershell -Command Set-Content a.txt 1", raw={})
        a2 = policy.RequestedAction(policy.Actor("codex", "s", 1, "tt"), "exec",
                                    command="powershell -Command Set-Content b.txt 2", raw={})
        d1, d2 = eng.decide(a1, 1), eng.decide(a2, 1)
        self.assertNotEqual(a1.dedupe_key(), a2.dedupe_key())
        self.assertIsNot(d1, d2)

class InterruptTestPart1:

    def test_interrupt_closes_turn_and_synthesizes_item_close(self):
        adapter = make_adapter(engine(), scenario="interrupt-hang")
        try:
            adapter.start_session(cwd=str(REPO_ROOT))
            adapter.start_thread(cwd=str(REPO_ROOT))
            out = adapter.start_turn("hang please")
            turn_id = out["turn_id"]
            # Wait until the item span is open (item/started(commandExecution) processed).
            self.assertTrue(wait_for(lambda: any(
                e["event_kind"] == "subagent" and e["marker"] == "open" for e in adapter.test_events)),
                "child item span should open before interrupt")
            adapter.interrupt(turn_id)
            turns = markers(adapter.test_events, "turn")
            subs = markers(adapter.test_events, "subagent")
            self.assertIn("open", [m for m, _c, _p in subs])
            # The open child item span was synthesized-closed as close_canceled.
            self.assertIn("close_canceled", [m for m, _c, _p in subs])
            self.assertTrue(any(p.get("synthesized") for m, _c, p in subs if m == "close_canceled"))
            # The turn closed close_canceled.
            self.assertIn("close_canceled", [m for m, _c, _p in turns])
            # Idle: no open item spans remain and no active turn.
            self.assertEqual(adapter._open_items, set())
            self.assertIsNone(adapter._active_turn)
        finally:
            adapter.kill()

class SecondControllerTestPart1:

    @staticmethod
    def _live_runtime_snapshot() -> tuple[tuple[str, bool, int, int], ...]:
        root = C.RUNTIME_DIR
        if not os.path.lexists(root):
            return ()
        paths = [root, *root.rglob("*")]
        return tuple(
            (
                "." if path == root else path.relative_to(root).as_posix(),
                path.is_dir(),
                path.lstat().st_size,
                path.lstat().st_mtime_ns,
            )
            for path in sorted(paths, key=lambda value: str(value).casefold())
        )

    @staticmethod
    def _live_lease_snapshot() -> tuple[bool, bytes | None, int | None]:
        path = C.RUNTIME_DIR / "codex-leases.json"
        if not path.exists():
            return False, None, None
        return True, path.read_bytes(), path.stat().st_mtime_ns

    def test_default_lease_uses_inherited_run_without_touching_live_runtime(self):
        root = inherited_test_root()
        before = self._live_lease_snapshot()
        adapter = make_adapter(engine())
        expected = root / "runtime" / "orchestration" / "codex-leases.json"
        self.assertEqual(adapter._lease.path, expected)

        owner, reclaimed = adapter._lease.acquire("test-default-lease", os.getpid(), adapter._nonce)
        self.assertIsNone(owner)
        self.assertFalse(reclaimed)
        self.assertTrue(expected.is_file())
        self.assertIn("test-default-lease", json.loads(expected.read_text(encoding="utf-8")))
        self.assertEqual(self._live_lease_snapshot(), before)

    def test_production_default_projects_to_runtime_without_creating_it(self):
        environment = dict(os.environ)
        environment.pop(TEST_RUN_ID_ENV, None)
        environment.pop(TEST_TEMP_ROOT_ENV, None)
        live_lease = C.RUNTIME_DIR / "codex-leases.json"
        before = self._live_lease_snapshot()
        with mock.patch.object(os, "environ", environment):
            adapter = make_adapter(engine())
        self.assertEqual(adapter._lease.path, live_lease)
        self.assertEqual(adapter._schema_runtime_dir(), C.RUNTIME_DIR)
        self.assertEqual(self._live_lease_snapshot(), before)

    def test_invalid_inherited_contexts_deny_before_creation(self):
        root = inherited_test_root()
        run_id = os.environ[TEST_RUN_ID_ENV]
        escaped = root.parent.parent / "escaped" / run_id
        cases = {
            "partial": {TEST_RUN_ID_ENV: run_id},
            "mismatch": {
                TEST_RUN_ID_ENV: "20000101T000000000000Z",
                TEST_TEMP_ROOT_ENV: str(root),
            },
            "escaped": {TEST_RUN_ID_ENV: run_id, TEST_TEMP_ROOT_ENV: str(escaped)},
        }
        for name, values in cases.items():
            environment = dict(os.environ)
            environment.pop(TEST_RUN_ID_ENV, None)
            environment.pop(TEST_TEMP_ROOT_ENV, None)
            environment.update(values)
            with self.subTest(name=name), mock.patch.object(os, "environ", environment):
                with self.assertRaises(RuntimeError):
                    make_adapter(engine())
        self.assertFalse(escaped.exists())

    def test_explicit_lease_path_is_authoritative_with_partial_context(self):
        explicit = inherited_test_root() / "explicit" / "leases.json"
        environment = dict(os.environ)
        environment.pop(TEST_TEMP_ROOT_ENV, None)
        with mock.patch.object(os, "environ", environment):
            adapter = make_adapter(engine(), lease_path=explicit)
        self.assertEqual(adapter._lease.path, explicit)
        self.assertFalse(explicit.exists())
        with self.assertRaises(RuntimeError):
            adapter._schema_runtime_dir()

    def test_default_start_session_uses_deterministic_run_component(self):
        root = inherited_test_root()
        before = self._live_runtime_snapshot()
        adapter = make_adapter(engine())
        runtime = None
        try:
            adapter.start_session(cwd=str(REPO_ROOT))
            runtime = adapter._runtime_dir
            self.assertEqual(runtime.parent, root / "runtime")
            self.assertTrue(runtime.name.startswith("codex-driving-"))
            self.assertEqual(len(runtime.name.removeprefix("codex-driving-")), 6)
            self.assertTrue(runtime.name.removeprefix("codex-driving-").isdigit())
            self.assertEqual(self._live_runtime_snapshot(), before)
        finally:
            cleanup = adapter.kill()
        self.assertEqual(cleanup["status"], "OK")
        self.assertFalse(runtime.exists())
        self.assertEqual(self._live_runtime_snapshot(), before)

    def test_open_routes_schema_and_private_runtime_without_live_tree_changes(self):
        root = inherited_test_root()
        before = self._live_runtime_snapshot()
        policy_snapshot = snapshot("ask")
        adapter = C.CodexAdapter(
            policy_snapshot.build_engine(),
            cmd=fake_cmd(),
            recorder=lambda _event: None,
            logger=lambda _message: None,
            request_timeout=10.0,
            approval_timeout=10.0,
            turn_timeout=10.0,
        )
        captured: list[Path] = []
        original_probe = codex_turns.schema_capabilities_from_installed

        def probe(command, *, runtime_dir=None, timeout=30.0):
            captured.append(Path(runtime_dir))
            return original_probe(command, runtime_dir=runtime_dir, timeout=timeout)

        runtime = None
        try:
            with mock.patch.object(codex_turns, "schema_capabilities_from_installed", side_effect=probe):
                opened = adapter.open(
                    {
                        "model": "gpt-fake",
                        "reasoning_effort": "medium",
                        "permission_mode": "ask",
                        "auth_mode": "subscription",
                    },
                    policy_snapshot,
                )
            self.assertEqual(opened["status"], "OK")
            self.assertEqual(captured, [root / "runtime" / "orchestration" / "schema-probe"])
            runtime = adapter._runtime_dir
            self.assertEqual(runtime.parent, root / "runtime")
            self.assertEqual(self._live_runtime_snapshot(), before)
        finally:
            cleanup = adapter.kill()
        self.assertEqual(cleanup["status"], "OK")
        self.assertFalse(runtime.exists())
        self.assertEqual(self._live_runtime_snapshot(), before)

    def _lease_path(self) -> Path:
        work = inherited_test_root()
        work.mkdir(parents=True, exist_ok=True)
        d = Path(tempfile.mkdtemp(prefix="codex-lease-", dir=work))
        self.addCleanup(shutil.rmtree, d)
        return d / "codex-leases.json"

    def test_live_foreign_owner_refuses_resume(self):
        lease = self._lease_path()
        # A live pid (THIS process) + a nonce that is not the adapter's.
        lease.write_text(json.dumps({"thread-live": {"pid": os.getpid(), "nonce": "foreign-nonce"}}),
                         encoding="utf-8")
        adapter = make_adapter(engine(), lease_path=lease)
        try:
            adapter.start_session()
            with self.assertRaises(C.CodexAdapterError) as ctx:
                adapter.resume("thread-live")
            self.assertEqual(ctx.exception.code, C.DENIED_THREAD_LEASED)
        finally:
            adapter.kill()

    def test_competing_acquires_are_atomic_and_exactly_one_owner_wins(self):
        lease = self._lease_path()
        registries = [C._LeaseRegistry(lease), C._LeaseRegistry(lease)]
        barrier = threading.Barrier(2)
        results: list[tuple[str, tuple[dict | None, bool]]] = []
        failures: list[BaseException] = []

        def acquire(index: int) -> None:
            try:
                nonce = f"owner-{index}"
                barrier.wait()
                results.append((nonce, registries[index].acquire("thread-race", os.getpid(), nonce)))
            except BaseException as error:  # surface worker failures on the main test thread
                failures.append(error)

        workers = [threading.Thread(target=acquire, args=(index,)) for index in range(2)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(5.0)
            self.assertFalse(worker.is_alive(), "lease contender did not finish")
        if failures:
            raise failures[0]

        winners = [(nonce, outcome) for nonce, outcome in results if outcome[0] is None]
        refused = [(nonce, outcome) for nonce, outcome in results if outcome[0] is not None]
        self.assertEqual(len(winners), 1, results)
        self.assertEqual(len(refused), 1, results)
        stored = json.loads(lease.read_text(encoding="utf-8"))["thread-race"]
        self.assertEqual(stored, {"pid": os.getpid(), "nonce": winners[0][0]})
        self.assertEqual(refused[0][1][0], stored)

    def test_dead_owner_is_reclaimed(self):
        lease = self._lease_path()
        # A dead pid (999999) -> the lease is reclaimable.
        lease.write_text(json.dumps({"thread-dead": {"pid": 999999, "nonce": "old-nonce"}}),
                         encoding="utf-8")
        adapter = make_adapter(engine(), lease_path=lease)
        try:
            adapter.start_session()
            out = adapter.resume("thread-dead")
            self.assertEqual(out["status"], "OK")
            self.assertTrue(out["reclaimed"])
            # The lease is now held by this adapter's pid.
            data = json.loads(lease.read_text(encoding="utf-8"))
            self.assertEqual(data["thread-dead"]["pid"], os.getpid())
        finally:
            adapter.kill()

    def test_lease_released_on_kill(self):
        lease = self._lease_path()
        adapter = make_adapter(engine(), lease_path=lease)
        adapter.start_session()
        adapter.start_thread()  # acquires a lease for the fake thread id
        data = json.loads(lease.read_text(encoding="utf-8"))
        self.assertIn(adapter.thread_id, data)
        adapter.kill()
        data_after = json.loads(lease.read_text(encoding="utf-8"))
        self.assertNotIn(adapter.thread_id, data_after)  # released on kill

    def test_resume_rpc_failure_releases_newly_claimed_lease(self):
        lease = self._lease_path()
        adapter = make_adapter(engine(), lease_path=lease)
        try:
            adapter.start_session()
            assert adapter._rpc is not None
            with mock.patch.object(adapter._rpc, "request", side_effect=RuntimeError("resume failed")):
                with self.assertRaisesRegex(RuntimeError, "resume failed"):
                    adapter.resume("thread-failed")
            registry = json.loads(lease.read_text(encoding="utf-8")) if lease.is_file() else {}
            self.assertNotIn("thread-failed", registry)
            self.assertIsNone(adapter._leased_thread)
        finally:
            adapter.kill()
