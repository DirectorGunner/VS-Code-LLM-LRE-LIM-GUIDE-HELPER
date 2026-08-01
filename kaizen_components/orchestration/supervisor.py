"""Public supervisor facade backed by static implementation mixins."""

from __future__ import annotations

from .supervisor_core import (
    Any,
    ApprovalBroker,
    ArtifactCache,
    CLAUDE_LOCAL_SETTINGS_REL,
    CODEX_HOOK_SHIM_REL,
    CODEX_OBSERVE_HOOK_EVENTS,
    CODEX_PROJECT_HOOKS_REL,
    CONTINUATION_MAX_BYTES,
    Callable,
    ContinuationTooLarge,
    DRIVEN_APPROVAL_TIMEOUT_DEFAULT,
    DiffSnapshotError,
    DiffSnapshotManager,
    DrivenSession,
    ENGINE_ALIASES,
    EngineExitPolicy,
    HOOK_SHIM_REL,
    HistoryService,
    KaizenDenied,
    KeepaliveRegistry,
    LOGFILE,
    MODEL_CATALOG_TTL_SECONDS,
    Mapping,
    MaterializedTurn,
    ModelIOStore,
    OWNERSHIP_FILE,
    OWNER_EXTENSION_SILENT,
    OWNER_VISIBLE_TERMINAL,
    OwnershipRegistry,
    OwnershipStateError,
    PIDFILE,
    PINNED_CLAUDE_SDK_VERSION,
    Path,
    ProviderChunkAssembler,
    ProviderIOStore,
    ProviderPairAssembler,
    REPO_ROOT,
    RUNTIME_DIR,
    SESSION_LONG_POLL_MAX_S,
    SNAPSHOT_EVERY,
    SessionArtifactError,
    SessionArtifactMaterializer,
    SessionProtocolError,
    SingleInstanceError,
    TOKENFILE,
    TURN_IDLE,
    TURN_RUNNING,
    TURN_TERMINAL,
    TurnReservation,
    WIRE_ENGINES,
    WORK_ROOT,
    WorkflowJournal,
    WorkflowServiceError,
    WorkspacePathAuthority,
    WorkspacePathError,
    WorkspaceWriterLease,
    WriterClaim,
    WriterClaimBinding,
    _ApprovalBrokerUnavailable,
    _BACKOFF_BASE,
    _BACKOFF_MAX,
    _BufferedRecorder,
    _CAPABILITY_DISCOVERY_FAILED,
    _CAPABILITY_DISCOVERY_PENDING,
    _CAPABILITY_PROBE_JOIN_SECONDS,
    _CAPABILITY_PROBE_PASS_BUDGET_SECONDS,
    _CLAUDE_CAPABILITY_PROBE_SUMMARY,
    _CLAUDE_DEFAULT_MAX_TURNS,
    _CLAUDE_MAX_TURNS_CEILING,
    _CLAUDE_PROVIDER_RUNTIME_ENV,
    _CONTROL_IN_FLIGHT_INIT_LOCK,
    _ClaudeProviderTarget,
    _DurableContinuationHistory,
    _EXTENSION_PACKAGE_MAX_BYTES,
    _EXTENSION_RUNTIME_ALLOWLIST,
    _EXTENSION_RUNTIME_FIELDS,
    _ExtensionRuntimeRegistration,
    _GENERATION_PROGRESS_MAX,
    _GENERATION_PROGRESS_STRIDE,
    _HEARTBEAT_SECONDS,
    _LOCAL_CATALOG_MAX_BYTES,
    _LOCAL_CATALOG_MAX_MODELS,
    _LOCAL_CATALOG_TIMEOUT,
    _LOCAL_LLM_CODE_FEATURE_EVIDENCE,
    _LOCAL_MODEL_CAPABILITIES,
    _LOCAL_MODEL_DETAIL_MAX_BYTES,
    _LOCAL_MODEL_DETAIL_WORKERS,
    _LOCAL_MODEL_ID_MAX_BYTES,
    _LOCAL_MODEL_ID_MAX_UTF16_UNITS,
    _LOCAL_PLATFORM_IDS,
    _LOCAL_PROFILE_PLATFORM_IDS,
    _LOCAL_SELF_HEAL_REPROBE_SECONDS,
    _LOGFILE_MAX_BYTES,
    _LOG_TRUNCATION_MARKER,
    _LOOPBACK_RESPONSE_BUDGET,
    _LocalPlatformBinding,
    _MutationInterceptionUnavailable,
    _Namespace,
    _PIDFILE_MAX_BYTES,
    _PROVIDER_TARGET_SPECS,
    _SESSION_ID_MAX_BYTES,
    _SESSION_LIST_RUN_LIMIT,
    _SHUTDOWN_DRIVEN_JOIN_SECONDS,
    _SHUTDOWN_HARD_EXIT_SECONDS,
    _SHUTDOWN_LOCK_ACQUIRE_SECONDS,
    _SOURCE_WRITER_MODES,
    _SessionPolicyGate,
    _TOKENFILE_MAX_BYTES,
    _USER_INPUT_ANSWERS_MAX_BYTES,
    _USER_INPUT_ANSWER_MAX_BYTES,
    _USER_INPUT_BODY_MAX_BYTES,
    _USER_INPUT_MAX_OPTIONS,
    _USER_INPUT_MAX_QUESTIONS,
    _VendorPreflightRefused,
    _WORKFLOW_RELAUNCH_BOOTSTRAP,
    _WorkflowProbeStopBinding,
    _WorkflowProbeToken,
    _bounded_user_input_text,
    _public_value,
    _registered_engines,
    _sanitize_user_input_questions,
    _validated_claude_provider_command,
    _validated_claude_provider_target,
    _validated_user_input_answers,
    agent_runs,
    annotations,
    argparse,
    assert_redacted,
    bind_model_io,
    build_continuation_prompt,
    build_session_list,
    build_workflow_relaunch_intent,
    canonical_snippet,
    canonical_title,
    canonical_workflow_probe_input,
    children,
    compose_governed_prompt,
    copy,
    dataclass,
    deque,
    discover_external_workflow_events,
    dist_mode,
    ensure_runtime_dir,
    hashlib,
    json,
    loopback,
    normalize_engine,
    observation_route_proofs,
    os,
    pack_session_policy_snapshot,
    parse_feature_flags,
    platform,
    policy,
    project_workflow_capabilities,
    read_resume_metadata,
    read_session_client_features,
    recover_stranded_model_io,
    run_driven_turn,
    scan_external_claude_transcripts,
    secrets,
    shutil,
    subprocess,
    sys,
    threading,
    time,
    unavailable_workflow_capabilities,
    unsupported_workflow_control,
    uuid,
    validate_canonical_workflow_probe_input,
    validate_context_refs,
    validate_durable_context_refs,
    validate_image_refs,
    validate_inline_payload,
    validate_provider_chunk,
    validate_provider_event,
    validate_provider_pair,
    validate_resume_metadata,
    validate_window_id,
    validate_workflow_input,
    validate_workflow_relaunch_intent,
    validate_workflow_route_probe,
    workflow_input_sha256,
    workflow_probe_input_sha256,
    workflow_relaunch_intent_sha256,
    workflow_relaunch_prompt,
)
from .supervision import (
    SupervisorAdapterLifecyclePart,
    SupervisorApprovalsPart,
    SupervisorBootControlPart,
    SupervisorCapabilityRefreshPart,
    SupervisorCapabilityStoragePart,
    SupervisorClaudeHooksPart,
    SupervisorCodexHooksPart,
    SupervisorContinuationHistoryPart,
    SupervisorContinuationResumePart,
    SupervisorDiffApprovalsPart,
    SupervisorDispatchPart,
    SupervisorFleetControlPart,
    SupervisorHookRecordsPart,
    SupervisorLifecyclePart,
    SupervisorLocalCapabilitiesPart,
    SupervisorLocalPlatformProbePart,
    SupervisorObservedHooksPart,
    SupervisorProviderCapturePart,
    SupervisorProviderTargetsPart,
    SupervisorRuntimeLoopPart,
    SupervisorRuntimeRegistrationPart,
    SupervisorSessionBindingsPart,
    SupervisorSessionCapabilitiesPart,
    SupervisorSessionCommandsPart,
    SupervisorSessionEventsPart,
    SupervisorSessionPreparationPart,
    SupervisorSessionProfilePart,
    SupervisorSessionRequestsPart,
    SupervisorSessionStartPart,
    SupervisorTurnLaunchPart,
    SupervisorVendorPreflightPart,
    SupervisorWorkflowRelaunchPart,
    SupervisorWorkflowRevisionPart,
    SupervisorWorkflowRoutesPart,
)


