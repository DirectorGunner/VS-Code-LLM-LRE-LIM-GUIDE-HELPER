"""Static test mixins for provider_targets."""

from __future__ import annotations

from tests._provider_targets_support import (
    Path,
    Supervisor,
    _bare_supervisor,
    _command_hash,
    _exact_target_descriptors,
    json,
    mock,
    shutil,
    tempfile,
    threading,
)
class ProviderTargetCatalogTestPart1:
    def test_exact_target_snapshot_uses_one_public_bounded_existing_table_envelope(self) -> None:
        from kaizen_components import capability_snapshots

        supervisor = _bare_supervisor()
        supervisor._driven_test_records = True
        descriptors, _commands = _exact_target_descriptors()
        descriptors["codex-cli"]["credential"] = "must-not-persist"
        descriptors["codex-cli"]["warnings"] = ["D:/private/warning.txt"]
        descriptors["codex-cli"]["availability"].update({
            "message": "token=must-not-persist",
            "path": "D:/private/provider.log",
            "credentials": {"token": "must-not-persist"},
        })
        descriptors["codex-cli"]["models"][0].update({
            "path": "D:/private/model.bin",
            "credentials": {"token": "must-not-persist"},
            "unknown_nested": {"secret": "must-not-persist"},
        })
        descriptors["codex-cli"]["auth_modes"].append("must-not-persist")
        descriptors["codex-cli"]["permission_modes"].append("D:/private")
        descriptors["codex-cli"]["provenance"]["command"] = ["D:/private/codex.exe"]
        captured: dict[str, object] = {}

        def upsert(workspace_root, snapshot, *, test=False, **_kwargs):
            captured.update({
                "workspace_root": workspace_root,
                "snapshot": snapshot,
                "test": test,
            })
            return {"probed_at": "2026-07-23T00:00:00+00:00"}

        with mock.patch.object(capability_snapshots, "upsert_provider_target_snapshot", side_effect=upsert):
            Supervisor._persist_provider_target_capabilities(supervisor, descriptors)

        self.assertTrue(captured["test"])
        envelope = captured["snapshot"]
        parsed = capability_snapshots.parse_provider_target_snapshot(envelope)
        self.assertEqual(set(parsed or {}), set(descriptors))
        self.assertEqual(
            [model["id"] for model in parsed["codex-vscode"]["models"]],
            ["codex-vscode-model"],
        )
        self.assertEqual(parsed["ollama"]["default_model"], "ollama-model")
        serialized = json.dumps(envelope, sort_keys=True)
        self.assertNotIn("must-not-persist", serialized)
        self.assertNotIn("D:/private", serialized)
        self.assertEqual(parsed["codex-cli"]["availability"], {"state": "available"})
        self.assertEqual(
            set(parsed["codex-cli"]["models"][0]),
            {"id", "label"},
        )
        self.assertEqual(
            set(envelope["targets"][0]["provenance"]),
            {"transport_id", "command_sha256"},
        )
        self.assertEqual(
            set(envelope["targets"][-1]["provenance"]),
            {"transport_id", "managed", "endpoint_config_hash"},
        )

    def test_transient_degraded_revalidation_preserves_the_last_good_exact_catalog(self) -> None:
        supervisor = _bare_supervisor()
        descriptors, commands = _exact_target_descriptors()
        successful = descriptors["codex-cli"]
        degraded = {
            "id": "codex",
            "transport_id": "codex-cli",
            "drivable": False,
            "availability": {"state": "degraded", "code": "DENIED_MODEL_REQUIRED"},
            "models": [],
            "default_model": None,
            "provenance": {
                "transport_id": "codex-cli",
                "command_sha256": _command_hash(commands["codex-cli"]),
            },
        }
        persisted = mock.Mock()
        supervisor._persist_provider_target_capabilities = persisted
        with mock.patch.object(
            supervisor,
            "_codex_target_command",
            side_effect=lambda transport_id: commands["codex-cli"] if transport_id == "codex-cli" else None,
        ), mock.patch.object(
            supervisor, "_claude_target_command", return_value=None,
        ), mock.patch.object(
            supervisor, "_local_platform_binding", return_value=None,
        ), mock.patch(
            "kaizen_components.orchestration.adapters.codex.probe_exact_capability",
            side_effect=[successful, degraded],
        ):
            supervisor._refresh_provider_target_capabilities()
            supervisor._refresh_provider_target_capabilities()

        retained = supervisor._provider_target_capabilities["codex-cli"]
        self.assertEqual(retained["default_model"], "codex-cli-model")
        self.assertEqual([model["id"] for model in retained["models"]], ["codex-cli-model"])
        self.assertEqual(persisted.call_count, 2)
        self.assertEqual(
            persisted.call_args.args[0]["codex-cli"]["default_model"],
            "codex-cli-model",
        )
        local_last_good = dict(descriptors["ollama"])
        local_last_good.pop("drivable")
        supervisor._provider_target_capabilities = {"ollama": local_last_good}
        with mock.patch.object(supervisor, "_codex_target_command", return_value=None), \
                mock.patch.object(supervisor, "_claude_target_command", return_value=None), \
                mock.patch.object(supervisor, "_local_platform_binding", return_value=None):
            supervisor._refresh_provider_target_capabilities()
        retained_local = supervisor._provider_target_capabilities["ollama"]
        retained_model = next(model for model in retained_local["models"] if model["id"] == "ollama-model")
        self.assertEqual(retained_model["availability"]["state"], "unavailable")
        self.assertIsNone(retained_local["default_model"])

    def test_oversized_target_build_skips_write_and_oversized_parse_is_rejected(self) -> None:
        from kaizen_components import capability_snapshots

        supervisor = _bare_supervisor()
        descriptors, _commands = _exact_target_descriptors()
        for transport_id, descriptor in descriptors.items():
            descriptor["models"] = [
                {
                    "id": f"{transport_id}-{index}",
                    "label": "x" * 2048,
                }
                for index in range(256)
            ]
            descriptor["default_model"] = f"{transport_id}-0"
        self.assertIsNone(capability_snapshots.provider_target_snapshot(descriptors))
        with mock.patch.object(capability_snapshots, "upsert_provider_target_snapshot") as upsert:
            Supervisor._persist_provider_target_capabilities(supervisor, descriptors)
        upsert.assert_not_called()

        normal, _commands = _exact_target_descriptors()
        envelope = capability_snapshots.provider_target_snapshot(normal)
        self.assertIsNotNone(envelope)
        envelope["targets"][0]["descriptor"]["label"] = "x" * (2 * 1024 * 1024)
        self.assertIsNone(capability_snapshots.parse_provider_target_snapshot(envelope))

    def test_reserved_target_writer_ownership_rejects_generic_collisions_and_empty_envelopes(self) -> None:
        from kaizen_components import capability_snapshots

        descriptors, _commands = _exact_target_descriptors()
        envelope = capability_snapshots.provider_target_snapshot(descriptors)
        self.assertIsNotNone(envelope)
        empty = {"type": capability_snapshots.PROVIDER_TARGET_SNAPSHOT_TYPE, "targets": []}
        self.assertIsNone(capability_snapshots.provider_target_snapshot({}))
        self.assertIsNone(capability_snapshots.parse_provider_target_snapshot(empty))
        with mock.patch.object(capability_snapshots, "write_tx") as write:
            for collision in (empty, envelope):
                with self.subTest(collision=collision["targets"]):
                    with self.assertRaisesRegex(ValueError, "dedicated writer"):
                        capability_snapshots.upsert_snapshot(
                            "D:/repo",
                            capability_snapshots.PROVIDER_TARGET_SNAPSHOT_ID,
                            collision,
                        )
            with self.assertRaisesRegex(ValueError, "invalid or empty"):
                capability_snapshots.upsert_provider_target_snapshot("D:/repo", empty)
            write.assert_not_called()
            result = capability_snapshots.upsert_provider_target_snapshot(
                "D:/repo",
                envelope,
                probed_at="2026-07-23T00:00:00+00:00",
            )
        self.assertEqual(result["probed_at"], "2026-07-23T00:00:00+00:00")
        write.assert_called_once()

        supervisor = _bare_supervisor()
        supervisor._driven_test_records = False
        with mock.patch.object(capability_snapshots, "upsert_snapshot") as upsert:
            supervisor._persist_capability_snapshots([{
                "id": capability_snapshots.PROVIDER_TARGET_SNAPSHOT_ID,
                "availability": {"state": "available"},
            }])
        upsert.assert_not_called()

    def test_restart_hydrates_exact_targets_without_probe_or_write_and_revalidates_provenance(self) -> None:
        from kaizen_components import capability_snapshots

        supervisor = _bare_supervisor()
        descriptors, commands = _exact_target_descriptors()
        persisted = {
            engine_id: {
                "snapshot": {
                    "id": engine_id,
                    "drivable": False,
                    "availability": {"state": "unavailable"},
                    "models": [],
                },
                "endpoint_config_hash": None,
                "probed_at": "2026-07-23T00:00:00+00:00",
            }
            for engine_id in ("local_llm", "codex", "claude")
        }
        persisted[capability_snapshots.PROVIDER_TARGET_SNAPSHOT_ID] = {
            "snapshot": capability_snapshots.provider_target_snapshot(descriptors),
            "endpoint_config_hash": None,
            "probed_at": "2026-07-23T00:00:00+00:00",
        }

        with mock.patch.object(capability_snapshots, "read_snapshots", return_value=persisted), \
                mock.patch.object(
                    capability_snapshots,
                    "upsert_snapshot",
                    side_effect=AssertionError("hydration wrote a snapshot"),
                ) as upsert:
            catalog = supervisor._hydrate_capabilities_from_snapshot()

        upsert.assert_not_called()
        self.assertEqual([item["id"] for item in catalog or []], ["local_llm", "codex", "claude"])
        self.assertEqual(
            supervisor._cached_provider_target_capability("codex-cli", commands["codex-cli"])["default_model"],
            "codex-cli-model",
        )
        self.assertEqual(
            supervisor._cached_provider_target_capability("codex-vscode", commands["codex-vscode"])["default_model"],
            "codex-vscode-model",
        )
        self.assertIsNone(
            supervisor._cached_provider_target_capability("codex-cli", ["D:/other/codex.exe", "app-server"]),
        )
        self.assertEqual(
            supervisor._cached_local_provider_target_capability(
                "ollama", mock.Mock(endpoint_config_hash="a" * 64),
            )["default_model"],
            "ollama-model",
        )
        self.assertIsNone(
            supervisor._cached_local_provider_target_capability(
                "ollama", mock.Mock(endpoint_config_hash="c" * 64),
            ),
        )

    def test_malformed_target_envelope_does_not_contaminate_engine_hydration(self) -> None:
        from kaizen_components import capability_snapshots

        supervisor = _bare_supervisor()
        persisted = {
            "codex": {
                "snapshot": {
                    "id": "codex",
                    "drivable": True,
                    "availability": {"state": "available"},
                    "models": [{"id": "engine-model"}],
                },
                "endpoint_config_hash": None,
                "probed_at": "2026-07-23T00:00:00+00:00",
            },
            capability_snapshots.PROVIDER_TARGET_SNAPSHOT_ID: {
                "snapshot": {
                    "type": capability_snapshots.PROVIDER_TARGET_SNAPSHOT_TYPE,
                    "targets": [{"id": "codex_cli", "transport_id": "claude-cli"}],
                },
                "endpoint_config_hash": None,
                "probed_at": "2026-07-23T00:00:00+00:00",
            },
        }
        supervisor._local_llm_startup_capability = lambda: {
            "id": "local_llm", "availability": {"state": "discovering"}, "models": [],
        }
        supervisor._materialize_capabilities = lambda values: values

        with mock.patch.object(capability_snapshots, "read_snapshots", return_value=persisted):
            catalog = supervisor._hydrate_capabilities_from_snapshot()

        self.assertEqual(
            next(item for item in catalog or [] if item["id"] == "codex")["models"],
            [{"id": "engine-model"}],
        )
        self.assertEqual(supervisor._provider_target_capabilities, {})

    def test_undetected_projection_still_returns_all_seven_targets(self) -> None:
        supervisor = _bare_supervisor()
        with mock.patch.object(supervisor, "_codex_target_command", return_value=None), \
                mock.patch.object(supervisor, "_claude_target_command", return_value=None), \
                mock.patch(
                    "kaizen_components.orchestration.local_runtime_pointer.read_active_pointer",
                    return_value=None,
                ), mock.patch(
                    "kaizen_components.model_catalog.discover_target_descriptors",
                    return_value={},
                ) as discover:
            targets = supervisor._provider_targets([])
        discover.assert_not_called()
        self.assertEqual(
            [target["id"] for target in targets],
            [
                "codex_extension", "claude_code_extension", "codex_cli",
                "claude_cli", "ollama", "llama_cpp", "transformers",
            ],
        )
        self.assertTrue(all(target["detected"] is False for target in targets))

    def test_vscode_ext_projection_uses_socket_validated_registration_without_rereading_binaries(self) -> None:
        supervisor = _bare_supervisor()
        supervisor._codex_hook_capture_configured = lambda: False
        root = Path(tempfile.mkdtemp(prefix="kaizen-provider-registration-"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        registrations = []
        commands: dict[str, list[str]] = {}
        for provider_id, transport_id, relative, suffix in (
            ("codex", "codex-vscode", "bin/windows-x86_64/codex.exe", ["app-server"]),
            ("claude", "claude-vscode", "resources/native-binary/claude.exe", []),
        ):
            executable = root.joinpath(*relative.split("/"))
            executable.parent.mkdir(parents=True, exist_ok=True)
            executable.write_bytes(transport_id.encode("ascii"))
            registration = mock.Mock(
                provider_id=provider_id,
                transport_id=transport_id,
                extension_root=root,
                executable_relative_path=relative,
            )
            registrations.append(registration)
            command = [str(executable.resolve()), *suffix]
            commands[transport_id] = command
            supervisor._provider_target_capabilities[transport_id] = {
                "id": provider_id,
                "transport_id": transport_id,
                "drivable": True,
                "availability": {"state": "available"},
                "models": [{"id": f"{transport_id}-model", "label": f"{transport_id} model"}],
                "default_model": f"{transport_id}-model",
                "auth_modes": ["subscription"],
                "permission_modes": ["plan"],
                "provenance": {
                    "transport_id": transport_id,
                    "command_sha256": _command_hash(command),
                },
            }
        supervisor._runtime_registrations_lock = threading.RLock()
        supervisor._runtime_registrations = {
            "window": (lambda: None, tuple(registrations)),
        }
        supervisor._runtime_registration_for = Supervisor._runtime_registration_for.__get__(
            supervisor, Supervisor,
        )
        with mock.patch.object(
            supervisor,
            "_revalidate_runtime_registration",
            side_effect=AssertionError("capability projection reread a registered extension binary"),
        ) as revalidate, mock.patch.object(
            supervisor,
            "_hash_file",
            side_effect=AssertionError("capability projection hashed a registered extension binary"),
        ) as hash_file, mock.patch.object(
            supervisor, "_codex_cli_executable", return_value=None,
        ), mock.patch(
            "kaizen_components.orchestration.supervisor.shutil.which", return_value=None,
        ), mock.patch(
            "kaizen_components.orchestration.local_runtime_pointer.read_active_pointer",
            return_value=None,
        ):
            targets = {target["id"]: target for target in supervisor._provider_targets([])}

        revalidate.assert_not_called()
        hash_file.assert_not_called()
        self.assertTrue(targets["codex_extension"]["detected"])
        self.assertTrue(targets["claude_code_extension"]["detected"])
        self.assertEqual(
            [model["id"] for model in targets["codex_extension"]["models"]],
            ["codex-vscode-model"],
        )
        self.assertEqual(
            [model["id"] for model in targets["claude_code_extension"]["models"]],
            ["claude-vscode-model"],
        )

        with mock.patch.object(
            supervisor, "_revalidate_runtime_registration", return_value=registrations[0],
        ) as revalidate:
            self.assertEqual(
                supervisor._codex_target_command("codex-vscode"),
                commands["codex-vscode"],
            )
        revalidate.assert_called_once_with(registrations[0])
