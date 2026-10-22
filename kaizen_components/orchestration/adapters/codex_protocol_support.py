"""Codex ``app-server`` adapter.

``codex app-server`` driven as an OWNED child behind the supervisor and the policy
chokepoint. The app-server speaks stdio, newline-delimited JSON-RPC 2.0 (one object per line):
client requests get id-correlated results, and the server ALSO issues server->client requests
(server-assigned id) the client must answer by id, notably the per-item approval
``item/commandExecution/requestApproval``. This adapter is that answering side, and every
approval is funneled through :meth:`policy.PolicyEngine.decide` PER ITEM before the reply is sent.

Ground truth is the validated P-B app-server probe evidence summarized below:

- initialize -> result carries ``userAgent`` (embeds the CLI semver, e.g. ".../0.130.0 ..."),
  ``codexHome``, ``platformFamily``; there is NO ``protocolVersion`` field, so the version floor is
  the parsed userAgent semver + the method surface, nothing else. Client then sends the
  ``initialized`` notification. One startup ``remoteControl/status/changed`` may arrive.
- thread/start -> ``result.thread.id`` (also ``.sessionId`` = the rollout root, ``.path``). Params of
  note: cwd, approvalPolicy, sandbox, model, ``config`` (the ONLY sanctioned per-spawn config path,
  never edit ``~/.codex/config.toml``), ``ephemeral``.
- turn/start {threadId, input} -> ``result.turn.id``; stream turn/started, item/started|completed,
  turn/completed {status}. turn/interrupt {threadId, turnId} -> ``{}`` ack, then
  turn/completed(status=interrupted). CAVEAT (P-B 2e): the in-flight commandExecution ITEM emits NO
  terminal event on interrupt, so turn/completed(interrupted) is treated as closing every still-open
  child item span (synthesized ``close_canceled``).
- Second controller (P-B 2c): the app-server enforces NO thread lock; two servers can resume one
  persisted thread and corrupt the shared rollout jsonl. The ORCHESTRATOR owns single-controller
  arbitration, this adapter keeps a per-threadId lease under the supervisor runtime dir and
  detect-and-refuses a resume held by a different LIVE controller.
- Side-channels (P-B 2d): ``command/exec`` (threadless, synchronous, honors only its own sandboxPolicy,
  no approval) is exposed ONLY as :meth:`exec_wrapped` (explicit restrictive sandbox required, routed
  through the policy engine first); ``thread/shellCommand`` runs FULLY UNSANDBOXED with no approval and
  is NEVER exposed, no code path here sends that method except the refusal constant.
- Approval-trigger nuance (P-B 2b): under a read-only sandbox a read-only command runs to completion
  with NO approval even under approvalPolicy=untrusted; approvals fire only when the sandbox would BLOCK
  the action. Any live gate must therefore use a sandbox-violating action (tests script the fake).

Containment reporting: ``sandbox_mode`` and ``containment_status()`` carry MEASURED runtime
state only, the ``windowsSandbox/readiness`` probe result and the boundary actually selected for the
thread/turn. Where no probe exists for the platform the report reads ``unmeasured`` rather than
asserting a sandbox nothing checked, and an unmeasured or measured-failed sandbox makes the
mutation-capable path unavailable rather than downgrading it. The supervisor and the policy chokepoint
remain the gates that do not depend on the vendor.

Headless-auth note (P-B 2f): tokens live in a plain file ``$CODEX_HOME/.codex/auth.json``
(no OS keychain); a non-interactive host reuses auth by placing a valid auth.json under a controlled
``CODEX_HOME`` and servicing the ``account/chatgptAuthTokens/refresh`` server request (or refreshing
out-of-band). Per-agent CODEX_HOME doubles as auth + rollout isolation.

STDOUT stays pristine: every log line goes to the injected logger (default stderr), so a consumer can
hand the child's stdout straight through. This module writes NO ledger rows itself, it emits
normalized recorder events through an injected ``recorder`` callable (the supervisor funnels them to
the run, event, and finalize writes); tests capture them in a list.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Mapping

from kaizen_components.language_text import word
from .. import children, policy
from ..supervisor import RUNTIME_DIR
from ..child_environment import VENDOR_CREDENTIAL_ENV as _SENSITIVE_ENV


def _is_system_drive(path: Path) -> bool:
    """Return whether a Windows path is missing a drive or resolves to the OS system drive."""

    if os.name != "nt":
        return False
    system_drive = os.environ.get("SystemDrive", "C:").rstrip("\\/").casefold()
    drive = path.drive.rstrip("\\/").casefold()
    return not drive or drive == system_drive


def _public_value(name: str, default: Any) -> Any:
    """Honor legacy facade patch seams while static modules own their globals."""

    public_module = sys.modules.get("kaizen_components.orchestration.adapters.codex")
    return getattr(public_module, name, default)


def _sandbox_type(sandbox_policy: Mapping[str, Any] | None) -> str | None:
    if not isinstance(sandbox_policy, Mapping):
        return None
    value = sandbox_policy.get("type")
    return str(value) if value is not None else None
from . import (
    ApprovalBrokerCallback,
    BrokerApprovalResult,
    MutationGuard,
    check_mutation_guard,
    mutation_guard_required,
    resolve_broker_result,
)
from ..session_artifacts import neutralize_at_refs

# --- version floor -----------------------------------------------------------------------------

# P-B recommendation: pin codex-cli >= 0.130.0. There is no initialize.protocolVersion, so the floor
# is the semver parsed out of the initialize result userAgent (below floor OR unparseable => observe
# only). The method-surface probe (assert_required_methods) is the second half of the gate.
VERSION_FLOOR: tuple[int, int, int] = (0, 130, 0)

# The complete app-server surface a drivable Codex build exposes. ``schema_from_live_dump`` reads the
# installed protocol bundle without starting an authenticated turn. Drivability additionally requires
# bounded read access (see ``probe_schema_capabilities``).
CORE_CLIENT_METHODS: frozenset[str] = frozenset({
    "model/list",
    "config/read",
    "thread/start",
    "turn/start",
    "turn/steer",
    "turn/interrupt",
    "command/exec",
    "thread/shellCommand",
    "windowsSandbox/readiness",
})
APPROVAL_METHODS: frozenset[str] = frozenset({
    "item/commandExecution/requestApproval",
    "item/fileChange/requestApproval",
    "item/permissions/requestApproval",
})
INTERACTION_METHODS: frozenset[str] = frozenset({
    "item/tool/requestUserInput",
    "mcpServer/elicitation/request",
})
LEGACY_APPROVAL_METHODS: frozenset[str] = frozenset({"execCommandApproval", "applyPatchApproval"})
REQUIRED_METHODS: frozenset[str] = frozenset({
    *CORE_CLIENT_METHODS,
    *APPROVAL_METHODS,
    *INTERACTION_METHODS,
})

# Server->client request names. The singular constant is retained for the compatibility tests.
APPROVAL_METHOD = "item/commandExecution/requestApproval"
FILE_CHANGE_APPROVAL_METHOD = "item/fileChange/requestApproval"
PERMISSIONS_APPROVAL_METHOD = "item/permissions/requestApproval"
USER_INPUT_METHODS = frozenset({"item/tool/requestUserInput", "tool/requestUserInput"})
MCP_ELICITATION_METHOD = "mcpServer/elicitation/request"
LEGACY_EXEC_APPROVAL_METHOD = "execCommandApproval"
LEGACY_PATCH_APPROVAL_METHOD = "applyPatchApproval"
# Auth-refresh server request (P-B 2f). Not answered in tests; recorded for headless auth. It is an unknown
# request as far as this adapter's answering logic goes -> it gets the safe default reply.
AUTH_REFRESH_METHOD = "account/chatgptAuthTokens/refresh"
# The unsandboxed full-access side channel. Named ONLY here (the refusal constant) and never sent.
SHELL_COMMAND_METHOD = "thread/shellCommand"

# Internal decision vocabulary (ledger/recorder events + on_approval callbacks). The WIRE speaks the
# vendor-native ReviewDecision verbs instead: P-B's live app-server REJECTED a bare
# {"decision":"denied"} and expects accept|acceptForSession|decline|cancel (the pinned contract),
# so every approval reply maps through _WIRE_DECISION before it is sent. acceptForSession is
# deliberately never sent, per-item gating forbids batch/session-wide grants.
DECISION_APPROVED = "approved"
DECISION_DENIED = "denied"
DECISION_ABORT = "abort"
WIRE_ACCEPT = "accept"
WIRE_DECLINE = "decline"
WIRE_CANCEL = "cancel"
_WIRE_DECISION = {DECISION_APPROVED: WIRE_ACCEPT, DECISION_DENIED: WIRE_DECLINE, DECISION_ABORT: WIRE_CANCEL}

# Refusal codes (DENIED_* payloads on the observe/refuse paths).
DENIED_CODEX_VERSION = "DENIED_CODEX_VERSION"
DENIED_THREAD_LEASED = "DENIED_THREAD_LEASED"
DENIED_UNSANDBOXED_SIDE_CHANNEL = "DENIED_UNSANDBOXED_SIDE_CHANNEL"
DENIED_SANDBOX_REQUIRED = "DENIED_SANDBOX_REQUIRED"
DENIED_SIDE_CHANNEL_POLICY = "DENIED_SIDE_CHANNEL_POLICY"
DENIED_POLICY_GATE_UNAVAILABLE = "DENIED_POLICY_GATE_UNAVAILABLE"
DENIED_PROFILE_UNSUPPORTED = "DENIED_PROFILE_UNSUPPORTED"
DENIED_PROFILE_MISMATCH = "DENIED_PROFILE_MISMATCH"
DENIED_CREDENTIAL_FILE = "DENIED_CREDENTIAL_FILE"
DENIED_ENGINE_UNAVAILABLE = "DENIED_ENGINE_UNAVAILABLE"
DENIED_USER_INPUT_ANSWER_REQUIRED = "DENIED_USER_INPUT_ANSWER_REQUIRED"

CODEX_TURN_TIMEOUT = "CODEX_TURN_TIMEOUT"
CODEX_PROTOCOL_ERROR = "CODEX_PROTOCOL_ERROR"
CODEX_FINAL_MESSAGE_MISSING = "CODEX_FINAL_MESSAGE_MISSING"
CODEX_CHILD_EXITED = "CODEX_CHILD_EXITED"
RUNTIME_CLEANUP_FAILED = "RUNTIME_CLEANUP_FAILED"
DENIED_PROVIDER_IO_PERSISTENCE = "DENIED_PROVIDER_IO_PERSISTENCE"
MAX_RPC_LINE_BYTES = 4 * 1024 * 1024
MAX_CODEX_STDERR_BYTES = 2 * 1024 * 1024


def _bounded_capture_text(
    value: Any,
    max_bytes: int | None,
    *,
    allow_nul: bool = False,
) -> str | None:
    if not isinstance(value, str) or not value or not allow_nul and "\x00" in value:
        return None
    try:
        encoded = value.encode("utf-8")
    except UnicodeEncodeError:
        return None
    return value if max_bytes is None or len(encoded) <= max_bytes else None


SUPPORTED_PERMISSION_MODES: tuple[str, ...] = ("plan", "ask", "agent")
SUPPORTED_AUTH_MODES: tuple[str, ...] = ("subscription", "api-key")
API_KEY_FILE_ENV = "KAIZEN_CODEX_API_KEY_FILE"
MAX_API_KEY_FILE_BYTES = 16 * 1024
# Identity vars restored to ambient for subscription children: a private empty CODEX_HOME, or the
# supervisor vendor-runtime masks (HOME/USERPROFILE/...), hides auth.json and breaks the installed
# login (subscription = installed Codex auth). api-key children keep the full mask.
_SUBSCRIPTION_IDENTITY_ENV = (
    "HOME",
    "USERPROFILE",
    "APPDATA",
    "LOCALAPPDATA",
    "XDG_CONFIG_HOME",
    "CODEX_HOME",
)

_GRANULAR_APPROVAL_POLICY: dict[str, Any] = {
    "granular": {
        "mcp_elicitations": True,
        "request_permissions": True,
        "rules": True,
        "sandbox_approval": True,
        "skill_approval": True,
    }
}

# Restrictive sandbox policies exec_wrapped will accept. danger-full-access is refused outright; the
# caller must pass one of these explicit restrictive shapes (never the user default).
_SAFE_SANDBOX_TYPES: frozenset[str] = frozenset({"read-only", "readOnly", "workspace-write", "workspaceWrite"})
_DANGER_SANDBOX_TYPES: frozenset[str] = frozenset({"danger-full-access", "dangerFullAccess"})

_VERSION_RE = re.compile(r"/(\d+)\.(\d+)\.(\d+)")


def _turn_result(
    status: str,
    *,
    vendor_turn_id: str | None = None,
    final_text: str | None = None,
    error_code: str | None = None,
    fatal: bool = False,
    partial_text: str | None = None,
) -> Any:
    """Late import avoids a package-initialization cycle while returning the frozen turn result type."""
    from . import TurnResult

    return TurnResult(
        status=status,
        vendor_turn_id=vendor_turn_id,
        final_text=final_text,
        error_code=error_code,
        fatal=fatal,
        partial_text=partial_text,
    )


def parse_user_agent_version(user_agent: str | None) -> tuple[int, int, int] | None:
    """Parse the CLI semver out of the initialize result ``userAgent`` (e.g. ".../0.130.0 ..."). The
    floor gate is (this semver >= VERSION_FLOOR); an unparseable userAgent returns None -> observe-only."""
    if not user_agent:
        return None
    match = _VERSION_RE.search(user_agent)
    if not match:
        return None
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def probe_method_surface(schema_json: Mapping[str, Any] | dict[str, Any]) -> set[str]:
    """Extract request method names from a generated schema or compact fixture.

    Codex 0.130 emits ``ClientRequest.json`` / ``ServerRequest.json`` as nested ``oneOf`` schemas whose
    request variants carry ``properties.method.enum``. Older tests use compact ``methods`` and
    ``requests`` containers. This walker accepts both without mistaking arbitrary ``name`` fields for
    RPC methods.
    """
    names: set[str] = set()

    def _harvest_fixture(entry: Any) -> None:
        if isinstance(entry, str):
            names.add(entry)
        elif isinstance(entry, Mapping):
            value = entry.get("method") or entry.get("name")
            if isinstance(value, str):
                names.add(value)

    def _walk(node: Any) -> None:
        if isinstance(node, Mapping):
            props = node.get("properties")
            if isinstance(props, Mapping):
                method_schema = props.get("method")
                if isinstance(method_schema, Mapping):
                    enum = method_schema.get("enum")
                    if isinstance(enum, list):
                        names.update(str(value) for value in enum if isinstance(value, str))
            for value in node.values():
                _walk(value)
        elif isinstance(node, list):
            for value in node:
                _walk(value)

    if isinstance(schema_json, Mapping):
        for container_key in ("methods", "clientRequests", "requests"):
            container = schema_json.get(container_key)
            if isinstance(container, list):
                for entry in container:
                    _harvest_fixture(entry)
            elif isinstance(container, Mapping):
                names.update(k for k in container.keys() if isinstance(k, str))
        _walk(schema_json)
        if not names:
            # Bare mapping of method-name -> spec (the last-resort shape).
            names.update(k for k in schema_json.keys() if isinstance(k, str) and "/" in k)
    return names


def _load_schema(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as error:
        raise CodexCapabilityError([f"malformed schema: {path.name} ({type(error).__name__})"]) from error
    if not isinstance(value, dict):
        raise CodexCapabilityError([f"malformed schema: {path.name} (root is not an object)"])
    return value


def _variant_properties(definition: Any, variant_type: str) -> set[str]:
    """Return property names for the ``SandboxPolicy`` variant with ``type == variant_type``."""
    if not isinstance(definition, Mapping):
        return set()
    for variant in definition.get("oneOf", []):
        if not isinstance(variant, Mapping):
            continue
        props = variant.get("properties")
        if not isinstance(props, Mapping):
            continue
        type_schema = props.get("type")
        enum = type_schema.get("enum") if isinstance(type_schema, Mapping) else None
        if isinstance(enum, list) and variant_type in enum:
            return {str(key) for key in props}
    return set()


def sandbox_readiness_probe_exists() -> bool:
    """Whether this platform exposes a sandbox readiness probe at all.

    The ONE place that fact is decided, read by both halves that depend on it: the runtime measures the
    ``unmeasured`` sentinel where no probe exists, and the containment gate refuses the mutation-capable
    path on that sentinel.  Advertising ``agent`` from a second, independent reading of the platform is
    how the descriptor came to promise a mode ``open`` always denies.
    """
    return os.name == "nt"


def permission_modes_for_capabilities(
    capabilities: Mapping[str, Any],
    *,
    runtime_readiness: Mapping[str, Any] | None = None,
) -> list[str]:
    """Project only permission modes admitted by the same readiness gates used at runtime."""

    if capabilities.get("bounded_read_access") is not True:
        return []
    modes = [mode for mode in SUPPORTED_PERMISSION_MODES if mode != "agent"]
    readiness = None
    if runtime_readiness is not None:
        readiness = str(runtime_readiness.get("status") or "unmeasured")
        if readiness not in {"ready", "unmeasured"}:
            return []
    agent_ready = (
        sandbox_readiness_probe_exists()
        and (runtime_readiness is None or readiness == "ready")
    )
    if agent_ready:
        modes.append("agent")
    return modes


def probe_schema_capabilities(bundle_dir: str | os.PathLike[str]) -> dict[str, Any]:
    """Inspect a generated app-server schema bundle without starting an authenticated Codex turn.

    The Codex drive boundary requires outside-workspace reads to be restrictable for Plan/Ask/Agent.
    Compatible schemas therefore need both ``readOnly.access`` and ``workspaceWrite.readOnlyAccess``
    on ``SandboxPolicy`` in addition to the complete request surface.
    """
    root = Path(bundle_dir)
    client = _load_schema(root / "ClientRequest.json")
    server = _load_schema(root / "ServerRequest.json")
    turn_start = _load_schema(root / "v2" / "TurnStartParams.json")
    methods = probe_method_surface(client) | probe_method_surface(server)
    sandbox = (turn_start.get("definitions") or {}).get("SandboxPolicy")
    read_only = _variant_properties(sandbox, "readOnly")
    workspace_write = _variant_properties(sandbox, "workspaceWrite")
    bounded_reads = "access" in read_only and "readOnlyAccess" in workspace_write
    missing = sorted(REQUIRED_METHODS - methods)
    return {
        "methods": methods,
        "missing_methods": missing,
        "bounded_read_access": bounded_reads,
        "read_only_fields": sorted(read_only),
        "workspace_write_fields": sorted(workspace_write),
    }


def assert_required_methods(surface: set[str]) -> None:
    """Raise if the probed method surface is missing any REQUIRED_METHODS entry. The separable half of
    the version gate (parse_user_agent_version is the other): both must pass to orchestrate."""
    missing = REQUIRED_METHODS - set(surface)
    if missing:
        raise CodexCapabilityError(sorted(missing))


class CodexCapabilityError(Exception):
    """The app-server method surface is missing a required method -> orchestrate is refused."""

    def __init__(self, missing: list[str]) -> None:
        super().__init__(f"codex app-server missing required methods: {missing}")
        self.missing = missing


class CodexAdapterError(Exception):
    """A refusal the adapter raises on an orchestrate path (observe-only, leased thread, side channel).
    Carries a DENIED_* code + fields so the caller can surface a structured denial."""

    def __init__(self, code: str, **fields: Any) -> None:
        super().__init__(f"{code}: {fields}")
        self.code = code
        self.fields = fields

    def payload(self) -> dict[str, Any]:
        return {"status": "DENIED", "code": self.code, **self.fields}


def load_api_key_file(path: str | os.PathLike[str] | None) -> str:
    """Read one owner-managed API token without normalizing or exposing it.

    Contract: regular UTF-8 file, 1..16 KiB, exactly one non-empty token line. Only one final LF/CRLF
    is removed; all other whitespace/control characters are malformed. Every failure returns the same
    safe denial code and never includes file content.
    """
    if not path:
        raise CodexAdapterError(
            DENIED_CREDENTIAL_FILE,
            required_action=word('runtime.orchestration.adapters.required_action.set_owner_protected_utf', variable=API_KEY_FILE_ENV),
        )
    source = Path(path)
    try:
        info = source.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_size < 1 or info.st_size > MAX_API_KEY_FILE_BYTES:
            raise ValueError("credential file must be regular and within the size limit")
        raw = source.read_bytes()
        text = raw.decode("utf-8", errors="strict")
    except (OSError, UnicodeError, ValueError) as error:
        raise CodexAdapterError(
            DENIED_CREDENTIAL_FILE,
            error_type=type(error).__name__,
            required_action=word('runtime.orchestration.adapters.required_action.provide_readable_regular_utf', variable=API_KEY_FILE_ENV),
        ) from error
    if text.endswith("\r\n"):
        token = text[:-2]
    elif text.endswith("\n"):
        token = text[:-1]
    else:
        token = text
    if not token or any(char.isspace() or ord(char) < 0x20 or ord(char) == 0x7F for char in token):
        raise CodexAdapterError(
            DENIED_CREDENTIAL_FILE,
            required_action=word('runtime.orchestration.adapters.required_action.contain_exactly_non_empty', variable=API_KEY_FILE_ENV),
        )
    return token


# --- JSON-RPC client over the child stdio ------------------------------------------------------


__all__ = [
    "API_KEY_FILE_ENV",
    "APPROVAL_METHOD",
    "APPROVAL_METHODS",
    "AUTH_REFRESH_METHOD",
    "Any",
    "ApprovalBrokerCallback",
    "BrokerApprovalResult",
    "CODEX_CHILD_EXITED",
    "CODEX_FINAL_MESSAGE_MISSING",
    "CODEX_PROTOCOL_ERROR",
    "CODEX_TURN_TIMEOUT",
    "CORE_CLIENT_METHODS",
    "Callable",
    "CodexAdapterError",
    "CodexCapabilityError",
    "DECISION_ABORT",
    "DECISION_APPROVED",
    "DECISION_DENIED",
    "DENIED_CODEX_VERSION",
    "DENIED_CREDENTIAL_FILE",
    "DENIED_ENGINE_UNAVAILABLE",
    "DENIED_POLICY_GATE_UNAVAILABLE",
    "DENIED_PROFILE_MISMATCH",
    "DENIED_PROFILE_UNSUPPORTED",
    "DENIED_PROVIDER_IO_PERSISTENCE",
    "DENIED_SANDBOX_REQUIRED",
    "DENIED_SIDE_CHANNEL_POLICY",
    "DENIED_THREAD_LEASED",
    "DENIED_UNSANDBOXED_SIDE_CHANNEL",
    "DENIED_USER_INPUT_ANSWER_REQUIRED",
    "FILE_CHANGE_APPROVAL_METHOD",
    "INTERACTION_METHODS",
    "LEGACY_APPROVAL_METHODS",
    "LEGACY_EXEC_APPROVAL_METHOD",
    "LEGACY_PATCH_APPROVAL_METHOD",
    "MAX_API_KEY_FILE_BYTES",
    "MAX_CODEX_STDERR_BYTES",
    "MAX_RPC_LINE_BYTES",
    "MCP_ELICITATION_METHOD",
    "Mapping",
    "MutationGuard",
    "PERMISSIONS_APPROVAL_METHOD",
    "Path",
    "REQUIRED_METHODS",
    "RUNTIME_CLEANUP_FAILED",
    "RUNTIME_DIR",
    "SHELL_COMMAND_METHOD",
    "SUPPORTED_AUTH_MODES",
    "SUPPORTED_PERMISSION_MODES",
    "USER_INPUT_METHODS",
    "VERSION_FLOOR",
    "WIRE_ACCEPT",
    "WIRE_CANCEL",
    "WIRE_DECLINE",
    "_DANGER_SANDBOX_TYPES",
    "_GRANULAR_APPROVAL_POLICY",
    "_SAFE_SANDBOX_TYPES",
    "_SENSITIVE_ENV",
    "_SUBSCRIPTION_IDENTITY_ENV",
    "_VERSION_RE",
    "_WIRE_DECISION",
    "_bounded_capture_text",
    "_is_system_drive",
    "_load_schema",
    "_public_value",
    "_sandbox_type",
    "_turn_result",
    "_variant_properties",
    "annotations",
    "assert_required_methods",
    "check_mutation_guard",
    "children",
    "contextmanager",
    "hashlib",
    "json",
    "load_api_key_file",
    "mutation_guard_required",
    "neutralize_at_refs",
    "os",
    "parse_user_agent_version",
    "permission_modes_for_capabilities",
    "policy",
    "probe_method_surface",
    "probe_schema_capabilities",
    "re",
    "resolve_broker_result",
    "sandbox_readiness_probe_exists",
    "shlex",
    "shutil",
    "stat",
    "subprocess",
    "sys",
    "tempfile",
    "threading",
    "uuid",
]
