"""Bounded top-level function fragments for kaizen_components.fleet.control_http."""

from __future__ import annotations

from typing import Any, Callable

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from ...paths import shown_error
from ..control_http_support import (
    BaseHTTPRequestHandler,
    ControlService,
    KaizenDenied,
    _CONTENTION_CODES,
    _LOOPBACK_HOSTS,
    _MAX_BODY_BYTES,
    _MAX_DRAIN_BYTES,
    _WILDCARD_HOSTS,
    datetime,
    http,
    json,
    parse_qs,
    quote,
    timezone,
    urllib,
    urlsplit,
)
def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
def assert_bind_allowed(host: str, tailnet_probe: Callable[[], bool]) -> None:
    """Pure guard, run BEFORE binding. Loopback (127.0.0.1/::1/localhost) is always allowed
    with no network. A wildcard (""/0.0.0.0/::) is always refused (a control port must never be exposed
    on every interface). Any other host requires ``tailnet_probe()`` True, a non-loopback control bind
    is legitimate only on the tailnet, never a bare public interface."""
    normalized = (host or "").strip().lower()
    if normalized in _LOOPBACK_HOSTS:
        return
    if normalized in _WILDCARD_HOSTS:
        raise KaizenDenied(
            "DENIED_CONTROL_BIND_WILDCARD",
            {"host": host, "required_action": word('runtime.fleet.required_action.bind_local_control_tailnet')},
            exit_code=2,
        )
    if not tailnet_probe():
        raise KaizenDenied(
            "DENIED_CONTROL_BIND_OFF_TAILNET",
            {"host": host, "required_action": word('runtime.fleet.required_action.bind_tailnet_interface_join')},
            exit_code=2,
        )
