"""Public CodexAdapter facade backed by static implementation mixins."""

from __future__ import annotations

from .codex_support import (
    API_KEY_FILE_ENV,
    APPROVAL_METHOD,
    APPROVAL_METHODS,
    AUTH_REFRESH_METHOD,
    Any,
    ApprovalBrokerCallback,
    BrokerApprovalResult,
    CODEX_CHILD_EXITED,
    CODEX_FINAL_MESSAGE_MISSING,
    CODEX_PROTOCOL_ERROR,
    CODEX_TURN_TIMEOUT,
    CORE_CLIENT_METHODS,
    Callable,
    CodexAdapterError,
    CodexCapabilityError,
    DECISION_ABORT,
    DECISION_APPROVED,
    DECISION_DENIED,
    DENIED_CODEX_VERSION,
    DENIED_CREDENTIAL_FILE,
    DENIED_ENGINE_UNAVAILABLE,
    DENIED_POLICY_GATE_UNAVAILABLE,
    DENIED_PROFILE_MISMATCH,
    DENIED_PROFILE_UNSUPPORTED,
    DENIED_PROVIDER_IO_PERSISTENCE,
    DENIED_SANDBOX_REQUIRED,
    DENIED_SIDE_CHANNEL_POLICY,
    DENIED_THREAD_LEASED,
    DENIED_UNSANDBOXED_SIDE_CHANNEL,
    DENIED_USER_INPUT_ANSWER_REQUIRED,
    FILE_CHANGE_APPROVAL_METHOD,
    INTERACTION_METHODS,
    LEGACY_APPROVAL_METHODS,
    LEGACY_EXEC_APPROVAL_METHOD,
    LEGACY_PATCH_APPROVAL_METHOD,
    MAX_API_KEY_FILE_BYTES,
    MAX_CODEX_STDERR_BYTES,
    MAX_RPC_LINE_BYTES,
    MCP_ELICITATION_METHOD,
    Mapping,
    MutationGuard,
    PERMISSIONS_APPROVAL_METHOD,
    Path,
    REQUIRED_METHODS,
    RUNTIME_CLEANUP_FAILED,
    RUNTIME_DIR,
    SHELL_COMMAND_METHOD,
    SUPPORTED_AUTH_MODES,
    SUPPORTED_PERMISSION_MODES,
    USER_INPUT_METHODS,
    VERSION_FLOOR,
    WIRE_ACCEPT,
    WIRE_CANCEL,
    WIRE_DECLINE,
    _DANGER_SANDBOX_TYPES,
    _GRANULAR_APPROVAL_POLICY,
    _JsonRpcClient,
    _LEASE_THREAD_LOCKS,
    _LEASE_THREAD_LOCKS_GUARD,
    _LeaseRegistry,
    _SAFE_SANDBOX_TYPES,
    _SENSITIVE_ENV,
    _SUBSCRIPTION_IDENTITY_ENV,
    _VERSION_RE,
    _WIRE_DECISION,
    _as_response_body,
    _bounded_capture_text,
    _is_system_drive,
    _lease_file_lock,
    _lease_thread_lock,
    _load_schema,
    _public_value,
    _sandbox_type,
    _turn_result,
    _variant_properties,
    annotations,
    assert_required_methods,
    check_mutation_guard,
    children,
    contextmanager,
    hashlib,
    json,
    load_api_key_file,
    mutation_guard_required,
    neutralize_at_refs,
    os,
    parse_user_agent_version,
    policy,
    probe_method_surface,
    probe_schema_capabilities,
    re,
    resolve_broker_result,
    sandbox_readiness_probe_exists,
    shlex,
    shutil,
    stat,
    subprocess,
    sys,
    tempfile,
    threading,
    uuid,
)
from .codex_lease_support import _LeaseRegistry
from .codex_runtime.approvals import CodexAdapterApprovalsPart
from .codex_runtime.execution import CodexAdapterExecutionPart
from .codex_runtime.protocol import CodexAdapterProtocolPart
from .codex_runtime.session import CodexAdapterSessionPart
from .codex_runtime.turns import CodexAdapterTurnsPart
from .codex_rpc_support import _JsonRpcClient
from .codex_schema_probe import (
    _command_prefix,
    schema_capabilities_from_installed,
    schema_from_live_dump,
)

DENIED_MODEL_REQUIRED = "DENIED_MODEL_REQUIRED"


class CodexAdapter(
    CodexAdapterSessionPart,
    CodexAdapterTurnsPart,
    CodexAdapterExecutionPart,
    CodexAdapterProtocolPart,
    CodexAdapterApprovalsPart,
):
    """Governed Codex app-server adapter."""


def _sandbox_type(sandbox_policy: Mapping[str, Any] | None) -> str | None:
    if not isinstance(sandbox_policy, Mapping):
        return None
    value = sandbox_policy.get("type")
    return str(value) if value is not None else None