class Supervisor(
    SupervisorLifecyclePart,
    SupervisorSessionBindingsPart,
    SupervisorBootControlPart,
    SupervisorRuntimeRegistrationPart,
    SupervisorProviderCapturePart,
    SupervisorWorkflowRoutesPart,
    SupervisorWorkflowRelaunchPart,
    SupervisorWorkflowRevisionPart,
    SupervisorFleetControlPart,
    SupervisorDiffApprovalsPart,
    SupervisorApprovalsPart,
    SupervisorDispatchPart,
    SupervisorSessionCapabilitiesPart,
    SupervisorProviderTargetsPart,
    SupervisorCapabilityRefreshPart,
    SupervisorCapabilityStoragePart,
    SupervisorLocalPlatformProbePart,
    SupervisorLocalCapabilitiesPart,
    SupervisorVendorPreflightPart,
    SupervisorSessionPreparationPart,
    SupervisorSessionStartPart,
    SupervisorSessionProfilePart,
    SupervisorSessionRequestsPart,
    SupervisorTurnLaunchPart,
    SupervisorContinuationHistoryPart,
    SupervisorContinuationResumePart,
    SupervisorSessionCommandsPart,
    SupervisorAdapterLifecyclePart,
    SupervisorSessionEventsPart,
    SupervisorCodexHooksPart,
    SupervisorClaudeHooksPart,
    SupervisorHookRecordsPart,
    SupervisorObservedHooksPart,
    SupervisorRuntimeLoopPart,
):
    """In-process supervisor, directly drivable without a background daemon."""


