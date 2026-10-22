"""CodexAdapterSandboxPart: the orchestrate gate, schema safety, sandbox readiness and containment checks of the Codex adapter.

CodexAdapterSessionPart inherits it; the methods here read the adapter state the session part sets and never start a
child themselves.
"""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

from kaizen_components.language_text import word
from ..codex_support import (
    DENIED_CODEX_VERSION,
    DENIED_ENGINE_UNAVAILABLE,
    DENIED_POLICY_GATE_UNAVAILABLE,
    VERSION_FLOOR,
    CodexAdapterError,
    Mapping,
    os,
    sandbox_readiness_probe_exists,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.adapters.codex_rpc_support import _JsonRpcClient
    from kaizen_components.orchestration.adapters.codex_shared import CodexAdapterShared
else:
    CodexAdapterShared = object

# Reserved containment sentinel: "no measurement was taken", never a measured vendor status. A Windows
# probe that answers with this literal is treated as malformed so the sentinel can never be forged.
UNMEASURED = "unmeasured"


class CodexAdapterSandboxPart(CodexAdapterShared):
    def _require_orchestrate(self, verb: str) -> None:
        if self.observe_only:
            raise CodexAdapterError(
                DENIED_CODEX_VERSION,
                verb=verb,
                user_agent=self.user_agent,
                server_version=list(self.server_version) if self.server_version else None,
                floor=list(VERSION_FLOOR),
                required_action=word('runtime.orchestration.adapters.required_action.upgrade_codex_cli_adapter'),
            )

    def _open_rpc(self) -> _JsonRpcClient:
        """The app-server channel, which exists once the adapter opened; before that every request refuses."""
        rpc = self._rpc
        if rpc is None:
            raise CodexAdapterError(
                DENIED_ENGINE_UNAVAILABLE,
                required_action=word('runtime.orchestration.adapters.required_action.open_codex_app_server'),
            )
        return rpc

    # --- common adapter contract ---------------------------------------------------------------

    def _assert_schema_safety(self, capabilities: Mapping[str, Any]) -> None:
        """Refuse an installed build that cannot carry the Codex drive boundary."""
        missing = list(capabilities.get("missing_methods") or [])
        if missing:
            raise CodexAdapterError(
                DENIED_POLICY_GATE_UNAVAILABLE,
                missing_methods=sorted(str(method) for method in missing),
                required_action=word('runtime.orchestration.adapters.required_action.upgrade_codex_app_server'),
            )
        if not capabilities.get("bounded_read_access"):
            raise CodexAdapterError(
                DENIED_POLICY_GATE_UNAVAILABLE,
                read_only_fields=list(capabilities.get("read_only_fields") or []),
                workspace_write_fields=list(capabilities.get("workspace_write_fields") or []),
                required_action=(
                    word('runtime.orchestration.adapters.required_action.upgrade_codex_build_sandboxpolicy')
                ),
            )

    @property
    def mutation_capable(self) -> bool:
        """Whether the boundary SELECTED for this session admits a workspace write."""
        return self._boundary.get("thread_sandbox") == "workspace-write"

    def _measure_sandbox_readiness(self) -> dict[str, Any]:
        """Measure sandbox readiness; never infer it.

        Where the platform exposes no readiness probe the result is the ``unmeasured`` sentinel rather
        than a claim about a control nothing checked. A probe that answers with a non-object, a missing
        status, or the reserved sentinel is ``malformed``, a measured failure, not an absent
        measurement, so it denies rather than degrading to the weaker unmeasured rule."""
        if not sandbox_readiness_probe_exists():
            return {"status": UNMEASURED, "detail": word('runtime.orchestration.adapters.answer.sandbox_readiness_probe_exists')}
        result = self._open_rpc().request("windowsSandbox/readiness", {})
        if not isinstance(result, Mapping):
            return {"status": "malformed"}
        status = result.get("status")
        if not isinstance(status, str) or status in ("", UNMEASURED):
            return {"status": "malformed"}
        return dict(result)

    def _assert_sandbox_containment(self) -> None:
        """An unavailable containment control makes the mutation-capable path unavailable.

        Decided on the MEASUREMENT and the selected boundary, never on ``os.name``. ``ready`` admits
        every path. Any other measured status denies every path, a probe that ran and reported a
        failure is stronger evidence than no probe.
        ``unmeasured`` denies only the mutation-capable path, and REFUSES it rather than silently
        downgrading it to read-only."""
        status = str(self._runtime_readiness.get("status") or UNMEASURED)
        if status == "ready":
            return
        mutation_capable = self.mutation_capable
        if status == UNMEASURED and not mutation_capable:
            return
        raise CodexAdapterError(
            DENIED_POLICY_GATE_UNAVAILABLE,
            sandbox_readiness=status,
            mutation_capable=mutation_capable,
            required_action=(
                word('runtime.orchestration.adapters.required_action.drive_codex_plan_ask')
                if status == UNMEASURED
                else word('runtime.orchestration.adapters.required_action.configure_update_codex_sandbox')
            ),
        )

    def _probe_runtime_catalog(self) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        if self._rpc is None:
            raise RuntimeError("codex app-server is not connected")
        model_result = self._rpc.request("model/list", {"includeHidden": True})
        config_result = self._rpc.request("config/read", {"includeLayers": False})
        self._runtime_readiness = self._measure_sandbox_readiness()
        self._assert_sandbox_containment()
        raw_models = model_result.get("data") if isinstance(model_result, Mapping) else None
        models: list[dict[str, Any]] = []
        for entry in raw_models if isinstance(raw_models, list) else []:
            if not isinstance(entry, Mapping):
                continue
            model_id = entry.get("id") or entry.get("model")
            if not isinstance(model_id, str) or not model_id:
                continue
            efforts: list[str] = []
            for option in entry.get("supportedReasoningEfforts") or []:
                if isinstance(option, Mapping) and isinstance(option.get("reasoningEffort"), str):
                    efforts.append(str(option["reasoningEffort"]))
                elif isinstance(option, str):
                    efforts.append(option)
            models.append({
                "id": model_id,
                "label": str(entry.get("displayName") or model_id),
                "reasoning_efforts": efforts,
                "default_effort": entry.get("defaultReasoningEffort"),
                "is_default": bool(entry.get("isDefault")),
            })
        config = config_result.get("config") if isinstance(config_result, Mapping) else {}
        return models, dict(config) if isinstance(config, Mapping) else {}
