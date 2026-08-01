"""Static test mixins for tool_gateway."""

from __future__ import annotations

from tests._tool_gateway_support import (
    BrokerApprovalResult,
    PROPOSE_CHANGES,
    RUN_PROCESS,
    SEARCH_TEXT,
    WorkspaceProposalExecutor,
    children,
    io,
    mock,
    policy,
    subprocess,
    sys,
    threading,
    time,
)
class ToolGatewayTestPart2:

    def test_uncertain_process_kill_remains_registered_fail_closed(self) -> None:
        class Process:
            stdout = io.StringIO("")
            stderr = io.StringIO("")
            stdin = None
            returncode = None

            @staticmethod
            def wait(timeout=None):
                time.sleep(0.1)
                raise subprocess.TimeoutExpired("fake", timeout)

            @staticmethod
            def poll():
                return None

        class Child:
            pid = 42
            process = Process()

            @staticmethod
            def poll():
                return None

            @staticmethod
            def kill_tree(timeout=5.0):
                raise RuntimeError("termination unproven")

            @staticmethod
            def release():
                raise AssertionError("live child cannot release")

        gateway = self.gateway(spawner=lambda *_args, **_kwargs: Child())
        result: dict[str, object] = {}
        thread = threading.Thread(target=lambda: result.update(gateway.execute(
            RUN_PROCESS,
            {"executable": "fake.exe", "timeout_ms": 1_000},
            self.context,
        )))
        thread.start()
        for _attempt in range(100):
            with gateway._active_lock:
                if gateway._active_processes:
                    break
            time.sleep(0.01)
        else:
            self.fail("fake child was not registered before cancellation")
        canceled = gateway.cancel_active_processes(0.5)
        thread.join(timeout=2.0)
        self.assertFalse(canceled["termination_proven"])
        self.assertEqual(canceled["active_count"], 1)
        self.assertEqual(result["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")

    def test_process_output_flood_is_drained_with_one_total_retention_cap(self) -> None:
        script = "import os;os.write(1,b'o'*1048576);os.write(2,b'e'*1048576)"
        result = self.gateway().execute(
            RUN_PROCESS,
            {"executable": sys.executable, "argv": ["-c", script], "timeout_ms": 10_000},
            self.context,
        )
        self.assertEqual(result["status"], "OK")
        retained = len(result["result"]["stdout"].encode("utf-8")) \
            + len(result["result"]["stderr"].encode("utf-8"))
        self.assertLessEqual(retained, 256 * 1024)
        self.assertTrue(result["result"]["truncated"])

    def test_catastrophic_regex_is_killed_by_isolated_timeout(self) -> None:
        (self.root / "catastrophic.txt").write_text("a" * 200_000 + "!", encoding="utf-8")
        result = self.gateway().execute(
            SEARCH_TEXT,
            {"query": "(a+)+$", "mode": "regex", "path": "catastrophic.txt"},
            self.context,
        )
        self.assertEqual(result["code"], "DENIED_TOOL_REGEX_TIMEOUT")
        self.assertFalse(result["fatal"])

    def test_process_ask_rejection_is_recoverable_and_never_spawns(self) -> None:
        spawner = mock.Mock(side_effect=AssertionError("must not spawn"))
        result = self.gateway(policy.ASK, approval_broker=lambda _request: "denied", spawner=spawner).execute(
            RUN_PROCESS,
            {"executable": sys.executable, "argv": ["-V"]},
            self.context,
        )
        self.assertEqual(result["code"], "DENIED_TOOL_REJECTED")
        self.assertFalse(result["fatal"])
        spawner.assert_not_called()

    def test_process_ask_broker_precedes_mutation_guard(self) -> None:
        order: list[str] = []

        def broker(_request):
            order.append("broker")
            return "approved"

        def guard(_action):
            order.append("guard")
            return None

        result = self.gateway(policy.ASK, approval_broker=broker, mutation_guard=guard).execute(
            RUN_PROCESS,
            {"executable": sys.executable, "argv": ["-c", "print('ok')"]},
            self.context,
        )
        self.assertEqual(result["status"], "OK")
        self.assertEqual(order, ["broker", "guard"])

    def test_real_policy_process_matrix_requires_approval_except_explicit_full(self) -> None:
        command = {
            "executable": sys.executable,
            "argv": ["-c", "print('matrix-ok')"],
            "cwd": ".",
            "timeout_ms": 10_000,
        }
        for mode in ("plan", "ask", "agent", "full"):
            with self.subTest(mode=mode):
                broker = mock.Mock(return_value="approved")
                spawned: list[list[str]] = []

                def spawn(argv, **kwargs):
                    spawned.append(list(argv))
                    return children.spawn_owned(argv, **kwargs)

                result = self.policy_gateway(mode, approval_broker=broker, spawner=spawn).execute(
                    RUN_PROCESS, command, self.context,
                )
                if mode == "plan":
                    self.assertEqual(result["code"], "MODE_CEILING:exec")
                    self.assertEqual(spawned, [])
                    broker.assert_not_called()
                    continue
                self.assertEqual(result["status"], "OK")
                self.assertEqual(result["result"]["effects_unknown"], True)
                self.assertEqual(spawned, [[sys.executable, "-c", "print('matrix-ok')"]])
                if mode in ("ask", "agent"):
                    broker.assert_called_once()
                    self.assertEqual(result["result"]["policy_decision"], "ask")
                else:
                    broker.assert_not_called()
                    self.assertEqual(result["result"]["policy_decision"], "allow")

    def test_real_policy_ask_and_agent_fail_closed_without_explicit_approval(self) -> None:
        for mode in ("ask", "agent"):
            with self.subTest(mode=mode):
                spawner = mock.Mock(side_effect=AssertionError("must not spawn"))
                result = self.policy_gateway(mode, spawner=spawner).execute(
                    RUN_PROCESS, {"executable": sys.executable, "argv": ["-V"]}, self.context,
                )
                self.assertEqual(result["code"], "ERROR_TOOL_APPROVAL_TRANSPORT")
                self.assertTrue(result["fatal"])
                spawner.assert_not_called()

    def test_real_full_policy_invariant_denies_direct_argv_git_push_before_spawn(self) -> None:
        broker = mock.Mock(side_effect=AssertionError("invariant must not broker"))
        spawner = mock.Mock(side_effect=AssertionError("invariant must not spawn"))
        result = self.policy_gateway("full", approval_broker=broker, spawner=spawner).execute(
            RUN_PROCESS,
            {"executable": "git", "argv": ["push", "origin", "main"], "cwd": ".", "timeout_ms": 5_000},
            self.context,
        )
        self.assertEqual(result["code"], policy.INV_GIT_PUSH)
        self.assertFalse(result["fatal"])
        broker.assert_not_called()
        spawner.assert_not_called()

    @staticmethod
    def apply_proposal(root: Path, value) -> dict[str, object]:
        """Minimal non-authoritative applier used only to prove whole-request broker ordering and preservation of create/modify/delete/rename kinds."""
        for change in value["changes"]:
            target = root / change["path"]
            if change["kind"] == "delete":
                target.unlink()
            elif change["kind"] == "rename":
                source = root / change["old_path"]
                source.rename(target)
                if "content" in change:
                    target.write_text(change["content"], encoding="utf-8")
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(change["content"], encoding="utf-8")
        return {"status": "OK"}

    def test_whole_request_proposal_broker_precedes_apply_and_preserves_all_kinds(self) -> None:
        (self.root / "modify.txt").write_text("before", encoding="utf-8")
        (self.root / "delete.txt").write_text("delete", encoding="utf-8")
        (self.root / "old.txt").write_text("old", encoding="utf-8")
        captured: dict[str, object] = {}

        def broker(request):
            captured.update(request)
            self.assertFalse((self.root / "create.txt").exists())
            return BrokerApprovalResult(
                "approved",
                updated_input=request["diff_request"]["updated_input"],
                post_apply=lambda: {"status": "OK", "partial_apply": False, "mismatches": []},
            )

        proposal = {
            "summary": "all kinds",
            "changes": [
                {"kind": "create", "path": "create.txt", "content": "new"},
                {"kind": "modify", "path": "modify.txt", "content": "after"},
                {"kind": "delete", "path": "delete.txt"},
                {"kind": "rename", "old_path": "old.txt", "path": "renamed.txt"},
            ],
        }
        result = self.gateway(
            approval_broker=broker,
            proposal_executor=lambda value: self.apply_proposal(self.root, value),
        ).execute(PROPOSE_CHANGES, proposal, self.context)
        self.assertEqual(result["status"], "OK")
        self.assertTrue(result["result"]["applied"])
        self.assertEqual((self.root / "create.txt").read_text(encoding="utf-8"), "new")
        self.assertEqual((self.root / "modify.txt").read_text(encoding="utf-8"), "after")
        self.assertFalse((self.root / "delete.txt").exists())
        self.assertEqual((self.root / "renamed.txt").read_text(encoding="utf-8"), "old")
        self.assertTrue(captured["negotiated"])
        diff = captured["diff_request"]["changes"]
        self.assertEqual({item["kind"] for item in diff}, {"create", "modify", "delete", "rename"})
        self.assertIn("proposed_content", diff[0])

    def test_proposal_rejection_is_recoverable_and_never_mutates(self) -> None:
        executor = mock.Mock(side_effect=AssertionError("must not execute"))
        result = self.gateway(
            approval_broker=lambda _request: "denied",
            proposal_executor=executor,
        ).execute(
            PROPOSE_CHANGES,
            {"changes": [{"kind": "create", "path": "never.txt", "content": "x"}]},
            self.context,
        )
        self.assertEqual(result["code"], "DENIED_TOOL_REJECTED")
        self.assertFalse(result["fatal"])
        self.assertFalse((self.root / "never.txt").exists())
        executor.assert_not_called()

    def test_shared_executor_stale_race_runs_broker_cleanup_but_reports_zero_apply_mutation(self) -> None:
        target = self.root / "race.txt"
        target.write_text("approved-base", encoding="utf-8")
        audit = mock.Mock(return_value={
            "status": "DENIED",
            "partial_apply": False,
            "mismatches": [{"path": "race.txt", "reason": "audit_expected_proposed"}],
        })

        def broker(request):
            target.write_text("changed-after-preview", encoding="utf-8")
            return BrokerApprovalResult(
                "approved",
                updated_input=request["diff_request"]["updated_input"],
                post_apply=audit,
            )

        result = self.gateway(
            approval_broker=broker,
            proposal_executor=WorkspaceProposalExecutor(self.root),
        ).execute(
            PROPOSE_CHANGES,
            {"changes": [{"kind": "modify", "path": "race.txt", "content": "proposed"}]},
            self.context,
        )

        self.assertEqual(result["code"], "DENIED_APPROVAL_STALE_RERUN_REQUIRED")
        self.assertTrue(result["fatal"])
        self.assertEqual(result["apply_extent"], "none")
        self.assertFalse(result["partial_apply"])
        self.assertEqual(result["mismatches"][0]["path"], "race.txt")
        self.assertEqual(target.read_text(encoding="utf-8"), "changed-after-preview")
        audit.assert_called_once_with()

    def test_preapply_denial_remains_none_when_post_state_is_externally_uncertain(self) -> None:
        class Prepared:
            baselines = ()

            @staticmethod
            def apply(_approved):
                raise AssertionError("preapply denial must not execute")

        class Executor:
            @staticmethod
            def prepare(_proposal):
                return Prepared()

        result = self.gateway(
            approval_broker=lambda request: BrokerApprovalResult(
                "approved",
                updated_input=request["diff_request"]["updated_input"],
                post_apply=lambda: {
                    "status": "DENIED", "apply_extent": "uncertain", "partial_apply": True,
                    "mismatches": [{"path": "", "reason": "apply_outcome_uncertain"}],
                },
            ),
            mutation_guard=lambda _action: {
                "status": "DENIED", "code": "DENIED_WORKSPACE_RECOVERY_REQUIRED",
                "required_action": "retry after the active writer finishes",
            },
            proposal_executor=Executor(),
        ).execute(
            PROPOSE_CHANGES,
            {"changes": [{"kind": "create", "path": "external.txt", "content": "x"}]},
            self.context,
        )

        self.assertEqual(result["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
        self.assertEqual(result["apply_extent"], "none")
        self.assertFalse(result["partial_apply"])
        self.assertTrue(result["mismatch_evidence_uncertain"])

    def test_prepared_stale_denial_remains_none_when_post_state_is_externally_uncertain(self) -> None:
        class Prepared:
            baselines = ()

            @staticmethod
            def apply(_approved):
                return {
                    "status": "DENIED",
                    "code": "DENIED_APPROVAL_STALE_RERUN_REQUIRED",
                    "partial_apply": False,
                    "mismatches": [{"path": "stale.txt", "reason": "approved_base_changed"}],
                }

        class Executor:
            @staticmethod
            def prepare(_proposal):
                return Prepared()

        result = self.gateway(
            approval_broker=lambda request: BrokerApprovalResult(
                "approved",
                updated_input=request["diff_request"]["updated_input"],
                post_apply=lambda: {
                    "status": "DENIED", "apply_extent": "uncertain", "partial_apply": True,
                    "mismatches": [{
                        "path": "stale.txt", "reason": "final_state_mismatch",
                        "expected_exists": True, "actual_exists": True,
                        "expected_sha256": "a" * 64, "actual_sha256": "b" * 64,
                    }],
                },
            ),
            proposal_executor=Executor(),
        ).execute(
            PROPOSE_CHANGES,
            {"changes": [{"kind": "create", "path": "stale.txt", "content": "x"}]},
            self.context,
        )

        self.assertEqual(result["code"], "DENIED_APPROVAL_STALE_RERUN_REQUIRED")
        self.assertEqual(result["apply_extent"], "none")
        self.assertFalse(result["partial_apply"])
        self.assertTrue(result["mismatch_evidence_uncertain"])

    def test_apply_recovery_factory_snapshots_only_after_mutation_guard(self) -> None:
        order: list[str] = []

        def guard(_action):
            order.append("guard")
            return None

        def factory():
            self.assertEqual(order, ["guard"])
            order.append("factory")

            def persist(state):
                order.append("clear" if state is None else str(state["phase"]))
                return True

            return persist

        result = self.gateway(
            approval_broker=lambda request: BrokerApprovalResult(
                "approved",
                updated_input=request["diff_request"]["updated_input"],
                post_apply=lambda: {"status": "OK", "partial_apply": False, "mismatches": []},
            ),
            mutation_guard=guard,
            proposal_executor=WorkspaceProposalExecutor(self.root),
            recovery_callback_factory=factory,
        ).execute(
            PROPOSE_CHANGES,
            {"changes": [{"kind": "create", "path": "captured.txt", "content": "safe"}]},
            self.context,
        )

        self.assertEqual(result["status"], "OK", result)
        self.assertEqual(order, ["guard", "factory", "staging", "mutating", "clear"])
        self.assertEqual((self.root / "captured.txt").read_text(encoding="utf-8"), "safe")
