"""SupervisorVendorPreflightPart implementation fragment."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

from kaizen_components.language_text import word
from ..supervisor_core import (
    Mapping,
    _BufferedRecorder,
    _VendorPreflightRefused,
    copy,
    secrets,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.session_drive_support import WriterClaimBinding
    from kaizen_components.orchestration import policy
    from kaizen_components.orchestration.supervisor_shared import SupervisorShared
else:
    SupervisorShared = object


class SupervisorVendorPreflightPart(SupervisorShared):
    def _probe_ollama_models(self) -> tuple[list[dict[str, Any]], list[str], str]:
        """Compatibility seam for the strict bounded Ollama catalog parser."""

        try:
            binding = self._local_platform_binding("ollama")
            if binding is None:
                raise ValueError("Ollama binding unavailable")
            return self._probe_local_platform_models(binding), [], "available"
        except Exception:  # noqa: BLE001 (callers receive only stable redacted capability state)
            return [], ["Ollama model catalog is not currently available."], "unavailable"

    def _vendor_preflight(
        self,
        engine: str,
        effective: dict[str, Any],
        snapshot: policy.PolicySnapshot,
        approval_timeout: float,
        requested_model: Any,
        requested_reasoning_effort: Any,
        writer_claim_binding: WriterClaimBinding,
        expected_command_sha256: str | None = None,
        streaming: bool = False,
    ) -> dict[str, Any]:
        """Open a vendor adapter without a prompt or durable records, buffering lifecycle events."""

        recorder = _BufferedRecorder()
        adapter: Any = None
        try:
            adapter_request = {
                "engine_name": engine, "approval_timeout": approval_timeout, "streaming": streaming,
            }
            for field in ("provider_target_id", "transport_id"):
                if effective.get(field) is not None:
                    adapter_request[field] = effective[field]
            if expected_command_sha256 is not None:
                adapter_request["_command_sha256"] = expected_command_sha256
            adapter = self._build_driven_adapter(
                f"preflight-{engine}-{secrets.token_hex(8)}",
                adapter_request,
                snapshot=snapshot,
                recorder_override=recorder,
                writer_claim_binding=writer_claim_binding,
            )
            opened = adapter.open(effective, snapshot)
            if not isinstance(opened, Mapping) or opened.get("status") != "OK":
                refusal = dict(opened) if isinstance(opened, Mapping) else {}
                refusal.setdefault("status", "DENIED")
                refusal.setdefault("code", "DENIED_POLICY_GATE_UNAVAILABLE")
                refusal.setdefault("required_action", "repair the vendor startup handshake before retrying")
                raise _VendorPreflightRefused(refusal)

            reported = opened.get("profile")
            if isinstance(reported, Mapping):
                reported_profile = dict(reported)
            else:
                reported_profile = {
                    key: opened.get(key)
                    for key in self._PROFILE_FIELDS
                    if opened.get(key) is not None
                }
            resolved = dict(effective)
            for key in self._PROFILE_FIELDS:
                if reported_profile.get(key) is not None:
                    resolved[key] = reported_profile[key]

            for key in ("permission_mode", "auth_mode"):
                if resolved.get(key) != effective.get(key):
                    raise _VendorPreflightRefused({
                        "status": "DENIED", "code": "DENIED_PROFILE_MISMATCH", "field": key,
                        "requested": effective.get(key), "effective": resolved.get(key),
                        "required_action": word('runtime.orchestration.supervision.required_action.start_new_conversation_vendor'),
                    })
            for key, requested in (("model", requested_model),
                                   ("reasoning_effort", requested_reasoning_effort)):
                if requested is not None and resolved.get(key) != requested:
                    raise _VendorPreflightRefused({
                        "status": "DENIED", "code": "DENIED_PROFILE_MISMATCH", "field": key,
                        "requested": requested, "effective": resolved.get(key),
                        "required_action": word('runtime.orchestration.supervision.required_action.start_new_conversation_vendor'),
                    })
            return {"status": "OK", "adapter": adapter, "recorder": recorder, "effective": resolved}
        except _VendorPreflightRefused as refused:
            denial = refused.response
        except Exception as error:  # noqa: BLE001 (known adapter errors expose a structured payload)
            payload_fn = getattr(error, "payload", None)
            if callable(payload_fn):
                value = payload_fn()
                denial = dict(value) if isinstance(value, Mapping) else {}
            else:
                denial = {}
            denial.setdefault("status", "DENIED")
            denial.setdefault("code", "DENIED_POLICY_GATE_UNAVAILABLE")
            denial.setdefault("required_action", "repair the vendor startup handshake before retrying")
        termination_proven = adapter is None
        if adapter is not None:
            termination_proven = self._kill_adapter_proven(adapter)
            self._cleanup_vendor_runtime(adapter)
        denial["_termination_proven"] = termination_proven
        denial["engine"] = engine
        return denial

    # --- driven-session ops (the daemon DRIVES a local-LLM turn under the ledger) ---------------------

    def _resolve_provider_target(
        self,
        provider_target_id: Any,
        engine: str,
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """Validate an additive direct-surface selection without changing legacy engine-only starts."""

        if provider_target_id is None:
            return None, None
        if not isinstance(provider_target_id, str) or not provider_target_id \
                or provider_target_id != provider_target_id.strip():
            return None, {
                "status": "DENIED", "code": "DENIED_PROVIDER_TARGET_INVALID",
                "required_action": word('runtime.orchestration.supervision.required_action.provider_target_id_exact'),
            }
        with self._capabilities_lock:
            engines = copy.deepcopy(self._capabilities or [])
        target = next(
            (item for item in self._provider_targets(engines) if item["id"] == provider_target_id),
            None,
        )
        if target is None or target["engine_id"] != engine:
            return None, {
                "status": "DENIED", "code": "DENIED_PROVIDER_TARGET_MISMATCH",
                "provider_target_id": provider_target_id, "engine": engine,
                "required_action": word('runtime.orchestration.supervision.required_action.select_provider_target_engine'),
            }
        if target.get("drivable") is not True:
            observation = target.get("observation")
            if isinstance(observation, Mapping) and observation.get("state") in ("available", "partial"):
                return None, {
                    "status": "DENIED", "code": "DENIED_PROVIDER_OBSERVE_ONLY",
                    "provider_target_id": provider_target_id,
                    "required_action": word('runtime.orchestration.supervision.required_action.arm_observe_surface_prompt'),
                }
            availability = target.get("availability")
            return None, {
                "status": "DENIED",
                "code": str(
                    availability.get("code")
                    if isinstance(availability, Mapping) else "DENIED_PROVIDER_TARGET_UNAVAILABLE"
                ),
                "provider_target_id": provider_target_id,
                "required_action": word('runtime.orchestration.supervision.required_action.refresh_capabilities_select_available'),
            }
        return target, None

    def _handle_session_start(self, args: dict[str, Any]) -> dict[str, Any]:
        """Validate optional continuation lineage, serialize successor admission, then start one leg."""

        continuation, denial = self._validate_continuation_start(args.get("continuation"))
        if denial is not None:
            return denial
        if continuation is None:
            return self._handle_session_start_admitted(args, None)
        resume_lock = self._resume_lock_for_run(continuation["agent_run_id"])
        if resume_lock is None:
            return {
                "status": "DENIED", "code": "DENIED_SESSION_IDENTITY_MISMATCH",
                "required_action": word('runtime.orchestration.supervision.required_action.refresh_conversation_history_select'),
            }
        with resume_lock:
            return self._handle_session_start_admitted(args, continuation)

    @staticmethod
    def _validate_continuation_start(value: Any) -> tuple[dict[str, str] | None, dict[str, Any] | None]:
        """Return one exact predecessor identity or a zero-record structured denial."""

        if value is None:
            return None, None
        if not isinstance(value, Mapping) or set(value) != {"session_id", "agent_run_id"}:
            return None, {
                "status": "DENIED", "code": "DENIED_CONTINUATION_INVALID", "field": "continuation",
                "required_action": word('runtime.orchestration.supervision.required_action.continuation_contain_exact_session'),
            }
        session_id = value.get("session_id")
        agent_run_id = value.get("agent_run_id")
        if not isinstance(session_id, str) or not isinstance(agent_run_id, str) \
                or any(not item or item != item.strip() for item in (session_id, agent_run_id)):
            return None, {
                "status": "DENIED", "code": "DENIED_CONTINUATION_INVALID", "field": "continuation",
                "required_action": word('runtime.orchestration.supervision.required_action.continuation_identifiers_non_empty'),
            }
        return {"session_id": session_id, "agent_run_id": agent_run_id}, None

