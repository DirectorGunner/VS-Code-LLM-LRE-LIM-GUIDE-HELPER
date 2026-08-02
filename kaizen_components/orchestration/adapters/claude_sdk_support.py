"""Own one fail-closed Claude SDK worker and framed streaming session per conversation with sanitized worker environment."""

from __future__ import annotations

import copy
import hashlib
import os
import secrets
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from .. import children
from ..apply_evidence import normalize_apply_evidence, staged_cleanup_paths
from ..child_environment import SECRET_ENV_EXACT, build_child_env, is_secret_env_key
from ..claude_worker_protocol import (
    CAPABILITY_PROBE_FEATURES,
    MAX_DELTA_BYTES,
    MAX_TURNS_DEFAULT,
    TOOL_NAMES,
    TOOL_SCHEMA_CONTRACT,
    WorkerProtocolError,
    sanitize_model_catalog,
    validate_capability_probe_result,
    validate_profile,
    validate_reference,
    validate_workflow_relaunch_intent,
)
from ..model_io_protocol import (
    canonical_context_manifest,
    canonical_json_bytes,
    context_sha256,
)
from ..proposal_executor import WorkspaceProposalExecutor
from ..workflow_service import (
    WORKFLOW_PROBE_NAME,
    WorkflowProjection,
    WorkflowServiceError,
    validate_workflow_probe,
    validate_workflow_route_probe,
    workflow_capabilities,
    workflow_probe_input_sha256,
)
from . import ApprovalBrokerCallback, MutationGuard, TurnResult, resolve_broker_result
from .claude_adapter_errors import (
    ClaudeSdkAdapterError,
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
    MODEL_CALL_BUDGET_EXHAUSTED,
    WORKER_DIED,
)
from .claude_model_io import ClaudeModelIOJournal
from .claude_worker_client import ClaudeWorkerClient


_REQUEST_TIMEOUT_SECONDS = 30.0
# The owned worker bounds cold provider initialization at 120 seconds.  The host must remain alive long
# enough to receive that authoritative result instead of manufacturing an earlier protocol timeout.
_INITIALIZE_TIMEOUT_SECONDS = 135.0
_CAPABILITY_PROBE_TIMEOUT_SECONDS = 5.0
_INTERRUPT_TIMEOUT_SECONDS = 2.0
_CLOSE_TIMEOUT_SECONDS = 5.0
_WORKFLOW_RELAUNCH_STAGE_TIMEOUT_SECONDS = 120.0
_INITIALIZE_TIMEOUT_MESSAGE = "Claude subscription initialization timed out. No prompt was sent. Confirm subscription sign-in and connectivity in an Anthropic-owned Claude application, then Refresh capabilities."
_AUTH_REQUIRED_MESSAGE = "Claude subscription authentication is required. Complete sign-in in an Anthropic-owned Claude application, then Refresh capabilities."
_CAPABILITY_PROMPT = b"KAIZEN_CAPABILITY_PROBE_PROMPT"
_CAPABILITY_CONTEXT = b"KAIZEN_CAPABILITY_CONTEXT"
_CAPABILITY_IMAGE = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010804000000b51c0c02"
    "0000000b4944415478da6364f80f00010501012718e3660000000049454e44ae426082"
)
_SYSTEM_PROMPT = " ".join((
    "You are an AI coding agent operating inside the Agent Kaizen SAVMI harness.",
    "Use only the five provided kaizen tools and the explicitly exposed built-in Workflow, which remains mediated by Kaizen policy and approval.",
    "The Workflow exception is parent-conversation-only; nested workflow agents must not invoke Workflow recursively.",
    "Never imply that a proposed change was applied until its tool result confirms a verified apply.",
    "Do not use vendor-native file, shell, web, any other agent or subagent, skill, plugin, MCP discovery, or @file expansion surfaces.",
    "A rejected tool request is authoritative; explain or choose a non-mutating alternative.",
))
_STRIP_ENV_EXACT = SECRET_ENV_EXACT  # one shared definition; kept as a name for the public re-export
_FORCE_ENV = {
    "CLAUDE_AGENT_SDK_CLIENT_APP": "agent-kaizen",
    "DISABLE_AUTOUPDATER": "1",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    "DISABLE_ERROR_REPORTING": "1",
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
    "CLAUDE_CODE_AUTO_CONNECT_IDE": "false",
    "CLAUDE_AGENT_SDK_DISABLE_BUILTIN_AGENTS": "1",
}
_AMBIENT_WORKER_ENV = frozenset({
    # Vendor-owned subscription identity discovery. Kaizen forwards the locations but never opens
    # or interprets credential material beneath them.
    "HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA",
    "XDG_CONFIG_HOME", "CLAUDE_CONFIG_DIR",
    # Minimal process bootstrap/locale state. PATH and scratch/cache are rebuilt from trusted D-only
    # adapter inputs below rather than inherited from the daemon.
    "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "SYSTEMDRIVE", "OS",
    "PROCESSOR_ARCHITECTURE", "PROCESSOR_ARCHITEW6432", "NUMBER_OF_PROCESSORS",
    "LANG", "LC_ALL", "LC_CTYPE", "PYTHONUTF8", "PYTHONIOENCODING",
    # A bounded owner-present provider leg may disable provider retries explicitly.
    "KAIZEN_CLAUDE_PROVIDER_RETRIES",
})
_CONTROLLED_WORKER_ENV = frozenset({
    "PATH", "TEMP", "TMP", "TMPDIR", "SQLITE_TMPDIR", "XDG_CACHE_HOME",
    "KAIZEN_WORKSPACE_ROOT", "KAIZEN_CLAUDE_SESSION_ROOT", "KAIZEN_CLAUDE_CACHE_ROOT",
    "KAIZEN_CLAUDE_PROVIDER_RETRIES",
})
_CONTROLLED_WORKER_ENV_PREFIXES = ("KAIZEN_FAKE_CLAUDE_",)  # hermetic worker-test seam only


def _blocked_worker_env_key(key: str) -> bool:
    """Return whether an environment key belongs to a secret or telemetry credential class."""
    return is_secret_env_key(key)


def _sanitized_worker_env(extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """Build the worker allowlist, strip secrets, apply controlled overrides, then force Kaizen invariants.

    The base is ``compose_child_env()`` rather than ``os.environ`` because the ambient allowlist
    carries PYTHONUTF8/PYTHONIOENCODING, which only hold their Kaizen values after that composition."""
    return build_child_env(
        base=children.compose_child_env(),
        ambient_allow=_AMBIENT_WORKER_ENV,
        overrides=extra,
        override_allow=_CONTROLLED_WORKER_ENV,
        override_prefixes=_CONTROLLED_WORKER_ENV_PREFIXES,
        force=_FORCE_ENV,
    )


def _runtime_command(runtime_root: Path) -> list[str]:
    from ..claude_runtime import resolve_worker_command

    return resolve_worker_command(runtime_root)


def _public_value(name: str, default: Any) -> Any:
    """Honor legacy facade patch seams while static mixins own their method globals."""

    public_module = sys.modules.get("kaizen_components.orchestration.adapters.claude_sdk")
    return getattr(public_module, name, default)


def _sanitize_public_models(value: Any) -> list[dict[str, Any]]:
    sanitizer = _public_value("sanitize_model_catalog", sanitize_model_catalog)
    return sanitizer(value)



__all__ = tuple(name for name in globals() if not name.startswith("__"))
