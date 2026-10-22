"""Neutral, bounded JSONL transport for external reprose runners.

The scheduler owns claims and publication.  This module only launches a runner,
binds its events to immutable scheduler facts, and demultiplexes terminals.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import json
from pathlib import Path
import subprocess
import threading
import time
from typing import Any, Callable, Mapping, Sequence

from kaizen_components.paths import shown_error
from kaizen_components.json_text import json_text
from ..runners.provider_process import ProviderChild
from . import runner_cleanup
from .call_activity import CAPABILITY, CallActivity, live_call_error


PROTOCOL = "reprose-runner-jsonl-v1"
TERMINAL_TYPES = frozenset({"task/completed", "task/interrupted", "task/failed"})
EVENT_TYPES = TERMINAL_TYPES | {"runner/ready", "task/started", "task/progress"}
MAX_ERROR_LENGTH = 1024
WAIT_CALLBACK_INTERVAL = 30.0

# Fields an event may carry but need not. Only the runner knows what a task cost, so a terminal
# may report it; a runner that reports nothing stays exactly as valid as it was.
OPTIONAL_FIELDS = {
    "task/completed": frozenset({"usage"}),
    "task/progress": frozenset({"live_call"}),
}


class RunnerProtocolError(RuntimeError):
    """A runner transport or protocol violation requiring lane recovery."""


@dataclass(frozen=True, slots=True)
class TaskBinding:
    """Scheduler-owned facts that identify one claimed, one-file task."""

    task_id: str
    execution_id: str
    rel: str
    source_sha256: str
    packet_sha256: str
    claim_generation: str

    def __post_init__(self) -> None:
        for name, value in (
            ("task_id", self.task_id),
            ("execution_id", self.execution_id),
            ("rel", self.rel),
            ("source_sha256", self.source_sha256),
            ("packet_sha256", self.packet_sha256),
            ("claim_generation", self.claim_generation),
        ):
            if not isinstance(value, str) or not value:
                raise ValueError(f"{name} must be a nonempty string")
        for name, value in (
            ("source_sha256", self.source_sha256),
            ("packet_sha256", self.packet_sha256),
        ):
            if len(value) != 64 or any(
                character not in "0123456789abcdef" for character in value
            ):
                raise ValueError(f"{name} must be a SHA-256 hexadecimal digest")


def _canonical_line(value: Mapping[str, Any]) -> bytes:
    return (json_text(value, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def _normalise_command(command: Sequence[str]) -> list[str]:
    if not command or not all(isinstance(item, str) and item for item in command):
        raise RunnerProtocolError("runner command must contain nonempty strings")
    executable = Path(command[0]).resolve(strict=True)
    if not executable.is_file():
        raise RunnerProtocolError(f"runner executable is not a file: {executable}")
    return [str(executable), *command[1:]]


class RunnerProtocolClient:
    """Thread-safe client for the one-task runner requests a lane submits."""

    def __init__(
        self,
        command: Sequence[str],
        *,
        cwd: Path,
        line_limit: int = 8 * 1024 * 1024,
        event_limit: int = 256,
        diagnostic_limit: int = 8192,
        retired_limit: int = 512,
        on_event: Callable[[Mapping[str, Any]], None] | None = None,
    ) -> None:
        if line_limit < 256 or event_limit < 1 or diagnostic_limit < 1 or retired_limit < 1:
            raise ValueError("all protocol limits must be positive and practical")
        self.command = _normalise_command(command)
        self.cwd = cwd.resolve(strict=True)
        self.line_limit, self.diagnostic_limit = line_limit, diagnostic_limit
        self.events: deque[dict[str, Any]] = deque(maxlen=event_limit)
        self.capabilities: frozenset[str] = frozenset()
        self._retired: deque[str] = deque(maxlen=retired_limit)
        self._retired_ids: set[str] = set()
        self._bindings: dict[str, TaskBinding] = {}
        self._terminals: dict[str, dict[str, Any]] = {}
        self._diagnostics = bytearray()
        self._on_event = on_event
        self._condition = threading.Condition()
        self._write_lock = threading.Lock()
        self._failure: str | None = None
        self._ready = False
        self._call_activity = CallActivity()
        self._closed = False
        self._tree_absent = False
        self._cleanup_proven = False
        self._cleanup_findings: tuple[str, ...] = ()
        self._cleanup_lock = threading.RLock()
        self._owned_child: ProviderChild | None = None
        self.process: subprocess.Popen[bytes] | None = None
        self._reader: threading.Thread | None = None
        self._stderr_reader: threading.Thread | None = None

    @property
    def failure(self) -> str | None:
        with self._condition:
            return self._failure

    @property
    def pid(self) -> int | None:
        return None if self.process is None else self.process.pid

    @property
    def cleanup_proven(self) -> bool:
        with self._condition:
            return self._cleanup_proven

    @property
    def cleanup_findings(self) -> tuple[str, ...]:
        with self._condition:
            return self._cleanup_findings

    def call_activity(self) -> dict[str, Any]:
        with self._condition:
            return self._call_activity.snapshot(
                int(any(task_id not in self._terminals for task_id in self._bindings)),
                failed=self._failure is not None, absent=self._tree_absent,
            )

    def _fail(self, message: str) -> None:
        with self._condition:
            if self._failure is None and not self._closed:
                self._failure = message
            self._condition.notify_all()

    def start(self) -> None:
        with self._cleanup_lock:
            with self._condition:
                if self.process is not None:
                    return
                if self._closed:
                    raise RunnerProtocolError("runner client is closed")
            try:
                def adopt(child: ProviderChild) -> None:
                    self._owned_child = child
                    self.process = child.process

                try:
                    child = runner_cleanup.spawn_runner(
                        self.command, self.cwd, handoff=adopt
                    )
                except Exception as exc:
                    raise RunnerProtocolError(f"cannot start runner: {shown_error(exc)}") from exc
                if self._owned_child is None:
                    adopt(child)
                self._reader = threading.Thread(
                    target=self._read_loop, name="reprose-runner-jsonl", daemon=True
                )
                self._stderr_reader = threading.Thread(
                    target=self._stderr_loop, name="reprose-runner-stderr", daemon=True
                )
                self._reader.start()
                self._stderr_reader.start()
            except BaseException as primary:
                try:
                    self.close()
                except BaseException as cleanup:  # noqa: BLE001 - preserve the cause
                    primary.add_note(f"runner startup cleanup failed: {shown_error(cleanup)}")
                raise

    def _record(self, event: Mapping[str, Any]) -> None:
        value = dict(event)
        self.events.append(value)
        if self._on_event is not None:
            try:
                self._on_event(value)
            except Exception as exc:
                if CAPABILITY in self.capabilities:
                    self._fail(f"runner event publication failed: {type(exc).__name__}: {shown_error(exc)}")

    def _retire(self, task_id: str) -> None:
        if len(self._retired) == self._retired.maxlen:
            expired = self._retired.popleft()
            self._retired_ids.remove(expired)
        self._retired.append(task_id)
        self._retired_ids.add(task_id)

    @staticmethod
    def _schema_error(event: Mapping[str, Any]) -> str | None:
        event_type = event["type"]
        schemas = {
            "task/started": {"type", "protocol", "execution_id", "task_id"},
            "task/progress": {
                "type", "protocol", "execution_id", "task_id", "spans_processed",
            },
            "task/completed": {
                "type", "protocol", "execution_id", "task_id", "patches",
            },
            "task/interrupted": {"type", "protocol", "execution_id", "task_id"},
            "task/failed": {
                "type", "protocol", "execution_id", "task_id", "retryable", "error",
            },
        }
        required = schemas[event_type]
        if not required <= set(event) <= required | OPTIONAL_FIELDS.get(event_type, frozenset()):
            return f"{event_type} has an invalid event schema"
        if "live_call" in event and (problem := live_call_error(event["live_call"])):
            return problem
        if event_type == "task/completed" and "usage" in event and not isinstance(
            event["usage"], Mapping
        ):
            return "task/completed has an invalid usage report"
        if event_type == "task/progress" and (
            not isinstance(event["spans_processed"], int)
            or isinstance(event["spans_processed"], bool)
            or event["spans_processed"] < 0
        ):
            return "task/progress has an invalid spans_processed value"
        if event_type == "task/failed" and (
            not isinstance(event["retryable"], bool)
            or not isinstance(event["error"], str)
            or not event["error"]
            or len(event["error"]) > MAX_ERROR_LENGTH
        ):
            return "task/failed has an invalid failure payload"
        if event_type == "task/completed" and not RunnerProtocolClient._valid_patches(
            event["patches"]
        ):
            return "task/completed has an invalid patch schema"
        return None

    def _consume_event(self, event: Mapping[str, Any]) -> None:
        if not isinstance(event, Mapping) or not isinstance(event.get("type"), str):
            self._fail("runner event must be an object with a type")
            return
        event_type = event["type"]
        if event_type not in EVENT_TYPES:
            self._fail(f"runner emitted unsupported event: {event_type}")
            return
        if event_type == "runner/ready":
            capabilities = event.get("capabilities")
            if set(event) != {"type", "protocol", "capabilities"} or event.get("protocol") != PROTOCOL or not isinstance(capabilities, list) or "one-task" not in capabilities or not all(isinstance(item, str) and item for item in capabilities) or len(set(capabilities)) != len(capabilities):
                self._fail("runner readiness handshake is invalid")
                return
            with self._condition:
                if self._ready:
                    self._failure = "runner emitted duplicate readiness"
                else:
                    self.capabilities = frozenset(capabilities)
                    self._call_activity.ready(self.capabilities)
                    self._ready = True
                self._condition.notify_all()
            self._record(event)
            return
        if event.get("protocol") != PROTOCOL:
            self._fail(f"{event_type} has an invalid protocol")
            return
        schema_error = self._schema_error(event)
        if schema_error is not None:
            self._fail(schema_error)
            return
        task_id, execution_id = event.get("task_id"), event.get("execution_id")
        if (
            not isinstance(task_id, str)
            or not task_id
            or not isinstance(execution_id, str)
            or not execution_id
        ):
            self._fail(f"{event_type} lacks task_id or execution_id")
            return
        with self._condition:
            binding = self._bindings.get(task_id)
            if binding is None:
                self._failure = f"runner emitted event for unknown or retired task: {task_id}"
            elif binding.execution_id != execution_id:
                self._failure = f"runner execution_id mismatch for task: {task_id}"
            elif task_id in self._terminals:
                self._failure = f"runner emitted event after terminal for {task_id}"
            elif (problem := self._call_activity.accept(event)) is not None:
                self._failure = problem
            elif event_type in TERMINAL_TYPES:
                self._terminals[task_id] = dict(event)
            self._condition.notify_all()
            accepted = self._failure is None
        if accepted:
            self._record(event)

    @staticmethod
    def _valid_patches(value: Any) -> bool:
        return isinstance(value, list) and all(
            isinstance(patch, Mapping)
            and set(patch) == {"span_id", "replacement_text"}
            and isinstance(patch["span_id"], str)
            and patch["span_id"]
            and isinstance(patch["replacement_text"], str)
            for patch in value
        )

    def _consume_line(self, raw: bytes) -> None:
        if len(raw) > self.line_limit: self._fail("runner emitted oversized JSONL record"); return
        try: event = json.loads(raw.decode("utf-8", errors="strict"))
        except (UnicodeError, ValueError, json.JSONDecodeError) as exc: self._fail(f"runner emitted invalid JSONL: {shown_error(exc)}"); return
        self._consume_event(event)

    def _read_loop(self) -> None:
        process = self.process
        if process is None or process.stdout is None: self._fail("runner stdout is unavailable"); return
        buffer = bytearray()
        read = getattr(process.stdout, "read1", process.stdout.read)
        try:
            while chunk := read(4096):
                buffer.extend(chunk)
                while (newline := buffer.find(b"\n")) >= 0:
                    line = bytes(buffer[:newline]); del buffer[:newline + 1]
                    if line: self._consume_line(line)
                    if self.failure is not None: return
                if len(buffer) > self.line_limit: self._fail("runner emitted oversized unterminated record"); return
            if buffer: self._fail("runner closed stdout with truncated JSONL record")
            elif not self._closed: self._fail("runner exited before controller closed it")
        except OSError as exc:
            if not self._closed: self._fail(f"runner stdout failed: {shown_error(exc)}")

    def _stderr_loop(self) -> None:
        process = self.process
        if process is None or process.stderr is None: return
        read = getattr(process.stderr, "read1", process.stderr.read)
        try:
            while chunk := read(4096):
                self._diagnostics.extend(chunk)
                if len(self._diagnostics) > self.diagnostic_limit: del self._diagnostics[:-self.diagnostic_limit]
        except OSError: return

    def wait_ready(self, timeout: float) -> frozenset[str]:
        self.start(); deadline = time.monotonic() + timeout
        with self._condition:
            while not self._ready and self._failure is None and not self._closed:
                remaining = deadline - time.monotonic()
                if remaining <= 0: raise RunnerProtocolError("timed out waiting for runner/ready")
                self._condition.wait(remaining)
            if self._failure: raise RunnerProtocolError(self._failure)
            if self._closed: raise RunnerProtocolError("runner closed before readiness")
            return self.capabilities

    def _send(self, value: Mapping[str, Any]) -> None:
        raw = _canonical_line(value)
        if len(raw) > self.line_limit: raise RunnerProtocolError("controller request exceeds JSONL line limit")
        process = self.process
        if process is None or process.stdin is None: raise RunnerProtocolError("runner is not started")
        with self._write_lock:
            try: process.stdin.write(raw); process.stdin.flush()
            except OSError as exc: raise RunnerProtocolError(f"cannot write to runner: {shown_error(exc)}") from exc

    def submit_task(self, binding: TaskBinding, packet: Mapping[str, Any]) -> None:
        if "one-task" not in self.capabilities: raise RunnerProtocolError("runner did not advertise one-task")
        with self._condition:
            if binding.task_id in self._bindings or binding.task_id in self._retired_ids: raise RunnerProtocolError(f"task ID is active or retired: {binding.task_id}")
            self._bindings[binding.task_id] = binding
        value: dict[str, Any] = {"type": "task/start", "protocol": PROTOCOL, "execution_id": binding.execution_id, "task_id": binding.task_id, "packet": dict(packet)}
        try: self._send(value)
        except Exception:
            with self._condition:
                self._bindings.pop(binding.task_id, None)
            raise

    def cancel(self, task_id: str) -> None:
        with self._condition:
            binding = self._bindings.get(task_id)
            if binding is None: raise RunnerProtocolError(f"cannot cancel unknown or retired task: {task_id}")
        self._send({"type": "task/cancel", "protocol": PROTOCOL, "execution_id": binding.execution_id, "task_id": task_id})

    def wait_task(
        self,
        task_id: str,
        timeout: float,
        *,
        on_wait: Callable[[], Any] | None = None,
    ) -> dict[str, Any]:
        if on_wait is not None and not callable(on_wait):
            raise TypeError("on_wait must be callable")
        deadline = time.monotonic() + timeout
        callback_at = time.monotonic() + WAIT_CALLBACK_INTERVAL
        while True:
            with self._condition:
                if task_id not in self._bindings:
                    raise RunnerProtocolError(f"unknown or retired task: {task_id}")
                if self._failure:
                    raise RunnerProtocolError(self._failure)
                if self._closed:
                    raise RunnerProtocolError(
                        f"runner closed before terminal event: {task_id}"
                    )
                terminal = self._terminals.pop(task_id, None)
                if terminal is not None:
                    self._bindings.pop(task_id)
                    self._retire(task_id)
                    return terminal
                now = time.monotonic()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise RunnerProtocolError(
                        f"timed out waiting for terminal event: {task_id}"
                    )
                wait_for = remaining
                if on_wait is not None:
                    wait_for = min(wait_for, max(0.0, callback_at - now))
                self._condition.wait(wait_for)
            if on_wait is not None and time.monotonic() >= callback_at:
                on_wait()
                callback_at = time.monotonic() + WAIT_CALLBACK_INTERVAL

    def diagnostics(self) -> str:
        return bytes(self._diagnostics).decode("utf-8", errors="replace")

    def close(self, timeout: float = 5.0) -> None:
        with self._cleanup_lock:
            with self._condition:
                if self._cleanup_proven:
                    return
                graceful = (
                    not self._closed and self._ready and self._failure is None
                    and not self._bindings
                    and (not self._call_activity.supported or self._call_activity.state == "idle")
                )
                if self._failure is None and (not self._ready or self._bindings):
                    self._failure = "runner closed with unfinished protocol work"
                self._closed = True
                self._condition.notify_all()
            child = self._owned_child
            if child is None:
                with self._condition:
                    self._tree_absent = True
                    self._cleanup_proven = True
                return
            report = runner_cleanup.close_runner(
                child,
                (self._reader, self._stderr_reader),
                timeout=timeout,
                tree_already_absent=self._tree_absent,
                graceful=graceful,
            )
            with self._condition:
                self._tree_absent = self._tree_absent or report.tree_absent
                self._cleanup_findings = tuple(
                    dict.fromkeys((*self._cleanup_findings, *report.problems))
                )
                self._cleanup_proven = (
                    self._tree_absent
                    and report.threads_stopped
                    and report.streams_closed
                )
                if report.normal_close_error is not None and self._failure is None:
                    self._failure = report.normal_close_error
            if report.interrupt is not None:
                if report.problems:
                    report.interrupt.add_note(
                        "runner cleanup findings: " + "; ".join(report.problems)
                    )
                raise report.interrupt.with_traceback(report.interrupt.__traceback__)
            if not self._cleanup_proven:
                problems = list(report.problems)
                if not self._tree_absent:
                    problems.append("runner process tree absence is unproven")
                if not report.threads_stopped:
                    problems.append("runner reader-thread exit is unproven")
                if not report.streams_closed:
                    problems.append("runner stream closure is unproven")
                raise RunnerProtocolError("; ".join(dict.fromkeys(problems)))
            if report.normal_close_error is not None:
                raise RunnerProtocolError(report.normal_close_error)
