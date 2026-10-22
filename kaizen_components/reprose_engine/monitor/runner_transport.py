"""Bounded subprocess transport for one external runner speaking the JSONL protocol."""

from __future__ import annotations

import json
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any
from typing import Callable
from typing import Mapping
from typing import Sequence

from kaizen_components.paths import shown_error
from ..coordination import runner_cleanup
from ..coordination.call_activity import CAPABILITY, CallActivity, live_call_error
from ..coordination.runner_protocol import MAX_ERROR_LENGTH
from ..coordination.runner_protocol import OPTIONAL_FIELDS
from ..runners.provider_process import ProviderChild
from .controller_bounds import (
    ControllerError,
    DEFAULT_DIAGNOSTIC_LIMIT,
    DEFAULT_EVENT_LIMIT,
    DEFAULT_LINE_LIMIT,
    PROTOCOL,
)
from .controller_files import _canonical_json, _normalise_runner_command
from .runner_task_state import RunnerTaskState
from .runner_transport_control import RunnerClientControlPart


class RunnerClient(RunnerClientControlPart):
    """Bounded subprocess transport for ``reprose-runner-jsonl-v1``."""

    TERMINAL_TYPES = frozenset(
        {"task/completed", "task/interrupted", "task/failed"}
    )
    EVENT_TYPES = TERMINAL_TYPES | {
        "runner/ready",
        "task/started",
        "task/progress",
    }

    def __init__(
        self,
        command: Sequence[str],
        *,
        cwd: Path,
        on_event: Callable[[Mapping[str, Any]], None] | None = None,
        event_limit: int = DEFAULT_EVENT_LIMIT,
        line_limit: int = DEFAULT_LINE_LIMIT,
        diagnostic_limit: int = DEFAULT_DIAGNOSTIC_LIMIT,
    ) -> None:
        if event_limit < 1 or line_limit < 256 or diagnostic_limit < 256:
            raise ControllerError("runner bounds must be positive and practical")
        normalized = _normalise_runner_command(command)
        if normalized is None:
            raise ControllerError("runner command is absent")
        self.command = normalized
        self.cwd = cwd.resolve(strict=True)
        self.on_event = on_event
        self.event_limit = event_limit
        self.line_limit = line_limit
        self.diagnostic_limit = diagnostic_limit
        self.process: subprocess.Popen[bytes] | None = None
        self.capabilities: frozenset[str] = frozenset()
        self.events: deque[dict[str, Any]] = deque(maxlen=event_limit)
        self._diagnostics = bytearray()
        self._condition = threading.Condition()
        self._write_lock = threading.Lock()
        self._terminals: dict[str, dict[str, Any]] = {}
        self._bindings: dict[str, RunnerTaskState] = {}
        self._retired: deque[str] = deque(maxlen=event_limit)
        self._retired_ids: set[str] = set()
        self._failure: str | None = None
        self._ready = False
        self._call_activity = CallActivity()
        self._closed = False
        self._tree_absent = False
        self._cleanup_proven = False
        self._cleanup_findings: tuple[str, ...] = ()
        self._cleanup_lock = threading.RLock()
        self._owned_child: ProviderChild | None = None
        self._reader: threading.Thread | None = None
        self._stderr_reader: threading.Thread | None = None

    @property
    def pid(self) -> int | None:
        return self.process.pid if self.process is not None else None

    @property
    def failure(self) -> str | None:
        with self._condition:
            return self._failure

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

    def start(self) -> None:
        with self._cleanup_lock:
            with self._condition:
                if self.process is not None:
                    return
                if self._closed:
                    raise ControllerError("runner client is closed")
            try:
                def adopt(child: ProviderChild) -> None:
                    self._owned_child = child
                    self.process = child.process

                try:
                    child = runner_cleanup.spawn_runner(
                        self.command, self.cwd, handoff=adopt
                    )
                except Exception as exc:
                    raise ControllerError(f"cannot start runner: {shown_error(exc)}") from exc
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

    def _record_event(self, event: Mapping[str, Any]) -> None:
        value = dict(event)
        self.events.append(value)
        callback = self.on_event
        if callback is not None:
            try:
                callback(value)
            except Exception as exc:
                if CAPABILITY in self.capabilities:
                    self._fail(f"runner event publication failed: {type(exc).__name__}: {shown_error(exc)}")

    def _fail(self, message: str) -> None:
        with self._condition:
            if self._failure is None and not self._closed:
                self._failure = message
            self._condition.notify_all()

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
                "type", "protocol", "execution_id", "task_id", "spans_processed"
            },
            "task/completed": {
                "type", "protocol", "execution_id", "task_id", "patches"
            },
            "task/interrupted": {"type", "protocol", "execution_id", "task_id"},
            "task/failed": {
                "type", "protocol", "execution_id", "task_id", "retryable", "error"
            },
        }
        required = schemas[event_type]
        if not required <= set(event) <= required | OPTIONAL_FIELDS.get(
            event_type, frozenset()
        ):
            return f"{event_type} has an invalid event schema"
        if "live_call" in event and (problem := live_call_error(event["live_call"])):
            return problem
        if event_type == "task/progress" and (
            type(event["spans_processed"]) is not int
            or event["spans_processed"] < 0
        ):
            return "task/progress has an invalid spans_processed value"
        if event_type == "task/failed" and (
            type(event["retryable"]) is not bool
            or type(event["error"]) is not str
            or not event["error"]
            or len(event["error"]) > MAX_ERROR_LENGTH
        ):
            return "task/failed has an invalid failure payload"
        if event_type == "task/completed" and not RunnerClient._valid_patches(
            event["patches"]
        ):
            return "task/completed has an invalid patch payload"
        if (
            event_type == "task/completed"
            and "usage" in event
            and not isinstance(event["usage"], Mapping)
        ):
            return "task/completed has an invalid usage report"
        return None

    @staticmethod
    def _valid_patches(value: Any) -> bool:
        return isinstance(value, list) and all(
            isinstance(patch, Mapping)
            and set(patch) == {"span_id", "replacement_text"}
            and type(patch["span_id"]) is str
            and bool(patch["span_id"])
            and type(patch["replacement_text"]) is str
            for patch in value
        )

    def _consume_line(self, raw: bytes) -> None:
        if len(raw) > self.line_limit:
            self._fail("runner emitted an oversized JSONL record")
            return
        try:
            event = json.loads(raw.decode("utf-8", errors="strict"))
        except (RecursionError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
            self._fail(f"runner emitted invalid JSONL: {shown_error(exc)}")
            return
        if not isinstance(event, dict) or not isinstance(event.get("type"), str):
            self._fail("runner event must be an object with a type")
            return
        event_type = event["type"]
        if event_type not in self.EVENT_TYPES:
            self._fail(f"runner emitted an unsupported event: {event_type}")
            return
        if event_type == "runner/ready":
            protocol = event.get("protocol")
            capabilities = event.get("capabilities")
            if (
                set(event) != {"type", "protocol", "capabilities"}
                or protocol != PROTOCOL
                or not isinstance(capabilities, list)
                or not all(isinstance(item, str) and item for item in capabilities)
                or len(set(capabilities)) != len(capabilities)
                or "one-task" not in capabilities
            ):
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
            self._record_event(event)
            return
        if event.get("protocol") != PROTOCOL:
            self._fail(f"{event_type} has an invalid protocol")
            return
        schema_error = self._schema_error(event)
        if schema_error is not None:
            self._fail(schema_error)
            return
        task_id = event.get("task_id")
        execution_id = event.get("execution_id")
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
                if task_id in self._retired_ids and event_type in self.TERMINAL_TYPES:
                    self._failure = f"runner emitted duplicate terminal event for {task_id}"
                else:
                    self._failure = (
                        f"runner emitted event for unknown or retired task: {task_id}"
                    )
            elif binding.execution_id != execution_id:
                self._failure = f"runner execution_id mismatch for task: {task_id}"
            elif task_id in self._terminals:
                if event_type in self.TERMINAL_TYPES:
                    self._failure = f"runner emitted duplicate terminal event for {task_id}"
                else:
                    self._failure = f"runner emitted {event_type} after terminal for {task_id}"
            elif (state_error := binding.validate_nonterminal(event)) is not None:
                self._failure = state_error
            elif (problem := self._call_activity.accept(event)) is not None:
                self._failure = problem
            elif event_type in self.TERMINAL_TYPES:
                self._terminals[task_id] = dict(event)
            self._condition.notify_all()
            accepted = self._failure is None
        if accepted:
            self._record_event(event)

    def _read_loop(self) -> None:
        process = self.process
        if process is None or process.stdout is None:
            self._fail("runner stdout is unavailable")
            return
        buffer = bytearray()
        read = getattr(process.stdout, "read1", process.stdout.read)
        try:
            while True:
                chunk = read(4096)
                if not chunk:
                    break
                buffer.extend(chunk)
                while True:
                    newline = buffer.find(b"\n")
                    if newline < 0:
                        break
                    line = bytes(buffer[:newline])
                    del buffer[: newline + 1]
                    if line:
                        self._consume_line(line)
                    if self.failure is not None:
                        return
                if len(buffer) > self.line_limit:
                    self._fail("runner emitted an oversized unterminated record")
                    return
            if buffer:
                self._fail("runner closed stdout with a truncated JSONL record")
            elif not self._closed:
                self._fail("runner exited before the controller closed it")
        except OSError as exc:
            if not self._closed:
                self._fail(f"runner stdout failed: {shown_error(exc)}")

    def _stderr_loop(self) -> None:
        process = self.process
        if process is None or process.stderr is None:
            return
        read = getattr(process.stderr, "read1", process.stderr.read)
        try:
            while True:
                chunk = read(4096)
                if not chunk:
                    return
                self._diagnostics.extend(chunk)
                if len(self._diagnostics) > self.diagnostic_limit:
                    del self._diagnostics[: len(self._diagnostics) - self.diagnostic_limit]
        except OSError:
            return

    def wait_ready(self, timeout: float) -> frozenset[str]:
        self.start()
        deadline = time.monotonic() + timeout
        with self._condition:
            while not self._ready and self._failure is None and not self._closed:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise ControllerError("timed out waiting for runner/ready")
                self._condition.wait(remaining)
            if self._failure is not None:
                raise ControllerError(self._failure)
            if self._closed:
                raise ControllerError("runner closed before runner/ready")
            return self.capabilities

    def send(self, value: Mapping[str, Any]) -> None:
        process = self.process
        if process is None or process.stdin is None:
            raise ControllerError("runner is not started")
        raw = _canonical_json(dict(value))
        if len(raw) > self.line_limit:
            raise ControllerError("controller request exceeds the JSONL line limit")
        with self._write_lock:
            try:
                process.stdin.write(raw)
                process.stdin.flush()
            except OSError as exc:
                raise ControllerError(f"cannot write to runner: {shown_error(exc)}") from exc

    def submit_task(self, *, execution_id: str, task_id: str, packet: Mapping[str, Any]) -> None:
        if "one-task" not in self.capabilities:
            raise ControllerError("runner did not advertise one-task")
        if (
            type(execution_id) is not str
            or not execution_id
            or type(task_id) is not str
            or not task_id
        ):
            raise ControllerError("execution_id and task_id must be nonempty")
        with self._condition:
            if self._bindings:
                raise ControllerError("one runner task is already active")
            if task_id in self._retired_ids:
                raise ControllerError(f"task ID is retired: {task_id}")
            spans = packet.get("spans")
            if not isinstance(spans, list) or not spans:
                raise ControllerError("runner task packet must contain assigned spans")
            self._bindings[task_id] = RunnerTaskState(execution_id, len(spans))
        try:
            self.send(
                {
                    "type": "task/start",
                    "protocol": PROTOCOL,
                    "execution_id": execution_id,
                    "task_id": task_id,
                    "packet": dict(packet),
                }
            )
        except BaseException:
            with self._condition:
                self._bindings.pop(task_id, None)
            raise
