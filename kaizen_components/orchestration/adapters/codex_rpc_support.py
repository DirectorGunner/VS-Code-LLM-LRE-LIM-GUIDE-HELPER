"""Bounded JSON-RPC transport support for Codex app-server."""

from kaizen_components.json_text import json_text
from .codex_protocol_support import (
    Any,
    Callable,
    CodexAdapterError,
    MAX_RPC_LINE_BYTES,
    Mapping,
    _public_value,
    children,
    json,
    threading,
)
from .codex_lease_support import _as_response_body

class _JsonRpcClient:
    """Newline-delimited JSON-RPC 2.0 over an OwnedChild's stdio. One reader thread drains child
    stdout: id-correlated results wake per-request waiters; notifications dispatch to a callback;
    server->client requests are answered by an answerer callback (unknown ones get a safe default).

    stdin/stdout are utf-8/errors=replace (children.spawn_owned already set that on the child), so a
    stray byte can never crash the reader. All logging goes to the injected logger, never stdout."""

    def __init__(
        self,
        child: children.OwnedChild,
        *,
        on_notification: Callable[[str, dict[str, Any]], None],
        on_server_request: Callable[[int | str, str, dict[str, Any]], dict[str, Any]],
        on_wire: Callable[[str, bytes, Mapping[str, Any] | None, str | None], None] | None = None,
        on_gap: Callable[[str], None] | None = None,
        on_disconnect: Callable[[], None] | None = None,
        logger: Callable[[str], None],
        request_timeout: float = 30.0,
    ) -> None:
        self._child = child
        self._proc = child.process
        self._on_notification = on_notification
        self._on_server_request = on_server_request
        self._on_wire = on_wire
        self._on_gap = on_gap
        self._on_disconnect = on_disconnect
        self._log = logger
        self._timeout = request_timeout
        self._next_id = 1
        self._id_lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._pending: dict[int, threading.Event] = {}
        self._results: dict[int, dict[str, Any]] = {}
        self._pending_lock = threading.Lock()
        self._closed = threading.Event()
        self._reader = threading.Thread(target=self._read_loop, name="codex-rpc-reader", daemon=True)

    def start(self) -> None:
        self._reader.start()

    def _read_loop(self) -> None:
        stdout_text = self._proc.stdout
        stdout = getattr(stdout_text, "buffer", stdout_text)
        if stdout is None:
            return
        try:
            while True:
                line_limit = _public_value("MAX_RPC_LINE_BYTES", MAX_RPC_LINE_BYTES)
                line = stdout.readline(line_limit + 1)
                if line in ("", b""):
                    break
                if self._closed.is_set():
                    break
                raw = line if isinstance(line, bytes) else line.encode("utf-8")
                if len(raw) > line_limit:
                    if self._on_wire is not None:
                        self._on_wire("inbound_limit_prefix", raw, None, "rpc_line_limit_exceeded")
                    if self._on_gap is not None:
                        self._on_gap("rpc_line_limit_exceeded")
                    break
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    message = json.loads(stripped)
                except (ValueError, UnicodeDecodeError):
                    if self._on_wire is not None:
                        self._on_wire("inbound", raw, None, None)
                    break
                if not isinstance(message, dict):
                    if self._on_wire is not None:
                        self._on_wire("inbound", raw, None, None)
                    break
                if self._on_wire is not None:
                    self._on_wire("inbound", raw, message, None)
                self._dispatch(message)
        except (ValueError, OSError, CodexAdapterError) as error:
            # Child stream closed/broke -> stop cleanly. Never raise past the reader thread.
            if isinstance(error, CodexAdapterError):
                self._log(f"rpc: provider capture failed ({error.code})")
            try:
                self._child.kill_tree()
            except Exception:
                pass
        finally:
            # Wake every waiter so no request hangs after the child dies.
            with self._pending_lock:
                for event in self._pending.values():
                    event.set()
            if self._on_disconnect is not None:
                try:
                    self._on_disconnect()
                except Exception as error:  # noqa: BLE001 (disconnect reporting cannot kill reader cleanup)
                    self._log(f"rpc: disconnect callback error ({type(error).__name__})")

    def _dispatch(self, message: dict[str, Any]) -> None:
        has_method = "method" in message
        has_id = "id" in message and message["id"] is not None
        if has_method and has_id:
            # Server -> client REQUEST: answer by id (unknown methods get a safe default).
            method = message.get("method")
            params = message.get("params")
            request_id = message["id"]
            # JSON-RPC names a request by a string or a number.
            if not isinstance(method, str) or not isinstance(params, Mapping) or not isinstance(request_id, (int, str)):
                self._send({
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32600, "message": "malformed server request"},
                })
                return
            self._answer_server_request(request_id, method, dict(params))
            return
        if has_method:
            # Notification.
            method = message.get("method")
            params = message.get("params")
            if not isinstance(method, str) or not isinstance(params, Mapping):
                self._log("rpc: dropped malformed notification")
                return
            try:
                self._on_notification(method, dict(params))
            except Exception as error:  # noqa: BLE001 (a handler bug must not kill the reader)
                self._log(f"rpc: notification handler error ({type(error).__name__})")
            return
        if has_id:
            # Response to one of our requests.
            self._deliver_result(message)

    def _answer_server_request(self, request_id: int | str, method: str, params: dict[str, Any]) -> None:
        try:
            result = self._on_server_request(request_id, method, params)
        except Exception as error:  # noqa: BLE001 (never crash the reader over an answerer bug)
            self._log(f"rpc: server-request answerer error for {method} ({type(error).__name__})")
            result = {"error": {"code": -32603, "message": "internal answerer error"}}
        self._send(
            {"jsonrpc": "2.0", "id": request_id, **_as_response_body(result)},
            context_method=method,
        )

    def _deliver_result(self, message: dict[str, Any]) -> None:
        req_id = message["id"]
        if not isinstance(req_id, int):
            return
        with self._pending_lock:
            event = self._pending.get(req_id)
            if event is None:
                return
            self._results[req_id] = message
            event.set()

    def request(self, method: str, params: dict[str, Any] | None = None, *, timeout: float | None = None) -> dict[str, Any]:
        """Send a client request, block for the id-correlated result. Raises TimeoutError on the
        per-request deadline and RuntimeError if the child died before answering."""
        with self._id_lock:
            req_id = self._next_id
            self._next_id += 1
        event = threading.Event()
        with self._pending_lock:
            self._pending[req_id] = event
        try:
            self._send({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {}})
        except Exception:
            with self._pending_lock:
                self._pending.pop(req_id, None)
            raise
        if not event.wait(timeout if timeout is not None else self._timeout):
            with self._pending_lock:
                self._pending.pop(req_id, None)
            raise TimeoutError(f"codex rpc request timed out: {method}")
        with self._pending_lock:
            self._pending.pop(req_id, None)
            message = self._results.pop(req_id, None)
        if message is None:
            raise RuntimeError(f"codex rpc child closed before answering: {method}")
        if "error" in message:
            raise RuntimeError(f"codex rpc error for {method}")
        return message.get("result") or {}

    def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        """Send a client notification (no id, no reply expected): e.g. ``initialized``."""
        body: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            body["params"] = params
        self._send(body)

    def _send(self, body: dict[str, Any], *, context_method: str | None = None) -> None:
        stdin_text = self._proc.stdin
        stdin = getattr(stdin_text, "buffer", stdin_text)
        if stdin is None:
            return
        line = json_text(body) + "\n"
        raw = line.encode("utf-8")
        with self._write_lock:
            if self._on_wire is not None:
                self._on_wire("outbound", raw, body, context_method)
            try:
                stdin.write(raw if stdin is not stdin_text else line)
                stdin.flush()
            except (OSError, ValueError):
                self._log("rpc: write to child stdin failed (child gone)")

    def close(self) -> None:
        self._closed.set()



__all__ = ["_JsonRpcClient"]