# --- CLI entry points (thin) --------------------------------------------------

def run_daemon(exit_after_boot: bool = False, *, workspace_root: Path | None = None,
               parent_watch: bool = False, owner_pid: int | None = None) -> dict[str, Any]:
    """``daemon run`` runtime. Returns a JSON-able summary; on single-instance conflict
    returns a DENIED payload (exit 2) instead of raising.

    ``parent_watch`` (D21) runs the silent extension-owned engine: it starts the stdin-EOF watch thread
    and enables the keepalive-refcount self-quiesce exit rule inside ``run_forever``. ``owner_pid`` (fix
    daemon-lifecycle) is the OWNING extension-host pid the parent-death watch tracks instead of a stale
    construction-time ppid; None keeps the historical construction-time-parent backstop. Omitted/False keeps
    the visible fleet-daemon behavior unchanged.
    """
    if workspace_root is not None and not Path(workspace_root).is_absolute():
        return {
            "status": "DENIED",
            "code": "DENIED_WORKSPACE_ROOT_INVALID",
            "required_action": "--workspace-root must name one canonical absolute existing directory",
            "exit_code": 2,
        }
    try:
        supervisor = Supervisor(workspace_root=workspace_root)
    except (OSError, RuntimeError, ValueError, OwnershipStateError, WorkspacePathError):
        return {
            "status": "DENIED",
            "code": "DENIED_WORKSPACE_ROOT_INVALID",
            "required_action": "--workspace-root must name one canonical absolute existing directory without redirects",
            "exit_code": 2,
        }
    try:
        try:
            boot = supervisor.boot()
        except SingleInstanceError as error:
            return {
                "status": "DENIED",
                "code": "DENIED_DAEMON_ALREADY_RUNNING",
                "pid": error.pid,
                "nonce": error.nonce,
                "required_action": "a supervisor already owns this workspace; use daemon status",
                "exit_code": 2,
            }
        if exit_after_boot:
            return {
                "status": "OK",
                "booted_and_exited": True,
                "nonce": supervisor.nonce,
                "swept": boot["swept"],
                "repo_root": str(supervisor.repo_root),
                "workspace_root": str(supervisor.workspace_root),
            }
        supervisor.run_forever(parent_watch=parent_watch, owner_pid=owner_pid)
        return {"status": "OK", "stopped": True}
    finally:
        supervisor.shutdown()


def query_status(repo_root: Path | None = None, timeout: float = 5.0) -> dict[str, Any]:
    """``daemon status`` = a loopback client. Clean 'not running' when no daemon listens."""
    return send_control(op="status", args={}, repo_root=repo_root, timeout=timeout)


def send_control(*, op: str, args: dict[str, Any], repo_root: Path | None = None, timeout: float = 5.0) -> dict[str, Any]:
    """Generic loopback client for the daemon control ops (M14 daemon verbs use this like ``status``).
    Resolves the control token + transport under the runtime dir; a clean 'not running' payload when no
    daemon listens (never a traceback) -- the same not-running shape ``status`` returns."""
    root = Path(os.path.abspath(repo_root or REPO_ROOT))
    runtime = root / "AI" / "work" / "orchestration" / "runtime"
    relative = (runtime / "control.token").relative_to(root).as_posix()
    authority = WorkspacePathAuthority(root)
    try:
        if authority.identity(relative) is None:
            return {"status": "OK", "running": False, "reason": "no control token (daemon not running)"}
        token = authority.read(relative, _TOKENFILE_MAX_BYTES).data.decode("utf-8").strip()
    except (UnicodeDecodeError, WorkspacePathError):
        return {
            "status": "DENIED",
            "code": "DENIED_WORKSPACE_PATH_AUTHORITY",
            "running": False,
            "reason": "control token path could not be proven",
        }
    finally:
        authority.close()
    try:
        response = loopback.send_request(
            root, runtime, {"op": op, "token": token, "args": args, "epoch": 0}, timeout=timeout
        )
    except (ConnectionError, OSError) as error:
        return {"status": "OK", "running": False, "reason": f"daemon not reachable: {error}"}
    return response

