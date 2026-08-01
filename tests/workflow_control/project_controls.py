"""Static test mixins for workflow_control."""

from __future__ import annotations

from tests._workflow_control_support import (
    DrivenSession,
    Supervisor,
    TURN_IDLE,
    WORKFLOW_ROUTES,
    WORKFLOW_ROUTE_AUTHORITIES,
    _Adapter,
    json,
    mock,
    threading,
    workflow_input_sha256,
)
class WorkflowControlTestPart1:
    def setUp(self) -> None:
        self.adapter = _Adapter()
        self.session = DrivenSession("session-1", "run-1", self.adapter, "claude", 30.0)
        self.session.update_workflow({
            "workflow_id": "workflow-1",
            "session_id": "session-1",
            "state": "running",
            "source": "kaizen",
        })
        self.supervisor = Supervisor.__new__(Supervisor)
        self.supervisor._driven = {"run-1": self.session}
        self.supervisor._driven_lock = threading.RLock()

    def test_list_projects_route_controls_and_stop_uses_owning_adapter(self) -> None:
        listed = self.supervisor._handle_workflow_list({"agent_run_id": "run-1", "session_id": "session-1"})
        self.assertEqual(listed["status"], "OK")
        self.assertTrue(listed["workflows"][0]["controls"]["stop"])
        self.assertFalse(listed["workflows"][0]["controls"]["pause"])
        stopped = self.supervisor._handle_workflow_control({
            "agent_run_id": "run-1",
            "workflow_id": "workflow-1",
            "action": "stop",
        })
        self.assertEqual(stopped["status"], "OK")
        self.assertEqual(self.adapter.stop_calls, 1)

    def test_revision_lineage_survives_later_provider_updates_as_an_exact_trio(self) -> None:
        self.assertTrue(self.session.update_workflow({
            "workflow_id": "workflow-1", "session_id": "session-1", "state": "running", "source": "kaizen",
            "source_revision_id": "revision-1", "revision_input_sha256": "a" * 64, "revision_route": "save",
        }))
        self.assertTrue(self.session.update_workflow({
            "workflow_id": "workflow-1", "session_id": "session-1", "state": "completed", "source": "kaizen",
        }))
        retained = self.session.workflow_snapshot()[0]
        self.assertEqual(
            {key: retained[key] for key in ("source_revision_id", "revision_input_sha256", "revision_route")},
            {"source_revision_id": "revision-1", "revision_input_sha256": "a" * 64, "revision_route": "save"},
        )
        self.assertFalse(self.session.update_workflow({
            "workflow_id": "workflow-1", "session_id": "session-1", "state": "completed", "source": "kaizen",
            "source_revision_id": "revision-2",
        }))

    def test_relaunch_projection_preserves_nonbootstrap_denials_and_requires_direct_proof(self) -> None:
        unavailable = self.supervisor._project_truthful_workflow_routes(None)
        self.assertEqual(unavailable["resume"]["code"], "DENIED_WORKFLOW_CAPABILITIES_UNAVAILABLE")
        version_denied = {
            "routes": [{
                "route": route,
                "available": False,
                "authority": WORKFLOW_ROUTE_AUTHORITIES[route],
                "code": "DENIED_WORKFLOW_VERSION_UNSUPPORTED",
            } for route in WORKFLOW_ROUTES],
        }
        projected = self.supervisor._project_truthful_workflow_routes(version_denied)
        self.assertEqual(projected["resume"]["code"], "DENIED_WORKFLOW_VERSION_UNSUPPORTED")
        bootstrap_without_direct = {
            "routes": [{
                "route": route,
                "available": False,
                "authority": WORKFLOW_ROUTE_AUTHORITIES[route],
                "code": f"DENIED_WORKFLOW_{route.upper()}_MODEL_MEDIATION_REQUIRED" if route in {"resume", "restart", "rerun"} else "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED",
            } for route in WORKFLOW_ROUTES],
        }
        projected = self.supervisor._project_truthful_workflow_routes(bootstrap_without_direct)
        self.assertEqual(projected["resume"]["code"], "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED")
        relaunch_proven = {
            "routes": [{
                "route": route,
                "available": route in {"resume", "restart", "rerun"},
                "authority": WORKFLOW_ROUTE_AUTHORITIES[route],
                **({} if route in {"resume", "restart", "rerun"} else {"code": "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED"}),
            } for route in WORKFLOW_ROUTES],
        }
        projected = self.supervisor._project_truthful_workflow_routes(relaunch_proven)
        self.assertEqual(projected["resume"]["code"], "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED")
        self.assertFalse(projected["resume"]["available"])

    def test_proven_relaunch_controls_follow_exact_terminal_state_rules(self) -> None:
        class ProvenAdapter(_Adapter):
            def workflow_capability_results(inner_self) -> dict[str, object]:
                return {
                    "routes": [{
                        "route": route,
                        "available": route in {"launch", "status", "stop", "resume", "restart", "rerun"},
                        "authority": WORKFLOW_ROUTE_AUTHORITIES[route],
                        **({} if route in {"launch", "status", "stop", "resume", "restart", "rerun"}
                           else {"code": "DENIED_WORKFLOW_ROUTE_UNPROVEN"}),
                    } for route in WORKFLOW_ROUTES],
                }

        session = DrivenSession("session-states", "run-states", ProvenAdapter(), "claude", 30.0)
        for suffix, state in (("running", "running"), ("killed", "killed"), ("completed", "completed"), ("lost", "control_lost")):
            session.update_workflow({
                "workflow_id": f"workflow-{suffix}", "session_id": "session-states", "state": state,
                "source": "kaizen",
                **({"provider_run_id": f"wf_{suffix}-run-1"} if state in {"killed", "completed"} else {}),
            })
        self.supervisor._driven = {"run-states": session}
        listed = self.supervisor._handle_workflow_list({"agent_run_id": "run-states"})
        rows = {item["state"]: item["controls"] for item in listed["workflows"]}
        self.assertTrue(rows["running"]["stop"])
        self.assertFalse(rows["running"]["resume"])
        self.assertFalse(rows["running"]["restart"])
        self.assertTrue(rows["killed"]["resume"])
        self.assertTrue(rows["killed"]["restart"])
        self.assertTrue(rows["killed"]["rerun"])
        self.assertFalse(rows["completed"]["resume"])
        self.assertTrue(rows["completed"]["restart"])
        self.assertTrue(rows["completed"]["rerun"])
        self.assertFalse(rows["control_lost"]["resume"])
        self.assertFalse(rows["control_lost"]["restart"])
        self.assertFalse(rows["control_lost"]["rerun"])

    def test_unproven_route_and_external_control_fail_closed(self) -> None:
        unavailable = self.supervisor._handle_workflow_control({
            "agent_run_id": "run-1",
            "workflow_id": "workflow-1",
            "action": "pause",
        })
        self.assertEqual(unavailable["code"], "DENIED_WORKFLOW_PAUSE_UNSUPPORTED")
        self.session.update_workflow({
            "workflow_id": "external-1",
            "session_id": "session-1",
            "state": "running",
            "source": "external",
        })
        denied = self.supervisor._handle_workflow_control({
            "agent_run_id": "run-1",
            "workflow_id": "external-1",
            "action": "stop",
        })
        self.assertEqual(denied["code"], "DENIED_WORKFLOW_OBSERVATIONAL_ONLY")
        self.assertEqual(self.adapter.stop_calls, 0)

    def test_fabricated_noncallable_route_availability_cannot_dispatch_effects(self) -> None:
        class FabricatedAdapter(_Adapter):
            def __init__(inner_self) -> None:
                super().__init__()
                inner_self.effects: list[tuple[str, str]] = []

            def workflow_capability_results(inner_self) -> dict[str, object]:
                return {
                    "routes": [{
                        "route": route,
                        "available": True,
                        "authority": "fabricated",
                    } for route in WORKFLOW_ROUTES],
                }

            def __getattr__(inner_self, name: str):
                if name in {"pause_workflow", "resume_workflow", "restart_workflow", "rerun_workflow"}:
                    return lambda workflow_id: inner_self.effects.append((name, workflow_id)) or {"status": "OK"}
                raise AttributeError(name)

        adapter = FabricatedAdapter()
        session = DrivenSession("session-fabricated", "run-fabricated", adapter, "claude", 30.0)
        session.update_workflow({
            "workflow_id": "workflow-fabricated",
            "session_id": "session-fabricated",
            "state": "running",
            "source": "kaizen",
        })
        self.supervisor._driven = {"run-fabricated": session}
        codes = {
            "pause": "DENIED_WORKFLOW_PAUSE_UNSUPPORTED",
            "resume": "DENIED_WORKFLOW_CAPABILITIES_UNAVAILABLE",
            "restart": "DENIED_WORKFLOW_CAPABILITIES_UNAVAILABLE",
            "rerun": "DENIED_WORKFLOW_CAPABILITIES_UNAVAILABLE",
        }
        for route, code in codes.items():
            with self.subTest(route=route):
                result = self.supervisor._handle_workflow_control({
                    "agent_run_id": "run-fabricated",
                    "workflow_id": "workflow-fabricated",
                    "action": route,
                })
                self.assertEqual(result["code"], code)
                self.assertEqual(result["route"], route)
        self.assertEqual(adapter.effects, [])

    def test_control_rejects_scope_extras_and_direct_launch(self) -> None:
        self.assertEqual(self.supervisor._handle_workflow_control({
            "agent_run_id": "run-1",
            "session_id": "session-other",
            "workflow_id": "workflow-1",
            "action": "stop",
        })["code"], "DENIED_WORKFLOW_SCOPE_MISMATCH")
        self.assertEqual(self.supervisor._handle_workflow_control({
            "agent_run_id": "run-1",
            "workflow_id": "workflow-1",
            "action": "stop",
            "unexpected": True,
        })["code"], "DENIED_WORKFLOW_FIELDS_REQUIRED")
        self.assertEqual(self.supervisor._handle_workflow_control({
            "agent_run_id": "run-1",
            "workflow_id": "workflow-1",
            "action": "launch",
        })["code"], "DENIED_WORKFLOW_DIRECT_LAUNCH_UNSUPPORTED")

    def test_relaunch_source_selects_exact_original_or_revision_and_rejects_foreign_rows(self) -> None:
        original_input = {"script": "return 1", "args": {"cache": "original"}}
        revised_input = {"script": "return 2", "args": {"cache": "revision"}}
        callback = {
            "callback": "canUseTool",
            "tool_name": "Workflow",
            "tool_input": original_input,
            "options": {"toolUseID": "tool-relaunch"},
        }
        revision = {
            "edited_payload": {**callback, "tool_input": revised_input},
            "reason": "selected revision",
            "revises_model_io_id": "mio-relaunch",
        }
        entries = {
            "mio-relaunch": {
                "session_id": "session-1", "agent_run_id": "run-1", "direction": "inbound",
                "boundary_kind": "callback_input", "delivery_state": "committed",
                "payload": json.dumps(callback, separators=(",", ":")).encode(),
            },
            "revision-relaunch": {
                "session_id": "session-1", "agent_run_id": "run-1", "direction": "internal",
                "boundary_kind": "revision", "delivery_state": "recorded",
                "payload": json.dumps(revision, separators=(",", ":")).encode(),
            },
        }
        self.supervisor._model_io_store = mock.Mock(get=lambda model_io_id: entries.get(model_io_id))
        occurrence = {
            "workflow_id": "workflow-relaunch", "session_id": "session-1", "agent_run_id": "run-1",
            "tool_use_id": "tool-relaunch", "source_model_io_id": "mio-relaunch", "state": "killed",
            "source": "kaizen", "provider_run_id": "wf_relaunch-run-1",
            "input_sha256": workflow_input_sha256(original_input),
        }
        source, denial = self.supervisor._workflow_relaunch_source(self.session, occurrence)
        self.assertIsNone(denial)
        self.assertEqual(source, original_input)
        revised_occurrence = {
            **occurrence,
            "source_revision_id": "revision-relaunch",
            "revision_input_sha256": workflow_input_sha256(revised_input),
        }
        source, denial = self.supervisor._workflow_relaunch_source(self.session, revised_occurrence)
        self.assertIsNone(denial)
        self.assertEqual(source, revised_input)
        entries["revision-relaunch"] = {**entries["revision-relaunch"], "session_id": "foreign"}
        source, denial = self.supervisor._workflow_relaunch_source(self.session, revised_occurrence)
        self.assertIsNone(source)
        self.assertEqual(denial["code"], "DENIED_WORKFLOW_REVISION_LINEAGE")

    def test_model_mediated_resume_stages_before_launch_and_returns_no_exact_input(self) -> None:
        source_input = {"script": "return 1", "args": {"value": 7}}
        callback = {
            "callback": "canUseTool", "tool_name": "Workflow", "tool_input": source_input,
            "options": {"toolUseID": "tool-resume"},
        }
        occurrence = {
            "workflow_id": "workflow-resume", "session_id": "session-1", "agent_run_id": "run-1",
            "tool_use_id": "tool-resume", "source_model_io_id": "mio-resume", "state": "killed",
            "source": "kaizen", "authority": "owned", "provider_run_id": "wf_resume-run-1",
            "input_sha256": workflow_input_sha256(source_input),
        }
        self.session.update_workflow(occurrence)
        self.supervisor._model_io_store = mock.Mock(get=lambda model_io_id: {
            "session_id": "session-1", "agent_run_id": "run-1", "direction": "inbound",
            "boundary_kind": "callback_input", "delivery_state": "committed",
            "payload": json.dumps(callback, separators=(",", ":")).encode(),
        } if model_io_id == "mio-resume" else None)
        staged: list[dict[str, object]] = []

        def stage(intent: dict[str, object]) -> dict[str, object]:
            staged.append(intent)
            return {
                "status": "OK", "latch_id": "latch-resume", "intent_model_io_id": "mio-intent-resume", "route": "resume",
                "expected_input_sha256": intent["expected_input_sha256"],
            }

        self.adapter.stage_workflow_relaunch = stage
        self.adapter.cancel_workflow_relaunch = lambda latch_id: {
            "status": "OK", "canceled": True, "latch_id": latch_id,
        }
        self.adapter.wait_workflow_relaunch_ready = lambda latch_id, intent_model_io_id: {
            "status": "OK",
            "ready": True,
            "latch_id": latch_id,
            "intent_model_io_id": intent_model_io_id,
            "turn_id": "turn-resume",
        }
        self.adapter.release_workflow_relaunch = lambda latch_id, intent_model_io_id, turn_id: {
            "status": "OK",
            "released": True,
            "idempotent": False,
            "latch_id": latch_id,
            "intent_model_io_id": intent_model_io_id,
            "turn_id": turn_id,
        }
        launched: list[dict[str, object]] = []

        def reserve(session: DrivenSession):
            reservation, denial = session.reserve_turn()
            self.assertIsNone(denial)
            return reservation, None, None

        def launch(session: DrivenSession, prompt: str, adapter_prompt: str, **kwargs: object):
            launched.append({"prompt": prompt, "adapter_prompt": adapter_prompt, **kwargs})
            self.assertTrue(session.commit_turn(kwargs["reservation"]))
            return {"status": "OK", "agent_run_id": "run-1", "turn_state": "running"}

        with mock.patch.object(self.supervisor, "_reserve_driven_turn", side_effect=reserve), mock.patch.object(
            self.supervisor, "_launch_driven_turn", side_effect=launch,
        ):
            result = self.supervisor._handle_workflow_control({
                "agent_run_id": "run-1", "workflow_id": "workflow-resume", "action": "resume",
            })
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["route"], "resume")
        self.assertNotIn("expected_input", result)
        self.assertTrue(result["invoked"])
        self.assertFalse(result["idempotent"])
        self.assertEqual(len(staged), 1)
        self.assertEqual(staged[0]["expected_input"]["resumeFromRunId"], "wf_resume-run-1")
        self.assertIn("KAIZEN_WORKFLOW_RELAUNCH_V1", launched[0]["adapter_prompt"])
        self.assertEqual(launched[0]["workflow_relaunch_latch_id"], "latch-resume")
        in_flight = self.supervisor._handle_workflow_control({
            "agent_run_id": "run-1", "workflow_id": "workflow-resume", "action": "resume",
        })
        self.assertEqual(in_flight["status"], "OK")
        self.assertFalse(in_flight["invoked"])
        self.assertTrue(in_flight["idempotent"])
        self.assertTrue(in_flight["in_flight"])
        self.assertEqual(len(staged), 1)
        self.assertEqual(len(launched), 1)
        drift = self.supervisor._handle_workflow_relaunch(self.session, occurrence, "restart")
        self.assertEqual(drift["code"], "DENIED_MODEL_IO_REPLAY_MISMATCH")
        self.assertEqual(len(staged), 1)
        self.session.clear_workflow_relaunch("latch-resume")
        with self.session.lock:
            self.session.state = TURN_IDLE
        self.session.update_workflow({
            "workflow_id": "workflow-resume-successor", "session_id": "session-1", "state": "launching",
            "source": "kaizen", "predecessor_workflow_id": "workflow-resume", "relaunch_route": "resume",
            "relaunch_intent_sha256": result["relaunch_intent_sha256"],
        })
        replay = self.supervisor._handle_workflow_control({
            "agent_run_id": "run-1", "workflow_id": "workflow-resume", "action": "resume",
        })
        self.assertEqual(replay["status"], "OK")
        self.assertFalse(replay["invoked"])
        self.assertTrue(replay["idempotent"])
        self.assertEqual(len(staged), 1)
