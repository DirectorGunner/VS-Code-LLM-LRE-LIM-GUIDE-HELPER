"""Supervisor daemon runtime.

The runtime behind ``kaizen.py daemon run``. It owns vendor/tool children truthfully
on Windows + POSIX and keeps the agent-run ledger honest across crashes:

- Single-instance: a pidfile + start-nonce under the project data root's ``runtime/orchestration/runtime/``.
  A second ``daemon run`` whose pidfile names a live process refuses.
- Loopback control channel (loopback.py): per-OS owner-only IPC; ``daemon status`` is
  a loopback client.
- Child ownership (children.py): Windows Job Object KILL_ON_JOB_CLOSE / POSIX process
  group -> a daemon close reaps the whole tree. THE invariant is the boot orphan-sweep;
  the Job Object is an optimization.
- Boot orphan-sweep: for every live child this workspace owns whose recorded
  pid+start-nonce is dead, release its ownership claim truthfully. It does not
  mutate Git metadata. The durable record is the typed
  session/turn/message/model-execution plane.
- Heartbeat + parent-liveness (ppid poll) + exponential backoff on the reconnect loop.

STDOUT is pristine: every log line goes to stderr and a file under the runtime dir,
never stdout, so a future adapter can hand a child's stdout straight through.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import platform
import secrets
import shutil
import subprocess
import sys
import threading
import time
import uuid
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from kaizen_components.json_text import json_text
from ..db import now
from ..denials import KaizenDenied
from ..paths import DATA_ROOT, PROJECT_RUNTIME_ROOT, SOURCE_ROOT, ensure_data_folder
from ..redaction import assert_redacted
from ..session_protocol import (
    SessionProtocolError,
    canonical_snippet,
    canonical_title,
    pack_session_policy_snapshot,
    parse_feature_flags,
    read_resume_metadata,
    read_session_client_features,
    validate_context_refs,
    validate_durable_context_refs,
    validate_image_refs,
    validate_resume_metadata,
)
from . import children, loopback, policy, session_receipts
from .artifact_cache import ArtifactCache
from .approvals import ApprovalBroker
from .continuation import CONTINUATION_MAX_BYTES, ContinuationTooLarge, build_continuation_prompt
from .connection_service import project_workflow_capabilities, unavailable_workflow_capabilities
from .diff_snapshots import DiffSnapshotError, DiffSnapshotManager
from .engine import (
    OWNER_EXTENSION_SILENT,
    OWNER_VISIBLE_TERMINAL,
    EngineExitPolicy,
    KeepaliveRegistry,
    validate_window_id,
)
from .history_service import build_session_list
from .provider_io_protocol import validate_provider_event
from .modes import CLAUDE_MAX_TURNS_CEILING as _CLAUDE_MAX_TURNS_CEILING
from .modes import dist_mode
from .session_drive import (
    DRIVEN_APPROVAL_TIMEOUT_DEFAULT,
    SESSION_LONG_POLL_MAX_S,
    DrivenSession,
    TurnReservation,
    TURN_IDLE,
    TURN_RUNNING,
    TURN_TERMINAL,
    WriterClaimBinding,
    run_driven_turn,
)
from .session_artifacts import (
    MaterializedTurn,
    SessionArtifactError,
    SessionArtifactMaterializer,
    compose_governed_prompt,
)
from .writer_lease import OwnershipRegistry, OwnershipStateError, WorkspaceWriterLease, WriterClaim
from .workspace_path_authority import WorkspacePathAuthority, WorkspacePathError
from .workflow_service import (
    PINNED_CLAUDE_SDK_VERSION,
    WorkflowServiceError,
    build_workflow_relaunch_intent,
    canonical_workflow_probe_input,
    discover_external_workflow_events,
    observation_route_proofs,
    scan_external_claude_transcripts,
    unsupported_workflow_control,
    validate_canonical_workflow_probe_input,
    validate_workflow_input,
    validate_workflow_relaunch_intent,
    validate_workflow_route_probe,
    workflow_input_sha256,
    workflow_probe_input_sha256,
    workflow_relaunch_intent_sha256,
    workflow_relaunch_prompt,
)
from .workflow_history import WorkflowJournal

# Runtime state lives inside the data root's untracked runtime/ folder and never follows ambient TEMP/TMP variables.
RUNTIME_DIR = PROJECT_RUNTIME_ROOT / "orchestration" / "runtime"
PIDFILE = RUNTIME_DIR / "supervisor.pid"
TOKENFILE = RUNTIME_DIR / "control.token"
OWNERSHIP_FILE = RUNTIME_DIR / "owned_runs.json"
LOGFILE = RUNTIME_DIR / "supervisor.log"

_HEARTBEAT_SECONDS = 2.0
_BACKOFF_BASE = 0.5
_BACKOFF_MAX = 30.0
# Bounded hard-exit fallback. Once the run loop breaks (parent gone / rule-driven),
# graceful shutdown gets this long to complete; past it a watchdog os._exit(0)s so a stuck keepalive
# serve thread or refcount can never keep the process alive. Comfortably exceeds a healthy quiesce.
_SHUTDOWN_HARD_EXIT_SECONDS = 20.0
# A capability probe pass bounds each per-engine join and its overall wall so a
# Stop mid-pass never wedges teardown behind a slow probe. An abandoned probe's
# thread is daemon and its engine keeps its previous/pending descriptor, never a crash on missing results.
_CAPABILITY_PROBE_JOIN_SECONDS = 5.0
_CAPABILITY_PROBE_PASS_BUDGET_SECONDS = 140.0
# A served model catalog older than this is re-probed on the next capabilities read.
MODEL_CATALOG_TTL_SECONDS = 300
# A persisted-unavailable local descriptor is re-probe-eligible on a plain
# refresh:false poll, rate-limited to at most one such self-heal per this window (the probe itself is bounded).
_LOCAL_SELF_HEAL_REPROBE_SECONDS = 30.0
# A graceful Stop wakes refresh followers but never waits materially on probe-owned locks.
_SHUTDOWN_LOCK_ACQUIRE_SECONDS = 0.05
# Kill all driven adapters first, then share one short join budget across every turn thread.
_SHUTDOWN_DRIVEN_JOIN_SECONDS = 0.75
# Serializes the one-time lazy materialization of a supervisor's in-flight control counter/lock so racing
# first control requests on a partially constructed instance converge on a single lock.
_CONTROL_IN_FLIGHT_INIT_LOCK = threading.Lock()
_SOURCE_WRITER_MODES = frozenset({"ask", "agent", "full"})
_WORKFLOW_RELAUNCH_BOOTSTRAP = {
    "resume": "DENIED_WORKFLOW_RESUME_MODEL_MEDIATION_REQUIRED",
    "restart": "DENIED_WORKFLOW_RESTART_MODEL_MEDIATION_REQUIRED",
    "rerun": "DENIED_WORKFLOW_RERUN_MODEL_MEDIATION_REQUIRED",
}
_LOOPBACK_RESPONSE_BUDGET = loopback.MAX_LINE_BYTES - 4096
_SESSION_LIST_RUN_LIMIT = 200
_PIDFILE_MAX_BYTES = 64 * 1024  # Maximum serialized private pidfile bytes.
_TOKENFILE_MAX_BYTES = 1024  # Maximum serialized loopback-token bytes.
_LOGFILE_MAX_BYTES = 4 * 1024 * 1024  # Bounded supervisor log size in bytes.
_LOG_TRUNCATION_MARKER = b"[older supervisor log bytes truncated at the bounded file limit]\n"


def _public_value(name: str, default: Any) -> Any:
    """Honor legacy facade patch seams while static mixins own their method globals."""

    public_module = sys.modules.get("kaizen_components.orchestration.supervisor")
    return getattr(public_module, name, default)
_USER_INPUT_MAX_QUESTIONS = 32
_USER_INPUT_BODY_MAX_BYTES = 64 * 1024
_USER_INPUT_ANSWER_MAX_BYTES = 64 * 1024
_USER_INPUT_ANSWERS_MAX_BYTES = 256 * 1024
_USER_INPUT_MAX_OPTIONS = 20
# _CLAUDE_MAX_TURNS_CEILING is imported from .modes (the shared supervisor-free home) so the daemon
# write/validation path and the zero-process session_reads projection cap Claude max_turns identically.
_CLAUDE_DEFAULT_MAX_TURNS = 8
_CAPABILITY_DISCOVERY_PENDING = "CAPABILITY_DISCOVERY_PENDING"
_CAPABILITY_DISCOVERY_FAILED = "CAPABILITY_DISCOVERY_FAILED"
# Coarse streaming-generation progress markers. One EVENTS_<n> marker per stride admitted
# deltas, hard-capped per turn, so a long stream shows motion in the composer strip without flooding the
# 200-entry progress ring with per-token appends.
_GENERATION_PROGRESS_STRIDE = 40
_GENERATION_PROGRESS_MAX = 8


def _bounded_user_input_text(value: Any, max_bytes: int, *, required: bool) -> str | None:
    """Return bounded Unicode text without NUL/surrogates, or None when it violates the approval-card contract."""
    if not isinstance(value, str) or required and not value.strip():
        return None
    if "\x00" in value or any(0xD800 <= ord(character) <= 0xDFFF for character in value):
        return None
    return value if len(value.encode("utf-8")) <= max_bytes else None


def _sanitize_user_input_questions(value: Any) -> list[dict[str, Any]] | None:
    """Normalize the bounded requestUserInput card schema persisted for the approval UI."""
    if not isinstance(value, list) or not value or len(value) > _USER_INPUT_MAX_QUESTIONS:
        return None
    questions: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in value:
        if not isinstance(raw, Mapping):
            return None
        question_id = _bounded_user_input_text(raw.get("id"), 256, required=True)
        question = _bounded_user_input_text(raw.get("question"), 4096, required=True)
        if question_id is None or question is None or question_id in seen:
            return None
        seen.add(question_id)
        clean: dict[str, Any] = {"id": question_id, "question": question}
        if "header" in raw:
            header = _bounded_user_input_text(raw.get("header"), 256, required=False)
            if header is None:
                return None
            clean["header"] = header
        raw_options = raw.get("options")
        if raw_options is not None:
            if not isinstance(raw_options, list) or len(raw_options) > _USER_INPUT_MAX_OPTIONS:
                return None
            options: list[dict[str, str]] = []
            for raw_option in raw_options:
                if not isinstance(raw_option, Mapping):
                    return None
                label = _bounded_user_input_text(raw_option.get("label"), 256, required=True)
                if label is None:
                    return None
                option = {"label": label}
                if "description" in raw_option:
                    description = _bounded_user_input_text(raw_option.get("description"), 4096, required=False)
                    if description is None:
                        return None
                    option["description"] = description
                options.append(option)
            if options:
                clean["options"] = options
        questions.append(clean)
    encoded = json_text({"questions": questions}, separators=(",", ":")).encode("utf-8")
    return questions if len(encoded) <= _USER_INPUT_BODY_MAX_BYTES else None


def _validated_user_input_answers(record: Mapping[str, Any], value: Any) -> dict[str, str] | None:
    """Validate exact free-text answer ids and bounded text against a persisted requestUserInput card."""
    active = record.get("active")
    body = active.get("body") if isinstance(active, Mapping) else None
    questions = body.get("questions") if isinstance(body, Mapping) else None
    clean_questions = _sanitize_user_input_questions(questions)
    if clean_questions is None:
        return None
    free_text_ids = {
        question["id"] for question in clean_questions if not question.get("options")
    }
    if not free_text_ids:
        return {} if value is None or value == {} else None
    if not isinstance(value, Mapping) or set(value) != free_text_ids:
        return None
    answers: dict[str, str] = {}
    total = 0
    for question_id, raw_answer in value.items():
        answer = _bounded_user_input_text(raw_answer, _USER_INPUT_ANSWER_MAX_BYTES, required=True)
        if answer is None:
            return None
        total += len(question_id.encode("utf-8")) + len(answer.encode("utf-8"))
        if total > _USER_INPUT_ANSWERS_MAX_BYTES:
            return None
        answers[str(question_id)] = answer
    return answers


# canonical engine ids on the wire + UI (plan "Canonical engine names"). The internal registry
# lane key stays `claude_cli`; normalization to `claude` happens at THIS boundary only. WIRE_ENGINES is
# the public order `_registered_engines()` publishes; ENGINE_ALIASES maps input aliases -> the wire id.
WIRE_ENGINES: tuple[str, ...] = ("local_llm", "codex", "claude")
ENGINE_ALIASES: dict[str, str] = {"claude_cli": "claude"}

# Ollama tags probe timeout (seconds) for the local_llm model catalog. Short + bounded: a missing
# server degrades the lane rather than blocking the capabilities response.
_LOCAL_CATALOG_TIMEOUT = 2.0
# One probe pass costs a dead local endpoint ONE bounded timeout, not two. Concurrent callers
# coalesce on a single in-flight probe per endpoint identity, and a completed outcome is reused only
# within the pass that recorded it (see _probe_local_platform_models); probes outside a pass stay fresh.
_LOCAL_CATALOG_MAX_BYTES = 256 * 1024
_LOCAL_CATALOG_MAX_MODELS = 256
_LOCAL_MODEL_ID_MAX_UTF16_UNITS = 256
_LOCAL_MODEL_ID_MAX_BYTES = 256
_LOCAL_MODEL_DETAIL_MAX_BYTES = 256 * 1024
_LOCAL_MODEL_DETAIL_WORKERS = 8
_LOCAL_MODEL_CAPABILITIES = ("completion", "thinking", "tools", "vision")
_SESSION_ID_MAX_BYTES = 256
_LOCAL_PLATFORM_IDS = ("ollama", "openai_compatible")
_LOCAL_PROFILE_PLATFORM_IDS = (*_LOCAL_PLATFORM_IDS, "transformers")
_PROVIDER_TARGET_SPECS: tuple[tuple[str, str, str, str, str], ...] = (
    ("codex_extension", "Codex Extension", "codex", "codex", "codex-vscode"),
    ("claude_code_extension", "Claude Code Extension", "claude", "claude", "claude-vscode"),
    ("codex_cli", "Codex CLI", "codex", "codex", "codex-cli"),
    ("claude_cli", "Claude CLI", "claude", "claude", "claude-cli"),
    ("ollama", "Ollama (DEVROOT managed)", "local_llm", "ollama", "ollama"),
    ("llama_cpp", "llama.cpp (DEVROOT managed)", "local_llm", "llama.cpp", "llama-cpp"),
    ("transformers", "Transformers (DEVROOT models)", "local_llm", "transformers", "transformers"),
)
_EXTENSION_RUNTIME_ALLOWLIST: dict[str, tuple[str, str, str, str]] = {
    "codex-vscode": (
        "codex", "openai.chatgpt", "bin/windows-x86_64/codex.exe", "codex-app-server",
    ),
    "claude-vscode": (
        "claude", "anthropic.claude-code", "resources/native-binary/claude.exe", "claude-stream-json",
    ),
}
_EXTENSION_RUNTIME_FIELDS = frozenset({
    "provider_id", "transport_id", "extension_id", "extension_version", "extension_root",
    "executable_relative_path", "executable_sha256",
})
_EXTENSION_PACKAGE_MAX_BYTES = 1024 * 1024

# The normal local lane is Kaizen code, not an opaque vendor runtime. These exact capabilities are
# therefore proven by the fixed in-process implementation boundary: the local adapter emits ordered
# deltas, the supervisor materializes governed context, and the provider-neutral ToolGateway owns
# proposals plus the canonical controlled-tool/direct-argv process surfaces. Keep this map exact: an
# absent, extra, or changed claim stays dark. Exact selected-model flags provide the second gate.
_LOCAL_LLM_CODE_FEATURE_EVIDENCE: dict[str, str] = {
    "streaming": "local-llm-adapter-ordered-delta",
    "image_attachments": "local-llm-content-addressed-vision-envelope",
    "governed_context": "supervisor-session-artifact-materializer",
    "diff_snapshots": "tool-gateway-workspace-proposal-executor",
    "controlled_tools": "tool-gateway-canonical-tool-set",
    "process_execution": "tool-gateway-direct-argv-process",
}


@dataclass(frozen=True)
class _LocalPlatformBinding:
    """One daemon-owned, credential-in-memory local platform binding."""

    platform_id: str
    protocol: str
    base_url: str
    api_key: str | None
    endpoint_config_hash: str
    managed: bool


@dataclass(frozen=True)
class _ExtensionRuntimeRegistration:
    """Validated in-memory extension executable locator; never persisted or returned with paths."""

    provider_id: str
    transport_id: str
    extension_id: str
    extension_version: str
    extension_root: Path
    executable_relative_path: str
    executable_sha256: str
    protocol: str


@dataclass(frozen=True)
class _DurableContinuationHistory:
    """Rehydrated durable messages, dropped-invalid count, expired-artifact descriptors: payload of `_driven_continuation_history`."""
    messages: tuple[dict[str, Any], ...]
    invalid_message_count: int
    expired_artifacts: tuple[dict[str, Any], ...]
    ordered_payload_ids: tuple[str, ...] = ()
    ordered_revision_ids: tuple[str, ...] = ()
    revision_ids_by_payload: tuple[str | None, ...] = ()


@dataclass(frozen=True)
class _WorkflowProbeStopBinding:
    """Hashed one-shot authority bound to one canonical live Workflow occurrence."""

    probe_id: str
    agent_run_id: str
    session_id: str
    workflow_id: str
    tool_use_id: str
    task_id: str
    input_sha256: str


class _WorkflowProbeToken:
    """Opaque in-process capability whose secret is never exposed through daemon serialization or logs."""

    __slots__ = ("_secret",)

    def __init__(self, secret: str) -> None:
        """Retain one random secret solely for the private one-shot consume call."""

        self._secret = secret

    def __repr__(self) -> str:
        """Return a fixed redacted representation that cannot disclose the capability secret."""

        return "<workflow-probe-capability>"


class _BufferedRecorder:
    """Hold adapter preflight events until a durable run recorder exists.

    Vendor ``open`` validates launcher, credentials, protocol/version, and sandbox before
    session and run creation. It may also emit harmless lifecycle diagnostics. This sink keeps those events out of
    the ledger until the run exists, then flushes them behind the mandatory first ``profile/point`` event.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._events: list[dict[str, Any]] = []
        self._sink: Callable[[dict[str, Any]], None] | None = None

    def __call__(self, event: dict[str, Any]) -> None:
        with self._lock:
            if self._sink is None:
                self._events.append(dict(event))
                return
            self._sink(event)

    def flush_to(self, sink: Callable[[dict[str, Any]], None]) -> None:
        # Named flush_to (not bind): the structural control-ingress guard treats any ``.bind(`` code
        # line as a listener construct.
        with self._lock:
            self._sink = sink
            pending, self._events = self._events, []
            for event in pending:
                sink(event)


