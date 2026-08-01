"""Static test mixins for claude_sdk_adapter."""

from __future__ import annotations

from tests._claude_sdk_adapter_support import (
    ClaudeSdkAdapterError,
    WorkflowServiceError,
    json,
    mock,
)
class ClaudeSdkAdapterTestPart3:

    def test_dedicated_workflow_probe_uses_committed_control_result_without_starting_inference(self) -> None:
        """Bootstrap P4A through one private correlated Stop, terminal lineage, and read-only Refresh."""

        self.open()
        occurrence = self.seed_probe_workflow("p4a")
        probe_id = "workflow-probe-p4a"
        operations: list[str] = []

        def stop_resolve(operation, **kwargs):
            operations.append(operation)
            if operation == "journal.put":
                chunk = kwargs["body"]["chunk"]
                return {"transfer_id": chunk["transfer_id"], "index": chunk["index"],
                        "complete": chunk["index"] == chunk["count"] - 1}
            if operation == "workflow.stop":
                control = json.loads([
                    call for call in self.model_io.calls
                    if call["operation"] == "prepare_outbound" and call["boundary_kind"] == "control_request"
                ][-1]["payload"])
                result = {
                    "operation": "workflow.probe_stop",
                    **{field: control[field] for field in (
                        "probe_id", "workflow_id", "tool_use_id", "task_id", "input_sha256",
                    )},
                    "accepted": True,
                }
                journal_id = self.stage_inbound(result)
                return {
                    "accepted": True,
                    **{field: result[field] for field in (
                        "probe_id", "workflow_id", "tool_use_id", "task_id", "input_sha256",
                    )},
                    "journal_id": journal_id,
                }
            raise AssertionError(operation)

        self.assertEqual(self.adapter.stop_workflow(occurrence["workflow_id"])["code"],
                         "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED")
        calls_before = len(self.model_io.calls)
        denied = self.adapter.probe_stop_workflow(
            occurrence["workflow_id"],
            probe_id=probe_id,
            tool_use_id=occurrence["tool_use_id"],
            task_id=occurrence["task_id"],
            input_sha256="d" * 64,
        )
        self.assertEqual(denied, {"status": "DENIED", "code": "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED"})
        self.assertEqual(len(self.model_io.calls), calls_before)
        with mock.patch.object(self.adapter, "_request", side_effect=stop_resolve):
            stopped = self.adapter.probe_stop_workflow(
                occurrence["workflow_id"],
                probe_id=probe_id,
                tool_use_id=occurrence["tool_use_id"],
                task_id=occurrence["task_id"],
                input_sha256=occurrence["input_sha256"],
            )
        self.assertEqual(stopped["status"], "OK")
        self.assertTrue(stopped["invoked"])
        self.assertEqual(stopped["workflow"]["state"], "stopping")
        self.assertFalse(self.adapter.workflow_capability_results()["workflows"])
        repeated = self.adapter.probe_stop_workflow(
            occurrence["workflow_id"],
            probe_id=probe_id,
            tool_use_id=occurrence["tool_use_id"],
            task_id=occurrence["task_id"],
            input_sha256=occurrence["input_sha256"],
        )
        self.assertTrue(repeated["idempotent"])
        control_rows = [
            call for call in self.model_io.calls
            if call["operation"] == "prepare_outbound" and call["boundary_kind"] == "control_request"
            and json.loads(call["payload"]).get("op") == "workflow.probe_stop"
        ]
        self.assertEqual(len(control_rows), 1)
        self.assertEqual(json.loads(control_rows[0]["payload"]), {
            "op": "workflow.probe_stop",
            "probe_id": probe_id,
            "workflow_id": occurrence["workflow_id"],
            "tool_use_id": occurrence["tool_use_id"],
            "task_id": occurrence["task_id"],
            "input_sha256": occurrence["input_sha256"],
        })
        self.adapter._workflow_projection.apply(
            {
                "kind": "task_notification",
                "task_id": occurrence["task_id"],
                "status": "stopped",
                "source_model_io_id": "mi-p4a-terminal",
            },
            session_id="as-test",
            agent_run_id="ar-test",
        )

        def refresh_resolve(operation, **kwargs):
            operations.append(operation)
            if operation == "journal.put":
                chunk = kwargs["body"]["chunk"]
                return {"transfer_id": chunk["transfer_id"], "index": chunk["index"],
                        "complete": chunk["index"] == chunk["count"] - 1}
            if operation == "workflow.capabilities":
                proof = {
                    "status": "proven",
                    "sdk_version": "0.3.207",
                    "probe_id": probe_id,
                    "workflow_id": occurrence["workflow_id"],
                    "tool_use_id": occurrence["tool_use_id"],
                    "task_id": occurrence["task_id"],
                    "input_sha256": occurrence["input_sha256"],
                    "enable_workflows": True,
                    "workflow_tool_reported": True,
                    "task_id_mapped": True,
                    "stop_task_mapped": True,
                    "terminal_event_seen": True,
                    "nested_gateway_mediated": True,
                    "bounded_read_only": True,
                    "no_unauthorized_effects": True,
                }
                journal_id = self.stage_inbound({"operation": "workflow.probe", "result": proof})
                return {"workflow_probe": proof, "control_journal_id": journal_id}
            raise AssertionError(operation)

        with mock.patch.object(self.adapter, "_request", side_effect=refresh_resolve):
            result = self.adapter.refresh_workflow_probe()
        self.assertEqual(result["status"], "OK")
        self.assertIsInstance(result["source_model_io_id"], str)
        routes = {item["route"]: item for item in result["workflow_capabilities"]["routes"]}
        self.assertTrue(all(routes[name]["available"] for name in ("launch", "status", "stop")))
        self.assertNotIn("turn.start", operations)

    def test_probe_terminal_lineage_accepts_completion_winning_the_stop_race(self) -> None:
        """Accept an authoritative completed terminal without relabeling it killed after Stop ACK."""

        occurrence = self.seed_probe_workflow("completion-race")
        correlation = {
            "probe_id": "workflow-probe-completion-race",
            "workflow_id": occurrence["workflow_id"],
            "tool_use_id": occurrence["tool_use_id"],
            "task_id": occurrence["task_id"],
            "input_sha256": occurrence["input_sha256"],
            "stop_control_model_io_id": "mi-completion-race-stop",
        }
        self.adapter._workflow_projection.request_stop(occurrence["workflow_id"], session_id="as-test")
        self.adapter._workflow_projection.record_stop_result(
            occurrence["workflow_id"],
            session_id="as-test",
            source_model_io_id=correlation["stop_control_model_io_id"],
        )
        self.adapter._workflow_probe_stop_correlation = dict(correlation)
        completed = self.adapter._workflow_projection.apply(
            {
                "kind": "task_notification",
                "task_id": occurrence["task_id"],
                "status": "completed",
                "source_model_io_id": "mi-completion-race-terminal",
            },
            session_id="as-test",
            agent_run_id="ar-test",
        )
        self.assertEqual(completed["state"], "completed")
        self.assertEqual(self.adapter._require_workflow_probe_terminal_lineage()["probe_id"],
                         correlation["probe_id"])

    def test_probe_stop_rejects_late_and_cross_run_occurrences_without_control_io(self) -> None:
        """Prevent the private seam from targeting terminal, foreign-session, or foreign-run occurrences."""

        for suffix, authority in (
            ("foreign-session", {"session_id": "as-other"}),
            ("foreign-run", {"agent_run_id": "ar-other"}),
        ):
            with self.subTest(suffix=suffix):
                occurrence = self.seed_probe_workflow(suffix, **authority)
                before = len(self.model_io.calls)
                denied = self.adapter.probe_stop_workflow(
                    occurrence["workflow_id"],
                    probe_id=f"workflow-probe-{suffix}",
                    tool_use_id=occurrence["tool_use_id"],
                    task_id=occurrence["task_id"],
                    input_sha256=occurrence["input_sha256"],
                )
                self.assertEqual(denied, {
                    "status": "DENIED",
                    "code": "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED",
                })
                self.assertEqual(len(self.model_io.calls), before)
        occurrence = self.seed_probe_workflow("late")
        self.adapter._workflow_projection.apply(
            {
                "kind": "task_notification",
                "task_id": occurrence["task_id"],
                "status": "completed",
                "source_model_io_id": "mi-late-terminal",
            },
            session_id="as-test",
            agent_run_id="ar-test",
        )
        before = len(self.model_io.calls)
        denied = self.adapter.probe_stop_workflow(
            occurrence["workflow_id"],
            probe_id="workflow-probe-late",
            tool_use_id=occurrence["tool_use_id"],
            task_id=occurrence["task_id"],
            input_sha256=occurrence["input_sha256"],
        )
        self.assertEqual(denied, {"status": "DENIED", "code": "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED"})
        self.assertEqual(len(self.model_io.calls), before)

    def test_probe_terminal_lineage_rejects_mixed_task_or_stop_occurrences(self) -> None:
        """Reject a terminal row unless its task mapping and committed Stop identity match the same occurrence."""

        occurrence = self.seed_probe_workflow("mixed-lineage")
        stop_model_io_id = "mi-mixed-lineage-stop"
        self.adapter._workflow_projection.request_stop(occurrence["workflow_id"], session_id="as-test")
        self.adapter._workflow_projection.record_stop_result(
            occurrence["workflow_id"],
            session_id="as-test",
            source_model_io_id=stop_model_io_id,
        )
        self.adapter._workflow_projection.apply(
            {
                "kind": "task_notification",
                "task_id": occurrence["task_id"],
                "status": "stopped",
                "source_model_io_id": "mi-mixed-lineage-terminal",
            },
            session_id="as-test",
            agent_run_id="ar-test",
        )
        correlation = {
            "probe_id": "workflow-probe-mixed-lineage",
            "workflow_id": occurrence["workflow_id"],
            "tool_use_id": occurrence["tool_use_id"],
            "task_id": "provider-other-task",
            "input_sha256": occurrence["input_sha256"],
            "stop_control_model_io_id": stop_model_io_id,
        }
        self.adapter._workflow_probe_stop_correlation = dict(correlation)
        with self.assertRaises(WorkflowServiceError):
            self.adapter._require_workflow_probe_terminal_lineage()
        correlation.update({
            "task_id": occurrence["task_id"],
            "stop_control_model_io_id": "mi-other-stop",
        })
        self.adapter._workflow_probe_stop_correlation = dict(correlation)
        with self.assertRaises(WorkflowServiceError):
            self.adapter._require_workflow_probe_terminal_lineage()
        self.assertFalse(self.adapter.workflow_capability_results()["workflows"])

    def test_probe_stop_rejects_any_mismatched_worker_response_correlation(self) -> None:
        """Keep direct Workflow routes dark when the worker response omits one persisted probe identity."""

        self.open()
        occurrence = self.seed_probe_workflow("response-mismatch")
        probe_id = "workflow-probe-response-mismatch"

        def resolve(operation, **kwargs):
            if operation == "journal.put":
                chunk = kwargs["body"]["chunk"]
                return {"transfer_id": chunk["transfer_id"], "index": chunk["index"],
                        "complete": chunk["index"] == chunk["count"] - 1}
            if operation == "workflow.stop":
                result = {
                    "operation": "workflow.probe_stop",
                    "probe_id": probe_id,
                    "workflow_id": occurrence["workflow_id"],
                    "tool_use_id": occurrence["tool_use_id"],
                    "task_id": occurrence["task_id"],
                    "input_sha256": occurrence["input_sha256"],
                    "accepted": True,
                }
                journal_id = self.stage_inbound(result)
                return {
                    "accepted": True,
                    "probe_id": probe_id,
                    "tool_use_id": occurrence["tool_use_id"],
                    "task_id": occurrence["task_id"],
                    "input_sha256": occurrence["input_sha256"],
                    "journal_id": journal_id,
                }
            raise AssertionError(operation)

        with mock.patch.object(self.adapter, "_request", side_effect=resolve):
            denied = self.adapter.probe_stop_workflow(
                occurrence["workflow_id"],
                probe_id=probe_id,
                tool_use_id=occurrence["tool_use_id"],
                task_id=occurrence["task_id"],
                input_sha256=occurrence["input_sha256"],
            )
        self.assertEqual(denied["status"], "DENIED")
        self.assertEqual(denied["code"], "DENIED_WORKER_PROTOCOL")
        self.assertIsNone(self.adapter._workflow_probe_stop_correlation)
        self.assertFalse(self.adapter.workflow_capability_results()["workflows"])
        self.assertEqual(denied["workflow"]["state"], "control_lost")

    def test_route_probe_updates_only_the_exact_validated_workflow_route(self) -> None:
        """Reject arbitrary booleans and enable only the route proven by complete pinned evidence."""

        self.open()
        proof = {
            "status": "proven",
            "sdk_version": "0.3.207",
            "route": "external_discovery",
            "probe_id": "external-scan-proof-1",
            "exact_input_replayed": True,
            "no_unauthorized_effects": True,
            "read_only": True,
            "version_bounded": True,
            "concurrent_write_checked": True,
        }
        result = self.adapter.record_workflow_route_probe("external_discovery", proof)
        routes = {item["route"]: item for item in result["routes"]}
        self.assertTrue(routes["external_discovery"]["available"])
        self.assertFalse(routes["private_transcript_scan"]["available"])

        with self.assertRaises(ClaudeSdkAdapterError) as raised:
            self.adapter.record_workflow_route_probe("private_transcript_scan", {"status": True})
        self.assertEqual(raised.exception.code, "DENIED_WORKFLOW_ROUTE_UNPROVEN")
        self.finalize_workflow_capability("route-resume")
        resume_proof = {
            "status": "proven",
            "sdk_version": "0.3.207",
            "route": "resume",
            "probe_id": "resume-proof-1",
            "exact_input_replayed": True,
            "no_unauthorized_effects": True,
            "source_workflow_id": "workflow-predecessor",
            "predecessor_workflow_id": "workflow-predecessor",
            "source_model_io_id": "mi-predecessor-source",
            "predecessor_provider_task_id": "task-predecessor",
            "predecessor_provider_run_id": "wf_predecessor-1",
            "predecessor_state": "killed",
            "predecessor_terminal_source_model_io_id": "mi-predecessor-terminal",
            "successor_workflow_id": "workflow-successor",
            "successor_source_model_io_id": "mi-successor-callback",
            "successor_provider_task_id": "task-successor",
            "successor_provider_run_id": "wf_successor-1",
            "relaunch_intent_model_io_id": "mi-relaunch-intent",
            "relaunch_intent_sha256": "a" * 64,
            "source_input_sha256": "b" * 64,
            "expected_input_sha256": "c" * 64,
            "replayed_input_sha256": "c" * 64,
            "callback_input_sha256": "c" * 64,
            "callback_source_model_io_id": "mi-successor-callback",
            "terminal_source_model_io_id": "mi-successor-terminal",
            "successor_terminal_state": "completed",
            "successor_terminal_success": True,
            "workflow_tool_call_count": 1,
            "unauthorized_effect_count": 0,
            "source_model_io_sequence_no": 10,
            "predecessor_terminal_sequence_no": 20,
            "relaunch_intent_sequence_no": 30,
            "successor_callback_sequence_no": 40,
            "successor_terminal_sequence_no": 50,
            "expected_resume_from_run_id": "wf_predecessor-1",
            "checkpoint_fidelity": True,
            "cached_results_preserved": True,
            "predecessor_checkpoint_sha256": "d" * 64,
            "successor_checkpoint_sha256": "d" * 64,
            "predecessor_cached_result_count": 1,
            "successor_cached_result_count": 1,
        }
        result = self.adapter.record_workflow_route_probe("resume", resume_proof)
        routes = {item["route"]: item for item in result["routes"]}
        self.assertTrue(routes["resume"]["available"])
        self.assertEqual(routes["resume"]["authority"], "model_mediated_workflow")
        with self.assertRaises(ClaudeSdkAdapterError) as unbound:
            self.adapter.record_workflow_route_probe("resume", {
                **resume_proof,
                "successor_workflow_id": resume_proof["predecessor_workflow_id"],
            })
        self.assertEqual(unbound.exception.code, "DENIED_WORKFLOW_ROUTE_UNPROVEN")
        with self.assertRaises(ClaudeSdkAdapterError) as pause:
            self.adapter.record_workflow_route_probe("pause", {
                "status": "proven",
                "sdk_version": "0.3.207",
                "route": "pause",
                "probe_id": "pause-proof-1",
                "exact_input_replayed": True,
                "no_unauthorized_effects": True,
                "checkpoint_fidelity": True,
                "no_lost_or_duplicated_work": True,
            })
        self.assertEqual(pause.exception.code, "DENIED_WORKFLOW_PAUSE_UNSUPPORTED")
        self.assertTrue(routes["external_discovery"]["available"])
        self.assertFalse(routes["private_transcript_scan"]["available"])
