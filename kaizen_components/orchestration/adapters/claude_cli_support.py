"""Owned Claude CLI stream-json adapter.

The supervisor supplies one already-validated executable argv. This module never resolves PATH, never
uses a shell, and never executes tools or approval controls: those protocol surfaces fail closed. Every
provider-visible wire occurrence is handed to the injected recorder before the next line is consumed.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import threading
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from kaizen_components.language_text import word
from .. import children
from . import ApprovalBrokerCallback, MutationGuard, TurnResult
from .claude_adapter_errors import (
    DENIED_AUTH_MODE_MISMATCH,
    DENIED_EFFORT_UNSUPPORTED,
    DENIED_MODEL_REQUIRED,
    DENIED_TOOL_UNSUPPORTED,
    DENIED_WORKER_OVERSIZE,
    DENIED_WORKER_PROTOCOL,
    ClaudeCliAdapterError,
)


MAX_LINE_BYTES = 1024 * 1024
MAX_PROMPT_BYTES = 1024 * 1024
MAX_TURN_PAYLOAD_BYTES = 8 * 1024 * 1024
MAX_STDERR_PAYLOAD_BYTES = 2 * 1024 * 1024
MAX_PROBE_STREAM_BYTES = 256 * 1024
DENIED_PROVIDER_IO_PERSISTENCE = "DENIED_PROVIDER_IO_PERSISTENCE"
DENIED_ENGINE_UNAVAILABLE = "DENIED_ENGINE_UNAVAILABLE"
DENIED_CAPABILITY_PROBE_TIMEOUT = "DENIED_CAPABILITY_PROBE_TIMEOUT"
CLAUDE_CLI_CHILD_EXITED = "CLAUDE_CLI_CHILD_EXITED"
CLAUDE_CLI_CANCELED = "CLAUDE_CLI_CANCELED"
_TRANSPORTS = frozenset({"claude-cli", "claude-vscode"})
_PERMISSION_MODES = {"plan": "plan", "ask": "default", "agent": "dontAsk"}


def _safe_text(value: Any) -> str | None:
    if not isinstance(value, str) or not value or "\x00" in value:
        return None
    try:
        return value if len(value.encode("utf-8")) <= 512 else None
    except UnicodeEncodeError:
        return None


def _source_id(frame: Mapping[str, Any], nested: Mapping[str, Any] | None = None) -> str | None:
    for source in (nested, frame):
        if not isinstance(source, Mapping):
            continue
        for field in ("uuid", "id", "message_id"):
            value = _safe_text(source.get(field))
            if value is not None:
                return value
    message = frame.get("message")
    if isinstance(message, Mapping):
        value = _safe_text(message.get("id"))
        if value is not None:
            return value
    return None


def _message_parts(message: Any) -> tuple[list[str], list[str], bool]:
    """Return visible text, displayed reasoning, and whether a tool/control block was present."""

    if not isinstance(message, Mapping):
        return [], [], False
    content = message.get("content")
    if isinstance(content, str):
        return ([content] if content else []), [], False
    if not isinstance(content, list):
        return [], [], False
    text: list[str] = []
    reasoning: list[str] = []
    unsupported = False
    for block in content:
        if not isinstance(block, Mapping):
            unsupported = True
            continue
        block_type = block.get("type")
        if block_type == "text":
            value = block.get("text")
            if isinstance(value, str) and value:
                text.append(value)
        elif block_type in ("thinking", "reasoning"):
            value = block.get("thinking", block.get("text"))
            if isinstance(value, str) and value:
                reasoning.append(value)
        elif block_type in ("tool_use", "tool_result", "server_tool_use", "web_search_tool_result"):
            unsupported = True
    return text, reasoning, unsupported


class _CapabilityProbeError(RuntimeError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _probe_option_block(help_text: str, option: str) -> str | None:
    lines = help_text.splitlines()
    option_start = re.compile(r"^(?:-\w,\s*)?--[a-z0-9-]+(?:\s|$)", re.IGNORECASE)
    target = re.compile(rf"^(?:-\w,\s*)?{re.escape(option)}(?:\s|$)", re.IGNORECASE)
    for index, line in enumerate(lines):
        stripped = line.strip()
        if target.match(stripped) is None:
            continue
        block = [stripped]
        for continuation in lines[index + 1:]:
            stripped_continuation = continuation.strip()
            if not stripped_continuation or option_start.match(stripped_continuation):
                break
            block.append(stripped_continuation)
        return " ".join(block)
    return None


def _parse_probe_help(help_text: str) -> tuple[list[str], list[str]]:
    model_block = _probe_option_block(help_text, "--model")
    effort_block = _probe_option_block(help_text, "--effort")
    if model_block is None or effort_block is None:
        raise _CapabilityProbeError(DENIED_WORKER_PROTOCOL)
    alias_claim = re.search(
        r"\balias\b(?P<body>.+?)(?=\bor\s+a\s+model(?:'s)?\s+full\s+name\b)",
        model_block,
        re.IGNORECASE,
    )
    if alias_claim is None or re.search(r"\be\.g\.", alias_claim.group("body"), re.IGNORECASE) is None:
        raise _CapabilityProbeError(DENIED_WORKER_PROTOCOL)
    aliases = list(dict.fromkeys(re.findall(
        r"['\"]([a-z][a-z0-9_-]{0,63})['\"]",
        alias_claim.group("body"),
    )))
    effort_claim = re.search(r"\(([^()\r\n]+)\)", effort_block)
    efforts = [] if effort_claim is None else [
        value.strip().strip("'\"")
        for value in effort_claim.group(1).split(",")
    ]
    if not aliases or not efforts or any(
        re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", value) is None for value in efforts
    ):
        raise _CapabilityProbeError(DENIED_WORKER_PROTOCOL)
    return aliases, list(dict.fromkeys(efforts))


def _probe_file_sha256(path: Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def _run_probe_command(
    command: list[str],
    *,
    workspace: Path,
    deadline: float,
    spawner: Callable[..., children.OwnedChild],
    env: Mapping[str, str] | None,
) -> tuple[bytes, bytes]:
    child_env = children.compose_child_env()
    child_env.update(dict(env or {}))
    for key in children.STRIP_ENV:
        child_env.pop(key, None)
    child_env.update(children.FORCE_ENV)
    child: children.OwnedChild | None = None
    streams: tuple[Any, Any] = (None, None)
    output: dict[str, list[bytes]] = {"stdout": [], "stderr": []}
    overflow = threading.Event()
    read_errors: list[BaseException] = []
    wake = threading.Event()

    def drain(name: str, stream: Any) -> None:
        total = 0
        stream = getattr(stream, "buffer", stream)
        try:
            while True:
                chunk = stream.readline(min(64 * 1024, MAX_PROBE_STREAM_BYTES - total + 1))
                if chunk in ("", b""):
                    return
                raw = chunk if isinstance(chunk, bytes) else chunk.encode("utf-8")
                total += len(raw)
                if total > MAX_PROBE_STREAM_BYTES:
                    overflow.set()
                    wake.set()
                    return
                output[name].append(raw)
        except (OSError, ValueError) as error:
            read_errors.append(error)
            wake.set()

    try:
        if time.monotonic() >= deadline:
            raise _CapabilityProbeError(DENIED_CAPABILITY_PROBE_TIMEOUT)
        child = spawner(
            command,
            cwd=str(workspace),
            env=child_env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        streams = (child.process.stdout, child.process.stderr)
        if any(stream is None for stream in streams):
            raise _CapabilityProbeError(DENIED_WORKER_PROTOCOL)
        readers = [
            threading.Thread(
                target=drain,
                args=(name, stream),
                name=f"claude-capability-{name}",
                daemon=True,
            )
            for name, stream in zip(("stdout", "stderr"), streams)
        ]
        for reader in readers:
            reader.start()
        while child.poll() is None and not overflow.is_set() and not read_errors:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise _CapabilityProbeError(DENIED_CAPABILITY_PROBE_TIMEOUT)
            if all(not reader.is_alive() for reader in readers):
                try:
                    child.process.wait(timeout=remaining)
                except subprocess.TimeoutExpired as error:
                    raise _CapabilityProbeError(DENIED_CAPABILITY_PROBE_TIMEOUT) from error
                break
            wake.wait(min(0.01, remaining))
            wake.clear()
        if overflow.is_set():
            raise _CapabilityProbeError(DENIED_WORKER_OVERSIZE)
        if read_errors:
            raise _CapabilityProbeError(DENIED_WORKER_PROTOCOL)
        remaining = deadline - time.monotonic()
        for reader in readers:
            reader.join(max(0.0, remaining))
            remaining = deadline - time.monotonic()
        if any(reader.is_alive() for reader in readers):
            raise _CapabilityProbeError(DENIED_CAPABILITY_PROBE_TIMEOUT)
        if read_errors:
            raise _CapabilityProbeError(DENIED_WORKER_PROTOCOL)
        if child.poll() != 0:
            raise _CapabilityProbeError(DENIED_ENGINE_UNAVAILABLE)
        return b"".join(output["stdout"]), b"".join(output["stderr"])
    finally:
        if child is not None and child.poll() is None:
            child.kill_tree()
        for stream in streams:
            if stream is not None:
                try:
                    stream.close()
                except (OSError, ValueError):
                    pass
        if child is not None:
            release = getattr(child, "release", None)
            if callable(release):
                release()


def probe_exact_capability(
    cmd: Sequence[str],
    *,
    workspace_root: str | Path,
    transport_id: str,
    timeout: float = 5.0,
    spawner: Callable[..., children.OwnedChild] | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Read exact executable version/help metadata without starting a provider session or prompt."""

    direct = list(cmd)
    workspace = Path(workspace_root).resolve()
    if (
        transport_id not in _TRANSPORTS
        or not direct
        or any(not isinstance(value, str) or not value or "\x00" in value for value in direct)
        or not Path(direct[0]).is_absolute()
        or len(direct) > 16
        or any(len(value.encode("utf-8")) > 4096 for value in direct)
        or not isinstance(timeout, (int, float))
        or isinstance(timeout, bool)
        or not 0 < timeout <= 60
    ):
        raise ValueError("invalid exact Claude capability probe inputs")
    provenance = {
        "probe": "cli-help-no-prompt",
        "transport_id": transport_id,
        "command_sha256": hashlib.sha256(
            b"\0".join(value.encode("utf-8") for value in direct)
        ).hexdigest(),
        "executable_sha256": _probe_file_sha256(Path(direct[0])),
    }
    base = {
        "id": "claude",
        "label": "Claude",
        "transport_id": transport_id,
        "models": [],
        "default_model": None,
        "default_reasoning_effort": None,
        "attested_effort_levels": [],
        "auth_modes": ["subscription"],
        "permission_modes": list(_PERMISSION_MODES),
        "warnings": ["No provider session or prompt was started."],
        "provenance": provenance,
    }
    try:
        spawn = spawner or children.spawn_owned
        deadline = time.monotonic() + float(timeout)
        version_stdout, version_stderr = _run_probe_command(
            [*direct, "--version"],
            workspace=workspace,
            deadline=deadline,
            spawner=spawn,
            env=env,
        )
        help_stdout, help_stderr = _run_probe_command(
            [*direct, "--help"],
            workspace=workspace,
            deadline=deadline,
            spawner=spawn,
            env=env,
        )
        try:
            version_text = b"\n".join(
                value for value in (version_stdout.strip(), version_stderr.strip()) if value
            ).decode("utf-8")
        except UnicodeDecodeError as error:
            raise _CapabilityProbeError(DENIED_WORKER_PROTOCOL) from error
        version_lines = [
            line.strip() for line in version_text.splitlines()
            if re.fullmatch(
                r"\d+(?:\.\d+){1,3}(?:[-+][0-9A-Za-z.-]+)?(?:\s+\([^()\r\n]{1,128}\))?",
                line.strip(),
            )
        ]
        if len(version_lines) != 1:
            raise _CapabilityProbeError(DENIED_WORKER_PROTOCOL)
        try:
            help_text = b"\n".join(
                value for value in (help_stdout, help_stderr) if value
            ).decode("utf-8")
        except UnicodeDecodeError as error:
            raise _CapabilityProbeError(DENIED_WORKER_PROTOCOL) from error
        aliases, efforts = _parse_probe_help(help_text)
        provenance.update({
            "version": version_lines[0],
            "version_output_sha256": hashlib.sha256(
                version_stdout + b"\0" + version_stderr
            ).hexdigest(),
            "help_output_sha256": hashlib.sha256(
                help_stdout + b"\0" + help_stderr
            ).hexdigest(),
        })
        return {
            **base,
            "drivable": True,
            "availability": {"state": "available"},
            "models": [
                {
                    "id": alias,
                    "label": alias,
                    "selector_kind": "provider_alias",
                    "transport_id": transport_id,
                    "reasoning_efforts": [],
                    "default_effort": None,
                }
                for alias in aliases
            ],
            "attested_effort_levels": efforts,
            "provenance": provenance,
        }
    except Exception as error:  # noqa: BLE001 (discovery is a non-throwing API surface)
        code = error.code if isinstance(error, _CapabilityProbeError) else DENIED_ENGINE_UNAVAILABLE
        return {
            **base,
            "drivable": False,
            "availability": {
                "state": "unavailable",
                "code": code,
                "message": word('runtime.orchestration.adapters.answer.claude_exact_capability_probe', name=type(error).__name__),
            },
            "provenance": provenance,
        }



__all__ = [
    "CLAUDE_CLI_CANCELED",
    "CLAUDE_CLI_CHILD_EXITED",
    "ClaudeCliAdapterError",
    "DENIED_AUTH_MODE_MISMATCH",
    "DENIED_CAPABILITY_PROBE_TIMEOUT",
    "DENIED_EFFORT_UNSUPPORTED",
    "DENIED_MODEL_REQUIRED",
    "DENIED_PROVIDER_IO_PERSISTENCE",
    "DENIED_TOOL_UNSUPPORTED",
    "DENIED_WORKER_OVERSIZE",
    "DENIED_WORKER_PROTOCOL",
    "MAX_LINE_BYTES",
    "MAX_PROBE_STREAM_BYTES",
    "MAX_PROMPT_BYTES",
    "MAX_STDERR_PAYLOAD_BYTES",
    "MAX_TURN_PAYLOAD_BYTES",
    "Mapping",
    "Path",
    "TurnResult",
    "_PERMISSION_MODES",
    "_TRANSPORTS",
    "_message_parts",
    "_safe_text",
    "_source_id",
    "children",
    "hashlib",
    "json",
    "probe_exact_capability",
    "subprocess",
    "threading",
    "uuid",
]
