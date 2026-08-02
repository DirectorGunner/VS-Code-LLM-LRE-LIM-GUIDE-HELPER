"""Static test mixins for claude_sdk_adapter."""

from __future__ import annotations

from tests.claude_sdk.legacy_constructor import (
    ClaudeSdkAdapterTestPart1,
)
from tests._claude_sdk_adapter_support import (
    AI_WORK,
    CAPABILITY_PROBE_FEATURES,
    ClaudeSdkAdapter,
    ClaudeSdkAdapterError,
    FAKE,
    FakeGateway,
    Path,
    SDK_VERSION,
    _sanitized_worker_env,
    claude_sdk,
    mock,
    os,
    probe_with_authority,
    sys,
    tempfile,
)
class CapabilityAndEnvironmentTestPart1:
    def test_env_keeps_only_identity_bootstrap_and_d_scoped_controls(self) -> None:
        with mock.patch.dict(os.environ, {
            "HOME": "D:\\identity-home",
            "USERPROFILE": "D:\\identity-placeholder",
            "HOMEDRIVE": "D:",
            "HOMEPATH": "\\identity-placeholder",
            "APPDATA": "D:\\identity-placeholder\\appdata",
            "LOCALAPPDATA": "D:\\identity-placeholder\\localappdata",
            "XDG_CONFIG_HOME": "D:\\identity-placeholder\\config",
            "CLAUDE_CONFIG_DIR": "D:\\identity-placeholder\\claude",
            "SystemRoot": "D:\\windows-placeholder",
            "ComSpec": "D:\\windows-placeholder\\cmd.exe",
            "ANTHROPIC_API_KEY": "sk-ant-not-forwarded-1234567890",
            "SOME_API_KEY": "not-forwarded",
            "HTTP_PROXY": "http://proxy.invalid",
            "NODE_EXTRA_CA_CERTS": "D:\\hostile-ca.pem",
            "NODE_TLS_REJECT_UNAUTHORIZED": "0",
            "OTEL_EXPORTER_OTLP_HEADERS": "secret",
            "PATH": "D:\\ambient-path-must-not-pass",
            "UNRELATED_INNOCUOUS_FLAG": "must-not-pass",
            "DATABASE_URL": "must-not-pass",
        }, clear=True):
            env = _sanitized_worker_env({
                "PATH": "D:\\dev\\node",
                "TEMP": "D:\\tmp",
                "TMP": "D:\\tmp",
                "TMPDIR": "D:\\tmp",
                "SQLITE_TMPDIR": "D:\\tmp",
                "XDG_CACHE_HOME": "D:\\cache",
                "KAIZEN_CLAUDE_SESSION_ROOT": "D:\\session",
            })
        self.assertEqual(env["HOME"], "D:\\identity-home")
        self.assertEqual(env["USERPROFILE"], "D:\\identity-placeholder")
        self.assertEqual(env["CLAUDE_CONFIG_DIR"], "D:\\identity-placeholder\\claude")
        self.assertEqual(env["SYSTEMROOT"], "D:\\windows-placeholder")
        self.assertEqual(env["COMSPEC"], "D:\\windows-placeholder\\cmd.exe")
        self.assertEqual(env["PATH"], "D:\\dev\\node")
        self.assertEqual(env["TEMP"], "D:\\tmp")
        self.assertEqual(env["SQLITE_TMPDIR"], "D:\\tmp")
        self.assertEqual(env["XDG_CACHE_HOME"], "D:\\cache")
        self.assertEqual(env["KAIZEN_CLAUDE_SESSION_ROOT"], "D:\\session")
        self.assertEqual(env["CLAUDE_AGENT_SDK_DISABLE_BUILTIN_AGENTS"], "1")
        for forbidden in (
            "ANTHROPIC_API_KEY", "SOME_API_KEY", "HTTP_PROXY", "NODE_EXTRA_CA_CERTS",
            "NODE_TLS_REJECT_UNAUTHORIZED", "OTEL_EXPORTER_OTLP_HEADERS",
            "UNRELATED_INNOCUOUS_FLAG", "DATABASE_URL",
        ):
            self.assertNotIn(forbidden, env)

    def test_env_stripping_is_case_insensitive_and_extra_cannot_reinject_or_widen(self) -> None:
        with mock.patch.dict(os.environ, {
            "USERPROFILE": "D:\\identity-placeholder",
            "mixed_Session_Token": "secret",
            "Provider_CREDENTIALS_Path": "secret-file",
            "node_options": "--require=attacker.js",
            "NODE_PATH": "D:\\attacker",
        }, clear=True):
            env = _sanitized_worker_env({
                "AnThRoPiC_ApI_KeY": "reinjected",
                "Node_Options": "--inspect",
                "SAFE_FLAG": "must-not-pass",
                "KAIZEN_UNRELATED_FLAG": "must-not-pass",
                "KAIZEN_FAKE_CLAUDE_FAULT": "worker-death",
            })
        self.assertEqual(env["USERPROFILE"], "D:\\identity-placeholder")
        self.assertEqual(env["KAIZEN_FAKE_CLAUDE_FAULT"], "worker-death")
        lowered = {key.casefold() for key in env}
        for forbidden in (
            "mixed_session_token", "provider_credentials_path", "node_options", "node_path",
            "anthropic_api_key", "safe_flag", "kaizen_unrelated_flag",
        ):
            self.assertNotIn(forbidden, lowered)

    def test_adapter_rebuilds_path_temp_and_cache_before_worker_spawn(self) -> None:
        captured: dict[str, str] = {}

        def refuse_spawn(*_args, **kwargs):
            captured.update(kwargs["env"])
            raise OSError("stop after environment capture")

        with tempfile.TemporaryDirectory(dir=AI_WORK) as tmp:
            root = Path(tmp).resolve()
            runtime = root / "runtime"
            adapter = ClaudeSdkAdapter(
                workspace_root=root,
                runtime_root=runtime,
                worker_command=[sys.executable, str(FAKE)],
                spawner=refuse_spawn,
            )
            setattr(adapter, "_kaizen_vendor_runtime", str(runtime))
            ClaudeSdkAdapterTestPart1.bind_authority(adapter)
            with mock.patch.dict(os.environ, {
                "USERPROFILE": "D:\\identity-placeholder",
                "PATH": "D:\\ambient-path-must-not-pass",
                "TEMP": "D:\\ambient-temp-must-not-pass",
                "XDG_CACHE_HOME": "D:\\ambient-cache-must-not-pass",
            }, clear=True), self.assertRaises(ClaudeSdkAdapterError):
                adapter.open({"auth_mode": "subscription", "permission_mode": "plan",
                              "_catalog_probe": True, "max_turns": 0}, None)
        expected_temp = str(runtime / "temp")
        expected_cache = str(runtime / "AI" / "runtime" / "orchestration" / "ui-cache")
        self.assertEqual(captured["PATH"], str(Path(sys.executable).resolve().parent))
        self.assertEqual(captured["TEMP"], expected_temp)
        self.assertEqual(captured["TMP"], expected_temp)
        self.assertEqual(captured["TMPDIR"], expected_temp)
        self.assertEqual(captured["SQLITE_TMPDIR"], expected_temp)
        self.assertEqual(captured["XDG_CACHE_HOME"], expected_cache)
        self.assertEqual(captured["USERPROFILE"], "D:\\identity-placeholder")

    def test_probe_returns_dynamic_models_and_proves_close(self) -> None:
        with tempfile.TemporaryDirectory(dir=AI_WORK) as tmp:
            result = probe_with_authority(tmp, worker_command=[sys.executable, str(FAKE)])
        self.assertTrue(result["drivable"])
        self.assertEqual(result["models"][0]["id"], "claude-test-model")
        self.assertEqual(result["auth_modes"], ["subscription"])
        self.assertEqual(result["max_turns"], {"min": 1, "default": 8, "max": 32})
        self.assertEqual(result["_probed_features"], list(CAPABILITY_PROBE_FEATURES))
        routes = {item["route"]: item for item in result["_workflow_capabilities"]["routes"]}
        self.assertTrue(all(not item["available"] for item in routes.values()))
        self.assertFalse(any(key.endswith("_proven") for key in result if key != "_subscription_auth_proven"))

    def test_configured_workspace_probe_keeps_runtime_and_cache_under_runtime_root(self) -> None:
        with tempfile.TemporaryDirectory(dir=AI_WORK) as tmp:
            base = Path(tmp).resolve()
            workspace = base / "governed"
            runtime = base
            workspace.mkdir()
            result = probe_with_authority(
                workspace,
                runtime_root=runtime,
                worker_command=[sys.executable, str(FAKE)],
            )
            self.assertTrue(result["drivable"])
            self.assertTrue((runtime / "AI" / "runtime" / "orchestration" / "ui-cache").is_dir())
            self.assertTrue((
                runtime / "AI" / "runtime" / "orchestration" / "runtime"
                / "capability-cache" / "claude-sdk-probe"
            ).is_dir())
            self.assertFalse((workspace / "AI").exists())

    def test_probe_logs_only_the_bounded_worker_refusal_code_and_field(self) -> None:
        messages: list[str] = []
        with tempfile.TemporaryDirectory(dir=AI_WORK) as tmp:
            result = probe_with_authority(
                tmp, worker_command=[sys.executable, str(FAKE)],
                env={"KAIZEN_FAKE_CLAUDE_FAULT": "initialize-field"}, logger=messages.append,
            )
        self.assertFalse(result["drivable"])
        self.assertEqual(result["availability"]["code"], "DENIED_WORKER_PROTOCOL")
        self.assertEqual(result["runtime"], {
            "kind": "claude-agent-sdk", "version": SDK_VERSION, "status": "ready",
        })
        self.assertEqual(messages, ["Claude capability probe denied code=DENIED_WORKER_PROTOCOL field=account"])

    def test_probe_exposes_only_a_fixed_actionable_initialization_timeout_message(self) -> None:
        descriptor = claude_sdk.unavailable_capability(
            "DENIED_SDK_UNAVAILABLE", "initialize_timeout", runtime_ready=True,
        )
        self.assertEqual(
            descriptor["availability"]["message"],
            "Claude subscription initialization timed out. No prompt was sent. Confirm subscription sign-in and connectivity in an Anthropic-owned Claude application, then Refresh capabilities.",
        )
        self.assertNotIn("initialize_timeout", descriptor["availability"]["message"])
        self.assertEqual(descriptor["availability"]["state"], "unavailable")
        self.assertEqual(descriptor["runtime"], {
            "kind": "claude-agent-sdk", "version": SDK_VERSION, "status": "ready",
        })

    def test_unavailable_capability_keeps_missing_runtime_and_explicit_auth_states_distinct(self) -> None:
        missing = claude_sdk.unavailable_capability()
        self.assertEqual(missing["availability"]["state"], "unavailable")
        self.assertEqual(missing["runtime"], {
            "kind": "claude-agent-sdk", "version": None, "status": "unavailable",
        })
        auth = claude_sdk.unavailable_capability(
            "DENIED_AUTH_UNAVAILABLE", runtime_ready=True,
        )
        self.assertEqual(auth["availability"], {
            "state": "auth_required",
            "code": "DENIED_AUTH_UNAVAILABLE",
            "message": "Claude subscription authentication is required. Complete sign-in in an Anthropic-owned Claude application, then Refresh capabilities.",
        })
        self.assertEqual(auth["runtime"], {
            "kind": "claude-agent-sdk", "version": SDK_VERSION, "status": "ready",
        })

    def test_probe_replaces_invalid_or_oversize_worker_error_field_without_leakage(self) -> None:
        for fault in ("initialize-invalid-field", "initialize-oversize-field"):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory(dir=AI_WORK) as tmp:
                messages: list[str] = []
                result = probe_with_authority(
                    tmp, worker_command=[sys.executable, str(FAKE)],
                    env={"KAIZEN_FAKE_CLAUDE_FAULT": fault}, logger=messages.append,
                )
                self.assertFalse(result["drivable"])
                self.assertEqual(result["availability"]["code"], "DENIED_WORKER_PROTOCOL")
                self.assertEqual(
                    messages,
                    ["Claude capability probe denied code=DENIED_WORKER_PROTOCOL field=unknown"],
                )
                self.assertNotIn("PRIVATE_FIELD_MUST_NOT_ESCAPE", "".join(messages))

    def test_explicit_probe_refresh_replaces_removed_model_with_supported_models_result(self) -> None:
        with tempfile.TemporaryDirectory(dir=AI_WORK) as tmp:
            initial = probe_with_authority(
                tmp, worker_command=[sys.executable, str(FAKE)],
                env={"KAIZEN_FAKE_CLAUDE_REFRESH_CATALOG": "replace"},
            )
            refreshed = probe_with_authority(
                tmp, worker_command=[sys.executable, str(FAKE)],
                env={"KAIZEN_FAKE_CLAUDE_REFRESH_CATALOG": "replace"}, refresh_models=True,
            )
        self.assertEqual(
            [item["id"] for item in initial["models"]],
            ["claude-stable-model", "claude-removed-model"],
        )
        self.assertEqual(
            [item["id"] for item in refreshed["models"]],
            ["claude-stable-model", "claude-new-model"],
        )

    def test_malformed_supported_models_refresh_fails_closed_without_partial_replacement(self) -> None:
        with tempfile.TemporaryDirectory(dir=AI_WORK) as tmp:
            adapter = ClaudeSdkAdapter(
                workspace_root=tmp, worker_command=[sys.executable, str(FAKE)],
                env={"KAIZEN_FAKE_CLAUDE_REFRESH_CATALOG": "malformed"},
                gateway_factory=lambda **_kwargs: FakeGateway(),
            )
            setattr(adapter, "_kaizen_vendor_runtime", str(Path(tmp) / "runtime-malformed-refresh"))
            ClaudeSdkAdapterTestPart1.bind_authority(adapter)
            try:
                opened = adapter.open({"auth_mode": "subscription", "permission_mode": "plan",
                                       "_catalog_probe": True, "max_turns": 0}, None)
                before = opened["models"]
                with self.assertRaises(ClaudeSdkAdapterError) as raised:
                    adapter.refresh_models()
                self.assertEqual(raised.exception.code, "DENIED_MODEL_UNAVAILABLE")
                self.assertEqual(adapter.models, before)
            finally:
                adapter.kill()

    def test_probe_evidence_is_per_feature_and_malformed_claims_stay_dark(self) -> None:
        with tempfile.TemporaryDirectory(dir=AI_WORK) as tmp:
            result = probe_with_authority(
                tmp,
                worker_command=[sys.executable, str(FAKE)],
                env={
                    "KAIZEN_FAKE_CLAUDE_PROBE_DARK": "image_attachments",
                    "KAIZEN_FAKE_CLAUDE_PROBE_CROSS_CLAIM": "controlled_tools",
                    "KAIZEN_FAKE_CLAUDE_PROBE_MALFORMED": "process_execution",
                },
            )
        self.assertTrue(result["drivable"])
        self.assertEqual(result["_probed_features"], [
            "streaming", "governed_context", "diff_snapshots",
        ])

    def test_initialize_and_close_alone_never_prove_advanced_features(self) -> None:
        with tempfile.TemporaryDirectory(dir=AI_WORK) as tmp:
            result = probe_with_authority(
                tmp,
                worker_command=[sys.executable, str(FAKE)],
                env={"KAIZEN_FAKE_CLAUDE_PROBE_DARK": ",".join(CAPABILITY_PROBE_FEATURES)},
            )
        self.assertTrue(result["drivable"])
        self.assertEqual(result["_probed_features"], [])