class _VendorPreflightRefused(Exception):
    def __init__(self, response: dict[str, Any]) -> None:
        super().__init__(str(response.get("code") or "vendor preflight refused"))
        self.response = response


class _MutationInterceptionUnavailable(RuntimeError):
    """A production adapter could not install the mandatory final mutation gate."""


class _ApprovalBrokerUnavailable(RuntimeError):
    """A production adapter could not install the mandatory approval broker."""


def ensure_runtime_dir() -> Path:
    """Creates/returns the data root's runtime dir through the data root's binding check; idempotent."""
    return ensure_data_folder(RUNTIME_DIR)


def normalize_engine(engine: str | None) -> str:
    """Map an input engine id (incl. the `claude_cli` alias) to its canonical wire id. Non-alias ids
    pass through unchanged; the boundary NEVER emits `claude_cli`."""
    e = str(engine or "").strip()
    return ENGINE_ALIASES.get(e, e)


class UnmappedEngineError(RuntimeError):
    """A registered adapter lane has no public wire id, so the registry cannot be published."""


def _registered_engines() -> list[str]:
    """Return the frozen internal adapter registry (not plugin discovery) as canonical wire ids.

    This is the ONLY place a registry lane key becomes public, so every serialized `engines` list and
    every downstream membership check reads the same canonical ids in WIRE_ENGINES order (aliased
    lanes collapse onto one entry). A registered lane with no public mapping is REFUSED rather than
    published: emitting it would leak an internal id, and dropping it silently would hide a
    registered adapter from the selector."""

    from .adapters import ADAPTER_CONSTRUCTORS

    public = {normalize_engine(lane) for lane in ADAPTER_CONSTRUCTORS}
    unmapped = sorted(public.difference(WIRE_ENGINES))
    if unmapped:
        raise UnmappedEngineError(f"registered adapter lanes have no public wire id: {unmapped}")
    return [engine for engine in WIRE_ENGINES if engine in public]


