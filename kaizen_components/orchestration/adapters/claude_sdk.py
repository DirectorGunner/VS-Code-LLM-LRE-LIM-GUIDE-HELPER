"""Public ClaudeSdkAdapter facade backed by static implementation mixins."""

from __future__ import annotations

from .claude_sdk_support import (
    Any,
    ApprovalBrokerCallback,
    CAPABILITY_PROBE_FEATURES,
    Callable,
    ClaudeModelIOJournal,
    ClaudeSdkAdapterError,
    ClaudeWorkerClient,
    DENIED_APPROVAL_STALE_RERUN_REQUIRED,
    DENIED_AUTH_MODE_MISMATCH,
    DENIED_AUTH_UNAVAILABLE,
    DENIED_EFFORT_UNSUPPORTED,
    DENIED_MODEL_IO_ACK_TIMEOUT,
    DENIED_MODEL_IO_PERSISTENCE,
    DENIED_MODEL_IO_REPLAY_MISMATCH,
    DENIED_MODEL_REQUIRED,
    DENIED_MODEL_UNAVAILABLE,
    DENIED_SDK_UNAVAILABLE,
    DENIED_TOOL_UNSUPPORTED,
    DENIED_WORKER_OVERSIZE,
    DENIED_WORKER_PROTOCOL,
    DENIED_WORKFLOW_CONTROL_LOST,
    DENIED_WORKFLOW_UNAVAILABLE,
    DENIED_WORKSPACE_RECOVERY_REQUIRED,
    MAX_DELTA_BYTES,
    MAX_TURNS_DEFAULT,
    MODEL_CALL_BUDGET_EXHAUSTED,
    Mapping,
    MutationGuard,
    Path,
    Sequence,
    TOOL_NAMES,
    TOOL_SCHEMA_CONTRACT,
    TurnResult,
    WORKER_DIED,
    WORKFLOW_PROBE_NAME,
    WorkerProtocolError,
    WorkflowProjection,
    WorkflowServiceError,
    WorkspaceProposalExecutor,
    _AMBIENT_WORKER_ENV,
    _AUTH_REQUIRED_MESSAGE,
    _CAPABILITY_CONTEXT,
    _CAPABILITY_IMAGE,
    _CAPABILITY_PROBE_TIMEOUT_SECONDS,
    _CAPABILITY_PROMPT,
    _CLOSE_TIMEOUT_SECONDS,
    _CONTROLLED_WORKER_ENV,
    _CONTROLLED_WORKER_ENV_PREFIXES,
    _FORCE_ENV,
    _INITIALIZE_TIMEOUT_MESSAGE,
    _INITIALIZE_TIMEOUT_SECONDS,
    _INTERRUPT_TIMEOUT_SECONDS,
    _REQUEST_TIMEOUT_SECONDS,
    _STRIP_ENV_EXACT,
    _SYSTEM_PROMPT,
    _WORKFLOW_RELAUNCH_STAGE_TIMEOUT_SECONDS,
    _blocked_worker_env_key,
    _public_value,
    _runtime_command,
    _sanitize_public_models,
    _sanitized_worker_env,
    annotations,
    canonical_context_manifest,
    canonical_json_bytes,
    children,
    context_sha256,
    copy,
    hashlib,
    normalize_apply_evidence,
    os,
    resolve_broker_result,
    sanitize_model_catalog,
    secrets,
    staged_cleanup_paths,
    subprocess,
    sys,
    threading,
    time,
    validate_capability_probe_result,
    validate_profile,
    validate_reference,
    validate_workflow_probe,
    validate_workflow_relaunch_intent,
    validate_workflow_route_probe,
    workflow_capabilities,
    workflow_probe_input_sha256,
)
from .claude_sdk_runtime.session import ClaudeSdkAdapterSessionPart
from .claude_sdk_runtime.shutdown import ClaudeSdkAdapterShutdownPart
from .claude_sdk_runtime.tools_runtime import ClaudeSdkAdapterToolsRuntimePart
from .claude_sdk_runtime.turns import ClaudeSdkAdapterTurnsPart
from .claude_sdk_runtime.worker_events import ClaudeSdkAdapterWorkerEventsPart
from .claude_sdk_runtime.workflow_relaunch import ClaudeSdkAdapterWorkflowRelaunchPart


class ClaudeSdkAdapter(
    ClaudeSdkAdapterSessionPart,
    ClaudeSdkAdapterWorkflowRelaunchPart,
    ClaudeSdkAdapterTurnsPart,
    ClaudeSdkAdapterShutdownPart,
    ClaudeSdkAdapterWorkerEventsPart,
    ClaudeSdkAdapterToolsRuntimePart,
):
    """One owned Node worker and one in-memory SDK streaming session per conversation."""