def _make_handler(service: "ControlService"):
    """Build a BaseHTTPRequestHandler bound to one ControlService. log_message routes through the
    service logger (callable) so stdout/stderr stay pristine; a handler exception becomes a 500
    {code: ERROR_CONTROL_INTERNAL} and NEVER kills the server (ThreadingHTTPServer would otherwise log a
    traceback)."""

    class _ControlHandler(BaseHTTPRequestHandler):
        # A short protocol version keeps connection handling simple; the client reads Content-Length.
        protocol_version = "HTTP/1.1"

        # Set TCP_NODELAY on every accepted connection. socketserver leaves Nagle ENABLED by default
        # and BaseHTTPRequestHandler writes unbuffered (wbufsize = 0), so each response leaves as two
        # segments, the flushed header block, then the body. Nagle withholds that second segment
        # until the first is acknowledged, and the peer's delayed-ACK timer sits on the acknowledgment,
        # adding a fixed ~40 ms to EVERY request. Measured live over the tailnet: a wired peer with a
        # 1.7 ms round trip saw a 43 ms request floor with only a 5 ms spread (a network cause would
        # scatter), while six parallel clients reached 136 writes/s (~7 ms each) because their stalls
        # overlapped, proving the delay was per-connection waiting, never server processing.
        disable_nagle_algorithm = True

        def handle(self) -> None:
            # A peer that drops a keep-alive socket with a RST rather than a graceful close (Windows
            # PowerShell's HTTP client does exactly this after its last request) raises inside
            # handle_one_request, OUTSIDE the do_GET/do_POST try-blocks, so socketserver would print an
            # unhandled traceback to the daemon's stderr for an entirely normal disconnect. Swallow the
            # disconnect family here: the request either completed or the peer is gone, and neither case
            # is actionable. Proven live over the tailnet exercise (WinError 10054).
            try:
                super().handle()
            except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
                self.close_connection = True

        def log_message(self, format: str, *args: Any) -> None:  # noqa: N802 (stdlib override name)
            service._log("control-http " + (format % args))

        def _send(self, status: int, payload: dict[str, Any]) -> None:
            # ALWAYS explicit utf-8 encode, never rely on the default encoding (Windows cp1252 GOTCHA
            # g_20260708084954: a default-encoded emit corrupts non-ASCII and can raise).
            data = json_text(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _gone(self, error: BaseException) -> bool:
            """True when the peer vanished mid-response. Answering a dead socket is impossible, and
            attempting it logs a misleading 500 for what is only a client that walked away (a long-poll
            timing out, or an operator interrupting a run)."""
            if isinstance(error, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
                self.close_connection = True
                return True
            return False

        def do_GET(self) -> None:  # noqa: N802 (stdlib handler name)
            try:
                split = urlsplit(self.path)
                status, payload = service.handle_get(split.path, parse_qs(split.query))
                self._send(status, payload)
            except KaizenDenied as denied:
                self._send(_status_for_code(denied.code), denied.payload())
            except Exception as error:  # noqa: BLE001 (a handler bug is a 500, never a server crash)
                if self._gone(error):
                    return
                self._send(500, {"status": "ERROR", "code": "ERROR_CONTROL_INTERNAL", "message": shown_error(error)})

        def do_POST(self) -> None:  # noqa: N802 (stdlib handler name)
            try:
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except (TypeError, ValueError):
                    self._send(400, {"status": "DENIED", "code": "DENIED_CONTROL_MALFORMED",
                                     "required_action": word('runtime.fleet.required_action.content_length_non_negative')})
                    return
                if length < 0:
                    self._send(400, {"status": "DENIED", "code": "DENIED_CONTROL_MALFORMED",
                                     "required_action": word('runtime.fleet.required_action.content_length_non_negative')})
                    return
                if length > _MAX_BODY_BYTES:
                    # DRAIN the in-flight body (bounded) BEFORE responding: the client is still writing;
                    # responding without reading resets its send mid-write (WinError 10053 flake) and it
                    # may never see the 413. A hostile huge Content-Length is drained only up to the cap,
                    # then the connection closes rather than reading forever.
                    remaining = min(length, _MAX_DRAIN_BYTES)
                    while remaining > 0:
                        chunk = self.rfile.read(min(65536, remaining))
                        if not chunk:
                            break
                        remaining -= len(chunk)
                    self.close_connection = True
                    self._send(413, {"status": "DENIED", "code": "DENIED_CONTROL_BODY_TOO_LARGE",
                                     "max_bytes": _MAX_BODY_BYTES})
                    return
                raw = self.rfile.read(length) if length > 0 else b""
                try:
                    wire = json.loads(raw.decode("utf-8")) if raw else {}
                except (ValueError, UnicodeDecodeError):
                    self._send(400, {"status": "DENIED", "code": "DENIED_CONTROL_MALFORMED",
                                     "required_action": word('runtime.fleet.required_action.send_json_body')})
                    return
                split = urlsplit(self.path)
                status, payload = service.handle_post(split.path, wire)
                self._send(status, payload)
            except KaizenDenied as denied:
                self._send(_status_for_code(denied.code), denied.payload())
            except Exception as error:  # noqa: BLE001 (a handler bug is a 500, never a server crash)
                if self._gone(error):
                    return
                self._send(500, {"status": "ERROR", "code": "ERROR_CONTROL_INTERNAL", "message": shown_error(error)})

    return _ControlHandler
def _status_for_code(code: str | None) -> int:
    """Map a denial code to its HTTP status: contention -> 409, ERROR_* -> 500, any other DENIED -> 400."""
    if code in _CONTENTION_CODES:
        return 409
    if code and code.startswith("ERROR_"):
        return 500
    return 400
def _split_bind(bind: str) -> tuple[str, int]:
    """Split ``host:port`` or bracketed IPv6; bare hosts, including IPv6, use port 0."""
    text = (bind or "").strip()
    if text.startswith("["):
        close = text.find("]")
        if close > 0:
            host, suffix = text[1:close], text[close + 1:]
            if not suffix:
                return host, 0
            if suffix.startswith(":"):
                try:
                    return host, int(suffix[1:])
                except ValueError:
                    return text, 0
        return text, 0
    if text.count(":") > 1:
        return text, 0
    if ":" in text:
        host, port = text.rsplit(":", 1)
        try:
            return host, int(port)
        except ValueError:
            return text, 0
    return text, 0
def _route_of(path: str) -> str:
    """Normalize URL path to route key (strip query + trailing slash, empty -> "/"); routing depends on it."""
    return urlsplit(path).path.rstrip("/") or "/"
def _parse_cursor(cursor: str) -> tuple[str, str] | None:
    if not cursor or "|" not in cursor:
        return None
    created_at, _, row_id = cursor.partition("|")
    return created_at, row_id
def _first(query: dict[str, list[str]], key: str, default: str) -> str:
    values = query.get(key)
    return values[0] if values else default
def _float_arg(value: str, default: float) -> float:
    try:
        return float(value)
    except (ValueError, TypeError):
        return default
def probe(base_url: str, timeout: float = 5.0) -> dict[str, Any]:
    """GET /v1/probe (unsigned health)."""
    return _get(base_url, "/v1/probe", timeout)
def get_events(base_url: str, since: str = "", wait: float = 0, timeout: float = 30.0) -> dict[str, Any]:
    """GET /v1/events?since=&wait= (unsigned read; long-poll when wait>0)."""
    path = f"/v1/events?since={quote(since)}&wait={wait}"
    return _get(base_url, path, timeout)
def post(base_url: str, path: str, body: Any, origin_node: str, timeout: float = 5.0) -> dict[str, Any]:
    """POST a plain-JSON mutating control request carrying ``origin_node`` for attribution (the
    tailnet is the trust boundary, so no envelopes). On an HTTPError the JSON body is READ and PARSED
    (denials are structured payloads, not raw exceptions), so the caller always gets a dict."""
    wire = dict(body) if isinstance(body, dict) else {}
    wire["origin_node"] = origin_node
    return _post(base_url, path, wire, timeout)
def _get(base_url: str, path: str, timeout: float) -> dict[str, Any]:
    request = urllib.request.Request(base_url.rstrip("/") + path, method="GET")
    return _send(request, timeout)
def _post(base_url: str, path: str, wire: Any, timeout: float) -> dict[str, Any]:
    data = json_text(wire).encode("utf-8")
    request = urllib.request.Request(
        base_url.rstrip("/") + path,
        data=data,
        method="POST",
        headers={"Content-Type": "application/json; charset=utf-8"},
    )
    return _send(request, timeout)
def _send(request: urllib.request.Request, timeout: float) -> dict[str, Any]:
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        # A DENIED/ERROR body is structured JSON on the error stream, read + parse it so the caller
        # sees {status: DENIED, code: ...} rather than an exception.
        try:
            return json.loads(error.read().decode("utf-8"))
        except (ValueError, OSError, http.client.HTTPException):
            return {"status": "ERROR", "code": "ERROR_CONTROL_HTTP", "http_status": error.code}
