"""Bounded framed-stdio client for one owned Claude SDK worker process."""

from __future__ import annotations

import queue
import secrets
import threading
from collections.abc import Callable, Mapping
from typing import Any

from ..claude_worker_protocol import (
    MAX_FRAME_BYTES,
    WorkerProtocolError,
    decode_frame,
    encode_frame,
)
from .claude_adapter_errors import (
    ClaudeSdkAdapterError,
    DENIED_WORKER_OVERSIZE,
    DENIED_WORKER_PROTOCOL,
    WORKER_DIED,
    safe_worker_error_field,
)


class ClaudeWorkerClient:
    """Own request correlation and framed stdout handling while the provider facade owns process lifecycle."""

    def __init__(
        self,
        *,
        child_getter: Callable[[], Any],
        worker_session_id: str,
        event_handler: Callable[[Mapping[str, Any]], None],
        failure_handler: Callable[[str, Any], None],
        closed_getter: Callable[[], bool],
    ) -> None:
        """Bind narrow callbacks without taking ownership of provider or gateway state."""

        self._child_getter = child_getter
        self._worker_session_id = worker_session_id
        self._event_handler = event_handler
        self._failure_handler = failure_handler
        self._closed_getter = closed_getter
        self.write_lock = threading.RLock()
        self.pending_lock = threading.RLock()
        self.pending: dict[str, queue.Queue[dict[str, Any]]] = {}
        self._close_lock = threading.RLock()
        self._closing = False
        self._close_request_id: str | None = None
        self._close_response_received = False

    def request(
        self,
        op: str,
        *,
        body: Mapping[str, Any],
        session_id: str | None = None,
        turn_id: str | None = None,
        timeout: float,
    ) -> dict[str, Any]:
        """Send one correlated request and map timeouts or worker refusals to stable adapter denials."""

        child = self._child_getter()
        if child is None or child.poll() is not None or child.process.stdin is None:
            raise ClaudeSdkAdapterError(WORKER_DIED, required_action="restart the Claude conversation")
        request_id = "rq-" + secrets.token_hex(12)
        frame: dict[str, Any] = {"v": 1, "type": "request", "id": request_id, "op": op, "body": dict(body)}
        if session_id is not None:
            frame["session_id"] = session_id
        if turn_id is not None:
            frame["turn_id"] = turn_id
        inbox: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=1)
        with self.pending_lock:
            self.pending[request_id] = inbox
        if op == "session.close":
            with self._close_lock:
                self._closing = True
                self._close_request_id = request_id
                self._close_response_received = False
        try:
            encoded = encode_frame(frame).decode("ascii")
            with self.write_lock:
                child.process.stdin.write(encoded)
                child.process.stdin.flush()
            try:
                response = inbox.get(timeout=timeout)
            except queue.Empty as error:
                raise ClaudeSdkAdapterError(
                    DENIED_WORKER_PROTOCOL,
                    required_action="restart the unresponsive Claude worker",
                    field=f"{op}.timeout",
                ) from error
            if response.get("ok") is not True:
                raw_error = response.get("error")
                code = raw_error.get("code") if isinstance(raw_error, Mapping) else DENIED_WORKER_PROTOCOL
                field = raw_error.get("field") if isinstance(raw_error, Mapping) else None
                raise ClaudeSdkAdapterError(
                    str(code) if isinstance(code, str) else DENIED_WORKER_PROTOCOL,
                    required_action="resolve the worker refusal before retrying",
                    field=field if isinstance(field, str) else None,
                )
            result = response.get("body")
            if not isinstance(result, Mapping):
                raise ClaudeSdkAdapterError(
                    DENIED_WORKER_PROTOCOL,
                    required_action="repair worker response shape",
                )
            return dict(result)
        finally:
            with self.pending_lock:
                self.pending.pop(request_id, None)

    def send_oneway(self, op: str, *, body: Mapping[str, Any], turn_id: str | None = None) -> None:
        """Write a host response without blocking the stdout reader that consumes its ignored response."""

        child = self._child_getter()
        if child is None or child.poll() is not None or child.process.stdin is None:
            raise WorkerProtocolError(WORKER_DIED, op)
        request_id = "rq-" + secrets.token_hex(12)
        frame: dict[str, Any] = {
            "v": 1,
            "type": "request",
            "id": request_id,
            "op": op,
            "session_id": self._worker_session_id,
            "body": dict(body),
        }
        if turn_id is not None:
            frame["turn_id"] = turn_id
        encoded = encode_frame(frame).decode("ascii")
        with self.write_lock:
            child.process.stdin.write(encoded)
            child.process.stdin.flush()

    def read_stdout(self) -> None:
        """Read bounded frames and suppress the expected EOF only after the close response was observed."""

        child = self._child_getter()
        stream = child.process.stdout if child is not None else None
        if stream is None:
            self._failure_handler(DENIED_WORKER_PROTOCOL, "stdout")
            return
        try:
            while True:
                binary = getattr(stream, "buffer", None)
                if binary is not None:
                    raw_line = binary.readline(MAX_FRAME_BYTES + 2)
                    if raw_line == b"":
                        break
                    if not raw_line.endswith(b"\n") or len(raw_line) > MAX_FRAME_BYTES:
                        raise WorkerProtocolError(DENIED_WORKER_OVERSIZE, "frame")
                    try:
                        line = raw_line.decode("utf-8")
                    except UnicodeDecodeError as error:
                        raise WorkerProtocolError(field="frame.encoding") from error
                else:
                    line = stream.readline(MAX_FRAME_BYTES + 2)
                    if line == "":
                        break
                    if not line.endswith("\n") or len(line.encode("utf-8")) > MAX_FRAME_BYTES:
                        raise WorkerProtocolError(DENIED_WORKER_OVERSIZE, "frame")
                frame = decode_frame(line)
                if frame["type"] == "response":
                    with self._close_lock:
                        if self._closing and frame["id"] == self._close_request_id:
                            self._close_response_received = True
                    with self.pending_lock:
                        inbox = self.pending.get(frame["id"])
                    if inbox is not None:
                        try:
                            inbox.put_nowait(frame)
                        except queue.Full:
                            raise WorkerProtocolError(field="duplicate response")
                else:
                    self._event_handler(frame)
        except WorkerProtocolError as error:
            self._failure_handler(error.code, error.field)
            return
        except Exception:
            self._failure_handler(DENIED_WORKER_PROTOCOL, "stdout")
            return
        with self._close_lock:
            clean_close_eof = self._closing and self._close_response_received
        if not self._closed_getter() and not clean_close_eof:
            self._failure_handler(WORKER_DIED, "stdout_eof")

    def notify_failure(self, code: str, field: Any = None) -> None:
        """Fan one sanitized worker failure out to every currently pending request."""

        with self.pending_lock:
            pending = list(self.pending.values())
        safe_field = safe_worker_error_field(field)
        error_body = {"code": code, **({"field": safe_field} if safe_field is not None else {})}
        failure = {
            "v": 1,
            "type": "response",
            "id": "worker-failed",
            "ok": False,
            "error": error_body,
        }
        for inbox in pending:
            try:
                inbox.put_nowait(failure)
            except queue.Full:
                pass

    def finish_close(self) -> None:
        """Clear transient close-correlation state after the facade reaches terminal teardown."""

        with self._close_lock:
            self._closing = False
            self._close_request_id = None
            self._close_response_received = False


__all__ = ["ClaudeWorkerClient"]
