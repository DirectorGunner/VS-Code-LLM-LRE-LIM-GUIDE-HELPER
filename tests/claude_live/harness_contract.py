"""Static test mixins for claude_live."""

from __future__ import annotations

from tests._claude_live_support import (
    Path,
    REPO_ROOT,
    WorkflowServiceError,
    _EXTERNAL_BLOCK_CODES,
    _LIVE_SCENARIO,
    _REQUIRED_WORKFLOW_ROUTES,
    _RUNTIME_ROOT,
    _WALL_TIMEOUT_SECONDS,
    _WORKFLOW_ROUTE_NAMES,
    _assert_p4b_pause_unsupported,
    _assert_p4b_relaunch_evidence,
    _rmtree,
    json,
    kaizen,
    os,
    subprocess,
    sys,
    tempfile,
    validate_workflow_route_probe,
)
class ClaudeLiveHarnessContractTestPart1:

    def test_embedded_live_scenario_remains_python_syntax_valid(self) -> None:
        compile(_LIVE_SCENARIO, "<claude-v6-live-scenario>", "exec")

    def test_relaunch_fixture_requires_committed_lineage_terminal_and_route_specific_evidence(self) -> None:
        for action in ("resume", "restart", "rerun"):
            source_digest = "a" * 64
            expected_digest = source_digest if action == "restart" else "b" * 64
            predecessor = {
                "workflow_id": "workflow-old",
                "source_model_io_id": "mi-old-source",
                "last_event_model_io_id": "mi-old-terminal",
                "provider_task_id": "task-old",
                "provider_run_id": "wf_old-run",
                "state": "killed" if action == "resume" else "completed",
                "source_revision_id": None,
                "revision_input_sha256": None,
                "selected_input_sha256": source_digest,
            }
            proof: dict[str, object] = {
                "status": "proven",
                "sdk_version": "0.3.207",
                "route": action,
                "probe_id": f"{action}-proof",
                "exact_input_replayed": True,
                "no_unauthorized_effects": True,
                "source_workflow_id": "workflow-old",
                "predecessor_workflow_id": "workflow-old",
                "source_model_io_id": "mi-old-source",
                "predecessor_provider_task_id": "task-old",
                "predecessor_provider_run_id": "wf_old-run",
                "predecessor_state": predecessor["state"],
                "predecessor_terminal_source_model_io_id": "mi-old-terminal",
                "successor_workflow_id": f"workflow-new-{action}",
                "successor_source_model_io_id": f"mi-new-callback-{action}",
                "successor_provider_task_id": f"task-new-{action}",
                "successor_provider_run_id": f"wf_new-{action}",
                "relaunch_intent_model_io_id": f"mi-intent-{action}",
                "relaunch_intent_sha256": "c" * 64,
                "source_input_sha256": source_digest,
                "expected_input_sha256": expected_digest,
                "replayed_input_sha256": expected_digest,
                "callback_input_sha256": expected_digest,
                "callback_source_model_io_id": f"mi-new-callback-{action}",
                "terminal_source_model_io_id": f"mi-new-terminal-{action}",
                "successor_terminal_state": "completed",
                "successor_terminal_success": True,
                "workflow_tool_call_count": 1,
                "unauthorized_effect_count": 0,
                "source_model_io_sequence_no": 10,
                "predecessor_terminal_sequence_no": 20,
                "relaunch_intent_sequence_no": 30,
                "successor_callback_sequence_no": 40,
                "successor_terminal_sequence_no": 50,
            }
            if action == "resume":
                proof.update({
                    "expected_resume_from_run_id": "wf_old-run",
                    "checkpoint_fidelity": True,
                    "cached_results_preserved": True,
                    "predecessor_checkpoint_sha256": "d" * 64,
                    "successor_checkpoint_sha256": "d" * 64,
                    "predecessor_cached_result_count": 2,
                    "successor_cached_result_count": 2,
                })
            elif action == "restart":
                proof.update({
                    "immutable_source_replayed": True,
                    "fresh_execution": True,
                    "resume_from_run_id_absent": True,
                    "predecessor_execution_sha256": "d" * 64,
                    "successor_execution_sha256": "e" * 64,
                    "resume_run_reference_count": 0,
                })
            else:
                proof.update({
                    "expected_resume_from_run_id": "wf_old-run",
                    "immutable_source_replayed": True,
                    "cached_results_preserved": True,
                    "predecessor_cached_results_sha256": "d" * 64,
                    "successor_cached_results_sha256": "d" * 64,
                    "predecessor_cached_result_count": 2,
                    "successor_cached_result_count": 2,
                })
            control: dict[str, object] = {
                "status": "OK",
                "workflow_id": f"workflow-new-{action}",
                "provider_task_id": f"task-new-{action}",
                "provider_run_id": f"wf_new-{action}",
                "workflow_state": "completed",
                "route_proof": proof,
            }
            _assert_p4b_relaunch_evidence(self, action, control, predecessor)
            for field, value in (
                ("workflow_id", "workflow-old"),
                ("provider_task_id", "task-old"),
                ("provider_run_id", "wf_old-run"),
                ("workflow_state", "running"),
            ):
                malformed = json.loads(json.dumps(control))
                malformed[field] = value
                with self.subTest(action=action, field=field), self.assertRaises(AssertionError):
                    _assert_p4b_relaunch_evidence(self, action, malformed, predecessor)
            for field, value in (
                ("callback_input_sha256", "f" * 64),
                ("callback_source_model_io_id", "mi-other"),
                ("successor_terminal_success", False),
                ("workflow_tool_call_count", 2),
                ("unauthorized_effect_count", 1),
            ):
                malformed = json.loads(json.dumps(control))
                malformed["route_proof"][field] = value
                with self.subTest(action=action, proof_field=field), self.assertRaises((AssertionError, WorkflowServiceError)):
                    _assert_p4b_relaunch_evidence(self, action, malformed, predecessor)

    def test_pause_is_explicitly_unsupported_and_excluded_from_required_live_routes(self) -> None:
        control = {"status": "DENIED", "code": "DENIED_WORKFLOW_PAUSE_UNSUPPORTED"}
        capability = {"available": False, "code": "DENIED_WORKFLOW_PAUSE_UNSUPPORTED", "authority": "none"}
        _assert_p4b_pause_unsupported(self, control, capability)
        self.assertNotIn("pause", _REQUIRED_WORKFLOW_ROUTES)
        self.assertIn("pause", _WORKFLOW_ROUTE_NAMES)
        with self.assertRaises(WorkflowServiceError) as raised:
            validate_workflow_route_probe("pause", {
                "status": "proven",
                "sdk_version": "0.3.207",
                "route": "pause",
                "probe_id": "pause-proof",
                "exact_input_replayed": True,
                "no_unauthorized_effects": True,
            })
        self.assertEqual(raised.exception.code, "DENIED_WORKFLOW_PAUSE_UNSUPPORTED")

    def test_bootstrap_gate_uses_only_direct_routes_before_route_specific_probes(self) -> None:
        self.assertNotIn("all(refreshed_routes", _LIVE_SCENARIO)
        self.assertIn("for route in DIRECT_ROUTES", _LIVE_SCENARIO)
        self.assertIn("run_relaunch_probe", _LIVE_SCENARIO)