class SingleInstanceError(Exception):
    """A live daemon already owns this workspace's pidfile."""

    def __init__(self, pid: int, nonce: str) -> None:
        super().__init__(f"daemon already running: pid={pid} nonce={nonce}")
        self.pid = pid
        self.nonce = nonce


class _Namespace(argparse.Namespace):
    """Minimal Namespace builder for record entry points that take argparse
    Namespaces; built in code so the daemon never shells out to kaizen.py."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__()
        for key, value in kwargs.items():
            setattr(self, key, value)



# The names the supervision parts import from this module, private helpers included.
__all__ = [
    "Any", "ApprovalBroker", "ArtifactCache", "CONTINUATION_MAX_BYTES", "Callable", "ContinuationTooLarge",
    "DATA_ROOT", "DRIVEN_APPROVAL_TIMEOUT_DEFAULT", "DiffSnapshotError", "DiffSnapshotManager", "DrivenSession",
    "ENGINE_ALIASES", "EngineExitPolicy", "KaizenDenied", "KeepaliveRegistry", "LOGFILE", "MODEL_CATALOG_TTL_SECONDS",
    "Mapping", "MaterializedTurn", "OWNERSHIP_FILE", "OWNER_EXTENSION_SILENT", "OWNER_VISIBLE_TERMINAL",
    "OwnershipRegistry", "OwnershipStateError", "PIDFILE", "PINNED_CLAUDE_SDK_VERSION", "Path", "RUNTIME_DIR",
    "SESSION_LONG_POLL_MAX_S", "SOURCE_ROOT", "SessionArtifactError", "SessionArtifactMaterializer",
    "SessionProtocolError", "SingleInstanceError", "TOKENFILE", "TURN_IDLE", "TURN_RUNNING", "TURN_TERMINAL",
    "TurnReservation", "WIRE_ENGINES", "WorkflowJournal", "WorkflowServiceError", "WorkspacePathAuthority",
    "WorkspacePathError", "WorkspaceWriterLease", "WriterClaim", "WriterClaimBinding", "_ApprovalBrokerUnavailable",
    "_BACKOFF_BASE", "_BACKOFF_MAX", "_BufferedRecorder", "_CAPABILITY_DISCOVERY_FAILED",
    "_CAPABILITY_DISCOVERY_PENDING", "_CAPABILITY_PROBE_JOIN_SECONDS", "_CAPABILITY_PROBE_PASS_BUDGET_SECONDS",
    "_CLAUDE_DEFAULT_MAX_TURNS", "_CLAUDE_MAX_TURNS_CEILING", "_CONTROL_IN_FLIGHT_INIT_LOCK",
    "_DurableContinuationHistory", "_EXTENSION_PACKAGE_MAX_BYTES", "_EXTENSION_RUNTIME_ALLOWLIST",
    "_EXTENSION_RUNTIME_FIELDS", "_ExtensionRuntimeRegistration", "_GENERATION_PROGRESS_MAX",
    "_GENERATION_PROGRESS_STRIDE", "_HEARTBEAT_SECONDS", "_LOCAL_CATALOG_MAX_BYTES", "_LOCAL_CATALOG_MAX_MODELS",
    "_LOCAL_CATALOG_TIMEOUT", "_LOCAL_LLM_CODE_FEATURE_EVIDENCE", "_LOCAL_MODEL_CAPABILITIES",
    "_LOCAL_MODEL_DETAIL_MAX_BYTES", "_LOCAL_MODEL_DETAIL_WORKERS", "_LOCAL_MODEL_ID_MAX_BYTES",
    "_LOCAL_MODEL_ID_MAX_UTF16_UNITS", "_LOCAL_PLATFORM_IDS", "_LOCAL_PROFILE_PLATFORM_IDS",
    "_LOCAL_SELF_HEAL_REPROBE_SECONDS", "_LOGFILE_MAX_BYTES", "_LOG_TRUNCATION_MARKER", "_LOOPBACK_RESPONSE_BUDGET",
    "_LocalPlatformBinding", "_MutationInterceptionUnavailable", "_Namespace", "_PIDFILE_MAX_BYTES",
    "_PROVIDER_TARGET_SPECS", "_SESSION_ID_MAX_BYTES", "_SESSION_LIST_RUN_LIMIT", "_SHUTDOWN_DRIVEN_JOIN_SECONDS",
    "_SHUTDOWN_HARD_EXIT_SECONDS", "_SHUTDOWN_LOCK_ACQUIRE_SECONDS", "_SOURCE_WRITER_MODES", "_TOKENFILE_MAX_BYTES",
    "_USER_INPUT_ANSWERS_MAX_BYTES", "_USER_INPUT_ANSWER_MAX_BYTES", "_USER_INPUT_BODY_MAX_BYTES",
    "_USER_INPUT_MAX_OPTIONS", "_USER_INPUT_MAX_QUESTIONS", "_VendorPreflightRefused", "_WORKFLOW_RELAUNCH_BOOTSTRAP",
    "_WorkflowProbeStopBinding", "_WorkflowProbeToken", "_bounded_user_input_text", "_public_value",
    "_registered_engines", "_sanitize_user_input_questions", "_validated_user_input_answers", "annotations",
    "argparse", "assert_redacted", "build_continuation_prompt", "build_session_list",
    "build_workflow_relaunch_intent", "canonical_snippet", "canonical_title", "canonical_workflow_probe_input",
    "children", "compose_governed_prompt", "copy", "dataclass", "deque", "discover_external_workflow_events",
    "dist_mode", "ensure_data_folder", "ensure_runtime_dir", "hashlib", "json", "loopback", "normalize_engine", "now",
    "observation_route_proofs", "os", "pack_session_policy_snapshot", "parse_feature_flags", "platform", "policy",
    "project_workflow_capabilities", "read_resume_metadata", "read_session_client_features", "run_driven_turn",
    "scan_external_claude_transcripts", "secrets", "session_receipts", "shutil", "subprocess", "sys", "threading",
    "time", "unavailable_workflow_capabilities", "unsupported_workflow_control", "uuid",
    "validate_canonical_workflow_probe_input", "validate_context_refs", "validate_durable_context_refs",
    "validate_image_refs", "validate_provider_event", "validate_resume_metadata", "validate_window_id",
    "validate_workflow_input", "validate_workflow_relaunch_intent", "validate_workflow_route_probe",
    "workflow_input_sha256", "workflow_probe_input_sha256", "workflow_relaunch_intent_sha256",
    "workflow_relaunch_prompt",
]
