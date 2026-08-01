"""Static test mixins for claude_sdk_adapter."""

from __future__ import annotations

import os
import unittest

from tests._claude_sdk_adapter_support import (
    ClaudeSdkAdapter,
    ClaudeSdkAdapterError,
    FAKE,
    WorkspaceProposalExecutor,
    json,
    mock,
    policy,
    sys,
    time,
)
class ClaudeSdkAdapterTestPart5:

    def test_read_card_metadata_retains_only_reproducible_locator_and_hash(self) -> None:
        opened = self.adapter._safe_tool_metadata({
            "tool_call_id": "tool-read-1",
            "name": "kaizen_read_file",
            "input": {
                "path": "te-context.txt", "start_line": 1, "end_line": 2,
                "max_bytes": 4096, "unexpected": "drop me",
            },
        })
        closed = self.adapter._safe_tool_result_metadata({
            "status": "OK",
            "result": {
                "path": "te-context.txt", "sha256": "a" * 64, "text": "private file text",
                "start_line": 1, "end_line": 2, "total_lines": 2, "truncated": False,
            },
        })
        self.assertEqual(opened, {
            "name": "kaizen_read_file", "tool_call_id": "tool-read-1", "path": "te-context.txt",
            "start_line": 1, "end_line": 2, "max_bytes": 4096,
        })
        self.assertEqual(closed, {
            "path": "te-context.txt", "sha256": "a" * 64, "start_line": 1,
            "end_line": 2, "total_lines": 2, "truncated": False,
        })
        self.assertNotIn("text", closed)

    def test_budget_exhaustion_and_reported_overrun_are_terminal(self) -> None:
        self.open()
        self.adapter._active_turn = "ct-budget"
        self.adapter._tool_call_ids.add("tool-from-budget-turn")
        exhausted_journal_id = self.stage_result_message(num_turns=8, subtype="error_max_turns")
        self.adapter._handle_event({
            "event": "turn.result", "session_id": self.adapter._worker_session_id,
            "turn_id": "ct-budget", "seq": 1,
            "body": {"journal_id": exhausted_journal_id, "subtype": "error_max_turns", "ok": False,
                     "code": "MODEL_CALL_BUDGET_EXHAUSTED", "num_turns": 8, "fatal": True},
        })
        exhausted = self.adapter._turn_result
        self.assertIsNotNone(exhausted)
        self.assertTrue(exhausted.fatal)
        self.assertEqual(exhausted.error_code, "MODEL_CALL_BUDGET_EXHAUSTED")
        self.assertEqual(self.adapter._tool_call_ids, set())

        self.adapter._active_turn = "ct-overrun"
        self.adapter._turn_result = None
        overrun_journal_id = self.stage_result_message(num_turns=9, result="must not survive")
        self.adapter._handle_event({
            "event": "turn.result", "session_id": self.adapter._worker_session_id,
            "turn_id": "ct-overrun", "seq": 1,
            "body": {"journal_id": overrun_journal_id, "subtype": "success", "ok": True, "num_turns": 9},
        })
        overrun = self.adapter._turn_result
        self.assertIsNotNone(overrun)
        self.assertTrue(overrun.fatal)
        self.assertEqual(overrun.error_code, "MODEL_CALL_BUDGET_EXHAUSTED")
        self.assertIsNone(overrun.final_text)

    def test_transition_source_is_deterministic_for_exact_retry(self) -> None:
        payload = b"{}"
        ack = self.model_io.prepare_outbound(
            session_id="as-test", agent_run_id="ar-test", source_event_id="transition-retry",
            boundary_kind="callback_output", payload=payload, turn_id="ct-retry",
        )
        first = self.adapter._transition_outbound(ack, "accepted")
        second = self.adapter._transition_outbound(ack, "accepted")
        self.assertEqual(first, second)
        sources = [call["transition_source_id"] for call in self.model_io.calls
                   if call["operation"] == "transition_outbound" and call["model_io_id"] == ack["model_io_id"]]
        self.assertEqual(len(set(sources)), 1)

    def test_failed_turn_settlement_uncertains_every_remaining_row_and_retains_unresolved_metadata(self) -> None:
        acks = [self.model_io.prepare_outbound(
            session_id="as-test", agent_run_id="ar-test", source_event_id=f"settle-{index}",
            boundary_kind="user_message", payload=f"{{\"index\":{index}}}".encode(), turn_id="ct-settle",
        ) for index in range(2)]
        for ack in acks:
            accepted = self.adapter._transition_outbound(ack, "accepted")
            self.adapter._track_turn_outbound("ct-settle", accepted)
        real_transition = self.model_io.transition_outbound
        attempted: list[tuple[str, str]] = []

        def transition(**kwargs):
            attempted.append((kwargs["model_io_id"], kwargs["delivery_state"]))
            if kwargs["model_io_id"] == acks[0]["model_io_id"]:
                raise RuntimeError("first row remains unresolved")
            return real_transition(**kwargs)

        with mock.patch.object(self.model_io, "transition_outbound", side_effect=transition), \
                self.assertRaises(ClaudeSdkAdapterError):
            self.adapter._settle_turn_outbound("ct-settle", "committed")
        self.assertEqual(attempted, [
            (acks[0]["model_io_id"], "committed"),
            (acks[0]["model_io_id"], "uncertain"),
            (acks[1]["model_io_id"], "uncertain"),
        ])
        self.assertEqual(self.adapter._outbound_by_turn["ct-settle"], [acks[0]["model_io_id"]])
        self.assertIn(acks[0]["model_io_id"], self.adapter._outbound_ack_metadata)
        self.assertNotIn(acks[1]["model_io_id"], self.adapter._outbound_ack_metadata)

        self.adapter._active_turn = "ct-settle"
        self.adapter._profile = {"max_turns": 8}
        result_journal_id = self.stage_result_message(num_turns=1)
        with mock.patch.object(self.model_io, "transition_outbound", side_effect=transition), \
                self.assertRaises(ClaudeSdkAdapterError):
            self.adapter._handle_event({
                "event": "turn.result", "session_id": self.adapter._worker_session_id,
                "turn_id": "ct-settle", "seq": 1,
                "body": {"journal_id": result_journal_id, "subtype": "success", "ok": True, "num_turns": 1},
            })
        self.assertFalse(any(event["event_kind"] == "turn" and event["marker"].startswith("close_")
                             for event in self.events))

    def test_events_are_bound_to_exact_worker_session_active_turn_and_unique_tool_call(self) -> None:
        self.adapter._active_turn = "ct-bound"
        valid = {
            "event": "delta", "session_id": self.adapter._worker_session_id,
            "turn_id": "ct-bound", "seq": 1, "body": {"text": "ok"},
        }
        self.adapter._handle_event(valid)
        for changed in (
            {**valid, "session_id": "ws-other", "seq": 2},
            {**valid, "turn_id": "ct-other", "seq": 2},
        ):
            with self.assertRaises(ValueError):
                self.adapter._handle_event(changed)
        self.adapter._tool_call_ids.add("tool-repeat:None")
        with self.assertRaises(ValueError):
            self.adapter._handle_event({
                "event": "tool.invoke", "session_id": self.adapter._worker_session_id,
                "turn_id": "ct-bound", "seq": 2,
                "body": {"call_id": "tool-repeat", "name": "kaizen_read_file", "input": {"path": "x"}},
            })

    def test_compaction_callbacks_are_committed_exactly_and_project_metadata_only(self) -> None:
        self.adapter._active_turn = "ct-compact"
        precompact = {
            "hook_event_name": "PreCompact",
            "trigger": "auto",
            "custom_instructions": "hidden compaction instructions",
            "session_id": "vendor-session",
            "transcript_path": "D:/private/transcript.jsonl",
            "cwd": "D:/private/workspace",
        }
        precompact_journal_id = self.stage_inbound(precompact)
        def request(operation, **kwargs):
            if operation == "journal.put":
                chunk = kwargs["body"]["chunk"]
                return {"transfer_id": chunk["transfer_id"], "index": chunk["index"],
                        "complete": chunk["index"] == chunk["count"] - 1}
            if operation == "compaction.result":
                return {"accepted": True}
            raise AssertionError(operation)

        with mock.patch.object(self.adapter, "_request", side_effect=request):
            self.adapter._handle_event({
                "event": "compaction.event", "session_id": self.adapter._worker_session_id,
                "turn_id": "ct-compact", "seq": 1,
                "body": {"phase": "pre_compact", "call_id": "compact-call-1",
                         "journal_id": precompact_journal_id},
            })
            for _ in range(100):
                callback_outputs = [call for call in self.model_io.calls
                                    if call["operation"] == "prepare_outbound"
                                    and call["boundary_kind"] == "callback_output"]
                if callback_outputs and self.model_io.rows[callback_outputs[-1]["model_io_id"]]["state"] == "committed":
                    break
                time.sleep(0.01)
            else:
                self.fail("PreCompact callback output was not committed")
        compact = {
            "type": "system", "subtype": "compact_boundary",
            "compact_metadata": {
                "trigger": "auto", "pre_tokens": 1200, "post_tokens": 340, "duration_ms": 25,
                "preserved_messages": {"anchor_uuid": "anchor-secret", "uuids": ["one-secret", "two-secret"]},
            },
        }
        compact_journal_id = self.stage_inbound(compact)
        self.adapter._handle_event({
            "event": "sdk.message", "session_id": self.adapter._worker_session_id,
            "turn_id": "ct-compact", "seq": 2,
            "body": {"journal_id": compact_journal_id, "sdk_type": "system",
                     "sdk_subtype": "compact_boundary", "retain": False},
        })
        projections = [event for event in self.events if event["event_kind"] == "verification"]
        self.assertEqual([event["payload"]["phase"] for event in projections], [
            "pre_compact", "compact_boundary",
        ])
        self.assertTrue(projections[0]["payload"]["custom_instructions_present"])
        self.assertEqual(projections[1]["payload"]["preserved_message_count"], 2)
        projected = json.dumps(projections)
        for hidden in ("hidden compaction instructions", "transcript.jsonl", "anchor-secret", "one-secret"):
            self.assertNotIn(hidden, projected)
        committed_payloads = [call["payload"] for call in self.model_io.calls
                              if call["operation"] == "commit_inbound"]
        self.assertIn(json.dumps(precompact, ensure_ascii=False, separators=(",", ":")).encode(), committed_payloads)
        self.assertIn(json.dumps(compact, ensure_ascii=False, separators=(",", ":")).encode(), committed_payloads)
        self.assertEqual(callback_outputs[-1]["payload"], b"{}")

        malformed = {"hook_event_name": "PreCompact", "trigger": 7, "custom_instructions": ["private"]}
        malformed_journal_id = self.stage_inbound(malformed)
        with mock.patch.object(self.adapter, "_request", side_effect=request):
            self.adapter._handle_compaction("ct-compact", {
                "phase": "pre_compact", "call_id": "compact-call-malformed",
                "journal_id": malformed_journal_id, "forced_code": "DENIED_WORKER_PROTOCOL",
            })
        denial_output = [call for call in self.model_io.calls
                         if call["operation"] == "prepare_outbound"
                         and call["boundary_kind"] == "callback_output"][-1]
        self.assertEqual(json.loads(denial_output["payload"]), {
            "continue": False, "stopReason": "DENIED_WORKER_PROTOCOL",
        })
        self.assertEqual(self.model_io.rows[denial_output["model_io_id"]]["state"], "committed")

    def test_steer_neutralizes_raw_vendor_mentions_before_staging(self) -> None:
        self.open()
        self.adapter._active_turn = "ct-steer"
        result = self.adapter.steer("inspect @secret.txt and user@example.invalid")
        self.assertEqual(result["status"], "OK")
        user_messages = [call for call in self.model_io.calls
                         if call["operation"] == "prepare_outbound" and call["boundary_kind"] == "user_message"]
        text = json.loads(user_messages[-1]["payload"])["prompt"]
        self.assertNotIn("@", text)
        self.assertIn("＠secret.txt", text)
        self.assertFalse((self.root / "runtime" / "inputs").exists())

    def test_existing_file_proposals_are_refused_off_the_windows_plane(self) -> None:
        """POSIX counterpart: prepare() refuses modify/delete/rename by design, so assert that.

        ``proposal_execution/prepare.py`` gates existing-file changes on ``os.name == "nt"`` and
        raises ``DENIED_TOOL_UNSUPPORTED`` elsewhere. Without this case the POSIX branch is asserted
        by nothing, and the Windows-only case below simply errored when first run on Linux.
        """
        if os.name == "nt":
            self.skipTest("Windows supports existing-file proposals; the case below covers it")
        proposal = {"changes": [{"kind": "modify", "path": "first.txt", "content": "new-1"}]}
        snapshot = policy.build_policy_snapshot(
            "claude", "ask", str(self.root), [], [], protected_paths=[], vendor_config_paths=[],
        )
        self.adapter._gateway_factory = None
        self.adapter._apply_recovery_callback_factory = lambda: None
        gateway = self.adapter._make_gateway(snapshot)
        with self.assertRaises(Exception) as raised:
            gateway._proposal_executor.prepare(proposal)
        self.assertEqual(getattr(raised.exception, "code", None), "DENIED_TOOL_UNSUPPORTED")

    @unittest.skipUnless(os.name == "nt", "existing-file proposals are a Windows-plane capability")
    def test_proposal_rehash_denies_stale_base_before_any_target_mutation(self) -> None:
        first = self.root / "first.txt"
        second = self.root / "second.txt"
        first.write_text("approved-base-1", encoding="utf-8")
        second.write_text("approved-base-2", encoding="utf-8")
        proposal = {"changes": [
            {"kind": "modify", "path": "first.txt", "content": "new-1"},
            {"kind": "modify", "path": "second.txt", "content": "new-2"},
        ]}
        snapshot = policy.build_policy_snapshot(
            "claude", "ask", str(self.root), [], [], protected_paths=[], vendor_config_paths=[],
        )
        self.adapter._gateway_factory = None
        recovery_factory = lambda: None
        self.adapter._apply_recovery_callback_factory = recovery_factory
        gateway = self.adapter._make_gateway(snapshot)
        self.adapter._gateway = gateway
        self.assertIsInstance(gateway._proposal_executor, WorkspaceProposalExecutor)
        self.assertIs(gateway._recovery_callback_factory, recovery_factory)
        prepared = gateway._proposal_executor.prepare(proposal)
        second.write_text("changed-after-approval", encoding="utf-8")
        result = prepared.apply(proposal)
        self.assertEqual(result["status"], "DENIED")
        self.assertEqual(result["code"], "DENIED_APPROVAL_STALE_RERUN_REQUIRED")
        self.assertFalse(result["partial_apply"])
        self.assertEqual(first.read_text(encoding="utf-8"), "approved-base-1")
        self.assertEqual(second.read_text(encoding="utf-8"), "changed-after-approval")

    def test_kill_skips_relaunch_stage_settlement_when_the_supervisor_is_stopping(self) -> None:
        # fix glue-shutdown / PART B #3: with a live staged relaunch, a NON-stopping kill settles the stage
        # (record-plane transition); a STOPPING kill SKIPS that settlement so the shutdown teardown is never
        # delayed by the write. The skipped stage stays UNPROVEN (never falsely proven).
        self.open()
        self.adapter.stage_workflow_relaunch(self.relaunch_intent())
        self.assertIsInstance(self.adapter._workflow_relaunch_stage, dict)
        with mock.patch.object(self.adapter, "_settle_workflow_relaunch_stage", return_value=True) as settle:
            self.adapter.kill()
        settle.assert_called_once()  # not stopping -> settlement runs

        # Re-open with a stop predicate that reports the supervisor tearing down.
        self.adapter = ClaudeSdkAdapter(
            workspace_root=self.root,
            worker_command=[sys.executable, str(FAKE)],
            recorder=self.events.append,
            gateway_factory=lambda **_kwargs: self.gateway,
            stop_condition=lambda: True,
        )
        setattr(self.adapter, "_kaizen_vendor_runtime", str(self.root / "runtime-stop"))
        self.model_io = self.bind_authority(self.adapter)
        self.open()
        self.adapter.stage_workflow_relaunch(self.relaunch_intent())
        self.assertIsInstance(self.adapter._workflow_relaunch_stage, dict)
        with mock.patch.object(self.adapter, "_settle_workflow_relaunch_stage", side_effect=AssertionError("settled while stopping")) as settle_stop:
            result = self.adapter.kill()
        settle_stop.assert_not_called()  # stopping -> settlement SKIPPED
        self.assertTrue(result["killed"])
        # The staged relaunch was not settled -> the kill honestly reports termination unproven (retained for recovery).
        self.assertIs(result["termination_proven"], False)

    def test_stop_condition_predicate_failure_falls_back_to_settling(self) -> None:
        # A raising stop predicate must not derail teardown: kill settles as if not stopping.
        self.adapter = ClaudeSdkAdapter(
            workspace_root=self.root,
            worker_command=[sys.executable, str(FAKE)],
            recorder=self.events.append,
            gateway_factory=lambda **_kwargs: self.gateway,
            stop_condition=lambda: (_ for _ in ()).throw(RuntimeError("broken predicate")),
        )
        setattr(self.adapter, "_kaizen_vendor_runtime", str(self.root / "runtime-broken"))
        self.model_io = self.bind_authority(self.adapter)
        self.open()
        self.adapter.stage_workflow_relaunch(self.relaunch_intent())
        with mock.patch.object(self.adapter, "_settle_workflow_relaunch_stage", return_value=True) as settle:
            self.adapter.kill()
        settle.assert_called_once()  # broken predicate -> treated as not stopping