class LiveClaudeV6AcceptanceTestPart1:

    def _require_installed_runtime(self) -> None:
        from kaizen_components.orchestration import claude_runtime

        try:
            validated = claude_runtime.validate_runtime(_RUNTIME_ROOT, source_root=claude_runtime.source_package_root())
        except claude_runtime.ClaudeRuntimeError as error:
            self.fail(f"installed pinned Claude runtime is not valid: {error.code} field={error.field}")
        self.assertEqual(validated["integrity"]["sdk_version"], "0.3.207")

    def _drive_real(self) -> dict:
        full_env = dict(os.environ)
        full_env["KAIZEN_CLAUDE_PROVIDER_RUNTIME_ROOT"] = str(_RUNTIME_ROOT)
        full_env["KAIZEN_CLAUDE_PROVIDER_RETRIES"] = "0"
        for key in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
            full_env.pop(key, None)
        scratch_parent = REPO_ROOT / "AI" / "work" / "v6-live-claude"
        scratch_parent.mkdir(parents=True, exist_ok=True)
        root = Path(tempfile.mkdtemp(prefix="v6-live-claude-", dir=str(scratch_parent)))
        try:
            rc, payload = kaizen(root, "K1", timeout=60.0)
            self.assertEqual(rc, 0, payload)
            full_env["KAIZEN_REPO_ROOT"] = str(root)
            process = subprocess.run(
                [sys.executable, "-c", _LIVE_SCENARIO],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=str(REPO_ROOT),
                env=full_env,
                timeout=_WALL_TIMEOUT_SECONDS,
            )
            self.assertEqual(process.returncode, 0, f"live scenario exited {process.returncode}; stderr={process.stderr[-2000:]}")
            for line in process.stdout.splitlines():
                if line.startswith("RESULT "):
                    return json.loads(line[len("RESULT "):])
            self.fail(f"live scenario returned no RESULT; stderr={process.stderr[-2000:]}")
        finally:
            _rmtree(root)

    def test_normal_supervisor_sdk_model_io_audit_stop_and_workflows(self) -> None:
        self._require_installed_runtime()
        out = self._drive_real()
        external = out.get("external_block")
        if isinstance(external, dict) and external.get("code") in _EXTERNAL_BLOCK_CODES:
            self.skipTest(f"NOT RUN/external-block: {external.get('code')}")
        self.assertNotIn("external_block", out, out)
        if out.get("start", {}).get("code") in _EXTERNAL_BLOCK_CODES:
            self.skipTest(f"NOT RUN/external-block: {out['start']['code']}")
        if out.get("model_io", {}).get("rate_limit_seen") and (not out.get("first_turn_idle") or out.get("audit_turn", {}).get("status") != "OK"):
            self.skipTest("NOT RUN/external-block: provider rate limit prevented the bounded leg")

        self.assertEqual(out["boot_model_io"].get("ready"), True, out)
        self.assertEqual(out["catalog"]["runtime"], {"kind": "claude-agent-sdk", "version": "0.3.207", "status": "ready"}, out)
        self.assertEqual(out["catalog"]["auth_modes"], ["subscription"], out)
        self.assertGreater(out["catalog"]["model_count"], 0, out)
        if out["catalog"]["selected_effort"] is None:
            self.assertEqual(out["catalog"]["advertised_efforts"], [], out)
        else:
            self.assertIn(out["catalog"]["selected_effort"], out["catalog"]["advertised_efforts"], out)
        self.assertEqual(out["provider_retries"], "0", out)
        self.assertEqual(out["start"]["status"], "OK", out)
        self.assertEqual(out["start"]["profile"]["model"], out["catalog"]["selected_model"], out)
        self.assertEqual(out["start"]["profile"]["reasoning_effort"], out["catalog"]["selected_effort"], out)
        self.assertEqual(out["start"]["profile"]["auth_mode"], "subscription", out)
        self.assertEqual(out["start"]["profile"]["max_turns"], 2, out)

        self.assertEqual(set(out["initial_route_names"]), set(_WORKFLOW_ROUTE_NAMES), out)
        self.assertEqual(set(out["bootstrap_route_names"]), set(_WORKFLOW_ROUTE_NAMES), out)
        self.assertEqual(set(out["refreshed_route_names"]), set(_WORKFLOW_ROUTE_NAMES), out)
        self.assertEqual(out["route_names"], list(_WORKFLOW_ROUTE_NAMES), out)
        self.assertEqual(out["required_routes"], list(_REQUIRED_WORKFLOW_ROUTES), out)
        self.assertTrue(out["probe_nested"], out)
        self.assertEqual(out["probe_stop"]["status"], "OK", out)
        self.assertTrue(out["probe_stop"].get("invoked"), out)
        self.assertIn(out["probe_terminal"]["state"], {"killed", "completed", "failed"}, out)
        self.assertTrue(out["first_turn_idle"], out)
        self.assertTrue(out["direct_routes_bright"], out)
        self.assertEqual(out["acceptance_turn"]["status"], "OK", out)
        _assert_p4b_pause_unsupported(self, out["workflow_controls"]["pause"], out["refreshed_routes"]["pause"])
        _assert_p4b_relaunch_evidence(self, "resume", out["workflow_controls"]["resume"], out["p4b_predecessors"]["resume"])
        self.assertEqual(out["workflow_controls"]["resume"].get("workflow_state"), "completed", out)
        self.assertEqual(out["workflow_controls"]["stop"]["status"], "OK", out)
        self.assertTrue(out["workflow_controls"]["stop"].get("invoked"), out)
        self.assertEqual(out["workflow_controls"]["stop"].get("workflow_state"), "stopping", out)
        states = {row["state"] for row in out["workflow_terminal_rows"]}
        self.assertIn("completed", states, out)
        self.assertIn("killed", states, out)
        self.assertTrue(all(row["source"] == "kaizen" and row["authority"] == "owned" for row in out["workflow_terminal_rows"]), out)
        self.assertEqual(out["workflow_refresh"]["status"], "OK", out)
        self.assertTrue(all(out["refreshed_routes"][route]["available"] for route in _REQUIRED_WORKFLOW_ROUTES), out)
        self.assertFalse(out["refreshed_routes"]["pause"]["available"], out)
        for action in ("status", "edit", "save"):
            self.assertEqual(out["workflow_controls"][action]["status"], "OK", out)
        for action in ("restart", "rerun"):
            _assert_p4b_relaunch_evidence(self, action, out["workflow_controls"][action], out["p4b_predecessors"][action])
        self.assertNotEqual(out["workflow_controls"]["edit"].get("revision_id"), out["workflow_controls"]["save"].get("revision_id"), out)

        discovery = out["external_discovery"]
        self.assertEqual(discovery["status"], "OK", out)
        self.assertEqual(discovery["authority"], "observational", out)
        self.assertEqual(discovery["errors"], [], out)
        self.assertGreaterEqual(len(discovery["workflows"]), 1, out)
        self.assertTrue(all(row["source"] == "external" and row["authority"] == "observational" and row["controls"] == {} for row in discovery["workflows"]), out)

        self.assertEqual(out["audit_mode"].get("status"), "OK", out)
        self.assertEqual(out["audit_turn"]["status"], "OK", out)
        self.assertEqual(out["audit_revision"]["status"], "OK", out)
        self.assertEqual(out["audit_revision"]["delivery_state"], "recorded", out)
        self.assertEqual(out["audit_approve"]["status"], "OK", out)
        self.assertTrue(out["audit_selected"], out)
        self.assertEqual(out["session_stop"]["status"], "OK", out)

        roles = [message["role"] for message in out["chat"]]
        self.assertGreaterEqual(roles.count("user"), 3, out)
        self.assertGreaterEqual(roles.count("assistant"), 1, out)
        self.assertTrue(all(0 <= message["bytes"] <= 1_048_576 and len(message["sha256"]) == 64 for message in out["chat"]), out)
        self.assertGreater(out["stream"]["count"], 0, out)
        self.assertLessEqual(out["stream"]["bytes"], 256 * 1024, out)
        self.assertEqual(len(out["stream"]["sha256"]), 64, out)
        self.assertFalse(out["stream"]["dropped"], out)

        model_io = out["model_io"]
        self.assertTrue(model_io["hash_ok"], out)
        self.assertTrue(model_io["ordering_ok"], out)
        self.assertTrue(model_io["profile_ok"], out)
        self.assertEqual(model_io["counts"].get("query_configuration"), 1, out)
        self.assertGreaterEqual(model_io["counts"].get("user_message", 0), 3, out)
        for boundary in ("sdk_message", "callback_input", "callback_output", "control_request", "control_result", "revision"):
            self.assertGreaterEqual(model_io["counts"].get(boundary, 0), 1, out)
        self.assertEqual(model_io["pending"], 0, out)
        proof = model_io["workflow_proof"]
        self.assertIsInstance(proof, dict, out)
        self.assertEqual(proof.get("status"), "proven", out)
        self.assertEqual(proof.get("sdk_version"), "0.3.207", out)
        self.assertEqual(proof.get("probe_id"), "workflow-probe-live-p4a", out)
        for field in ("workflow_id", "tool_use_id", "task_id", "input_sha256"):
            self.assertIsInstance(proof.get(field), str, out)
            self.assertTrue(proof.get(field), out)
        self.assertEqual(proof.get("workflow_id"), out["probe_terminal"]["workflow_id"], out)
        for field in ("enable_workflows", "workflow_tool_reported", "task_id_mapped", "stop_task_mapped", "terminal_event_seen", "nested_gateway_mediated", "bounded_read_only", "no_unauthorized_effects"):
            self.assertIs(proof.get(field), True, out)

        self.assertEqual(out["shutdown"], {
            "status": "OK",
            "owned_children": 0,
            "approvals": 0,
            "leases": 0,
            "prepared": 0,
            "accepted": 0,
            "pending_acks": 0,
            "children_clean": True,
            "recovery_required": False,
        }, out)
        self.assertEqual(out["integrity"], {"ok": True, "model_io_violations": 0}, out)
        self.assertEqual(out["sensitive_runtime_names"], [], out)
