"""Static test mixins for vendor_supervisor_integration."""

from __future__ import annotations

from tests.vendor_supervisor.support import (
    FAKE_CLAUDE_WORKER,
    Path,
    REPO_ROOT,
    hashlib,
    json,
    mock,
    os,
    probe_with_authority,
    sys,
    tempfile,
)
from tests._fixture_isolation import inherited_test_root
from kaizen_components.workspace_allocation import (
    allocate_test_component,
    cleanup_test_component,
    cleanup_test_context,
    resolve_test_context,
)


def _isolated_supervisor(test, supervisor_type):
    context = resolve_test_context(REPO_ROOT)
    if context.outer:
        test.addCleanup(cleanup_test_context, context)
    repo_root = allocate_test_component(context, "repositories", "vendor-supervisor-")
    test.addCleanup(cleanup_test_component, context, repo_root)
    supervisor = supervisor_type(repo_root=repo_root, workspace_root=repo_root)
    test.addCleanup(supervisor.shutdown)
    return supervisor


class CapabilityIntegrationTestPart1:
    @classmethod
    def setUpClass(cls) -> None:
        from kaizen_components.orchestration.supervisor import Supervisor

        cls._snapshot_persistence_patch = mock.patch.object(
            Supervisor, "_persist_capability_snapshots", autospec=True,
        )
        cls._snapshot_persistence_block = cls._snapshot_persistence_patch.start()
        cls.addClassCleanup(cls._snapshot_persistence_patch.stop)
        cls._live_log_patch = mock.patch.object(Supervisor, "log", autospec=True)
        cls._live_log_block = cls._live_log_patch.start()
        cls.addClassCleanup(cls._live_log_patch.stop)

    @staticmethod
    def _snapshot():
        from kaizen_components.orchestration import policy

        return policy.build_policy_snapshot(
            engine="claude",
            permission_mode="plan",
            workspace_root=str(REPO_ROOT),
            designated_write_roots=[],
            rules=[],
            protected_paths=[],
            vendor_config_paths=[],
        )

    def test_capability_integration_class_cannot_write_seeded_snapshots(self) -> None:
        from kaizen_components import capability_snapshots
        from kaizen_components.orchestration.supervisor import Supervisor

        seeded = {"claude": {"snapshot": {"id": "persisted-sentinel"}}}
        before = json.dumps(seeded, sort_keys=True)
        calls_before = self._snapshot_persistence_block.call_count

        def overwrite_sentinel(*_args, **_kwargs):
            seeded["claude"]["snapshot"] = {"id": "mocked-descriptor"}
            return {"probed_at": "test-only", "content_hash": "test-only"}

        sup = _isolated_supervisor(self, Supervisor)
        with mock.patch.object(capability_snapshots, "upsert_snapshot", side_effect=overwrite_sentinel) as snapshot_write:
            sup._materialize_capabilities([{
                "id": "claude",
                "drivable": False,
                "availability": {"state": "unavailable", "code": "TEST_ONLY"},
            }])
        self.assertEqual(json.dumps(seeded, sort_keys=True), before)
        snapshot_write.assert_not_called()
        self.assertEqual(self._snapshot_persistence_block.call_count, calls_before + 1)

    def test_normal_local_descriptor_uses_exact_code_evidence_while_vendors_stay_probe_gated(self) -> None:
        from kaizen_components.orchestration import supervisor as supervisor_module
        from kaizen_components.orchestration.supervisor import Supervisor, _LocalPlatformBinding

        sup = _isolated_supervisor(self, Supervisor)
        managed_ollama = _LocalPlatformBinding(
            platform_id="ollama",
            protocol="ollama",
            base_url="http://127.0.0.1:11434",
            api_key=None,
            endpoint_config_hash="managed-ollama-test-endpoint",
            managed=True,
        )
        expected_evidence = {
            "streaming": "local-llm-adapter-ordered-delta",
            "image_attachments": "local-llm-content-addressed-vision-envelope",
            "governed_context": "supervisor-session-artifact-materializer",
            "diff_snapshots": "tool-gateway-workspace-proposal-executor",
            "controlled_tools": "tool-gateway-canonical-tool-set",
            "process_execution": "tool-gateway-direct-argv-process",
        }
        spoofed_vendor = {
            "id": "claude", "label": "Claude", "drivable": True,
            "availability": {"state": "available", "code": None, "message": ""},
            "models": [], "auth_modes": ["subscription"], "permission_modes": ["plan"],
            "warnings": [], "_code_proven_features": dict(expected_evidence),
        }
        with mock.patch.object(
            sup,
            "_local_platform_binding",
            side_effect=lambda platform_id, **_kwargs: managed_ollama if platform_id == "ollama" else None,
        ), mock.patch.object(sup, "_probe_ollama_models", return_value=([], [], "available")):
            raw_local = sup._local_llm_capability()
            with mock.patch.object(sup, "_codex_capability", return_value=dict(spoofed_vendor, id="codex")), \
                 mock.patch.object(sup, "_claude_capability", return_value=dict(spoofed_vendor)):
                built = {entry["id"]: entry for entry in sup._build_capabilities()}

        self.assertEqual(raw_local["_code_proven_features"], expected_evidence)
        self.assertEqual(
            built["local_llm"]["features"],
            {
                "streaming": True,
                # Code-proven by the in-process vision envelope; the selected model's exact vision
                # flag is the adapter's second gate at stage time, not a capability-descriptor gate.
                "image_attachments": True,
                "governed_context": True,
                "diff_snapshots": True,
                "writer_leasing": True,
                "subscription_auth": False,
                "controlled_tools": True,
                "process_execution": True,
                "workflows": False,
                "audit_output": False,
            },
        )
        self.assertNotIn("_code_proven_features", built["local_llm"])
        for engine in ("codex", "claude"):
            for feature in supervisor_module._LOCAL_LLM_CODE_FEATURE_EVIDENCE:
                self.assertFalse(built[engine]["features"][feature], (engine, feature))

        tampered = dict(raw_local)
        tampered["_code_proven_features"] = {**expected_evidence, "streaming": "unproven"}
        with mock.patch.object(sup, "_local_llm_capability", return_value=tampered), \
             mock.patch.object(sup, "_codex_capability", return_value=dict(spoofed_vendor, id="codex")), \
             mock.patch.object(sup, "_claude_capability", return_value=dict(spoofed_vendor)):
            local_features = sup._build_capabilities()[0]["features"]
        for feature in expected_evidence:
            self.assertFalse(local_features[feature], feature)

    def test_codex_probe_is_d_scoped_and_claude_shape_comes_from_sdk_probe(self) -> None:
        from kaizen_components.orchestration.adapters import codex
        from kaizen_components.orchestration.adapters import claude_sdk
        from kaizen_components.orchestration.supervisor import Supervisor

        seen: dict[str, object] = {}

        def installed(_command="codex", *, runtime_dir=None):
            seen["runtime_dir"] = str(runtime_dir)
            return {
                "id": "codex",
                "label": "Codex",
                "drivable": False,
                "availability": {
                    "state": "policy_gate_unavailable",
                    "code": "DENIED_POLICY_GATE_UNAVAILABLE",
                    "message": "bounded reads unavailable",
                },
                "models": [],
                "default_model": None,
                "default_reasoning_effort": None,
                "auth_modes": ["subscription", "api-key"],
                "permission_modes": [],
                "warnings": [],
            }

        # Mock the Claude module probe so this stays hermetic (drivable regardless of an installed claude):
        # a passing probe canonicalizes to a drivable claude descriptor with all four permission modes.
        def claude_installed(_workspace, *, runtime_root=None, worker_command=None, logger=None, **authority):
            del runtime_root, worker_command
            self.assertEqual(logger, sup.log)
            self.assertEqual(authority["session_id"], "as-probe")
            self.assertEqual(authority["agent_run_id"], "ar-probe")
            self.assertIn("model_io_store", authority)
            self.assertIn("context_manifest", authority)
            return {
                "id": "claude", "label": "Claude", "drivable": True,
                "availability": {"state": "available", "code": None, "message": ""},
                "models": [{"id": "sonnet", "label": "sonnet",
                            "reasoning_efforts": ["low", "high"], "default_effort": None}],
                "default_model": None, "default_reasoning_effort": None,
                "auth_modes": ["subscription"],
                "permission_modes": ["plan", "ask", "agent", "full"],
                "warnings": [],
                "_streaming_proven": True,
                "_subscription_auth_proven": True,
                "_controlled_tools_proven": True,
            }

        before_temp = os.environ.get("TEMP")
        before_home = os.environ.get("CODEX_HOME")
        sup = _isolated_supervisor(self, Supervisor)
        sup._gate_domains = {"model_provider_writes": {"evaluated": True, "ready": True}}
        with mock.patch.object(codex, "installed_capability", side_effect=installed), \
             mock.patch.object(claude_sdk, "probe_capability", side_effect=claude_installed), \
             mock.patch.object(sup, "_build_session_snapshot", return_value=self._snapshot()), \
             mock.patch.object(sup, "_open_claude_capability_probe", return_value=("as-probe", "ar-probe")), \
             mock.patch.object(sup, "_finalize_claude_capability_probe"), \
             mock.patch.object(sup, "_frozen_claude_provider_target",
                               return_value=mock.Mock(command=("node", "worker.js"))):
            capabilities = sup._build_capabilities()
        by_id = {entry["id"]: entry for entry in capabilities}

        runtime_dir = Path(str(seen["runtime_dir"])).resolve()
        self.assertTrue(runtime_dir.is_relative_to(sup.runtime_dir.resolve()))
        self.assertEqual(os.environ.get("TEMP"), before_temp)
        self.assertEqual(os.environ.get("CODEX_HOME"), before_home)
        self.assertFalse(by_id["codex"]["drivable"])
        self.assertEqual(by_id["codex"]["availability"]["code"], "DENIED_POLICY_GATE_UNAVAILABLE")
        self.assertEqual(by_id["codex"]["permission_modes"], [])
        self.assertTrue(by_id["claude"]["drivable"])
        self.assertEqual(by_id["claude"]["availability"]["state"], "available")
        self.assertIsNone(by_id["claude"]["availability"]["code"])
        self.assertEqual(by_id["claude"]["permission_modes"], ["plan", "ask", "agent", "full"])
        self.assertEqual(by_id["claude"]["auth_modes"], ["subscription"])
        self.assertTrue(by_id["claude"]["features"]["subscription_auth"])
        for feature in (
            "streaming", "image_attachments", "governed_context", "diff_snapshots",
            "controlled_tools", "process_execution",
        ):
            self.assertFalse(by_id["claude"]["features"][feature], feature)

    def test_only_targeted_feature_probe_results_enable_advanced_features(self) -> None:
        from kaizen_components.orchestration.supervisor import Supervisor

        descriptor = {
            "id": "claude", "label": "Claude", "drivable": True,
            "availability": {"state": "available", "code": None, "message": ""},
            "models": [{"id": "sonnet", "label": "Sonnet"}],
            "auth_modes": ["subscription"], "permission_modes": ["plan"], "warnings": [],
            # Legacy initialize/close claims must not light any advanced feature.
            "_streaming_proven": True, "_image_attachments_proven": True,
            "_governed_context_proven": True, "_diff_snapshots_proven": True,
            "_controlled_tools_proven": True, "_process_execution_proven": True,
            # Only these exact targeted probes are accepted.
            "_probed_features": ["streaming", "controlled_tools", "unknown"],
        }
        sup = _isolated_supervisor(self, Supervisor)
        with mock.patch.object(sup, "_local_llm_capability", return_value=dict(descriptor, id="local_llm")), \
             mock.patch.object(sup, "_codex_capability", return_value=dict(descriptor, id="codex")), \
             mock.patch.object(sup, "_claude_capability", return_value=dict(descriptor)):
            features = sup._build_capabilities()[2]["features"]
        self.assertTrue(features["streaming"])
        self.assertTrue(features["controlled_tools"])
        for feature in ("image_attachments", "governed_context", "diff_snapshots", "process_execution"):
            self.assertFalse(features[feature], feature)

    def test_duplicate_probe_claim_keeps_only_that_feature_dark(self) -> None:
        from kaizen_components.orchestration.supervisor import Supervisor

        descriptor = {
            "id": "claude", "label": "Claude", "drivable": True,
            "availability": {"state": "available", "code": None, "message": ""},
            "models": [{"id": "model-a", "label": "Model A"}],
            "auth_modes": ["subscription"], "permission_modes": ["plan"], "warnings": [],
            "_probed_features": ["streaming", "streaming", "controlled_tools", 7],
        }
        sup = _isolated_supervisor(self, Supervisor)
        with mock.patch.object(sup, "_local_llm_capability", return_value=dict(descriptor, id="local_llm")), \
             mock.patch.object(sup, "_codex_capability", return_value=dict(descriptor, id="codex")), \
             mock.patch.object(sup, "_claude_capability", return_value=dict(descriptor)):
            features = sup._build_capabilities()[2]["features"]
        self.assertFalse(features["streaming"])
        self.assertTrue(features["controlled_tools"])

    def test_fake_worker_targeted_probes_shape_all_six_features_without_provider_calls(self) -> None:
        from kaizen_components.orchestration.adapters import claude_sdk
        from kaizen_components.orchestration.supervisor import Supervisor

        with tempfile.TemporaryDirectory(dir=inherited_test_root()) as tmp:
            descriptor = probe_with_authority(
                tmp, worker_command=[sys.executable, FAKE_CLAUDE_WORKER],
            )
        sup = _isolated_supervisor(self, Supervisor)
        dark = dict(descriptor, drivable=False, _probed_features=[])
        with mock.patch.object(sup, "_local_llm_capability", return_value=dict(dark, id="local_llm")), \
             mock.patch.object(sup, "_codex_capability", return_value=dict(dark, id="codex")), \
             mock.patch.object(sup, "_claude_capability", return_value=dict(descriptor)):
            features = sup._build_capabilities()[2]["features"]
        for feature in (
            "streaming", "image_attachments", "governed_context", "diff_snapshots",
            "controlled_tools", "process_execution",
        ):
            self.assertTrue(features[feature], feature)

    def test_only_explicit_refresh_requests_supported_models_from_sdk_probe(self) -> None:
        from kaizen_components.orchestration.adapters import claude_sdk
        from kaizen_components.orchestration.supervisor import Supervisor

        descriptor = claude_sdk.unavailable_capability()
        sup = _isolated_supervisor(self, Supervisor)
        sup._gate_domains = {"model_provider_writes": {"evaluated": True, "ready": True}}
        target = mock.Mock(command=("node", "worker.js"))
        with mock.patch.object(sup, "_frozen_claude_provider_target", return_value=target), \
             mock.patch.object(sup, "_build_session_snapshot", return_value=self._snapshot()), \
             mock.patch.object(sup, "_open_claude_capability_probe", return_value=("as-probe", "ar-probe")), \
             mock.patch.object(sup, "_finalize_claude_capability_probe"), \
             mock.patch.object(claude_sdk, "probe_capability", return_value=descriptor) as probe:
            sup._claude_capability()
            sup._claude_capability(refresh_catalog=True)
        self.assertEqual(probe.call_args_list[0].kwargs["logger"], sup.log)
        self.assertEqual(probe.call_args_list[1].kwargs["logger"], sup.log)
        self.assertNotIn("refresh_models", probe.call_args_list[0].kwargs)
        self.assertIs(probe.call_args_list[1].kwargs["refresh_models"], True)

    def test_configured_workspace_probe_separates_policy_cwd_from_kaizen_runtime(self) -> None:
        from kaizen_components.orchestration import policy
        from kaizen_components.orchestration.adapters import claude_sdk
        from kaizen_components.orchestration.supervisor import Supervisor

        with tempfile.TemporaryDirectory(dir=inherited_test_root()) as tmp:
            base = Path(tmp).resolve()
            repo = base / "kaizen"
            workspace = base / "governed"
            repo.mkdir()
            workspace.mkdir()
            sup = Supervisor(repo_root=repo, workspace_root=workspace)
            sup._gate_domains = {"model_provider_writes": {"evaluated": True, "ready": True}}
            snapshot = policy.build_policy_snapshot(
                "claude", "plan", str(workspace), [], [], protected_paths=[], vendor_config_paths=[],
            )
            descriptor = claude_sdk.unavailable_capability()
            try:
                with mock.patch.object(sup, "_frozen_claude_provider_target", return_value=mock.Mock(command=("node", "worker.js"))), \
                        mock.patch.object(sup, "_build_session_snapshot", return_value=snapshot), \
                        mock.patch.object(sup, "_open_claude_capability_probe", return_value=("as-probe", "ar-probe")), \
                        mock.patch.object(sup, "_finalize_claude_capability_probe"), \
                        mock.patch.object(claude_sdk, "probe_capability", return_value=descriptor) as probe:
                    sup._claude_capability()
                self.assertEqual(probe.call_args.args, (workspace,))
                self.assertEqual(probe.call_args.kwargs["runtime_root"], repo)
                self.assertEqual(
                    probe.call_args.kwargs["context_manifest"]["policy_snapshot_sha256"],
                    hashlib.sha256(policy.snapshot_to_json(snapshot).encode("utf-8")).hexdigest(),
                )
            finally:
                sup.shutdown()
