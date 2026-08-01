"""Static test mixins for workflow_control."""

from __future__ import annotations

from tests._workflow_control_support import (
    build_workflow_relaunch_intent,
    json,
    mock,
    workflow_input_sha256,
    workflow_relaunch_intent_sha256,
)
class WorkflowControlTestPart2:

    def test_relaunch_stage_failure_rolls_back_and_never_launches(self) -> None:
        source_input = {"script": "return 1"}
        callback = {
            "callback": "canUseTool", "tool_name": "Workflow", "tool_input": source_input,
            "options": {"toolUseID": "tool-fail"},
        }
        self.session.update_workflow({
            "workflow_id": "workflow-fail", "session_id": "session-1", "agent_run_id": "run-1",
            "tool_use_id": "tool-fail", "source_model_io_id": "mio-fail", "state": "completed",
            "source": "kaizen", "provider_run_id": "wf_failed-run-1",
            "input_sha256": workflow_input_sha256(source_input),
        })
        self.supervisor._model_io_store = mock.Mock(get=lambda _model_io_id: {
            "session_id": "session-1", "agent_run_id": "run-1", "direction": "inbound",
            "boundary_kind": "callback_input", "delivery_state": "committed",
            "payload": json.dumps(callback, separators=(",", ":")).encode(),
        })

        class StageFailure(RuntimeError):
            code = "DENIED_MODEL_IO_PERSISTENCE"
            field = "workflow_relaunch_intent"

        self.adapter.stage_workflow_relaunch = lambda _intent: (_ for _ in ()).throw(StageFailure())

        def reserve(session: DrivenSession):
            reservation, denial = session.reserve_turn()
            self.assertIsNone(denial)
            return reservation, None, None

        def cancel(session: DrivenSession, reservation: object, _claim: object, denial: dict[str, object], **_kwargs: object):
            self.assertTrue(session.rollback_turn(reservation))
            return denial

        launch = mock.Mock()
        with mock.patch.object(self.supervisor, "_reserve_driven_turn", side_effect=reserve), mock.patch.object(
            self.supervisor, "_cancel_reserved_turn", side_effect=cancel,
        ), mock.patch.object(self.supervisor, "_launch_driven_turn", launch):
            result = self.supervisor._handle_workflow_control({
                "agent_run_id": "run-1", "workflow_id": "workflow-fail", "action": "restart",
            })
        self.assertEqual(result["code"], "DENIED_MODEL_IO_PERSISTENCE")
        self.assertEqual(self.session.turn_state, "open")
        launch.assert_not_called()

    def test_relaunch_malformed_ready_ack_terminalizes_without_release_or_invoked_success(self) -> None:
        source_input = {"script": "return 1"}
        callback = {
            "callback": "canUseTool",
            "tool_name": "Workflow",
            "tool_input": source_input,
            "options": {"toolUseID": "tool-ready-mismatch"},
        }
        self.session.update_workflow({
            "workflow_id": "workflow-ready-mismatch",
            "session_id": "session-1",
            "agent_run_id": "run-1",
            "tool_use_id": "tool-ready-mismatch",
            "source_model_io_id": "mio-ready-mismatch",
            "state": "completed",
            "source": "kaizen",
            "input_sha256": workflow_input_sha256(source_input),
        })
        self.supervisor._model_io_store = mock.Mock(get=lambda _model_io_id: {
            "session_id": "session-1",
            "agent_run_id": "run-1",
            "direction": "inbound",
            "boundary_kind": "callback_input",
            "delivery_state": "committed",
            "payload": json.dumps(callback, separators=(",", ":")).encode(),
        })
        self.adapter.stage_workflow_relaunch = lambda intent: {
            "status": "OK",
            "latch_id": "latch-ready-mismatch",
            "intent_model_io_id": "mio-intent-ready-mismatch",
            "route": "restart",
            "expected_input_sha256": intent["expected_input_sha256"],
        }
        self.adapter.wait_workflow_relaunch_ready = lambda _latch_id, _intent_model_io_id: {
            "status": "OK",
            "ready": True,
            "latch_id": "wrong-latch",
            "intent_model_io_id": "mio-intent-ready-mismatch",
            "turn_id": "turn-ready-mismatch",
        }
        release = mock.Mock()
        self.adapter.release_workflow_relaunch = release

        def reserve(session: DrivenSession):
            reservation, denial = session.reserve_turn()
            self.assertIsNone(denial)
            return reservation, None, None

        def launch(session: DrivenSession, _prompt: str, **kwargs: object):
            self.assertTrue(session.commit_turn(kwargs["reservation"]))
            return {"status": "OK", "agent_run_id": "run-1", "turn_state": "running"}

        terminal = {"status": "DENIED", "code": "DENIED_MODEL_IO_REPLAY_MISMATCH", "turn_state": "terminal"}
        with mock.patch.object(self.supervisor, "_reserve_driven_turn", side_effect=reserve), mock.patch.object(
            self.supervisor,
            "_launch_driven_turn",
            side_effect=launch,
        ), mock.patch.object(
            self.supervisor,
            "_terminalize_started_workflow_relaunch",
            return_value=terminal,
        ) as terminalize:
            result = self.supervisor._handle_workflow_control({
                "agent_run_id": "run-1",
                "workflow_id": "workflow-ready-mismatch",
                "action": "restart",
            })
        self.assertEqual(result, terminal)
        terminalize.assert_called_once_with(self.session, "DENIED_MODEL_IO_REPLAY_MISMATCH")
        release.assert_not_called()

    def test_relaunch_stage_ack_without_latch_terminalizes_uncertain_session(self) -> None:
        source_input = {"script": "return 1"}
        callback = {
            "callback": "canUseTool", "tool_name": "Workflow", "tool_input": source_input,
            "options": {"toolUseID": "tool-uncertain"},
        }
        self.session.update_workflow({
            "workflow_id": "workflow-uncertain", "session_id": "session-1", "agent_run_id": "run-1",
            "tool_use_id": "tool-uncertain", "source_model_io_id": "mio-uncertain", "state": "completed",
            "source": "kaizen", "input_sha256": workflow_input_sha256(source_input),
        })
        self.supervisor._model_io_store = mock.Mock(get=lambda _model_io_id: {
            "session_id": "session-1", "agent_run_id": "run-1", "direction": "inbound",
            "boundary_kind": "callback_input", "delivery_state": "committed",
            "payload": json.dumps(callback, separators=(",", ":")).encode(),
        })
        self.adapter.stage_workflow_relaunch = lambda _intent: {"status": "OK"}

        def reserve(session: DrivenSession):
            reservation, denial = session.reserve_turn()
            self.assertIsNone(denial)
            return reservation, None, None

        self.supervisor._writer_lease = mock.Mock()
        self.supervisor._writer_lease.recovery_denial.return_value = {
            "status": "DENIED", "code": "DENIED_WORKSPACE_RECOVERY_REQUIRED",
        }
        launch = mock.Mock()
        with mock.patch.object(self.supervisor, "_reserve_driven_turn", side_effect=reserve), mock.patch.object(
            self.supervisor, "_kill_adapter_proven", return_value=True,
        ) as killed, mock.patch.object(self.supervisor, "_finalize_driven") as finalized, mock.patch.object(
            self.supervisor, "_launch_driven_turn", launch,
        ):
            result = self.supervisor._handle_workflow_control({
                "agent_run_id": "run-1", "workflow_id": "workflow-uncertain", "action": "restart",
            })
        self.assertEqual(result["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
        self.assertEqual(result["turn_state"], "terminal")
        self.assertEqual(self.session.turn_state, "terminal")
        killed.assert_called_once_with(self.adapter)
        finalized.assert_called_once()
        launch.assert_not_called()

    def test_relaunch_callback_and_new_occurrence_lineage_are_exact_one_shot(self) -> None:
        source = {"script": "return 1"}
        predecessor = {
            "workflow_id": "workflow-source", "session_id": "session-1", "source_model_io_id": "mio-source",
            "source": "kaizen", "authority": "owned", "state": "killed", "provider_run_id": "wf_source-run-1",
            "input_sha256": workflow_input_sha256(source), "source_revision_id": "revision-source",
            "revision_input_sha256": workflow_input_sha256(source), "revision_route": "save",
        }
        intent = build_workflow_relaunch_intent("resume", source, predecessor, session_id="session-1")
        reservation, denial = self.session.reserve_turn()
        self.assertIsNone(denial)
        self.assertTrue(self.session.arm_workflow_relaunch(intent, "latch-1", "mio-intent-1"))
        self.assertFalse(self.session.authorize_workflow_relaunch_callback(
            tool_input={"script": "altered"}, call_id="call-1", turn_id="turn-1", source_model_io_id="mio-new",
        ))
        self.assertTrue(self.session.authorize_workflow_relaunch_callback(
            tool_input=intent["expected_input"], call_id="call-1", turn_id="turn-1", source_model_io_id="mio-new",
        ))
        self.assertFalse(self.session.authorize_workflow_relaunch_callback(
            tool_input=intent["expected_input"], call_id="call-2", turn_id="turn-1", source_model_io_id="mio-other",
        ))
        successor = self.session.correlate_workflow_relaunch({
            "workflow_id": "workflow-successor", "session_id": "session-1", "source_model_io_id": "mio-new",
            "input_sha256": intent["expected_input_sha256"], "tool_use_id": "tool-successor", "state": "launching",
        }, source_kind="launching", intent_sha256=workflow_relaunch_intent_sha256(intent))
        self.assertIsNotNone(successor)
        self.assertEqual(successor["predecessor_workflow_id"], "workflow-source")
        self.assertEqual(successor["relaunch_route"], "resume")
        self.assertEqual(successor["relaunch_intent_model_io_id"], "mio-intent-1")
        self.assertEqual(successor["relaunch_source_revision_id"], "revision-source")
        self.assertNotIn("source_revision_id", successor)
        self.assertTrue(self.session.update_workflow(successor))
        self.assertTrue(self.session.update_workflow({
            "workflow_id": "workflow-successor", "session_id": "session-1", "source_model_io_id": "mio-new",
            "input_sha256": intent["expected_input_sha256"], "tool_use_id": "tool-successor", "state": "running",
        }))
        retained = next(item for item in self.session.workflow_snapshot() if item["workflow_id"] == "workflow-successor")
        self.assertEqual(retained["relaunch_source_revision_id"], "revision-source")
        successor_callback = {
            "callback": "canUseTool", "tool_name": "Workflow", "tool_input": intent["expected_input"],
            "options": {"toolUseID": "tool-successor"},
        }
        self.supervisor._model_io_store = mock.Mock(get=lambda model_io_id: {
            "session_id": "session-1", "agent_run_id": "run-1", "direction": "inbound",
            "boundary_kind": "callback_input", "delivery_state": "committed",
            "payload": json.dumps(successor_callback, separators=(",", ":")).encode(),
        } if model_io_id == "mio-new" else None)
        chained_source, chained_denial = self.supervisor._workflow_relaunch_source(self.session, retained)
        self.assertIsNone(chained_denial)
        self.assertEqual(chained_source, intent["expected_input"])
        replayed = self.session.correlate_workflow_relaunch({
            "workflow_id": "workflow-successor", "session_id": "session-1", "source_model_io_id": "mio-new",
            "input_sha256": intent["expected_input_sha256"], "tool_use_id": "tool-successor", "state": "launching",
        }, source_kind="launching", intent_sha256=workflow_relaunch_intent_sha256(intent))
        self.assertIsNotNone(replayed)
        self.assertEqual(replayed["relaunch_intent_model_io_id"], "mio-intent-1")
        self.assertIsNone(self.session.correlate_workflow_relaunch({
            "workflow_id": "workflow-duplicate", "session_id": "session-1", "source_model_io_id": "mio-other",
            "input_sha256": intent["expected_input_sha256"], "state": "launching",
        }, source_kind="launching", intent_sha256=workflow_relaunch_intent_sha256(intent)))
        self.assertIsNotNone(reservation)

    def test_completed_relaunch_proof_records_only_exact_builder_evidence(self) -> None:
        source = {"script": "return 1"}
        predecessor = {
            "workflow_id": "workflow-proof-source",
            "session_id": "session-1",
            "source_model_io_id": "mio-proof-source",
            "source": "kaizen",
            "state": "completed",
            "input_sha256": workflow_input_sha256(source),
        }
        intent = build_workflow_relaunch_intent("restart", source, predecessor, session_id="session-1")
        reservation, denial = self.session.reserve_turn()
        self.assertIsNone(denial)
        self.assertTrue(self.session.arm_workflow_relaunch(intent, "latch-proof", "mio-proof-intent"))
        self.assertTrue(self.session.authorize_workflow_relaunch_callback(
            tool_input=intent["expected_input"],
            call_id="call-proof",
            turn_id="turn-proof",
            source_model_io_id="mio-proof-successor",
        ))
        successor = self.session.correlate_workflow_relaunch({
            "workflow_id": "workflow-proof-successor",
            "session_id": "session-1",
            "source_model_io_id": "mio-proof-successor",
            "input_sha256": intent["expected_input_sha256"],
            "state": "launching",
        }, source_kind="launching", intent_sha256=workflow_relaunch_intent_sha256(intent))
        self.assertIsNotNone(successor)
        builder = mock.Mock(return_value={"route": "restart", "status": "proven"})
        self.supervisor._workflow_journal = mock.Mock(build_relaunch_route_proof=builder)
        self.assertTrue(self.supervisor._record_completed_workflow_relaunch_proof(self.session))
        builder.assert_called_once_with(
            session_id="session-1",
            agent_run_id="run-1",
            successor_workflow_id="workflow-proof-successor",
        )
        self.assertEqual(set(self.adapter.route_probes), {"restart"})
        self.supervisor._workflow_journal.build_relaunch_route_proof.return_value = None
        self.assertFalse(self.supervisor._record_completed_workflow_relaunch_proof(self.session))
        self.assertIsNotNone(reservation)