def probe_capability(
    workspace_root: str | Path,
    *,
    runtime_root: str | Path | None = None,
    worker_command: Sequence[str] | None = None,
    spawner: Callable[..., children.OwnedChild] | None = None,
    env: Mapping[str, str] | None = None,
    refresh_models: bool = False,
    logger: Callable[[str], None] | None = None,
    model_io_store: Any | None = None,
    session_id: str | None = None,
    agent_run_id: str | None = None,
    context_manifest: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Run one fully persisted catalog-only Query probe; absent D15 authority sends nothing."""

    workspace = Path(workspace_root).resolve()
    runtime = Path(runtime_root).resolve() if runtime_root is not None else workspace
    adapter = ClaudeSdkAdapter(
        workspace_root=workspace, runtime_root=runtime_root, worker_command=worker_command,
        spawner=spawner, env=env, logger=logger,
    )
    setattr(adapter, "_kaizen_vendor_runtime", str(
        runtime / "AI" / "runtime" / "orchestration" / "runtime" / "capability-cache" / "claude-sdk-probe"
    ))
    try:
        if model_io_store is None or session_id is None or agent_run_id is None or context_manifest is None:
            raise ClaudeSdkAdapterError(
                DENIED_MODEL_IO_PERSISTENCE,
                required_action="create probe session/run authority and bind ModelIOStore before catalog discovery",
            )
        adapter.bind_session(session_id)
        adapter.bind_model_io(model_io_store, agent_run_id)
        adapter.bind_context_manifest(context_manifest)
        opened = adapter.open(
            {"auth_mode": "subscription", "permission_mode": "plan", "max_turns": 0,
             "_catalog_probe": True},
            None,
        )
        models = adapter.refresh_models() if refresh_models else opened["models"]
        probed_features = adapter.probe_features()
        closed = adapter.close()
        if closed.get("termination_proven") is not True:
            raise ClaudeSdkAdapterError(WORKER_DIED, required_action="repair Claude worker teardown")
        return {
            "id": "claude", "label": "Claude", "drivable": True,
            "availability": {"state": "available", "code": None, "message": ""},
            "models": models, "default_model": None, "default_reasoning_effort": None,
            "auth_modes": ["subscription"], "permission_modes": ["plan", "ask", "agent", "full"],
            "runtime": {"kind": "claude-agent-sdk", "version": opened.get("runtime_version"),
                        "status": "ready"},
            "max_turns": {"min": 1, "default": MAX_TURNS_DEFAULT, "max": 32},
            "_subscription_auth_proven": True,
            "_probed_features": list(probed_features),
            "_workflow_capabilities": adapter.workflow_capability_results(),
        }
    except ClaudeSdkAdapterError as error:
        adapter.kill()
        if logger is not None:
            logger(f"Claude capability probe denied code={error.code} field={error.field or 'unknown'}")
        return unavailable_capability(error.code, error.field, runtime_ready=worker_command is not None)


def unavailable_capability(
    code: str = DENIED_SDK_UNAVAILABLE,
    field: str | None = None,
    *,
    runtime_ready: bool = False,
) -> dict[str, Any]:
    """Return one path-free descriptor while preserving separately proven runtime integrity truth."""

    if field == "initialize_timeout":
        message = _INITIALIZE_TIMEOUT_MESSAGE
    elif code == DENIED_AUTH_UNAVAILABLE:
        message = _AUTH_REQUIRED_MESSAGE
    elif runtime_ready:
        message = "Claude subscription provider is not ready."
    else:
        message = "Claude subscription runtime is not ready."
    runtime_version: str | None = None
    if runtime_ready:
        from ..claude_runtime import SDK_VERSION

        runtime_version = SDK_VERSION
    availability_state = "auth_required" if code == DENIED_AUTH_UNAVAILABLE else "unavailable"
    return {
        "id": "claude", "label": "Claude", "drivable": False,
        "availability": {"state": availability_state, "code": code, "message": message},
        "models": [], "default_model": None, "default_reasoning_effort": None,
        "auth_modes": ["subscription"], "permission_modes": ["plan", "ask", "agent", "full"],
        "runtime": {"kind": "claude-agent-sdk", "version": runtime_version,
                    "status": "ready" if runtime_ready else "unavailable"},
        "max_turns": {"min": 1, "default": MAX_TURNS_DEFAULT, "max": 32},
        "warnings": [],
        "_workflow_capabilities": workflow_capabilities("unavailable"),
    }


__all__ = [
    "ClaudeSdkAdapter", "ClaudeSdkAdapterError", "probe_capability", "unavailable_capability", "_sanitized_worker_env",
]

