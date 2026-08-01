"""Static test mixins for workflow_service."""

from __future__ import annotations

from tests.workflow_service.support import (
    ClaudeSdkAdapter,
    ClaudeSdkAdapterError,
    PINNED_CLAUDE_SDK_VERSION,
    WORKFLOW_PROBE_AGENT_PROMPT,
    WORKFLOW_PROBE_SCRIPT,
    WorkflowServiceError,
    _bind_durable_revision_route_proof,
    build_workflow_relaunch_intent,
    canonical_workflow_probe_input,
    json,
    observation_route_proofs,
    relaunch_route_probe,
    revision_route_probe,
    revision_route_proofs,
    validate_canonical_workflow_probe_input,
    validate_workflow_input,
    validate_workflow_probe,
    validate_workflow_relaunch_intent,
    validate_workflow_route_probe,
    workflow_capabilities,
    workflow_input_sha256,
    workflow_module,
    workflow_probe,
    workflow_probe_input_sha256,
    workflow_relaunch_intent_sha256,
    workflow_relaunch_prompt,
)
class WorkflowCapabilityTestPart1:
    def test_facade_preserves_the_prior_public_import_surface(self) -> None:
        expected = [
            "MAX_EXTERNAL_EVENTS", "MAX_EXTERNAL_FILE_BYTES", "MAX_EXTERNAL_FILES", "MAX_EXTERNAL_RESULT_BYTES",
            "MAX_EXTERNAL_TOTAL_BYTES", "PINNED_CLAUDE_SDK_VERSION", "WORKFLOW_PROBE_AGENT_PROMPT",
            "WORKFLOW_PROBE_NAME", "WORKFLOW_PROBE_SCRIPT", "WorkflowProjection", "WorkflowServiceError",
            "build_workflow_relaunch_intent", "canonical_workflow_probe_input", "discover_external_workflow_events", "observation_route_proofs",
            "revision_route_proofs", "scan_external_claude_transcripts", "validate_canonical_workflow_probe_input",
            "validate_workflow_input", "validate_workflow_probe", "validate_workflow_relaunch_intent",
            "validate_workflow_route_probe", "unsupported_workflow_control", "workflow_capabilities", "workflow_input_sha256",
            "workflow_probe_input_sha256", "workflow_relaunch_intent_sha256", "workflow_relaunch_prompt",
        ]
        self.assertEqual(workflow_module.__all__, expected)
        self.assertTrue(all(hasattr(workflow_module, name) for name in expected))
        self.assertEqual(workflow_module.MAX_EXTERNAL_DEPTH, 4)

    def test_direct_routes_remain_dark_until_exact_live_probe(self) -> None:
        dark = workflow_capabilities(PINNED_CLAUDE_SDK_VERSION)
        self.assertFalse(dark["workflows"])
        self.assertTrue(all(not item["available"] for item in dark["routes"]))
        proven = workflow_capabilities(PINNED_CLAUDE_SDK_VERSION, workflow_probe=workflow_probe())
        routes = {item["route"]: item for item in proven["routes"]}
        self.assertTrue(all(routes[name]["available"] for name in ("launch", "status", "stop")))
        self.assertEqual(routes["stop"]["authority"], "query.stopTask")
        self.assertFalse(routes["pause"]["available"])

    def test_live_probe_digest_is_canonical_probe_bound_and_fail_closed(self) -> None:
        proof = workflow_probe()
        self.assertEqual(validate_workflow_probe(proof), proof)
        invalid_proofs = {
            "mismatched": {**proof, "input_sha256": "0" * 64},
            "cross_probe": {**proof, "input_sha256": workflow_probe_input_sha256("workflow-probe-2")},
            "uppercase": {**proof, "input_sha256": str(proof["input_sha256"]).upper()},
            "malformed": {**proof, "input_sha256": "not-a-sha256"},
            "missing": {key: value for key, value in proof.items() if key != "input_sha256"},
            "extra": {**proof, "unexpected": True},
        }
        for case, invalid in invalid_proofs.items():
            with self.subTest(case=case):
                with self.assertRaises(WorkflowServiceError) as raised:
                    validate_workflow_probe(invalid)
                self.assertEqual(raised.exception.code, "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED")
                capabilities = workflow_capabilities(PINNED_CLAUDE_SDK_VERSION, workflow_probe=invalid)
                routes = {item["route"]: item for item in capabilities["routes"]}
                self.assertFalse(capabilities["workflows"])
                for route in ("launch", "status", "stop"):
                    self.assertFalse(routes[route]["available"])
                    self.assertEqual(routes[route]["code"], "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED")

    def test_version_mismatch_denies_every_route(self) -> None:
        routes = workflow_capabilities("0.3.208", workflow_probe=workflow_probe())["routes"]
        self.assertTrue(all(item["code"] == "DENIED_WORKFLOW_VERSION_UNSUPPORTED" for item in routes))

    def test_completed_observation_scan_proves_only_read_only_routes(self) -> None:
        scan = {
            "source": "claude_private_read_only",
            "authority": "observational",
            "sdk_version": PINNED_CLAUDE_SDK_VERSION,
            "root_fingerprint": "a" * 64,
            "scanned_bytes": 0,
            "event_count": 0,
            "observations": [],
            "errors": [],
        }
        proofs = observation_route_proofs(scan, probe_id="observation-probe-1")
        routes = {item["route"]: item for item in workflow_capabilities(
            PINNED_CLAUDE_SDK_VERSION, route_probes=proofs,
        )["routes"]}
        self.assertTrue(routes["external_discovery"]["available"])
        self.assertTrue(routes["private_transcript_scan"]["available"])
        self.assertFalse(routes["pause"]["available"])
        with self.assertRaises(WorkflowServiceError):
            observation_route_proofs({**scan, "authority": "owned"}, probe_id="observation-probe-2")

    def test_durable_revision_evidence_proves_only_edit_and_save(self) -> None:
        proofs = {
            route: _bind_durable_revision_route_proof(revision_route_probe(route))
            for route in ("edit", "save")
        }
        with self.assertRaises(TypeError):
            proofs["save"]["route"] = "edit"
        routes = {item["route"]: item for item in workflow_capabilities(
            PINNED_CLAUDE_SDK_VERSION, route_probes=proofs,
        )["routes"]}
        self.assertTrue(routes["edit"]["available"])
        self.assertTrue(routes["save"]["available"])
        self.assertFalse(routes["rerun"]["available"])
        with self.assertRaises(WorkflowServiceError) as standalone:
            revision_route_proofs(probe_id="revision-probe-1")
        self.assertEqual(standalone.exception.code, "DENIED_WORKFLOW_ROUTE_UNPROVEN")
        boolean_only = {
            "status": "proven", "sdk_version": PINNED_CLAUDE_SDK_VERSION, "route": "save",
            "probe_id": "revision-probe-1", "exact_input_replayed": True,
            "no_unauthorized_effects": True, "immutable_revision_recorded": True,
            "revalidation_passed": True,
        }
        with self.assertRaises(WorkflowServiceError):
            validate_workflow_route_probe("save", boolean_only)
        with self.assertRaises(WorkflowServiceError):
            validate_workflow_route_probe("save", revision_route_probe("save"))
        adapter = ClaudeSdkAdapter()
        with self.assertRaises(ClaudeSdkAdapterError) as injected:
            adapter.record_workflow_route_probe("save", revision_route_probe("save"))
        self.assertEqual(injected.exception.code, "DENIED_WORKFLOW_ROUTE_UNPROVEN")
        adapter._initialized_runtime_version = PINNED_CLAUDE_SDK_VERSION
        adapter.record_workflow_route_probe("save", proofs["save"])
        adapter_routes = {item["route"]: item for item in adapter.workflow_capability_results()["routes"]}
        self.assertTrue(adapter_routes["save"]["available"])
        for field, value in (
            ("probe_id", "injected-event"),
            ("source_revision_event_sequence_no", 11),
            ("lineage_event_sha256", "A" * 64),
            ("expected_source_revision_id", "source-revision-edit"),
        ):
            route = "edit" if field == "expected_source_revision_id" else "save"
            with self.subTest(field=field), self.assertRaises(WorkflowServiceError):
                _bind_durable_revision_route_proof({**revision_route_probe(route), field: value})
        with self.assertRaises(WorkflowServiceError):
            validate_workflow_input({"script": "ok", "opaque": True})

    def test_canonical_live_probe_input_is_exact_and_probe_bound(self) -> None:
        value = canonical_workflow_probe_input("probe-1")
        self.assertEqual(validate_canonical_workflow_probe_input(value, probe_id="probe-1"), value)
        self.assertEqual(len(workflow_probe_input_sha256("probe-1")), 64)
        self.assertTrue(WORKFLOW_PROBE_SCRIPT.startswith("export const meta = {\n"))
        self.assertEqual(WORKFLOW_PROBE_SCRIPT.count("agent("), 1)
        self.assertIn(f"return await agent('{WORKFLOW_PROBE_AGENT_PROMPT}'", WORKFLOW_PROBE_SCRIPT)
        with self.assertRaises(WorkflowServiceError):
            validate_canonical_workflow_probe_input({**value, "title": "extra"}, probe_id="probe-1")
        with self.assertRaises(WorkflowServiceError):
            validate_canonical_workflow_probe_input(value, probe_id="probe-2")

    def test_pause_stays_noncallable_while_exact_relaunch_proofs_brighten_only_their_route(self) -> None:
        proofs: dict[str, dict[str, object]] = {}
        pause = {
            "status": "proven",
            "sdk_version": PINNED_CLAUDE_SDK_VERSION,
            "route": "pause",
            "probe_id": "pause-proof-1",
            "exact_input_replayed": True,
            "no_unauthorized_effects": True,
            "checkpoint_fidelity": True,
            "no_lost_or_duplicated_work": True,
        }
        with self.assertRaises(WorkflowServiceError) as raised:
            validate_workflow_route_probe("pause", pause)
        self.assertEqual(raised.exception.code, "DENIED_WORKFLOW_PAUSE_UNSUPPORTED")
        proofs["pause"] = pause
        for route in ("resume", "restart", "rerun"):
            proof = relaunch_route_probe(route, revised=route == "rerun")
            proofs[route] = proof
            self.assertEqual(validate_workflow_route_probe(route, proof), proof)
        routes = {item["route"]: item for item in workflow_capabilities(
            PINNED_CLAUDE_SDK_VERSION,
            workflow_probe=workflow_probe(),
            route_probes=proofs,
        )["routes"]}
        self.assertFalse(routes["pause"]["available"])
        self.assertEqual(routes["pause"]["code"], "DENIED_WORKFLOW_PAUSE_UNSUPPORTED")
        self.assertEqual(routes["pause"]["authority"], "none")
        for route in ("resume", "restart", "rerun"):
            self.assertTrue(routes[route]["available"])
            self.assertEqual(routes[route]["authority"], "model_mediated_workflow")

        unproven = {item["route"]: item for item in workflow_capabilities(
            PINNED_CLAUDE_SDK_VERSION, workflow_probe=workflow_probe(),
        )["routes"]}
        for route in ("resume", "restart", "rerun"):
            self.assertFalse(unproven[route]["available"])
            self.assertEqual(unproven[route]["authority"], "model_mediated_workflow")
            self.assertEqual(unproven[route]["code"], f"DENIED_WORKFLOW_{route.upper()}_MODEL_MEDIATION_REQUIRED")

    def test_relaunch_route_proofs_reject_unbound_lineage_hashes_terminal_and_route_semantics(self) -> None:
        """Reject any hand-built proof that breaks predecessor, intent, callback, successor, terminal, or route binding."""

        mutations = {
            "same_workflow": ("successor_workflow_id", "workflow-predecessor"),
            "same_task": ("successor_provider_task_id", "task-predecessor"),
            "same_run": ("successor_provider_run_id", "wf_predecessor-1"),
            "wrong_callback_hash": ("callback_input_sha256", "d" * 64),
            "wrong_callback_row": ("callback_source_model_io_id", "mi-other-callback"),
            "nonterminal": ("successor_terminal_state", "running"),
            "failed_terminal": ("successor_terminal_success", False),
            "extra_call": ("workflow_tool_call_count", 2),
            "unauthorized_effect": ("unauthorized_effect_count", 1),
            "out_of_order": ("successor_callback_sequence_no", 20),
        }
        for route in ("resume", "restart", "rerun"):
            proof = relaunch_route_probe(route, revised=True)
            for case, (field, value) in mutations.items():
                malformed = {**proof, field: value}
                with self.subTest(route=route, case=case), self.assertRaises(WorkflowServiceError):
                    validate_workflow_route_probe(route, malformed)
            wrong_revision = {**proof, "source_revision_input_sha256": "e" * 64}
            with self.subTest(route=route, case="revision_hash"), self.assertRaises(WorkflowServiceError):
                validate_workflow_route_probe(route, wrong_revision)
        restart = relaunch_route_probe("restart")
        for field in ("fresh_execution", "resume_from_run_id_absent"):
            with self.subTest(route="restart", field=field), self.assertRaises(WorkflowServiceError):
                validate_workflow_route_probe("restart", {**restart, field: False})
        restart_cache_claim = {**restart, "cached_results_preserved": True}
        with self.assertRaises(WorkflowServiceError):
            validate_workflow_route_probe("restart", restart_cache_claim)
        for field, value in (
            ("successor_execution_sha256", restart["predecessor_execution_sha256"]),
            ("resume_run_reference_count", 1),
        ):
            with self.subTest(route="restart", field=field), self.assertRaises(WorkflowServiceError):
                validate_workflow_route_probe("restart", {**restart, field: value})
        for route in ("resume", "rerun"):
            proof = relaunch_route_probe(route)
            with self.subTest(route=route, field="predecessor_run"), self.assertRaises(WorkflowServiceError):
                validate_workflow_route_probe(route, {**proof, "expected_resume_from_run_id": "wf_other-run"})
            with self.subTest(route=route, field="cache_count"), self.assertRaises(WorkflowServiceError):
                validate_workflow_route_probe(route, {**proof, "successor_cached_result_count": 1})
            digest_field = "successor_checkpoint_sha256" if route == "resume" else "successor_cached_results_sha256"
            with self.subTest(route=route, field=digest_field), self.assertRaises(WorkflowServiceError):
                validate_workflow_route_probe(route, {**proof, digest_field: "f" * 64})

    def test_immutable_relaunch_intents_are_deterministic_and_fail_closed(self) -> None:
        source = {"script": "export const meta = {name:'x',description:'x',phases:[]}; return 1", "args": {"value": 7}}
        source_copy = json.loads(json.dumps(source))
        occurrence = {
            "workflow_id": "workflow-source-1",
            "session_id": "session-source-1",
            "source_model_io_id": "model-io-source-1",
            "source": "kaizen",
            "authority": "owned",
            "state": "killed",
            "provider_run_id": "wf_source-run-1",
            "input_sha256": workflow_input_sha256(source),
        }
        first = build_workflow_relaunch_intent("resume", source, occurrence, session_id="session-source-1")
        second = build_workflow_relaunch_intent("resume", source, occurrence, session_id="session-source-1")
        self.assertEqual(first, second)
        self.assertEqual(source, source_copy)
        self.assertEqual(first["source_input"], source)
        self.assertEqual(first["expected_input"], {**source, "resumeFromRunId": "wf_source-run-1"})
        self.assertEqual(first["expected_input_sha256"], workflow_input_sha256(first["expected_input"]))
        restarted = build_workflow_relaunch_intent("restart", source, occurrence, session_id="session-source-1")
        rerun = build_workflow_relaunch_intent("rerun", source, occurrence, session_id="session-source-1")
        self.assertEqual(restarted["expected_input"], source)
        self.assertNotIn("predecessor_run_id", restarted)
        self.assertEqual(rerun["expected_input"], {**source, "resumeFromRunId": "wf_source-run-1"})
        self.assertEqual(rerun["predecessor_run_id"], "wf_source-run-1")
        self.assertEqual(rerun["source_input_sha256"], occurrence["input_sha256"])
        revised_source = {**source, "script": "export const meta = {name:'revised',description:'x',phases:[]}; return 2"}
        revised_occurrence = {
            **occurrence,
            "source_revision_id": "revision-source-1",
            "revision_input_sha256": workflow_input_sha256(revised_source),
        }
        revised = build_workflow_relaunch_intent(
            "rerun", revised_source, revised_occurrence, session_id="session-source-1",
        )
        self.assertEqual(revised["source_revision_id"], "revision-source-1")
        self.assertEqual(revised["expected_input"], {**revised_source, "resumeFromRunId": "wf_source-run-1"})

        self.assertEqual(validate_workflow_relaunch_intent(first), first)
        self.assertEqual(workflow_relaunch_intent_sha256(first), workflow_relaunch_intent_sha256(second))
        prompt = workflow_relaunch_prompt(first)
        self.assertTrue(prompt.startswith("KAIZEN_WORKFLOW_RELAUNCH_V1\nRoute: resume\n"))
        self.assertIn('"resumeFromRunId":"wf_source-run-1"', prompt)
        altered = {**first, "expected_input_sha256": "0" * 64}
        with self.assertRaises(WorkflowServiceError) as raised:
            validate_workflow_relaunch_intent(altered)
        self.assertEqual(raised.exception.code, "DENIED_MODEL_IO_REPLAY_MISMATCH")
        with self.assertRaises(WorkflowServiceError) as raised:
            build_workflow_relaunch_intent(
                "restart",
                {"scriptPath": "D:/workflow.js"},
                {**occurrence, "input_sha256": workflow_input_sha256({"scriptPath": "D:/workflow.js"})},
                session_id="session-source-1",
            )
        self.assertEqual(raised.exception.field, "workflow.input.scriptPath")

        failures = (
            ({**occurrence, "session_id": "foreign"}, "session-source-1", "DENIED_WORKFLOW_SCOPE_MISMATCH"),
            ({**occurrence, "input_sha256": "f" * 64}, "session-source-1", "DENIED_WORKFLOW_REVISION_LINEAGE"),
            ({**occurrence, "state": "running"}, "session-source-1", "DENIED_WORKFLOW_RELAUNCH_REQUIRES_TERMINAL"),
            ({**occurrence, "state": "completed"}, "session-source-1", "DENIED_WORKFLOW_RESUME_REQUIRES_STOPPED_RUN"),
            ({**occurrence, "source": "external"}, "session-source-1", "DENIED_WORKFLOW_OBSERVATIONAL_ONLY"),
        )
        for candidate, session_id, code in failures:
            with self.subTest(code=code), self.assertRaises(WorkflowServiceError) as raised:
                build_workflow_relaunch_intent("resume", source, candidate, session_id=session_id)
            self.assertEqual(raised.exception.code, code)
