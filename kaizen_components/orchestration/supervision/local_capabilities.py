"""SupervisorLocalCapabilitiesPart implementation fragment."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

from kaizen_components.language_text import word
from ..supervisor_core import (
    MODEL_CATALOG_TTL_SECONDS,
    Mapping,
    _CAPABILITY_DISCOVERY_PENDING,
    _LOCAL_CATALOG_TIMEOUT,
    _LOCAL_LLM_CODE_FEATURE_EVIDENCE,
    _LOCAL_PLATFORM_IDS,
    normalize_engine,
    os,
    secrets,
    threading,
    time,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.supervisor_shared import SupervisorShared
else:
    SupervisorShared = object


class SupervisorLocalCapabilitiesPart(SupervisorShared):
    def _local_platform_descriptor(
        self,
        platform_id: str,
        *,
        discover: bool,
        managed_only: bool = False,
    ) -> dict[str, Any] | None:
        label, protocol = self._local_platform_identity(platform_id)
        if not discover:
            configured = platform_id == "ollama" or bool(
                isinstance(os.environ.get("KAIZEN_OPENAI_COMPAT_BASE_URL"), str)
                and os.environ.get("KAIZEN_OPENAI_COMPAT_BASE_URL", "").strip()
            )
            if not configured:
                return None
            models = self._managed_ollama_model_descriptors() if platform_id == "ollama" else []
            return {
                "id": platform_id,
                "label": label,
                "protocol": protocol,
                "availability": {
                    "state": "discovering",
                    "code": _CAPABILITY_DISCOVERY_PENDING,
                    "message": word('runtime.orchestration.supervision.answer.model_discovery_pending_refresh'),
                },
                "models": models,
                "default_model": None,
            }
        try:
            binding = self._local_platform_binding(platform_id, managed_only=managed_only)
        except Exception:  # noqa: BLE001 (capability payloads expose no endpoint or exception text)
            binding = None
            configured = platform_id == "ollama" or bool(
                isinstance(os.environ.get("KAIZEN_OPENAI_COMPAT_BASE_URL"), str)
                and os.environ.get("KAIZEN_OPENAI_COMPAT_BASE_URL", "").strip()
            )
            if not configured:
                return None
            return {
                "id": platform_id,
                "label": label,
                "protocol": protocol,
                "availability": {
                    "state": "unavailable",
                    "code": "DENIED_PLATFORM_UNAVAILABLE",
                    "message": word('runtime.orchestration.supervision.answer.platform_configuration_invalid_repair'),
                },
                "models": [],
                "default_model": None,
            }
        if binding is None:
            return None
        try:
            managed_binding = (
                binding if binding.managed
                else self._local_platform_binding(platform_id, managed_only=True)
            )
        except Exception:
            managed_binding = None
        managed = managed_binding is not None and secrets.compare_digest(
            managed_binding.endpoint_config_hash, binding.endpoint_config_hash,
        )
        try:
            if platform_id == "ollama" and not managed_only:
                models, _warnings, state = self._probe_ollama_models()
                if state != "available":
                    raise ValueError("Ollama catalog unavailable")
            else:
                models = self._probe_local_platform_models(binding)
        except Exception:  # noqa: BLE001 (capability payloads expose no endpoint, credentials, or response bytes)
            offline_models = self._managed_ollama_model_descriptors() if platform_id == "ollama" else []
            return {
                "id": platform_id,
                "label": label,
                "protocol": protocol,
                "_managed": managed,
                "availability": {
                    "state": "unavailable",
                    "code": "DENIED_PLATFORM_UNAVAILABLE",
                    "message": word('runtime.orchestration.supervision.answer.model_catalog_unavailable_check'),
                },
                "models": offline_models,
                "default_model": None,
                "_endpoint_config_hash": binding.endpoint_config_hash,
            }
        return {
            "id": platform_id,
            "label": label,
            "protocol": protocol,
            "_managed": managed,
            "availability": {"state": "available", "code": None, "message": ""},
            "models": models,
            "default_model": None,
            "_endpoint_config_hash": binding.endpoint_config_hash,
        }

    def _compose_local_capability(self, *, discover: bool) -> dict[str, Any]:
        if discover:
            # Probe the two local platforms CONCURRENTLY so a dead endpoint's bounded timeout
            # overlaps the live platform's catalog fetch instead of serializing in front of or behind it.
            # Each probe is internally bounded (_LOCAL_CATALOG_TIMEOUT); the outer join is a backstop only.
            outcomes: dict[str, dict[str, Any] | None] = {}
            errors: dict[str, BaseException] = {}

            def probe(platform_id: str) -> None:
                try:
                    outcomes[platform_id] = self._local_platform_descriptor(platform_id, discover=True)
                except BaseException as error:  # noqa: BLE001 (re-raised on the composing thread below)
                    errors[platform_id] = error

            probes = [
                threading.Thread(
                    target=probe, args=(platform_id,),
                    name=f"local-platform-probe-{platform_id}", daemon=True,
                )
                for platform_id in _LOCAL_PLATFORM_IDS
            ]
            for thread in probes:
                thread.start()
            deadline = time.monotonic() + _LOCAL_CATALOG_TIMEOUT + 2.0
            for thread in probes:
                thread.join(max(0.0, deadline - time.monotonic()))
            for platform_id in _LOCAL_PLATFORM_IDS:
                if platform_id in errors:
                    raise errors[platform_id]
            platforms = [
                descriptor
                for platform_id in _LOCAL_PLATFORM_IDS
                if (descriptor := outcomes.get(platform_id)) is not None
            ]
        else:
            platforms = [
                descriptor
                for platform_id in _LOCAL_PLATFORM_IDS
                if (descriptor := self._local_platform_descriptor(platform_id, discover=discover)) is not None
            ]
        ollama = next((item for item in platforms if item["id"] == "ollama"), None)
        primary = ollama or (platforms[0] if platforms else None)
        primary_availability = dict(primary["availability"]) if primary is not None else {
            "state": "unavailable",
            "code": "DENIED_LOCAL_RUNTIME_NOT_MANAGED",
            "message": word('runtime.orchestration.supervision.answer.devroot_managed_local_runtime'),
        }
        warnings = [] if primary_availability["state"] == "available" else [
            "A DEVROOT-managed local model runtime is not currently ready."
        ]
        return {
            "id": "local_llm",
            "label": word('runtime.orchestration.supervision.answer.local_model'),
            "drivable": bool(platforms),
            "availability": primary_availability,
            "platforms": platforms,
            "default_platform": primary["id"] if primary is not None else None,
            "models": list(primary["models"]) if primary is not None else [],
            "default_model": primary.get("default_model") if primary is not None else None,
            "default_reasoning_effort": None,
            "auth_modes": ["none"],
            "permission_modes": list(self._ALL_PERMISSION_MODES),
            "warnings": warnings,
            "_code_proven_features": dict(_LOCAL_LLM_CODE_FEATURE_EVIDENCE),
        }

    def _local_llm_startup_capability(self) -> dict[str, Any]:
        """Publish configured platform identities without any HTTP or provider probe."""

        return self._compose_local_capability(discover=False)

    def _local_llm_capability(self) -> dict[str, Any]:
        """Discover exact model catalogs for configured local platforms."""

        return self._compose_local_capability(discover=True)

    def _codex_capability(self) -> dict[str, Any]:
        """Run Codex's non-turn installed-schema probe with workspace runtime scratch."""

        from ..adapters import codex

        root = (self.runtime_dir / "capability-cache" / "codex").resolve()
        descriptor = dict(codex.installed_capability(runtime_dir=root / "schema"))
        descriptor["model_catalog_transport_id"] = "codex-cli"
        return descriptor

    def _claude_capability(self) -> dict[str, Any]:
        """Probe the installed Claude Code command line without starting a session."""

        from ..adapters import claude_cli

        command = self._claude_target_command("claude-cli")
        if command is None:
            descriptor = self._vendor_pending_capability("claude")
            descriptor["availability"] = {
                "state": "unavailable",
                "code": "DENIED_ENGINE_UNAVAILABLE",
                "message": word('runtime.orchestration.supervision.answer.claude_code_detected_path'),
            }
            return descriptor
        descriptor = dict(claude_cli.probe_exact_capability(
            command, workspace_root=self.workspace_root, transport_id="claude-cli",
        ))
        descriptor["model_catalog_transport_id"] = "claude-cli"
        return descriptor

    def _capability_for_engine(self, engine: str) -> dict[str, Any] | None:
        """Return cached engine truth; only direct pre-boot embeddings retain implicit TTL rebuilding."""

        wire_id = normalize_engine(engine)
        observed_at = time.monotonic()
        with self._capabilities_lock:
            missing = self._capabilities is None
            expired = self._capabilities_built_at > 0.0 and (
                observed_at - self._capabilities_built_at >= MODEL_CATALOG_TTL_SECONDS
            )
        if missing or expired and not self._booted:
            rebuilt = self._build_capabilities()
            with self._capabilities_lock:
                self._capabilities = rebuilt
                self._capabilities_built_at = time.monotonic()
        with self._capabilities_lock:
            for descriptor in self._capabilities or []:
                if descriptor.get("id") == wire_id:
                    return dict(descriptor)
        return None

    def _engine_feature(self, engine: str, name: str) -> bool:
        """True iff the engine's cached descriptor has feature `name` enabled."""
        descriptor = self._capability_for_engine(engine)
        features = descriptor.get("features") if isinstance(descriptor, Mapping) else None
        return isinstance(features, Mapping) and features.get(name) is True