def probe_exact_capability(
    cmd: list[str] | tuple[str, ...],
    *,
    workspace_root: str | os.PathLike[str],
    transport_id: str,
    timeout: float = 30.0,
    spawner: Callable[..., children.OwnedChild] | None = None,
    env: Mapping[str, str] | None = None,
    logger: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Probe one validated Codex executable without starting a thread or turn.

    The probe runs generated-schema safety, app-server initialize, model/list, config/read, and Windows
    readiness, then proves owned-child cleanup. Exact provider wire is intentionally discarded here:
    capability discovery has no durable run identity and must not require provider-capture persistence.
    """

    direct = list(cmd)
    workspace = Path(workspace_root).resolve()
    if transport_id not in ("codex-cli", "codex-vscode") \
            or not direct \
            or any(not isinstance(value, str) or not value or "\x00" in value for value in direct) \
            or not Path(direct[0]).is_absolute() \
            or len(direct) > 16 or any(len(value.encode("utf-8")) > 4096 for value in direct) \
            or not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or not 0 < timeout <= 60:
        raise ValueError("invalid exact Codex capability probe inputs")

    def file_hash(path: Path) -> str | None:
        try:
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            return digest.hexdigest()
        except OSError:
            return None

    command_hash = hashlib.sha256(
        b"\0".join(value.encode("utf-8") for value in direct)
    ).hexdigest()
    provenance: dict[str, Any] = {
        "probe": "app-server-no-turn",
        "transport_id": transport_id,
        "command_sha256": command_hash,
        "executable_sha256": file_hash(Path(direct[0])),
    }
    base = {
        "id": "codex",
        "label": "Codex",
        "transport_id": transport_id,
        "models": [],
        "default_model": None,
        "default_reasoning_effort": None,
        "auth_modes": list(SUPPORTED_AUTH_MODES),
        "permission_modes": list(SUPPORTED_PERMISSION_MODES),
        "warnings": ["No provider thread or turn was started."],
        "provenance": provenance,
    }
    schema_command = direct[:-1] if direct[-1] == "app-server" else direct
    schema_runtime = workspace / "AI" / "work" / "orchestration" / "runtime" / "codex-capability-schema"
    adapter: CodexAdapter | None = None
    try:
        schema = schema_capabilities_from_installed(
            schema_command,
            runtime_dir=schema_runtime,
            timeout=float(timeout),
        )
        adapter = CodexAdapter(
            policy.PolicyEngine([], [], []),
            cmd=direct,
            transport_id=transport_id,
            spawner=spawner,
            recorder=lambda _event: None,
            logger=logger or (lambda _message: None),
            env=env,
            codex_home=str(
                workspace / "AI" / "work" / "orchestration" / "runtime" / "codex-capability"
            ),
            request_timeout=float(timeout),
            turn_timeout=float(timeout),
            schema_capabilities=schema,
        )
        adapter._assert_schema_safety(schema)
        started = adapter.start_session(cwd=str(workspace), profile={"auth_mode": "subscription"})
        if started.get("observe_only") is True:
            raise CodexAdapterError(
                DENIED_CODEX_VERSION,
                required_action="upgrade Codex to the supported app-server version floor",
            )
        models, config = adapter._probe_runtime_catalog()
        model_ids = {str(model["id"]) for model in models}
        configured = config.get("model")
        default_model = str(configured) if isinstance(configured, str) and configured in model_ids else next(
            (str(model["id"]) for model in models if model.get("is_default") is True),
            None,
        )
        selected = next((model for model in models if model["id"] == default_model), None)
        configured_effort = config.get("model_reasoning_effort")
        default_effort = (
            str(configured_effort)
            if isinstance(configured_effort, str) and isinstance(selected, Mapping)
            and configured_effort in selected.get("reasoning_efforts", [])
            else selected.get("default_effort") if isinstance(selected, Mapping) else None
        )
        provenance.update({
            "user_agent": adapter.user_agent,
            "server_version": list(adapter.server_version) if adapter.server_version else None,
            "schema_safety": "passed",
            "sandbox_readiness": dict(adapter._runtime_readiness),
        })
        closed = adapter.close()
        if closed.get("status") != "OK" or closed.get("termination_proven") is not True:
            raise CodexAdapterError(
                RUNTIME_CLEANUP_FAILED,
                required_action="repair Codex owned-child cleanup before discovery",
            )
        adapter = None
        if not models:
            return {
                **base,
                "drivable": False,
                "availability": {
                    "state": "degraded",
                    "code": DENIED_MODEL_REQUIRED,
                    "message": "Codex reported no exact selectable models.",
                },
                "provenance": provenance,
            }
        return {
            **base,
            "drivable": True,
            "availability": {"state": "available"},
            "models": models,
            "default_model": default_model,
            "default_reasoning_effort": default_effort,
            "provenance": provenance,
        }
    except Exception as error:  # noqa: BLE001 -- capability discovery is a non-throwing API surface
        code = error.code if isinstance(error, CodexAdapterError) else DENIED_ENGINE_UNAVAILABLE
        return {
            **base,
            "drivable": False,
            "availability": {
                "state": "unavailable",
                "code": code,
                "message": f"Codex exact capability probe failed ({type(error).__name__})",
            },
            "provenance": provenance,
        }
    finally:
        if adapter is not None:
            adapter.kill()


def installed_capability(
    codex_cmd: str | os.PathLike[str] | list[str] | tuple[str, ...] = "codex",
    *,
    runtime_dir: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Return the canonical capability descriptor from the non-turn installed-schema probe.

    A schema pass is reported ``degraded`` rather than drivable because model/config, sandbox readiness,
    and session-hook loading still run at ``open``. A schema failure is an exact fail-closed denial. The
    installed 0.130 build lands on the bounded-read denial and therefore never starts app-server here.
    """
    base = {
        "id": "codex",
        "label": "Codex",
        "models": [],
        "default_model": None,
        "default_reasoning_effort": None,
        "auth_modes": list(SUPPORTED_AUTH_MODES),
        "warnings": [],
    }
    try:
        caps = schema_capabilities_from_installed(codex_cmd, runtime_dir=runtime_dir)
    except Exception as error:  # noqa: BLE001 -- capability discovery is a non-throwing API surface
        return {
            **base,
            "drivable": False,
            "availability": {
                "state": "unavailable",
                "code": DENIED_ENGINE_UNAVAILABLE,
                "message": f"Codex schema probe failed ({type(error).__name__})",
            },
            "permission_modes": [],
            "warnings": ["No authenticated turn was started."],
        }
    missing = list(caps.get("missing_methods") or [])
    if missing:
        return {
            **base,
            "drivable": False,
            "availability": {
                "state": "policy_gate_unavailable",
                "code": DENIED_POLICY_GATE_UNAVAILABLE,
                "message": f"Codex app-server is missing required methods: {', '.join(missing)}",
            },
            "permission_modes": [],
            "warnings": ["Upgrade Codex before enabling driven sessions."],
        }
    if not caps.get("pre_tool_command_hook") or not caps.get("bounded_read_access"):
        return {
            **base,
            "drivable": False,
            "availability": {
                "state": "policy_gate_unavailable",
                "code": DENIED_POLICY_GATE_UNAVAILABLE,
                "message": (
                    "Installed Codex cannot boundary-gate outside-workspace reads; PreToolUse remains "
                    "defense-in-depth and cannot substitute for readOnly.access/workspaceWrite.readOnlyAccess"
                ),
            },
            "permission_modes": [],
            "warnings": [
                "Upgrade to a Codex app-server build with bounded read access. Full remains unsupported."
            ],
        }
    modes = permission_modes_for_capabilities(caps)
    warnings = ["Full is unavailable because it cannot preserve the invariant floor."]
    if "agent" not in modes:
        warnings.append(
            "Agent is unavailable: this Codex build declares no PostToolUse command hook, so a "
            "mutation-capable turn cannot be post-attested."
            if not caps.get("post_tool_command_hook") else
            "Agent is unavailable: this platform exposes no sandbox readiness probe, so a "
            "mutation-capable turn cannot pass the containment gate."
        )
    return {
        **base,
        "drivable": False,
        "availability": {
            "state": "degraded",
            "code": "DENIED_ENGINE_DEGRADED",
            "message": "Schema safety passed; runtime model/config, sandbox readiness, and hook loading validate at start",
        },
        "permission_modes": modes,
        "warnings": warnings,
    }


def permission_modes_for_capabilities(caps: Mapping[str, Any]) -> list[str]:
    """The permission modes a MEASURED installed build can actually carry (ARC-065 sentence 2).

    TWO controls gate ``agent``, and both are refusals ``open`` already performs, so a descriptor that
    named either one would be the aspirational label ARC-065 forbids. Post-action attestation needs a
    PostToolUse command hook. The mutation-capable path additionally needs a sandbox readiness
    measurement, and a platform with no readiness probe measures the ``unmeasured`` sentinel that
    ``_assert_sandbox_containment`` refuses -- for that path, and only that path. Either way the
    read-only modes stay, explicitly labelled rather than the build being reported wholly undrivable."""
    if caps.get("post_tool_command_hook") and sandbox_readiness_probe_exists():
        return list(SUPPORTED_PERMISSION_MODES)
    return [mode for mode in SUPPORTED_PERMISSION_MODES if mode != "agent"]

