"""SupervisorSessionProfilePart implementation fragment."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

from kaizen_components.message_display import capture as owned_capture
from kaizen_components.payload_display import capture_field, owned_payload

from kaizen_components.language_text import word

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
from ...paths import shown_path

if TYPE_CHECKING:
    from kaizen_components.orchestration.supervisor_shared import SupervisorShared
else:
    SupervisorShared = object


class SupervisorSessionProfilePart(SupervisorShared):
    def _gate_driven_engine(
        self,
        engine: str,
        *,
        provider_target: Mapping[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Return None only for a registered engine whose cached canonical capability is drivable.

        Local keeps the stable driven-conversation path. Vendor availability is not inferred from registration: the exact
        structured availability code is returned before session/run unless the installed safety probe explicitly
        opens it. This lets a future compatible capability use the vendor path without weakening today's
        fail-closed Codex/Claude descriptors.

        ``engine`` is the canonical wire id (callers normalize at the request boundary) so membership
        is checked against the public ids `_registered_engines()` publishes and the denial payload carries
        no internal lane key."""
        registered = _registered_engines()
        if engine not in registered:
            return {"status": "DENIED", "code": "DENIED_UNKNOWN_ENGINE", "engine": engine,
                    "registered": registered,
                    "required_action": word('daemon.profile.engine_registered')}
        if engine == "local_llm":
            return None
        if provider_target is not None and provider_target.get("drivable") is True:
            return None
        if engine == "claude":
            return {"status": "DENIED", "code": "DENIED_PROVIDER_TARGET_REQUIRED", "engine": engine,
                    "required_action": word('daemon.profile.claude_target')}
        capability = self._capability_for_engine(engine)
        if capability is None:
            return {"status": "DENIED", "code": "DENIED_ENGINE_UNAVAILABLE", "engine": engine,
                    "required_action": word('daemon.profile.engine_refresh')}
        if not capability.get("drivable"):
            availability = capability.get("availability")
            if not isinstance(availability, Mapping):
                availability = {}
            availability_denial = {
                "status": "DENIED",
                "code": str(availability.get("code") or "DENIED_ENGINE_UNAVAILABLE"),
                "engine": engine,
                "message": (availability_display := capture_field(availability, "message") if availability.get("message")
                            else owned_capture(word('daemon.profile.engine_unsafe'), conversion="s")).canonical,
                "required_action": word('daemon.profile.engine_availability'),
            }
            return owned_payload(availability_denial, message=availability_display)
        return None

    def _validate_driven_args(self, prompt: Any, model: Any, max_turns: Any,
                              approval_timeout: Any) -> dict[str, Any] | None:
        """Deterministic session/start arg validation. None ⇒ valid. Else a structured DENIED (code +
        required_action). Runs BEFORE any session/run write so bad input leaves ZERO ledger rows. bool is
        rejected for max_turns (a bool is an int subclass but never a turn count); approval_timeout must
        be a finite number > 0 (NaN/inf refused)."""
        import math

        if not isinstance(prompt, str) or not prompt.strip():
            return {"status": "DENIED", "code": "DENIED_PROMPT_INVALID",
                    "required_action": word('daemon.profile.prompt_invalid')}
        if model is not None and (
            not isinstance(model, str) or not model.strip() or model != model.strip()
        ):
            return {"status": "DENIED", "code": "DENIED_MODEL_INVALID",
                    "required_action": word('daemon.profile.model_invalid')}
        if max_turns is not None and (isinstance(max_turns, bool) or not isinstance(max_turns, int) or max_turns < 1):
            return {"status": "DENIED", "code": "DENIED_MAX_TURNS_INVALID",
                    "required_action": word('daemon.profile.turns_invalid')}
        if approval_timeout is not None:
            if isinstance(approval_timeout, bool) or not isinstance(approval_timeout, (int, float)):
                return {"status": "DENIED", "code": "DENIED_APPROVAL_TIMEOUT_INVALID",
                        "required_action": word('daemon.profile.timeout_invalid')}
            if not math.isfinite(approval_timeout) or approval_timeout <= 0:
                return {"status": "DENIED", "code": "DENIED_APPROVAL_TIMEOUT_INVALID",
                        "required_action": word('daemon.profile.timeout_invalid')}
        return None

    def _validate_session_workspace_root(self, raw_workspace_root: Any) -> dict[str, Any] | None:
        """Attest one start request to this daemon's immutable canonical workspace before provider work."""

        roots_differ = os.path.normcase(str(self.workspace_root)) != os.path.normcase(str(self.repo_root))
        if raw_workspace_root is None:
            if roots_differ:
                return {
                    "status": "DENIED",
                    "code": "DENIED_WORKSPACE_ROOT_REQUIRED",
                    "workspace_root": shown_path(self.workspace_root),
                    "required_action": word('daemon.profile.workspace_required'),
                }
            return None
        if not isinstance(raw_workspace_root, str) or not raw_workspace_root \
                or raw_workspace_root != raw_workspace_root.strip() or "\x00" in raw_workspace_root:
            return {
                "status": "DENIED",
                "code": "DENIED_WORKSPACE_ROOT_INVALID",
                "workspace_root": shown_path(self.workspace_root),
                "required_action": word('daemon.profile.workspace_invalid'),
            }
        if not Path(raw_workspace_root).is_absolute():
            return {
                "status": "DENIED",
                "code": "DENIED_WORKSPACE_ROOT_INVALID",
                "workspace_root": shown_path(self.workspace_root),
                "required_action": word('daemon.profile.workspace_invalid'),
            }
        try:
            requested = Path(os.path.abspath(raw_workspace_root)).resolve(strict=True)
        except (OSError, RuntimeError, ValueError):
            return {
                "status": "DENIED",
                "code": "DENIED_WORKSPACE_ROOT_INVALID",
                "workspace_root": shown_path(self.workspace_root),
                "required_action": word('daemon.profile.workspace_invalid'),
            }
        if not requested.is_dir() or os.path.normcase(str(requested)) != os.path.normcase(str(self.workspace_root)):
            return {
                "status": "DENIED",
                "code": "DENIED_WORKSPACE_ROOT_MISMATCH",
                "workspace_root": shown_path(self.workspace_root),
                "requested_workspace_root": shown_path(requested),
                "required_action": word('daemon.profile.workspace_mismatch'),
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
        """Deterministic profile validation (BEFORE any session/run write). Returns either a structured
        DENIED dict (status='DENIED') or a resolved profile dict
        {model, reasoning_effort, permission_mode, auth_mode, profile_model} on success.

        Rules:
        - profile must be a dict when present; unknown fields -> DENIED_PROFILE_FIELD_UNKNOWN.
        - legacy top-level ``model`` conflicting with profile.model -> DENIED_MODEL_CONFLICT.
        - permission_mode in PERMISSION_MODES (default 'plan').
        - auth_mode for local_llm must be 'none' (defaulted); local reasoning_effort must be advertised
          by the selected model's exact thinking capability.
        - permission_mode 'full' without full_opt_in true -> DENIED_FULL_CONFIRMATION_REQUIRED."""
        prof = profile if profile is not None else {}
        if not isinstance(prof, dict):
            return {"status": "DENIED", "code": "DENIED_PROFILE_INVALID",
                    "required_action": word('daemon.profile.profile_object')}
        unknown = [k for k in prof if k not in self._PROFILE_FIELDS]
        if unknown:
            return {"status": "DENIED", "code": "DENIED_PROFILE_FIELD_UNKNOWN", "unknown": unknown,
                    "allowed": list(self._PROFILE_FIELDS),
                    "required_action": word('daemon.profile.profile_fields')}

        profile_model = prof.get("model")
        if profile_model is not None and (
            not isinstance(profile_model, str) or not profile_model.strip() or profile_model != profile_model.strip()
        ):
            return {"status": "DENIED", "code": "DENIED_MODEL_INVALID",
                    "required_action": word('daemon.profile.profile_model_invalid')}
        if legacy_model is not None and (
            not isinstance(legacy_model, str) or not legacy_model.strip() or legacy_model != legacy_model.strip()
        ):
            return {"status": "DENIED", "code": "DENIED_MODEL_INVALID",
                    "required_action": word('daemon.profile.model_invalid')}
        # A top-level model is accepted; a conflict with profile.model is DENIED.
        if legacy_model is not None and profile_model is not None and legacy_model != profile_model:
            return {"status": "DENIED", "code": "DENIED_MODEL_CONFLICT",
                    "legacy_model": legacy_model, "profile_model": profile_model,
                    "required_action": word('daemon.profile.model_conflict')}
        capability = capability_override or self._capability_for_engine(engine)
        profile_platform = prof.get("platform")
        platform: str | None = None
        platform_capability: Mapping[str, Any] | None = None
        endpoint_config_hash: str | None = None
        if engine != "local_llm" and profile_platform is not None:
            return {"status": "DENIED", "code": "DENIED_PROFILE_UNSUPPORTED", "field": "platform",
                    "required_action": word('daemon.profile.platform_unsupported')}
        if engine == "local_llm":
            if profile_platform is not None and (
                not isinstance(profile_platform, str) or not profile_platform
                or profile_platform != profile_platform.strip()
            ):
                return {"status": "DENIED", "code": "DENIED_PLATFORM_UNKNOWN", "field": "platform",
                        "required_action": word('daemon.profile.platform_exact')}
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
                        "required_action": word('daemon.profile.platform_refresh')}
            platform_availability = platform_capability.get("availability")
            if not isinstance(platform_availability, Mapping) \
                    or platform_availability.get("state") != "available":
                return {"status": "DENIED", "code": "DENIED_PLATFORM_UNAVAILABLE", "field": "platform",
                        "platform": platform,
                        "required_action": word('daemon.profile.platform_repair_refresh')}
            candidate_hash = platform_capability.get("_endpoint_config_hash") or platform_capability.get("_catalog_root_hash")
            endpoint_config_hash = candidate_hash if isinstance(candidate_hash, str) and candidate_hash else None
        eff_model = profile_model if profile_model is not None else legacy_model
        if eff_model is None and engine == "local_llm" and platform == "ollama":
            configured_model = os.environ.get("KAIZEN_LLM_MODEL")
            eff_model = configured_model.strip() if isinstance(configured_model, str) and configured_model.strip() else None
        if engine == "local_llm" and not eff_model:
            return {"status": "DENIED", "code": "DENIED_MODEL_REQUIRED", "field": "model",
                    "required_action": word('daemon.profile.local_model_required')}
        if eff_model is None and engine == "claude":
            return {"status": "DENIED", "code": "DENIED_MODEL_REQUIRED", "field": "model",
                    "required_action": word('daemon.profile.vendor_model_required')}
        if eff_model is None and capability is not None:
            eff_model = capability.get("default_model")

        permission_mode = prof.get("permission_mode") or "plan"
        if permission_mode not in policy.PERMISSION_MODES:
            return {"status": "DENIED", "code": "DENIED_PERMISSION_MODE_INVALID",
                    "permission_mode": permission_mode, "allowed": list(policy.PERMISSION_MODES),
                    "required_action": word('daemon.profile.permission_invalid', plan=word('daemon.choice.permission_mode.plan'), ask=word('daemon.choice.permission_mode.ask'), agent=word('daemon.choice.permission_mode.agent'), full=word('daemon.choice.permission_mode.full'))}
        if capability is not None:
            advertised_permissions = list(capability.get("permission_modes") or [])
            if permission_mode not in advertised_permissions:
                return {"status": "DENIED", "code": "DENIED_PROFILE_UNSUPPORTED",
                        "field": "permission_mode", "permission_mode": permission_mode,
                        "allowed": advertised_permissions,
                        "required_action": word('daemon.profile.permission_advertised')}

        requested_reasoning_effort = prof.get("reasoning_effort")
        # An omitted effort is an intentional provider-default choice. Never materialize a catalog
        # default into the outbound profile; only an explicit advertised value crosses the boundary.
        reasoning_effort = requested_reasoning_effort
        if reasoning_effort is not None and not isinstance(reasoning_effort, str):
            return {"status": "DENIED", "code": "DENIED_PROFILE_UNSUPPORTED", "field": "reasoning_effort",
                    "required_action": word('daemon.profile.effort_string')}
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
                    "required_action": word('daemon.profile.local_model_refresh')}
        if engine == "local_llm" and isinstance(selected, Mapping):
            model_availability = selected.get("availability")
            if (isinstance(model_availability, Mapping) and model_availability.get("state") != "available") \
                    or selected.get("compatibility", "chat") != "chat":
                denial_code = model_availability.get("code") if isinstance(model_availability, Mapping) else None
                return {
                    "status": "DENIED",
                    "code": denial_code if isinstance(denial_code, str) and denial_code.startswith("DENIED_") else "DENIED_MODEL_UNAVAILABLE",
                    "field": "model", "model": eff_model, "platform": platform,
                    "required_action": word('daemon.profile.model_location'),
                }
        # A non-empty Codex catalog is authoritative. An empty one keeps the typed-model
        # path; Claude account discovery is always authoritative.
        if (engine == "claude" or (engine == "codex" and bool(model_catalog))) and selected is None:
            return {"status": "DENIED", "code": "DENIED_MODEL_UNAVAILABLE", "field": "model",
                    "model": eff_model,
                    "required_action": word('daemon.profile.vendor_model_refresh')}
        if selected is not None:
            advertised_efforts = list(selected.get("reasoning_efforts") or [])
            if reasoning_effort is not None and reasoning_effort not in advertised_efforts:
                return {"status": "DENIED", "code": "DENIED_EFFORT_UNSUPPORTED",
                        "field": "reasoning_effort", "reasoning_effort": reasoning_effort,
                        "allowed": advertised_efforts,
                        "required_action": word('daemon.profile.effort_advertised')}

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
                    "required_action": word('daemon.profile.completion_required'),
                }

        auth_mode = prof.get("auth_mode")
        if engine == "local_llm":
            if auth_mode not in (None, "none"):
                return {"status": "DENIED", "code": "DENIED_AUTH_MODE_INVALID", "auth_mode": auth_mode,
                        "required_action": word('daemon.profile.local_auth_invalid', none=word('daemon.choice.auth_mode.none'))}
            auth_mode = "none"
        elif engine == "claude":
            auth_mode = auth_mode or "subscription"
            if auth_mode != "subscription":
                return {"status": "DENIED", "code": "DENIED_AUTH_MODE_MISMATCH", "field": "auth_mode",
                        "required_action": word('daemon.profile.claude_auth_identity')}
            advertised_auth = list((capability or {}).get("auth_modes") or [])
            if "subscription" not in advertised_auth:
                return {"status": "DENIED", "code": "DENIED_AUTH_UNAVAILABLE", "field": "auth_mode",
                        "required_action": word('daemon.profile.claude_auth_required')}
        else:
            auth_mode = auth_mode or "subscription"
            advertised_auth = list((capability or {}).get("auth_modes") or [])
            if auth_mode not in ("subscription", "api-key") or auth_mode not in advertised_auth:
                return {"status": "DENIED", "code": "DENIED_PROFILE_UNSUPPORTED", "field": "auth_mode",
                        "auth_mode": auth_mode, "allowed": advertised_auth,
                        "required_action": word('daemon.profile.vendor_auth_invalid', subscription=word('daemon.choice.auth_mode.subscription'), api_key=word('daemon.choice.auth_mode.api-key'))}

        if permission_mode == "full" and full_opt_in is not True:
            return {"status": "DENIED", "code": "DENIED_FULL_CONFIRMATION_REQUIRED",
                    "required_action": word('daemon.profile.full_confirmation', full=word('daemon.choice.permission_mode.full').capitalize())}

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
                    "required_action": word('daemon.profile.local_platform_restart')}
        if not isinstance(model, str) or not model:
            return {"status": "DENIED", "code": "DENIED_MODEL_UNAVAILABLE", "field": "model",
                    "required_action": word('daemon.profile.local_model_restart')}
        if require_persisted_hash and (not isinstance(expected_hash, str) or not expected_hash):
            return {"status": "DENIED", "code": "DENIED_ENDPOINT_CHANGED", "field": "platform",
                    "required_action": word('daemon.profile.binding_restart')}
        if platform_id == "transformers":
            try:
                from ...model_catalog import discover_target_descriptors, model_is_available, primary_model_location

                descriptor = discover_target_descriptors()["transformers"]
                provenance = found if isinstance(found := descriptor.get("provenance"), Mapping) else {}
                catalog_hash = provenance.get("catalog_root_hash")
                selected = next((
                    entry for entry in descriptor.get("models", [])
                    if isinstance(entry, Mapping) and entry.get("id") == model
                ), None)
                model_path = primary_model_location(selected) if isinstance(selected, Mapping) else None
                available = isinstance(selected, Mapping) and model_is_available(selected)
            except Exception:  # noqa: BLE001 (filesystem details never cross the session boundary)
                descriptor, catalog_hash, selected, model_path, available = {}, None, None, None, False
            if not isinstance(catalog_hash, str) or not isinstance(selected, Mapping) \
                    or not available or not isinstance(model_path, str):
                return {
                    "status": "DENIED", "code": "DENIED_MODEL_UNAVAILABLE", "field": "model",
                    "model": model, "platform": platform_id,
                    "required_action": word('daemon.profile.model_location'),
                }
            if isinstance(expected_hash, str) and expected_hash \
                    and not secrets.compare_digest(expected_hash, catalog_hash):
                return {"status": "DENIED", "code": "DENIED_ENDPOINT_CHANGED", "field": "platform",
                        "required_action": word('daemon.profile.catalog_reconcile')}
            provider = None
            if self._adapter_factory is None:
                try:
                    from ..adapters.local_llm import default_chat_provider

                    provider = default_chat_provider(model, platform="transformers", model_path=model_path)
                except Exception:  # noqa: BLE001 (construction failures expose no local path details)
                    return {"status": "DENIED", "code": "DENIED_PLATFORM_UNAVAILABLE", "field": "platform",
                            "platform": platform_id,
                            "required_action": word('daemon.profile.transformers_repair')}
            return {
                "status": "OK", "platform": platform_id, "model": model,
                "endpoint_config_hash": catalog_hash, "provider": provider,
            }
        try:
            binding = self._local_platform_binding(platform_id, managed_only=managed_only)
        except Exception:  # noqa: BLE001 (endpoint details never cross the session boundary)
            binding = None
        if binding is None:
            return {"status": "DENIED", "code": "DENIED_ENDPOINT_CHANGED", "field": "platform",
                    "required_action": word('daemon.profile.endpoint_restore')}
        if isinstance(expected_hash, str) and expected_hash \
                and not secrets.compare_digest(expected_hash, binding.endpoint_config_hash):
            return {"status": "DENIED", "code": "DENIED_ENDPOINT_CHANGED", "field": "platform",
                    "required_action": word('daemon.profile.endpoint_restore')}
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
                        "required_action": word('daemon.profile.endpoint_restore')}
            if not isinstance(availability, Mapping) or availability.get("state") != "available" \
                    or not isinstance(catalog, list) or not any(
                        isinstance(entry, Mapping) and entry.get("id") == model for entry in catalog
                    ):
                return {"status": "DENIED", "code": "DENIED_MODEL_UNAVAILABLE", "field": "model",
                        "model": model, "platform": platform_id,
                        "required_action": word('daemon.profile.model_restore')}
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
                        "required_action": word('daemon.profile.model_restore')}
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
            except Exception:  # noqa: BLE001 (construction failures expose no endpoint or credential material)
                return {"status": "DENIED", "code": "DENIED_PLATFORM_UNAVAILABLE", "field": "platform",
                        "platform": platform_id,
                        "required_action": word('daemon.profile.platform_repair')}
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

