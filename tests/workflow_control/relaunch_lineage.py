"""Static test mixins for workflow_control."""

from __future__ import annotations

from tests._workflow_control_support import (
    DrivenSession,
    WORKFLOW_ROUTES,
    WORKFLOW_ROUTE_AUTHORITIES,
    _Adapter,
    build_workflow_relaunch_intent,
    canonical_workflow_probe_input,
    json,
    mock,
    os,
    threading,
    workflow_input_sha256,
    workflow_probe_input_sha256,
    workflow_relaunch_intent_sha256,
)
class WorkflowControlTestPart4:

    def test_relaunch_projection_persists_exact_lineage_without_overwriting_original_callback_identity(self) -> None:
        source = {"script": "return 1"}
        predecessor = {
            "workflow_id": "workflow-predecessor", "session_id": "session-1", "source_model_io_id": "mio-original",
            "source": "kaizen", "state": "killed", "provider_run_id": "wf_predecessor-run-1",
            "input_sha256": workflow_input_sha256(source),
        }
        intent = build_workflow_relaunch_intent("resume", source, predecessor, session_id="session-1")
        reservation, denial = self.session.reserve_turn()
        self.assertIsNone(denial)
        self.assertTrue(self.session.arm_workflow_relaunch(intent, "latch-durable", "mio-intent-durable"))
        self.assertTrue(self.session.authorize_workflow_relaunch_callback(
            tool_input=intent["expected_input"], call_id="call-durable", turn_id="turn-durable",
            source_model_io_id="mio-successor",
        ))
        calls: list[dict[str, object]] = []

        class Journal:
            @staticmethod
            def record(**kwargs: object) -> dict[str, object]:
                calls.append(dict(kwargs))
                workflow_id = kwargs.get("workflow_id") or "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
                return {
                    "workflow_id": workflow_id,
                    "event_id": f"event-{len(calls)}",
                    "sequence_no": 20 + len(calls),
                    "projection": {"schema": "workflow_projection_v1"},
                }

        self.supervisor._workflow_journal = Journal()
        projected = self.supervisor._record_workflow_projection(self.session, {
            "workflow_id": "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
            "session_id": "session-1",
            "agent_run_id": "run-1",
            "tool_use_id": "tool-successor",
            "source_model_io_id": "mio-successor",
            "last_event_model_io_id": "mio-successor",
            "input_sha256": intent["expected_input_sha256"],
            "source": "kaizen",
            "state": "launching",
            "control_confidence": "owning_query",
            "projection_kind": "launching",
        })
        self.assertEqual(calls[0]["predecessor_workflow_id"], "workflow-predecessor")
        self.assertEqual(calls[0]["relaunch_intent_model_io_id"], "mio-intent-durable")
        self.assertEqual(calls[0]["relaunch_intent_sha256"], workflow_relaunch_intent_sha256(intent))
        self.assertEqual(projected["source_model_io_id"], "mio-successor")
        self.assertNotIn("source_revision_id", projected)
        updated = self.supervisor._record_workflow_projection(self.session, {
            **projected,
            "last_event_model_io_id": "mio-sdk-update",
            "state": "running",
            "projection_kind": "task_updated",
        })
        self.assertEqual(updated["source_model_io_id"], "mio-successor")
        self.assertEqual(updated["relaunch_intent_model_io_id"], "mio-intent-durable")
        self.assertNotIn("relaunch_intent_model_io_id", calls[1])
        self.assertIsNotNone(reservation)

    def test_historical_list_is_bounded_read_only_journal_projection(self) -> None:
        class Journal:
            @staticmethod
            def page(**kwargs: object) -> dict[str, object]:
                return {
                    "status": "OK",
                    "session_id": kwargs["session_id"],
                    "agent_run_id": kwargs["agent_run_id"],
                    "workflows": [{"workflow_id": "workflow-old", "state": "control_lost", "controls": {}}],
                }

        self.supervisor._driven = {}
        self.supervisor._workflow_journal = Journal()
        result = self.supervisor._handle_workflow_list({"agent_run_id": "run-old", "session_id": "session-old"})
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["workflows"][0]["controls"], {})
        self.assertFalse(result["workflow_capabilities"]["stop"]["available"])

    def test_live_list_refresh_calls_only_owning_no_inference_workflow_probe(self) -> None:
        class Adapter(_Adapter):
            proven = False
            refresh_calls = 0

            def workflow_capability_results(self) -> dict[str, object]:
                return {
                    "routes": [{
                        "route": route,
                        "available": self.proven and route in {"launch", "status", "stop"},
                        "authority": WORKFLOW_ROUTE_AUTHORITIES[route],
                        **({} if self.proven and route in {"launch", "status", "stop"} else {"code": "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED"}),
                    } for route in WORKFLOW_ROUTES],
                }

            def refresh_workflow_probe(self) -> dict[str, object]:
                self.refresh_calls += 1
                self.proven = True
                return {"status": "OK"}

        adapter = Adapter()
        session = DrivenSession("session-refresh", "run-refresh", adapter, "claude", 30.0)
        self.supervisor._driven = {"run-refresh": session}
        result = self.supervisor._handle_workflow_list({
            "agent_run_id": "run-refresh", "session_id": "session-refresh", "refresh": True,
        })
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["workflow_refresh"], {"status": "OK"})
        self.assertEqual(adapter.refresh_calls, 1)
        self.assertTrue(all(result["workflow_capabilities"][route]["available"] for route in ("launch", "status", "stop")))
        self.assertFalse(hasattr(adapter, "run_turn"))

    def test_private_probe_stop_capability_is_exact_one_shot_and_never_public(self) -> None:
        probe_id = "probe-private-1"

        class Adapter(_Adapter):
            probe_calls = 0

            def probe_stop_workflow(inner_self, **kwargs: object) -> dict[str, object]:
                inner_self.probe_calls += 1
                return {
                    "status": "OK",
                    "invoked": True,
                    "workflow": {
                        "workflow_id": kwargs["workflow_id"],
                        "session_id": "session-private",
                        "state": "stopping",
                        "source": "kaizen",
                    },
                }

        adapter = Adapter()
        session = DrivenSession("session-private", "run-private", adapter, "claude", 30.0)
        tool_input = canonical_workflow_probe_input(probe_id)
        session.update_workflow({
            "workflow_id": "workflow-private",
            "session_id": "session-private",
            "agent_run_id": "run-private",
            "tool_use_id": "tool-private",
            "provider_task_id": "task-private",
            "source_model_io_id": "mio-private",
            "input_sha256": workflow_probe_input_sha256(probe_id),
            "state": "running",
            "source": "kaizen",
        })
        self.supervisor._driven = {"run-private": session}
        self.supervisor._live_test_authorized = True
        self.supervisor._gate_domains = {"model_provider_writes": {"evaluated": True, "ready": True}}
        self.supervisor._workflow_probe_stop_capabilities = {}
        self.supervisor._workflow_probe_stop_lock = threading.RLock()
        callback = {
            "callback": "canUseTool",
            "tool_name": "Workflow",
            "tool_input": tool_input,
            "options": {"toolUseID": "tool-private"},
        }

        class Store:
            @staticmethod
            def get(model_io_id: str) -> dict[str, object] | None:
                return {
                    "id": model_io_id,
                    "session_id": "session-private",
                    "agent_run_id": "run-private",
                    "direction": "inbound",
                    "boundary_kind": "callback_input",
                    "delivery_state": "committed",
                    "payload": json.dumps(callback, separators=(",", ":")).encode(),
                } if model_io_id == "mio-private" else None

        self.supervisor._model_io_store = Store()
        with mock.patch.dict(os.environ, {"KAIZEN_RUN_LIVE": "1"}):
            token = self.supervisor._mint_workflow_probe_stop_capability(
                agent_run_id="run-private",
                session_id="session-private",
                workflow_id="workflow-private",
                probe_id=probe_id,
            )
            self.assertEqual(repr(token), "<workflow-probe-capability>")
            first = self.supervisor._consume_workflow_probe_stop_capability(token)
            replay = self.supervisor._consume_workflow_probe_stop_capability(token)
            tokenless = self.supervisor._consume_workflow_probe_stop_capability(object())
        self.assertEqual(first["status"], "OK")
        self.assertEqual(replay["code"], "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED")
        self.assertEqual(tokenless["code"], "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED")
        self.assertEqual(adapter.probe_calls, 1)
        self.assertEqual(self.supervisor._handle_control({"op": "workflow/probe-stop", "args": {}})["code"], "DENIED_UNKNOWN_OP")

    def test_external_discovery_journals_each_folded_observation_before_live_projection(self) -> None:
        observed = {"observation_key": "a" * 64}
        projection = {
            "schema": "workflow_external_projection_v1",
            "workflow_id": "6a2eec65-79a4-4abf-9e32-5cba5a0b8fe5",
            "session_id": "session-1",
            "agent_run_id": "run-1",
            "source": "external",
            "authority": "observational",
            "control_confidence": "none",
            "controls": {},
            "observation_key": "a" * 64,
            "state": "running",
        }
        calls: list[dict[str, object]] = []

        class Journal:
            def record_external(inner_self, **kwargs: object) -> dict[str, object]:
                self.assertFalse(any(item.get("source") == "external" for item in self.session.workflow_snapshot()))
                calls.append(dict(kwargs))
                return {"status": "OK", "projection": projection}

        routes = {
            route: {
                "available": route in {"external_discovery", "private_transcript_scan"},
                **({} if route in {"external_discovery", "private_transcript_scan"} else {"code": "DENIED_WORKFLOW_ROUTE_UNPROVEN"}),
            }
            for route in WORKFLOW_ROUTES
        }
        self.supervisor._workflow_journal = Journal()
        with mock.patch.object(self.supervisor, "_workflow_routes", return_value=routes), mock.patch("kaizen_components.orchestration.supervisor.scan_external_claude_transcripts", return_value={"errors": [{"relative_path": "bad.jsonl", "code": "DENIED_EXTERNAL_SCAN_CORRUPT"}]}), mock.patch("kaizen_components.orchestration.supervisor.discover_external_workflow_events", return_value=[observed]):
            result = self.supervisor._handle_workflow_discover({
                "agent_run_id": "run-1",
                "session_id": "session-1",
                "root": "D:/private-claude",
            })
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["workflows"], [projection])
        self.assertEqual(result["errors"], [{"relative_path": "bad.jsonl", "code": "DENIED_EXTERNAL_SCAN_CORRUPT"}])
        self.assertEqual(calls, [{"session_id": "session-1", "agent_run_id": "run-1", "observation": observed}])
        landed = next(item for item in self.session.workflow_snapshot() if item.get("source") == "external")
        self.assertEqual(landed, projection)

    def test_explicit_discovery_bootstraps_only_observation_route_proofs(self) -> None:
        class Adapter(_Adapter):
            def __init__(inner_self) -> None:
                super().__init__()
                inner_self.proofs: dict[str, dict[str, object]] = {}

            def workflow_capability_results(inner_self) -> dict[str, object]:
                return {
                    "routes": [{
                        "route": route,
                        "available": route in inner_self.proofs,
                        "authority": WORKFLOW_ROUTE_AUTHORITIES[route],
                        **({} if route in inner_self.proofs else {"code": "DENIED_WORKFLOW_ROUTE_UNPROVEN"}),
                    } for route in WORKFLOW_ROUTES],
                }

            def record_workflow_route_probe(inner_self, route: str, proof: dict[str, object]) -> dict[str, object]:
                inner_self.proofs[route] = dict(proof)
                return inner_self.workflow_capability_results()

        adapter = Adapter()
        session = DrivenSession("session-probe", "run-probe", adapter, "claude", 30.0)
        self.supervisor._driven = {"run-probe": session}
        self.supervisor._workflow_journal = mock.Mock()
        scan = {
            "source": "claude_private_read_only",
            "authority": "observational",
            "sdk_version": "0.3.207",
            "root_fingerprint": "a" * 64,
            "scanned_bytes": 0,
            "event_count": 0,
            "observations": [],
            "errors": [],
        }
        with mock.patch("kaizen_components.orchestration.supervisor.scan_external_claude_transcripts", return_value=scan), mock.patch("kaizen_components.orchestration.supervisor.discover_external_workflow_events", return_value=[]):
            result = self.supervisor._handle_workflow_discover({
                "agent_run_id": "run-probe",
                "session_id": "session-probe",
                "root": "D:/private-claude",
            })
        self.assertEqual(result["status"], "OK")
        self.assertEqual(set(adapter.proofs), {"external_discovery", "private_transcript_scan"})
        self.assertTrue(all(proof["no_unauthorized_effects"] for proof in adapter.proofs.values()))
        self.assertFalse(self.supervisor._workflow_routes(session)["pause"]["available"])
