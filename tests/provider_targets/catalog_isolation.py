"""Static test mixins for provider_targets."""

from __future__ import annotations

from tests._provider_targets_support import (
    Path,
    _bare_supervisor,
    _command_hash,
    _exact_target_descriptors,
    json,
    mock,
    os,
    tempfile,
    threading,
    unittest,
)
from tests._fixture_isolation import inherited_test_root
class ProviderTargetCatalogTestPart2:

    def test_cli_and_extension_exact_catalogs_cannot_cross_contaminate(self) -> None:
        supervisor = _bare_supervisor()
        commands = {
            "codex-cli": [str((Path.cwd() / "codex-cli.exe").resolve()), "app-server"],
            "codex-vscode": [str((Path.cwd() / "codex-extension.exe").resolve()), "app-server"],
            "claude-cli": [str((Path.cwd() / "claude-cli.exe").resolve())],
            "claude-vscode": [str((Path.cwd() / "claude-extension.exe").resolve())],
        }

        def probe(command, *, workspace_root, transport_id, logger=None):
            del workspace_root, logger
            return {
                "id": "codex" if transport_id.startswith("codex-") else "claude",
                "label": "Codex" if transport_id.startswith("codex-") else "Claude",
                "transport_id": transport_id,
                "drivable": True, "availability": {"state": "available"},
                "models": [{"id": f"{transport_id}-model", "label": transport_id}],
                "default_model": f"{transport_id}-model",
                "auth_modes": ["subscription"],
                "permission_modes": ["plan"],
                "provenance": {
                    "transport_id": transport_id,
                    "command_sha256": _command_hash(command),
                },
            }

        engines = [
            {
                "id": "codex", "drivable": True,
                "availability": {"state": "available"},
                "model_catalog_transport_id": "codex-cli",
                "models": [{"id": "generic-codex-model", "label": "generic"}],
                "default_model": "generic-codex-model",
            },
            {
                "id": "claude", "drivable": True,
                "availability": {"state": "available"},
                "models": [{"id": "sdk-only-model", "label": "SDK only"}],
                "default_model": "sdk-only-model",
            },
        ]
        with mock.patch.object(
            supervisor, "_codex_target_command",
            side_effect=lambda transport_id, **_kwargs: commands.get(transport_id),
        ), mock.patch.object(
            supervisor, "_claude_target_command",
            side_effect=lambda transport_id, **_kwargs: commands.get(transport_id),
        ), mock.patch(
            "kaizen_components.orchestration.adapters.codex.probe_exact_capability",
            side_effect=probe,
        ), mock.patch(
            "kaizen_components.orchestration.adapters.claude_cli.probe_exact_capability",
            side_effect=probe,
        ), mock.patch(
            "kaizen_components.orchestration.local_runtime_pointer.read_active_pointer",
            return_value=None,
        ):
            supervisor._refresh_provider_target_capabilities()
            targets = {target["id"]: target for target in supervisor._provider_targets(engines)}

        self.assertEqual(
            [model["id"] for model in targets["codex_cli"]["models"]],
            ["codex-cli-model"],
        )
        self.assertEqual(
            [model["id"] for model in targets["codex_extension"]["models"]],
            ["codex-vscode-model"],
        )
        self.assertNotIn("generic-codex-model", {
            model["id"]
            for target in (targets["codex_cli"], targets["codex_extension"])
            for model in target["models"]
        })
        self.assertEqual(
            [model["id"] for model in targets["claude_cli"]["models"]],
            ["claude-cli-model"],
        )
        self.assertEqual(
            [model["id"] for model in targets["claude_code_extension"]["models"]],
            ["claude-vscode-model"],
        )
        self.assertNotIn("sdk-only-model", {
            model["id"]
            for target in (targets["claude_cli"], targets["claude_code_extension"])
            for model in target["models"]
        })
        self.assertEqual(
            {
                target_id: targets[target_id]["default_model"]
                for target_id in (
                    "codex_cli", "codex_extension", "claude_cli", "claude_code_extension",
                )
            },
            {
                "codex_cli": "codex-cli-model",
                "codex_extension": "codex-vscode-model",
                "claude_cli": "claude-cli-model",
                "claude_code_extension": "claude-vscode-model",
            },
        )

    def test_live_targets_expose_only_explicit_catalog_member_defaults(self) -> None:
        supervisor = _bare_supervisor()
        command = [str((Path.cwd() / "codex-cli.exe").resolve()), "app-server"]
        exact = {
            "id": "codex",
            "transport_id": "codex-cli",
            "drivable": True,
            "availability": {"state": "available"},
            "models": [{"id": "first"}, {"id": "second"}],
            "provenance": {
                "transport_id": "codex-cli",
                "command_sha256": _command_hash(command),
            },
        }
        supervisor._provider_target_capabilities["codex-cli"] = exact
        with mock.patch.object(
            supervisor, "_codex_target_command",
            side_effect=lambda transport_id, **_kwargs: command if transport_id == "codex-cli" else None,
        ), mock.patch.object(
            supervisor, "_claude_target_command", return_value=None,
        ), mock.patch.object(
            supervisor, "_local_platform_binding", return_value=None,
        ), mock.patch.object(
            supervisor, "_codex_hook_capture_configured", return_value=False,
        ):
            for candidate, expected in ((None, None), ("missing", None), ("second", "second")):
                with self.subTest(surface="cli", candidate=candidate):
                    exact["default_model"] = candidate
                    target = {
                        item["id"]: item for item in supervisor._provider_targets([])
                    }["codex_cli"]
                    self.assertEqual([model["id"] for model in target["models"]], ["first", "second"])
                    self.assertEqual(target["default_model"], expected)

        binding = mock.Mock(endpoint_config_hash="ollama-endpoint")
        platform = {
            "availability": {"state": "available"},
            "models": [{"id": "first"}, {"id": "second"}],
        }
        with mock.patch.object(
            supervisor, "_codex_target_command", return_value=None,
        ), mock.patch.object(
            supervisor, "_claude_target_command", return_value=None,
        ), mock.patch.object(
            supervisor, "_local_platform_binding",
            side_effect=lambda platform_id, **_kwargs: binding if platform_id == "ollama" else None,
        ), mock.patch.object(
            supervisor, "_cached_local_provider_target_capability",
            side_effect=lambda transport_id, _binding: platform if transport_id == "ollama" else None,
        ), mock.patch.object(
            supervisor, "_codex_hook_capture_configured", return_value=False,
        ):
            for candidate, expected in ((None, None), ("missing", None), ("second", "second")):
                with self.subTest(surface="local", candidate=candidate):
                    platform["default_model"] = candidate
                    target = {
                        item["id"]: item for item in supervisor._provider_targets([])
                    }["ollama"]
                    self.assertEqual([model["id"] for model in target["models"]], ["first", "second"])
                    self.assertEqual(target["default_model"], expected)

    def test_wrong_target_provenance_is_not_reused(self) -> None:
        supervisor = _bare_supervisor()
        command = [str((Path.cwd() / "codex-extension.exe").resolve()), "app-server"]
        supervisor._provider_target_capabilities["codex-vscode"] = {
            "transport_id": "codex-cli",
            "drivable": True,
            "models": [{"id": "cli-only"}],
            "provenance": {
                "transport_id": "codex-cli",
                "command_sha256": _command_hash(command),
            },
        }
        self.assertIsNone(
            supervisor._cached_provider_target_capability("codex-vscode", command),
        )

    def test_vendor_command_change_between_target_resolution_and_adapter_build_fails_before_launch(self) -> None:
        supervisor = _bare_supervisor()
        command_a = ["D:/tools/codex-a.exe", "app-server"]
        command_b = ["D:/tools/codex-b.exe", "app-server"]
        descriptor, _commands = _exact_target_descriptors()
        supervisor._provider_target_capabilities = {"codex-cli": {
            **descriptor["codex-cli"],
            "provenance": {
                "transport_id": "codex-cli",
                "command_sha256": _command_hash(command_a),
            },
        }}
        supervisor._capabilities = []
        supervisor._capabilities_lock = threading.RLock()
        supervisor.repo_root = Path.cwd()
        supervisor._writer_lease = None
        launch = mock.Mock()
        supervisor._adapter_factory = launch
        launch_phase = False

        def resolve(transport_id, **_kwargs):
            if transport_id != "codex-cli":
                return None
            return command_b if launch_phase else command_a

        with mock.patch.object(supervisor, "_codex_target_command", side_effect=resolve), \
                mock.patch.object(supervisor, "_claude_target_command", return_value=None), \
                mock.patch.object(supervisor, "_local_platform_binding", return_value=None), \
                mock.patch.object(supervisor, "_managed_ollama_model_descriptors", return_value=[]), \
                mock.patch.object(supervisor, "_codex_hook_capture_configured", return_value=False), \
                mock.patch.object(
                    supervisor,
                    "_new_vendor_runtime",
                    side_effect=AssertionError("provider launch preparation ran"),
                ) as runtime:
            target, denial = supervisor._resolve_provider_target("codex_cli", "codex")
            self.assertIsNone(denial)
            self.assertEqual(target["_command_sha256"], _command_hash(command_a))
            self.assertNotIn("_command_sha256", supervisor._public_capability_value(target))
            launch_phase = True
            with self.assertRaisesRegex(RuntimeError, "command changed"):
                supervisor._build_driven_adapter(
                    "run-1",
                    {
                        "engine_name": "codex",
                        "transport_id": target["transport_id"],
                        "_command_sha256": target["_command_sha256"],
                    },
                    recorder_override=lambda _event: None,
                )

        runtime.assert_not_called()
        launch.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows npm shim resolution")
    def test_windows_codex_shim_resolves_native_binary_for_probe_and_invocation(self) -> None:
        supervisor = _bare_supervisor()
        temp_root = inherited_test_root()
        with tempfile.TemporaryDirectory(prefix="codex-cli-resolution-", dir=temp_root) as raw_root:
            root = Path(raw_root)
            shim = root / "codex.CMD"
            shim.write_text("@echo off\n", encoding="utf-8")
            package_root = root / "node_modules" / "@openai" / "codex"
            native_root = package_root / "node_modules" / "@openai" / "codex-win32-x64"
            executable = native_root / "vendor" / "x86_64-pc-windows-msvc" / "codex" / "codex.exe"
            executable.parent.mkdir(parents=True)
            executable.write_bytes(b"native")
            package_root.joinpath("package.json").write_text(json.dumps({
                "name": "@openai/codex",
                "version": "1.2.3",
                "optionalDependencies": {
                    "@openai/codex-win32-x64": "npm:@openai/codex@1.2.3-win32-x64",
                },
            }), encoding="utf-8")
            native_root.joinpath("package.json").write_text(json.dumps({
                "name": "@openai/codex",
                "version": "1.2.3-win32-x64",
                "os": ["win32"],
                "cpu": ["x64"],
            }), encoding="utf-8")
            with mock.patch(
                "kaizen_components.orchestration.supervisor.shutil.which",
                return_value=str(shim),
            ), mock.patch(
                "kaizen_components.orchestration.supervisor.platform.machine",
                return_value="AMD64",
            ):
                command = supervisor._codex_target_command("codex-cli")
            self.assertEqual(command, [str(executable.resolve()), "app-server"])
            shim.unlink()
            shim.write_text("@echo malicious\n", encoding="utf-8")
            executable.unlink()
            with mock.patch(
                "kaizen_components.orchestration.supervisor.shutil.which",
                return_value=str(shim),
            ), mock.patch(
                "kaizen_components.orchestration.supervisor.platform.machine",
                return_value="AMD64",
            ):
                self.assertIsNone(supervisor._codex_target_command("codex-cli"))

            executable.write_bytes(b"native")
            captured: dict[str, object] = {}

            class Adapter:
                pass

            supervisor.repo_root = root
            supervisor._writer_lease = None
            supervisor._adapter_factory = lambda _run, _recorder, kwargs: (
                captured.update(kwargs) or Adapter()
            )
            supervisor._new_vendor_runtime = lambda _engine: (
                root / "runtime", {"CODEX_HOME": str(root / "codex-home")},
            )
            with mock.patch.object(
                supervisor, "_codex_target_command", return_value=command,
            ) as resolver:
                supervisor._build_driven_adapter(
                    "run-1",
                    {
                        "engine_name": "codex",
                        "transport_id": "codex-cli",
                        "_command_sha256": _command_hash(command),
                        "approval_timeout": 1.0,
                    },
                    recorder_override=lambda _event: None,
                )
            resolver.assert_called_once_with("codex-cli")
            self.assertEqual(captured["cmd"], command)

    def test_exact_claude_alias_catalog_drives_profile_validation(self) -> None:
        supervisor = _bare_supervisor()
        supervisor._capability_for_engine = lambda _engine: {
            "id": "claude",
            "models": [{"id": "sdk-only-model", "reasoning_efforts": []}],
            "auth_modes": ["subscription"],
            "permission_modes": ["plan"],
        }
        target = {
            "id": "claude_cli", "engine_id": "claude", "drivable": True,
            "models": [{"id": "sonnet", "reasoning_efforts": []}],
            "default_model": None,
            "auth_modes": ["subscription"],
            "permission_modes": ["plan"],
        }
        profile = supervisor._validate_profile(
            "claude",
            None,
            {"model": "sonnet", "permission_mode": "plan"},
            False,
            capability_override=target,
        )
        self.assertEqual(profile["model"], "sonnet")
        denied = supervisor._validate_profile(
            "claude",
            None,
            {"model": "sdk-only-model", "permission_mode": "plan"},
            False,
            capability_override=target,
        )
        self.assertEqual(denied["code"], "DENIED_MODEL_UNAVAILABLE")

    def test_shared_claude_hooks_are_partial_and_never_claim_target_attribution(self) -> None:
        supervisor = _bare_supervisor()
        supervisor._claude_hook_capture_available = lambda: True
        supervisor._runtime_registration_for = lambda transport_id: (
            object() if transport_id == "claude-vscode" else None
        )
        engines = [{"id": "claude", "drivable": False, "models": []}]
        with mock.patch.object(supervisor, "_codex_target_command", return_value=None), \
                mock.patch.object(
                    supervisor, "_claude_target_command",
                    side_effect=lambda transport_id, **_kwargs: [f"{transport_id}.exe"],
                ), \
                mock.patch(
                    "kaizen_components.orchestration.local_runtime_pointer.read_active_pointer",
                    return_value=None,
                ):
            targets = {target["id"]: target for target in supervisor._provider_targets(engines)}
        for target_id in ("claude_cli", "claude_code_extension"):
            self.assertEqual(targets[target_id]["observation"]["state"], "partial")
            self.assertEqual(
                targets[target_id]["observation"]["code"],
                "CLAUDE_HOOK_CAPTURE_PARTIAL_SHARED_UNATTRIBUTED",
            )
            self.assertIn("cannot identify CLI versus Extension", targets[target_id]["observation"]["message"])
            self.assertIn("transient or hidden reasoning", targets[target_id]["observation"]["message"])
