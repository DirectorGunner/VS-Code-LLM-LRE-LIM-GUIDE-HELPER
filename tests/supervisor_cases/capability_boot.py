"""Static test mixins for supervisor."""

from __future__ import annotations

from tests._supervisor_support import (
    Path,
    json,
    mock,
    os,
    shutil,
    supervisor_module,
    tempfile,
)
class ProgressiveCapabilityBootTestPart1:

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="kaizen-progressive-boot-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.supervisor = supervisor_module.Supervisor(self.root)
        self.addCleanup(self._close_supervisor)

    def _close_supervisor(self) -> None:
        self.supervisor._booted = False
        self.supervisor.shutdown()

    @staticmethod
    def _local_descriptor() -> dict:
        models = [{"id": "local-model", "label": "local-model", "reasoning_efforts": []}]
        return {
            "id": "local_llm",
            "label": "Local Model",
            "drivable": True,
            "availability": {"state": "available", "code": None, "message": ""},
            "platforms": [{
                "id": "ollama", "label": "Ollama", "protocol": "ollama",
                "availability": {"state": "available", "code": None, "message": ""},
                "models": models, "default_model": None,
                "_endpoint_config_hash": "a" * 64,
            }],
            "default_platform": "ollama",
            "models": models,
            "default_model": None,
            "default_reasoning_effort": None,
            "auth_modes": ["none"],
            "permission_modes": ["plan"],
            "warnings": [],
            "_code_proven_features": dict(supervisor_module._LOCAL_LLM_CODE_FEATURE_EVIDENCE),
        }

    @staticmethod
    def _startup_local_descriptor() -> dict:
        descriptor = ProgressiveCapabilityBootTestPart1._local_descriptor()
        pending = {
            "state": "discovering",
            "code": "CAPABILITY_DISCOVERY_PENDING",
            "message": "Model discovery is pending; refresh capabilities after the daemon connects.",
        }
        descriptor["availability"] = pending
        descriptor["models"] = []
        descriptor["platforms"][0]["availability"] = dict(pending)
        descriptor["platforms"][0]["models"] = []
        return descriptor

    @staticmethod
    def _complete_catalog() -> list[dict]:
        return [
            {"id": "local_llm", "drivable": True, "availability": {"state": "available"}},
            {"id": "codex", "drivable": False, "availability": {"state": "policy_gate_unavailable"}},
            {"id": "claude", "drivable": False, "availability": {"state": "unavailable"}},
        ]

    def test_boot_publishes_local_and_pending_vendors_before_loopback_without_vendor_probes(self) -> None:
        sup = self.supervisor
        order: list[str] = []
        logs: list[str] = []
        race_response: dict = {}
        engine = mock.Mock(protected_paths=(), rules=())

        def model_io() -> None:
            order.append("model_io")
            sup._gate_domains = {"model_provider_writes": {"evaluated": True, "ready": True}}
            sup._model_io_status = {"ready": True}

        def start_loopback() -> None:
            order.append("loopback")
            by_id = {item["id"]: item for item in sup._capabilities or []}
            self.assertTrue(by_id["local_llm"]["drivable"])
            self.assertEqual(by_id["local_llm"]["models"], [])
            self.assertEqual(by_id["local_llm"]["platforms"][0]["availability"]["state"], "discovering")
            for provider in ("codex", "claude"):
                self.assertFalse(by_id[provider]["drivable"])
                self.assertEqual(by_id[provider]["availability"], {
                    "state": "discovering",
                    "code": "CAPABILITY_DISCOVERY_PENDING",
                    "message": "Capability discovery is pending; run Refresh capabilities after the daemon connects.",
                })
            sup._loopback = mock.Mock(transport="pipe")
            self.assertIsNone(sup._fleet)
            race_response.update(sup._handle_session_capabilities({}))

        with mock.patch.object(sup, "orphan_sweep", side_effect=lambda: order.append("orphan") or {}), \
                mock.patch.object(sup, "_reconcile_approval_orphans", side_effect=lambda: order.append("approval") or True), \
                mock.patch.object(sup._writer_lease, "reconcile_after_orphan_sweep", side_effect=lambda *_args, **_kwargs: order.append("writer") or True), \
                mock.patch.object(sup._artifact_cache, "cleanup", side_effect=lambda **_kwargs: order.append("artifact")), \
                mock.patch.object(supervisor_module.policy, "build_engine_from_db", side_effect=lambda: order.append("policy") or engine), \
                mock.patch.object(sup, "_initialize_model_io", side_effect=model_io), \
                mock.patch.object(sup, "_local_llm_startup_capability", side_effect=lambda: order.append("local") or self._startup_local_descriptor()), \
                mock.patch.object(sup, "_local_llm_capability", return_value=self._local_descriptor()) as local_discovery, \
                mock.patch.object(sup, "_persist_capability_snapshots"), \
                mock.patch.object(sup, "_codex_capability", side_effect=AssertionError("Codex probe ran during boot")) as codex, \
                mock.patch.object(sup, "_claude_capability", side_effect=AssertionError("Claude probe ran during boot")) as claude, \
                mock.patch.object(sup, "_boot_fleet", side_effect=lambda: order.append("fleet")), \
                mock.patch.object(sup, "_start_loopback", side_effect=start_loopback), \
                mock.patch.object(sup, "_start_control", side_effect=lambda: order.append("control") or {"active": False, "address": None}), \
                mock.patch.object(sup, "log", side_effect=logs.append):
            result = sup._boot_claimed()

        self.assertEqual(order, ["orphan", "approval", "writer", "artifact", "policy", "model_io", "local", "loopback", "fleet", "control"])
        codex.assert_not_called()
        claude.assert_not_called()
        local_discovery.assert_called_once_with()
        self.assertEqual([model["id"] for model in race_response["engines"][0]["models"]], ["local-model"])
        self.assertEqual(race_response["engines"][1]["availability"]["state"], "discovering")
        self.assertEqual(race_response["engines"][2]["availability"]["state"], "discovering")
        self.assertEqual(result["transport"], "pipe")
        progress = [line for line in logs if line.startswith("progress scope=daemon-start ")]
        self.assertEqual(
            [(line.split("stage=", 1)[1].split()[0], line.split("state=", 1)[1].split()[0]) for line in progress],
            [(stage, state) for stage in ("core", "local", "codex", "claude", "loopback", "fleet", "completion") for state in ("start", "finish")],
        )
        self.assertTrue(all("elapsed_ms=" in line and "code=" in line for line in progress))
        self.assertIn("code=CAPABILITY_DISCOVERY_PENDING", progress[5])
        self.assertIn("code=CAPABILITY_DISCOVERY_PENDING", progress[7])
        self.assertNotIn("stderr", "\n".join(progress).lower())
        self.assertNotIn("payload", "\n".join(progress).lower())

    def test_boot_hydrates_persisted_catalog_before_refresh_false_without_probe_or_write(self) -> None:
        sup = self.supervisor
        from kaizen_components import capability_snapshots as cap_mod

        models = [{"id": "persisted-model", "label": "Persisted Model"}]
        snapshot = {
            engine_id: {
                "snapshot": {
                    "id": engine_id,
                    "label": engine_id,
                    "drivable": True,
                    "availability": {"state": "available", "code": None, "message": ""},
                    "models": models,
                    "default_model": "persisted-model",
                },
                "endpoint_config_hash": f"{index}" * 64,
                "probed_at": f"2026-07-23T0{index}:00:00+00:00",
            }
            for index, engine_id in enumerate(("local_llm", "codex", "claude"), start=1)
        }
        commands = {
            "codex-vscode": ["D:/extensions/codex.exe", "app-server"],
            "claude-vscode": ["D:/extensions/claude.exe"],
            "codex-cli": ["D:/tools/codex.exe", "app-server"],
            "claude-cli": ["D:/tools/claude.exe"],
        }
        target_descriptors: dict[str, dict[str, object]] = {}
        for transport_id, command in commands.items():
            provider_id = "codex" if transport_id.startswith("codex-") else "claude"
            model_id = f"{transport_id}-persisted"
            model = {
                "id": model_id,
                "label": model_id,
                "reasoning_efforts": ["low"],
                "default_effort": "low",
            }
            if provider_id == "claude":
                model.update({"selector_kind": "provider_alias", "transport_id": transport_id})
            target_descriptors[transport_id] = {
                "id": provider_id,
                "label": provider_id.title(),
                "transport_id": transport_id,
                "drivable": True,
                "availability": {"state": "available"},
                "models": [model],
                "default_model": model_id,
                "default_reasoning_effort": "low",
                "auth_modes": ["subscription"],
                "permission_modes": ["plan"],
                "provenance": {
                    "transport_id": transport_id,
                    "command_sha256": sup._provider_target_command_sha256(command),
                },
            }
        local_hashes = {"ollama": "5" * 64, "openai_compatible": "6" * 64}
        for transport_id, provider_id, platform_id in (
            ("ollama", "ollama", "ollama"),
            ("llama-cpp", "openai_compatible", "openai_compatible"),
        ):
            model_id = f"{transport_id}-persisted"
            target_descriptors[transport_id] = {
                "id": provider_id,
                "label": provider_id,
                "transport_id": transport_id,
                "managed": True,
                "drivable": True,
                "availability": {"state": "available"},
                "models": [{"id": model_id, "label": model_id}],
                "default_model": model_id,
                "auth_modes": ["none"],
                "permission_modes": ["plan"],
                "provenance": {
                    "transport_id": transport_id,
                    "managed": True,
                    "endpoint_config_hash": local_hashes[platform_id],
                },
            }
        target_envelope = cap_mod.provider_target_snapshot(target_descriptors)
        self.assertIsNotNone(target_envelope)
        snapshot[cap_mod.PROVIDER_TARGET_SNAPSHOT_ID] = {
            "snapshot": target_envelope,
            "endpoint_config_hash": None,
            "probed_at": "2026-07-23T07:00:00+00:00",
        }
        engine = mock.Mock(protected_paths=(), rules=())

        def model_io() -> None:
            sup._gate_domains = {"model_provider_writes": {"evaluated": True, "ready": True}}
            sup._model_io_status = {"ready": True}

        def start_loopback() -> None:
            sup._loopback = mock.Mock(transport="pipe")

        with mock.patch.object(sup, "orphan_sweep", return_value={}), \
                mock.patch.object(sup, "_reconcile_approval_orphans", return_value=True), \
                mock.patch.object(sup._writer_lease, "reconcile_after_orphan_sweep", return_value=True), \
                mock.patch.object(sup._artifact_cache, "cleanup"), \
                mock.patch.object(supervisor_module.policy, "build_engine_from_db", return_value=engine), \
                mock.patch.object(sup, "_initialize_model_io", side_effect=model_io), \
                mock.patch.object(cap_mod, "read_snapshots", return_value=snapshot) as read, \
                mock.patch.object(
                    sup, "_build_startup_capabilities",
                    side_effect=AssertionError("startup placeholders masked persisted catalog"),
                ) as startup, \
                mock.patch.object(
                    sup, "_build_capabilities",
                    side_effect=AssertionError("refresh:false ran provider probes"),
                ) as probe, \
                mock.patch.object(
                    sup, "_persist_capability_snapshots",
                    side_effect=AssertionError("boot hydration wrote capability snapshots"),
                ) as persist, \
                mock.patch.object(
                    sup, "_codex_target_command",
                    side_effect=lambda transport_id, **_kwargs: commands.get(transport_id),
                ), \
                mock.patch.object(
                    sup, "_claude_target_command",
                    side_effect=lambda transport_id, **_kwargs: commands.get(transport_id),
                ), \
                mock.patch.object(
                    sup, "_local_platform_binding",
                    side_effect=lambda platform_id, **_kwargs: mock.Mock(
                        endpoint_config_hash=local_hashes[platform_id],
                    ),
                ), \
                mock.patch.object(sup, "_codex_hook_capture_configured", return_value=False), \
                mock.patch.object(sup, "_claude_hook_capture_available", return_value=False), \
                mock.patch.object(sup, "_refresh_local_capability", side_effect=AssertionError("local probe ran")), \
                mock.patch.object(sup, "_boot_fleet"), \
                mock.patch.object(sup, "_start_loopback", side_effect=start_loopback), \
                mock.patch.object(sup, "_start_control", return_value={"active": False, "address": None}), \
                mock.patch.object(sup, "log"):
            sup._boot_claimed()
            response = sup._handle_session_capabilities({})

        read.assert_called_once_with(str(sup.workspace_root))
        startup.assert_not_called()
        probe.assert_not_called()
        persist.assert_not_called()
        self.assertEqual(
            {
                engine["id"]: (engine["models"], engine["default_model"], engine["probed_at"])
                for engine in response["engines"]
            },
            {
                engine_id: (
                    models,
                    "persisted-model",
                    f"2026-07-23T0{index}:00:00+00:00",
                )
                for index, engine_id in enumerate(("local_llm", "codex", "claude"), start=1)
            },
        )
        targets = {target["id"]: target for target in response["provider_targets"]}
        expected = {
            "codex_extension": "codex-vscode-persisted",
            "claude_code_extension": "claude-vscode-persisted",
            "codex_cli": "codex-cli-persisted",
            "claude_cli": "claude-cli-persisted",
            "ollama": "ollama-persisted",
            "llama_cpp": "llama-cpp-persisted",
        }
        self.assertEqual(
            {
                target_id: [model["id"] for model in targets[target_id]["models"]]
                for target_id in expected
            },
            {target_id: [model_id] for target_id, model_id in expected.items()},
        )
        self.assertEqual(
            {target_id: targets[target_id]["default_model"] for target_id in expected},
            expected,
        )

    def test_provider_target_persist_never_overwrites_last_good_with_a_partial_catalog(self) -> None:
        from kaizen_components import capability_snapshots as cap_mod

        sup = self.supervisor
        sup._driven_test_records = False
        descriptor = {
            "id": "codex",
            "label": "Codex",
            "transport_id": "codex-cli",
            "drivable": True,
            "availability": {"state": "available"},
            "models": [
                {"id": "valid-model", "label": "Valid model"},
                {"id": "malformed-model"},
            ],
            "default_model": "valid-model",
            "auth_modes": ["subscription"],
            "permission_modes": ["plan"],
            "provenance": {
                "transport_id": "codex-cli",
                "command_sha256": "a" * 64,
            },
        }
        with mock.patch.object(cap_mod, "upsert_provider_target_snapshot") as upsert, \
                mock.patch.object(sup, "log"):
            sup._persist_provider_target_capabilities({"codex-cli": descriptor})
        upsert.assert_not_called()

    def test_live_managed_ollama_catalog_overrides_stale_provider_target_cache(self) -> None:
        sup = self.supervisor
        endpoint_hash = "a" * 64
        sup._capabilities = sup._materialize_capabilities([self._local_descriptor()])
        sup._capabilities_built_at = supervisor_module.time.monotonic()
        sup._booted = True
        sup._provider_target_capabilities = {
            "ollama": {
                "id": "ollama",
                "label": "Ollama",
                "transport_id": "ollama",
                "managed": True,
                "availability": {
                    "state": "degraded",
                    "code": "PROVIDER_RUNTIME_SELECTED",
                    "message": "Ollama is selected; model discovery is pending.",
                },
                "models": [{"id": "stale-model", "label": "stale-model"}],
                "default_model": None,
                "provenance": {
                    "transport_id": "ollama",
                    "managed": True,
                    "endpoint_config_hash": endpoint_hash,
                },
            },
        }

        def binding(platform_id: str, **_kwargs):
            return mock.Mock(endpoint_config_hash=endpoint_hash) if platform_id == "ollama" else None

        with mock.patch.object(sup, "_local_platform_binding", side_effect=binding), \
                mock.patch.object(sup, "_codex_target_command", return_value=None), \
                mock.patch.object(sup, "_claude_target_command", return_value=None), \
                mock.patch.object(sup, "_codex_hook_capture_configured", return_value=False), \
                mock.patch.object(sup, "_claude_hook_capture_available", return_value=False):
            response = sup._handle_session_capabilities({})
            target, denial = sup._resolve_provider_target("ollama", "local_llm")

        ollama = next(item for item in response["provider_targets"] if item["id"] == "ollama")
        self.assertEqual(ollama["availability"]["state"], "available")
        self.assertTrue(ollama["drivable"])
        self.assertEqual([model["id"] for model in ollama["models"]], ["local-model"])
        self.assertIsNone(denial)
        self.assertEqual([model["id"] for model in target["models"]], ["local-model"])

    def test_startup_local_placeholders_never_resolve_bindings_or_probe_transport(self) -> None:
        sup = self.supervisor
        configured = {"KAIZEN_OPENAI_COMPAT_BASE_URL": "http://fixture.ts.net/v1"}
        with mock.patch.dict(os.environ, configured, clear=False), \
                mock.patch.object(sup, "_local_platform_binding", side_effect=AssertionError("binding resolved")) as binding, \
                mock.patch("kaizen_components.fleet.net.on_tailnet", side_effect=AssertionError("tailnet probed")) as tailnet, \
                mock.patch("subprocess.run", side_effect=AssertionError("subprocess started")) as process:
            descriptor = sup._local_llm_startup_capability()

        binding.assert_not_called()
        tailnet.assert_not_called()
        process.assert_not_called()
        self.assertEqual([platform["id"] for platform in descriptor["platforms"]], ["ollama", "openai_compatible"])
        self.assertEqual([platform["label"] for platform in descriptor["platforms"]], ["Ollama", "llama.cpp"])
        self.assertEqual([platform["protocol"] for platform in descriptor["platforms"]], ["ollama", "openai_compatible"])
        self.assertTrue(all(platform["availability"]["state"] == "discovering" for platform in descriptor["platforms"]))
        self.assertNotIn("_endpoint_config_hash", json.dumps(descriptor))
