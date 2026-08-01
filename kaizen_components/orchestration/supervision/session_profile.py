"""SupervisorSessionProfilePart implementation fragment."""

from __future__ import annotations

from . import readiness
from ..supervisor_core import (
    Mapping,
    Path,
    _LOCAL_MODEL_CAPABILITIES,
    _LOCAL_PROFILE_PLATFORM_IDS,
    _registered_engines,
    os,
    policy,
    secrets,
)


class SupervisorSessionProfilePart:
    def _gate_driven_engine(
        self,
        engine: str,
        *,
        provider_target: Mapping[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Return None only for a registered engine whose cached canonical capability is drivable.

        Local keeps the stable H2.2 path. Vendor availability is not inferred from registration: the exact
        structured availability code is returned before C1/T5 unless the installed safety probe explicitly
        opens it. This lets a future compatible capability use the vendor path without weakening today's
        fail-closed Codex/Claude descriptors.

        ``engine`` is the canonical wire id -- callers normalize at the request boundary -- so membership
        is checked against the public ids `_registered_engines()` publishes and the denial payload carries
        no internal lane key."""
        registered = _registered_engines()
        if engine not in registered:
            return {"status": "DENIED", "code": "DENIED_UNKNOWN_ENGINE", "engine": engine,
                    "registered": registered,
                    "required_action": "select a registered engine from session/capabilities"}
        if engine == "local_llm":
            return None
        if provider_target is not None and provider_target.get("drivable") is True:
            return None
        if engine == "claude" and not readiness.domain_ready(self, "model_provider_writes"):
            return self._model_io_unavailable()
        capability = self._capability_for_engine(engine)
        if capability is None:
            return {"status": "DENIED", "code": "DENIED_ENGINE_UNAVAILABLE", "engine": engine,
                    "required_action": "refresh session/capabilities and select an available engine"}
        if not capability.get("drivable"):
            availability = capability.get("availability")
            if not isinstance(availability, Mapping):
                availability = {}
            return {
                "status": "DENIED",
                "code": str(availability.get("code") or "DENIED_ENGINE_UNAVAILABLE"),
                "engine": engine,
                "message": str(availability.get("message") or "engine is not safely drivable"),
                "required_action": "resolve the engine availability issue reported by session/capabilities",
            }
        return None

    def _validate_driven_args(self, prompt: Any, model: Any, max_turns: Any,
                              approval_timeout: Any) -> dict[str, Any] | None:
        """Deterministic session/start arg validation. None ⇒ valid. Else a structured DENIED (code +
        required_action). Runs BEFORE any C1/T5 write so bad input leaves ZERO ledger rows. bool is
        rejected for max_turns (a bool is an int subclass but never a turn count); approval_timeout must
        be a finite number > 0 (NaN/inf refused)."""
        import math

        if not isinstance(prompt, str) or not prompt.strip():
            return {"status": "DENIED", "code": "DENIED_PROMPT_INVALID",
                    "required_action": "prompt must be a non-empty string"}
        if model is not None and (
            not isinstance(model, str) or not model.strip() or model != model.strip()
        ):
            return {"status": "DENIED", "code": "DENIED_MODEL_INVALID",
                    "required_action": "model must be one non-empty exact model id without surrounding whitespace"}
        if max_turns is not None and (isinstance(max_turns, bool) or not isinstance(max_turns, int) or max_turns < 1):
            return {"status": "DENIED", "code": "DENIED_MAX_TURNS_INVALID",
                    "required_action": "max_turns must be an integer >= 1 when present"}
        if approval_timeout is not None:
            if isinstance(approval_timeout, bool) or not isinstance(approval_timeout, (int, float)):
                return {"status": "DENIED", "code": "DENIED_APPROVAL_TIMEOUT_INVALID",
                        "required_action": "approval_timeout must be a finite number > 0 when present"}
            if not math.isfinite(approval_timeout) or approval_timeout <= 0:
                return {"status": "DENIED", "code": "DENIED_APPROVAL_TIMEOUT_INVALID",
                        "required_action": "approval_timeout must be a finite number > 0 when present"}
        return None

    def _validate_session_workspace_root(self, raw_workspace_root: Any) -> dict[str, Any] | None:
        """Attest one start request to this daemon's immutable canonical workspace before provider work."""

        roots_differ = os.path.normcase(str(self.workspace_root)) != os.path.normcase(str(self.repo_root))
        if raw_workspace_root is None:
            if roots_differ:
                return {
                    "status": "DENIED",
                    "code": "DENIED_WORKSPACE_ROOT_REQUIRED",
                    "workspace_root": str(self.workspace_root),
                    "required_action": "refresh session/capabilities and resend its attested workspace_root",
                }
            return None
        if not isinstance(raw_workspace_root, str) or not raw_workspace_root \
                or raw_workspace_root != raw_workspace_root.strip() or "\x00" in raw_workspace_root:
            return {
                "status": "DENIED",
                "code": "DENIED_WORKSPACE_ROOT_INVALID",
                "workspace_root": str(self.workspace_root),
                "required_action": "workspace_root must be one canonical absolute existing directory",
            }
        if not Path(raw_workspace_root).is_absolute():
            return {
                "status": "DENIED",
                "code": "DENIED_WORKSPACE_ROOT_INVALID",
                "workspace_root": str(self.workspace_root),
                "required_action": "workspace_root must be one canonical absolute existing directory",
            }
        try:
            requested = Path(os.path.abspath(raw_workspace_root)).resolve(strict=True)
        except (OSError, RuntimeError, ValueError):
            return {
                "status": "DENIED",
                "code": "DENIED_WORKSPACE_ROOT_INVALID",
                "workspace_root": str(self.workspace_root),
                "required_action": "workspace_root must be one canonical absolute existing directory",
            }
        if not requested.is_dir() or os.path.normcase(str(requested)) != os.path.normcase(str(self.workspace_root)):
            return {
                "status": "DENIED",
                "code": "DENIED_WORKSPACE_ROOT_MISMATCH",
                "workspace_root": str(self.workspace_root),
                "requested_workspace_root": str(requested),
                "required_action": "use the workspace_root attested by this daemon or launch a daemon bound to the requested workspace",
            }
        return None

    _PROFILE_FIELDS = ("model", "platform", "reasoning_effort", "permission_mode", "auth_mode")

    def _validate_profile(
        self,
        engine: str,
        legacy_model: Any,
        profile: Any,
        full_opt_in: bool,
        *,
        capability_override: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Deterministic H2.1 profile validation (BEFORE any C1/T5 write). Returns either a structured
        DENIED dict (status='DENIED') or a resolved profile dict
        {model, reasoning_effort, permission_mode, auth_mode, profile_model} on success.

        Rules (plan §"Session protocol"):
        - profile must be a dict when present; unknown fields -> DENIED_PROFILE_FIELD_UNKNOWN.
        - legacy top-level ``model`` conflicting with profile.model -> DENIED_MODEL_CONFLICT.
        - permission_mode in PERMISSION_MODES (default 'plan').
        - auth_mode for local_llm must be 'none' (defaulted); local reasoning_effort must be advertised
          by the selected model's exact thinking capability.
        - permission_mode 'full' without full_opt_in true -> DENIED_FULL_CONFIRMATION_REQUIRED."""
        prof = profile if profile is not None else {}
        if not isinstance(prof, dict):
            return {"status": "DENIED", "code": "DENIED_PROFILE_INVALID",
                    "required_action": "profile must be a JSON object {model?, platform?, reasoning_effort?, permission_mode?, auth_mode?}"}
        unknown = [k for k in prof if k not in self._PROFILE_FIELDS]
        if unknown:
            return {"status": "DENIED", "code": "DENIED_PROFILE_FIELD_UNKNOWN", "unknown": unknown,
                    "allowed": list(self._PROFILE_FIELDS),
                    "required_action": "profile accepts only model|platform|reasoning_effort|permission_mode|auth_mode"}

        profile_model = prof.get("model")
        if profile_model is not None and (
            not isinstance(profile_model, str) or not profile_model.strip() or profile_model != profile_model.strip()
        ):
            return {"status": "DENIED", "code": "DENIED_MODEL_INVALID",
                    "required_action": "profile.model must be one non-empty exact model id without surrounding whitespace"}
        if legacy_model is not None and (
            not isinstance(legacy_model, str) or not legacy_model.strip() or legacy_model != legacy_model.strip()
        ):
            return {"status": "DENIED", "code": "DENIED_MODEL_INVALID",
                    "required_action": "model must be one non-empty exact model id without surrounding whitespace"}
        # Legacy top-level model is temporarily accepted; a conflict with profile.model is DENIED.
        if legacy_model is not None and profile_model is not None and legacy_model != profile_model:
            return {"status": "DENIED", "code": "DENIED_MODEL_CONFLICT",
                    "legacy_model": legacy_model, "profile_model": profile_model,
                    "required_action": "pass model via profile.model OR the legacy top-level model, not both with different values"}
        capability = capability_override or self._capability_for_engine(engine)
        profile_platform = prof.get("platform")
        platform: str | None = None
        platform_capability: Mapping[str, Any] | None = None
        endpoint_config_hash: str | None = None
        if engine != "local_llm" and profile_platform is not None:
            return {"status": "DENIED", "code": "DENIED_PROFILE_UNSUPPORTED", "field": "platform",
                    "required_action": "profile.platform is supported only for local_llm"}
        if engine == "local_llm":
            if profile_platform is not None and (
                not isinstance(profile_platform, str) or not profile_platform
                or profile_platform != profile_platform.strip()
            ):
                return {"status": "DENIED", "code": "DENIED_PLATFORM_UNKNOWN", "field": "platform",
                        "required_action": "select one exact platform id returned by session/capabilities"}
            platform = profile_platform or str((capability or {}).get("default_platform") or "ollama")
            advertised_platforms = (capability or {}).get("platforms")
            if not isinstance(advertised_platforms, list):
                advertised_platforms = [{
                    "id": "ollama",
                    "availability": (capability or {}).get("availability") or {},
                    "models": (capability or {}).get("models") or [],
                }]
            platform_capability = next(
                (entry for entry in advertised_platforms
                 if isinstance(entry, Mapping) and entry.get("id") == platform),
                None,
            )
            if platform_capability is None:
                return {"status": "DENIED", "code": "DENIED_PLATFORM_UNKNOWN", "field": "platform",
                        "platform": platform,
                        "required_action": "refresh capabilities and select one exact advertised local platform"}
            platform_availability = platform_capability.get("availability")
            if not isinstance(platform_availability, Mapping) \
                    or platform_availability.get("state") != "available":
                return {"status": "DENIED", "code": "DENIED_PLATFORM_UNAVAILABLE", "field": "platform",
                        "platform": platform,
                        "required_action": "repair the daemon-owned platform configuration, refresh capabilities, and retry"}
            candidate_hash = platform_capability.get("_endpoint_config_hash") or platform_capability.get("_catalog_root_hash")
            endpoint_config_hash = candidate_hash if isinstance(candidate_hash, str) and candidate_hash else None
        eff_model = profile_model if profile_model is not None else legacy_model
        if eff_model is None and engine == "local_llm" and platform == "ollama":
            configured_model = os.environ.get("KAIZEN_LLM_MODEL")
            eff_model = configured_model.strip() if isinstance(configured_model, str) and configured_model.strip() else None
        if engine == "local_llm" and not eff_model:
            return {"status": "DENIED", "code": "DENIED_MODEL_REQUIRED", "field": "model",
                    "required_action": "select one exact model returned for the selected local platform"}
        if eff_model is None and engine == "claude":
            return {"status": "DENIED", "code": "DENIED_MODEL_REQUIRED", "field": "model",
                    "required_action": "select one model returned by session/capabilities"}
        if eff_model is None and capability is not None:
            eff_model = capability.get("default_model")

        permission_mode = prof.get("permission_mode") or "plan"
        if permission_mode not in policy.PERMISSION_MODES:
            return {"status": "DENIED", "code": "DENIED_PERMISSION_MODE_INVALID",
                    "permission_mode": permission_mode, "allowed": list(policy.PERMISSION_MODES),
                    "required_action": "permission_mode must be plan|ask|agent|full"}
        if capability is not None:
            advertised_permissions = list(capability.get("permission_modes") or [])
            if permission_mode not in advertised_permissions:
                return {"status": "DENIED", "code": "DENIED_PROFILE_UNSUPPORTED",
                        "field": "permission_mode", "permission_mode": permission_mode,
                        "allowed": advertised_permissions,
                        "required_action": "select only a permission mode advertised by session/capabilities"}

        requested_reasoning_effort = prof.get("reasoning_effort")
        # An omitted effort is an intentional provider-default choice. Never materialize a catalog
        # default into the outbound profile; only an explicit advertised value crosses the boundary.
        reasoning_effort = requested_reasoning_effort
        if reasoning_effort is not None and not isinstance(reasoning_effort, str):
            return {"status": "DENIED", "code": "DENIED_PROFILE_UNSUPPORTED", "field": "reasoning_effort",
                    "required_action": "reasoning_effort must be an advertised string value"}
        selected = None
        model_catalog = platform_capability.get("models") if platform_capability is not None \
            else capability.get("models") if capability is not None else []
        if isinstance(model_catalog, list):
            selected = next(
                (entry for entry in model_catalog
                 if isinstance(entry, Mapping) and entry.get("id") == eff_model),
                None,
            )
        if engine == "local_llm" and selected is None:
            return {"status": "DENIED", "code": "DENIED_MODEL_UNAVAILABLE", "field": "model",
                    "model": eff_model,
                    "platform": platform,
                    "required_action": "refresh the selected platform catalog and select one exact returned id"}
        if engine == "local_llm" and isinstance(selected, Mapping):
            model_availability = selected.get("availability")
            if (isinstance(model_availability, Mapping) and model_availability.get("state") != "available") \
                    or selected.get("compatibility", "chat") != "chat":
                denial_code = model_availability.get("code") if isinstance(model_availability, Mapping) else None
                return {
                    "status": "DENIED",
                    "code": denial_code if isinstance(denial_code, str) and denial_code.startswith("DENIED_") else "DENIED_MODEL_UNAVAILABLE",
                    "field": "model", "model": eff_model, "platform": platform,
                    "required_action": "find a valid location, re-download the model, or delete its persisted catalog record",
                }
        # A non-empty Codex catalog is authoritative. Empty legacy catalogs retain the temporary
        # typed-model compatibility path; Claude account discovery is always authoritative.
        if (engine == "claude" or (engine == "codex" and bool(model_catalog))) and selected is None:
            return {"status": "DENIED", "code": "DENIED_MODEL_UNAVAILABLE", "field": "model",
                    "model": eff_model,
                    "required_action": "refresh the provider model catalog and select one exact returned id"}
        if selected is not None:
            advertised_efforts = list(selected.get("reasoning_efforts") or [])
            if reasoning_effort is not None and reasoning_effort not in advertised_efforts:
                return {"status": "DENIED", "code": "DENIED_EFFORT_UNSUPPORTED",
                        "field": "reasoning_effort", "reasoning_effort": reasoning_effort,
                        "allowed": advertised_efforts,
                        "required_action": "select a reasoning effort advertised for the selected model"}

        backend_flags: dict[str, bool] | None = None
        if engine == "local_llm":
            raw_capabilities = selected.get("capabilities") if isinstance(selected, Mapping) else None
            if not isinstance(raw_capabilities, list) or len(raw_capabilities) > len(_LOCAL_MODEL_CAPABILITIES) \
                    or any(item not in _LOCAL_MODEL_CAPABILITIES for item in raw_capabilities) \
                    or len(set(raw_capabilities)) != len(raw_capabilities):
                raw_capabilities = []
            backend_flags = {
                capability_name: capability_name in raw_capabilities
                for capability_name in _LOCAL_MODEL_CAPABILITIES
            }
            if not backend_flags["completion"]:
                return {
                    "status": "DENIED", "code": "DENIED_MODEL_CAPABILITY_UNAVAILABLE",
                    "field": "model", "model": eff_model, "platform": platform,
                    "capability": "completion",
                    "required_action": "refresh exact model capabilities or select a completion-capable model",
                }

        auth_mode = prof.get("auth_mode")
        if engine == "local_llm":
            if auth_mode not in (None, "none"):
                return {"status": "DENIED", "code": "DENIED_AUTH_MODE_INVALID", "auth_mode": auth_mode,
                        "required_action": "local_llm auth_mode must be none"}
            auth_mode = "none"
        elif engine == "claude":
            auth_mode = auth_mode or "subscription"
            if auth_mode != "subscription":
                return {"status": "DENIED", "code": "DENIED_AUTH_MODE_MISMATCH", "field": "auth_mode",
                        "required_action": "Claude uses only the existing vendor-managed subscription identity"}
            advertised_auth = list((capability or {}).get("auth_modes") or [])
            if "subscription" not in advertised_auth:
                return {"status": "DENIED", "code": "DENIED_AUTH_UNAVAILABLE", "field": "auth_mode",
                        "required_action": "complete the external vendor-owned subscription authentication flow"}
        else:
            auth_mode = auth_mode or "subscription"
            advertised_auth = list((capability or {}).get("auth_modes") or [])
            if auth_mode not in ("subscription", "api-key") or auth_mode not in advertised_auth:
                return {"status": "DENIED", "code": "DENIED_PROFILE_UNSUPPORTED", "field": "auth_mode",
                        "auth_mode": auth_mode, "allowed": advertised_auth,
                        "required_action": "vendor auth_mode must be subscription|api-key and advertised by session/capabilities"}

        if permission_mode == "full" and full_opt_in is not True:
            return {"status": "DENIED", "code": "DENIED_FULL_CONFIRMATION_REQUIRED",
                    "required_action": "Full mode needs a fresh, never-persisted confirmation: resend with full_opt_in true"}

        return {"model": eff_model, "platform": platform, "endpoint_config_hash": endpoint_config_hash,
                "reasoning_effort": reasoning_effort,
                **({"backend_flags": backend_flags} if backend_flags is not None else {}),
                "permission_mode": permission_mode, "auth_mode": auth_mode, "profile_model": profile_model,
                "profile_platform": profile_platform,
                "profile_reasoning_effort": requested_reasoning_effort}

    def _prepare_local_provider(
        self,
        profile: Mapping[str, Any],
        *,
        refresh_catalog: bool,
        require_persisted_hash: bool = False,
        managed_only: bool = False,
    ) -> dict[str, Any]:
        """Re-resolve one immutable local binding and optionally construct its chat provider without a turn."""

        platform_id = profile.get("platform")
        model = profile.get("model")
        expected_hash = profile.get("endpoint_config_hash")
        if not isinstance(platform_id, str) or platform_id not in _LOCAL_PROFILE_PLATFORM_IDS:
            return {"status": "DENIED", "code": "DENIED_PLATFORM_UNKNOWN", "field": "platform",
                    "required_action": "start a new conversation with one advertised local platform"}
        if not isinstance(model, str) or not model:
            return {"status": "DENIED", "code": "DENIED_MODEL_UNAVAILABLE", "field": "model",
                    "required_action": "start a new conversation with one exact advertised model"}
        if require_persisted_hash and (not isinstance(expected_hash, str) or not expected_hash):
            return {"status": "DENIED", "code": "DENIED_ENDPOINT_CHANGED", "field": "platform",
                    "required_action": "start a new conversation to establish an immutable endpoint binding"}
        if platform_id == "transformers":
            try:
                from ...model_catalog import discover_target_descriptors, model_is_available, primary_model_location

                descriptor = discover_target_descriptors()["transformers"]
                provenance = descriptor.get("provenance") if isinstance(descriptor.get("provenance"), Mapping) else {}
                catalog_hash = provenance.get("catalog_root_hash")
                selected = next((
                    entry for entry in descriptor.get("models", [])
                    if isinstance(entry, Mapping) and entry.get("id") == model
                ), None)
                model_path = primary_model_location(selected) if isinstance(selected, Mapping) else None
            except Exception:  # noqa: BLE001 -- filesystem details never cross the session boundary
                descriptor, catalog_hash, selected, model_path = {}, None, None, None
            if not isinstance(catalog_hash, str) or not isinstance(selected, Mapping) \
                    or not model_is_available(selected) or not isinstance(model_path, str):
                return {
                    "status": "DENIED", "code": "DENIED_MODEL_UNAVAILABLE", "field": "model",
                    "model": model, "platform": platform_id,
                    "required_action": "find a valid location, re-download the model, or delete its persisted catalog record",
                }
            if isinstance(expected_hash, str) and expected_hash \
                    and not secrets.compare_digest(expected_hash, catalog_hash):
                return {"status": "DENIED", "code": "DENIED_ENDPOINT_CHANGED", "field": "platform",
                        "required_action": "start a new conversation after reconciling the local model catalog"}
            provider = None
            if self._adapter_factory is None:
                try:
                    from ..adapters.local_llm import default_chat_provider

                    provider = default_chat_provider(model, platform="transformers", model_path=model_path)
                except Exception:  # noqa: BLE001 -- construction failures expose no local path details
                    return {"status": "DENIED", "code": "DENIED_PLATFORM_UNAVAILABLE", "field": "platform",
                            "platform": platform_id,
                            "required_action": "repair the installed Transformers runtime and retry"}
            return {
                "status": "OK", "platform": platform_id, "model": model,
                "endpoint_config_hash": catalog_hash, "provider": provider,
            }
        try:
            binding = self._local_platform_binding(platform_id, managed_only=managed_only)
        except Exception:  # noqa: BLE001 -- endpoint details never cross the session boundary
            binding = None
        if binding is None:
            return {"status": "DENIED", "code": "DENIED_ENDPOINT_CHANGED", "field": "platform",
                    "required_action": "restore the accepted daemon-owned endpoint or start a new conversation"}
        if isinstance(expected_hash, str) and expected_hash \
                and not secrets.compare_digest(expected_hash, binding.endpoint_config_hash):
            return {"status": "DENIED", "code": "DENIED_ENDPOINT_CHANGED", "field": "platform",
                    "required_action": "restore the accepted daemon-owned endpoint or start a new conversation"}
        if refresh_catalog:
            descriptor = self._local_platform_descriptor(
                platform_id,
                discover=True,
                managed_only=managed_only,
            )
            availability = descriptor.get("availability") if isinstance(descriptor, Mapping) else None
            catalog = descriptor.get("models") if isinstance(descriptor, Mapping) else None
            current_hash = descriptor.get("_endpoint_config_hash") if isinstance(descriptor, Mapping) else None
            if not isinstance(current_hash, str) or not secrets.compare_digest(
                current_hash, binding.endpoint_config_hash,
            ):
                return {"status": "DENIED", "code": "DENIED_ENDPOINT_CHANGED", "field": "platform",
                        "required_action": "restore the accepted daemon-owned endpoint or start a new conversation"}
            if not isinstance(availability, Mapping) or availability.get("state") != "available" \
                    or not isinstance(catalog, list) or not any(
                        isinstance(entry, Mapping) and entry.get("id") == model for entry in catalog
                    ):
                return {"status": "DENIED", "code": "DENIED_MODEL_UNAVAILABLE", "field": "model",
                        "model": model, "platform": platform_id,
                        "required_action": "restore the exact model on the accepted endpoint or start a new conversation"}
        elif require_persisted_hash:
            if managed_only:
                descriptor = self._local_platform_descriptor(
                    platform_id, discover=True, managed_only=True,
                )
            else:
                capability = self._capability_for_engine("local_llm") or {}
                platforms = capability.get("platforms")
                descriptor = next(
                    (entry for entry in platforms
                     if isinstance(entry, Mapping) and entry.get("id") == platform_id),
                    None,
                ) if isinstance(platforms, list) else None
            catalog = descriptor.get("models") if isinstance(descriptor, Mapping) else None
            availability = descriptor.get("availability") if isinstance(descriptor, Mapping) else None
            if not isinstance(availability, Mapping) or availability.get("state") != "available" \
                    or not isinstance(catalog, list) or not any(
                        isinstance(entry, Mapping) and entry.get("id") == model for entry in catalog
                    ):
                return {"status": "DENIED", "code": "DENIED_MODEL_UNAVAILABLE", "field": "model",
                        "model": model, "platform": platform_id,
                        "required_action": "restore the exact model on the accepted endpoint or start a new conversation"}
        provider = None
        if self._adapter_factory is None:
            try:
                from ..adapters.local_llm import default_chat_provider

                provider = default_chat_provider(
                    model,
                    platform=platform_id,
                    base_url=binding.base_url,
                    api_key=binding.api_key,
                )
            except Exception:  # noqa: BLE001 -- construction failures expose no endpoint or credential material
                return {"status": "DENIED", "code": "DENIED_PLATFORM_UNAVAILABLE", "field": "platform",
                        "platform": platform_id,
                        "required_action": "repair the daemon-owned platform configuration and retry"}
        return {
            "status": "OK",
            "platform": platform_id,
            "model": model,
            "endpoint_config_hash": binding.endpoint_config_hash,
            "provider": provider,
        }

    @staticmethod
    def _public_effective_profile(profile: Mapping[str, Any]) -> dict[str, Any]:
        """Return the client-visible profile without the durable endpoint-binding fingerprint."""

        return {key: value for key, value in profile.items() if key != "endpoint_config_hash"}

