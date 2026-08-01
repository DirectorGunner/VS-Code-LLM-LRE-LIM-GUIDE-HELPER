"""Static test mixins for provider_targets."""

from __future__ import annotations

from tests._provider_targets_support import (
    Path,
    RuntimePointer,
    _bare_supervisor,
    mock,
)
class ProviderTargetCatalogTestPart3:

    def test_devroot_target_catalog_and_provider_ignore_conflicting_env_endpoint(self) -> None:
        supervisor = _bare_supervisor()
        supervisor._adapter_factory = None
        pointer_url = "http://127.0.0.1:23456/v1"
        env_url = "http://127.0.0.1:34567/v1"
        observed_probe_urls: list[str] = []
        constructed: dict[str, str] = {}

        def pointer(platform_id, **_kwargs):
            if platform_id != "ollama":
                return None
            return RuntimePointer(
                platform_id="ollama",
                selection_id="managed-ollama",
                base_url=pointer_url,
                pointer_path="D:/dev/Ollama/active.json",
            )

        def probe(binding):
            observed_probe_urls.append(binding.base_url)
            return [{"id": "pointer-model", "label": "pointer-model", "reasoning_efforts": [], "default_effort": None}]

        def provider(_model, *, platform, base_url, api_key):
            del platform, api_key
            constructed["base_url"] = base_url
            return lambda **_kwargs: {}

        engines = [{
            "id": "local_llm",
            "platforms": [{
                "id": "ollama",
                "managed": False,
                "availability": {"state": "available"},
                "models": [{"id": "env-model"}],
            }],
        }]
        local_catalog = {
            "ollama": {
                "id": "ollama", "label": "Ollama", "protocol": "ollama", "transport_id": "ollama",
                "availability": {"state": "unavailable", "code": "DENIED_LOCAL_RUNTIME_NOT_RUNNING"},
                "models": [{
                    "id": "pointer-model", "label": "pointer-model", "reasoning_efforts": [],
                    "storage_kind": "ollama_manifest", "runtime_ids": ["ollama"],
                    "locations": [str(Path.cwd() / "AI" / "work" / "pointer-model")],
                    "checked_at": "2026-07-24T00:00:00+00:00", "compatibility": "chat",
                    "availability": {"state": "available", "code": "MODEL_ASSET_AVAILABLE"},
                }],
                "default_model": None, "auth_modes": ["none"], "permission_modes": ["plan"],
                "drivable": False, "managed": True,
                "provenance": {"transport_id": "ollama", "managed": True, "catalog_root_hash": "c" * 64},
            },
        }
        with mock.patch.object(supervisor, "_codex_target_command", return_value=None), \
                mock.patch.object(supervisor, "_claude_target_command", return_value=None), \
                mock.patch(
                    "kaizen_components.orchestration.local_runtime_pointer.read_active_pointer",
                    side_effect=pointer,
                ), mock.patch.object(
                    supervisor, "_probe_local_platform_models", side_effect=probe,
                ), mock.patch.dict(
                    "os.environ", {"KAIZEN_LLM_BASE_URL": env_url},
                ), mock.patch(
                    "kaizen_components.orchestration.adapters.local_llm.default_chat_provider",
                    side_effect=provider,
                ), mock.patch(
                    "kaizen_components.model_catalog.discover_target_descriptors",
                    return_value=local_catalog,
                ):
            supervisor._refresh_provider_target_capabilities()
            target = {
                item["id"]: item for item in supervisor._provider_targets(engines)
            }["ollama"]
            prepared = supervisor._prepare_local_provider(
                {
                    "platform": "ollama",
                    "model": "pointer-model",
                    "endpoint_config_hash": target["_endpoint_config_hash"],
                },
                refresh_catalog=False,
                managed_only=True,
            )

        self.assertEqual([model["id"] for model in target["models"]], ["pointer-model"])
        self.assertNotIn("env-model", [model["id"] for model in target["models"]])
        self.assertEqual(observed_probe_urls, [pointer_url])
        self.assertEqual(prepared["status"], "OK")
        self.assertEqual(constructed["base_url"], pointer_url)
