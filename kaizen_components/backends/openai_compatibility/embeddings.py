"""Bounded OpenAICompatClient class fragment."""

from __future__ import annotations

from typing import Any, Callable, Iterator, TYPE_CHECKING

from kaizen_components.json_text import json_text
from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

from kaizen_components.language_text import word
from kaizen_components.paths import shown_error

from ..openai_compat_support import (
    STREAM_FRAME_CHECKPOINT,
    STREAM_POLL_INTERVAL_SECONDS,
    KaizenDenied,
    WireObserver,
    _CallbackFailure,
    http_open,
    json,
    socket,
    time,
    urllib,
)

if TYPE_CHECKING:
    from kaizen_components.backends.openai_compat_shared import OpenAICompatClientShared
else:
    OpenAICompatClientShared = object


def _backend_denial(code, fields, *, exit_code):
    """Preserve canonical fields and project only explicitly owned human recipes."""
    canonical = {name: value.canonical if isinstance(value, display.Message) else value
                 for name, value in fields.items()}
    return attach_denial(KaizenDenied(code, canonical, exit_code=exit_code),
                         reason=fields.get('reason'), required_action=fields.get('required_action'))


class OpenAICompatEmbeddings(OpenAICompatClientShared):
    _STREAM_LINE_MAX_BYTES = 1024 * 1024
    _BODY_MAX_BYTES = 32 * 1024 * 1024
    _THINKING_MAX_BYTES = 1024 * 1024
    _TOOL_CALL_MAX_COUNT = 64
    _TOOL_CALL_ID_MAX_BYTES = 256
    _TOOL_NAME_MAX_BYTES = 256
    _TOOL_ARGUMENTS_MAX_BYTES = 256 * 1024

    def __init__(self, base_url: str, *, api_key: str | None = None, timeout: float = 60.0) -> None:
        """Base_url trailing slash stripped; timeout seconds."""
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    @staticmethod
    def _capture_gap(reason: str, limit: int, observed_at_least: int = 0) -> bytes:
        """Return one bounded canonical descriptor when complete provider bytes are unavailable."""
        return json_text({
                "capture_gap": {
                    "limit_bytes": limit,
                    "observed_bytes_at_least": observed_at_least,
                    "reason": reason,
                },
            }, sort_keys=True, separators=(",", ":")).encode("utf-8")

    @staticmethod
    def _observe(observer: WireObserver | None, kind: str, payload: bytes) -> None:
        """Invoke the required wire observer without interpreting or changing exact bytes."""
        if observer is not None:
            observer(kind, payload)

    @staticmethod
    def _observe_in_stream(observer: WireObserver | None, kind: str, payload: bytes) -> None:
        """Distinguish callback failures from transport failures until the outer stream boundary."""
        try:
            OpenAICompatEmbeddings._observe(observer, kind, payload)
        except Exception as error:
            raise _CallbackFailure(error) from error

    @staticmethod
    def _emit_delta(on_delta: Callable[[str], None], fragment: str) -> None:
        """Keep interrupt/persistence failures distinct from transport failures."""
        try:
            on_delta(fragment)
        except Exception as error:
            raise _CallbackFailure(error) from error

    @staticmethod
    def _check_stream_frame(on_delta: Callable[[str], None]) -> None:
        """Run an optional transport-frame checkpoint without emitting a display delta."""
        checkpoint = getattr(on_delta, STREAM_FRAME_CHECKPOINT, None)
        if not callable(checkpoint):
            return
        try:
            checkpoint()
        except Exception as error:
            raise _CallbackFailure(error) from error

    @staticmethod
    def _response_socket_io(response: Any) -> socket.SocketIO | None:
        """Return the response's real raw SocketIO for cancellation-cadence polling, or None."""
        raw = getattr(getattr(response, "fp", None), "raw", None)
        if isinstance(raw, socket.SocketIO) and isinstance(getattr(raw, "_sock", None), socket.socket):
            return raw
        return None

    def _blocking_lines(self, response: Any) -> Iterator[bytes]:
        """The blocking stream read: one blocking readline per line, bounded by the client timeout."""
        while True:
            raw = response.readline(self._STREAM_LINE_MAX_BYTES + 1)
            if not raw:
                return
            yield raw

    def _stream_lines(self, response: Any, on_delta: Callable[[str], None]) -> Iterator[bytes]:
        """Yield raw stream lines, polling the frame checkpoint on a bounded cadence during silence.

        Without an attached checkpoint (or on a transport without a reachable socket) this is the
        plain blocking read bounded by the client timeout. With one, the socket timeout is shortened
        so a silent stream re-checks cancellation at least every STREAM_POLL_INTERVAL_SECONDS while
        consecutive silence stays bounded by ``self.timeout`` exactly as before (the timeout that
        trips after ``self.timeout`` of silence propagates unchanged).
        """
        checkpoint_present = callable(getattr(on_delta, STREAM_FRAME_CHECKPOINT, None))
        read1: Callable[[int], bytes] | None = getattr(response, "read1", None)
        raw_io = self._response_socket_io(response) if checkpoint_present and callable(read1) else None
        interval = min(STREAM_POLL_INTERVAL_SECONDS, self.timeout)
        if raw_io is not None:
            try:
                raw_io._sock.settimeout(interval)  # noqa: SLF001 (the owned stream's live socket)  # pyright: ignore[reportAttributeAccessIssue]
            except OSError:
                raw_io = None
        if raw_io is None or read1 is None:
            yield from self._blocking_lines(response)
            return
        carry = bytearray()
        silence_started = time.monotonic()
        last_poll = silence_started
        while True:
            newline = carry.find(b"\n")
            while newline >= 0:
                line = bytes(carry[:newline + 1])
                del carry[:newline + 1]
                yield line
                newline = carry.find(b"\n")
            if len(carry) > self._STREAM_LINE_MAX_BYTES:
                # The consumer terminates an overlong line exactly as the readline path would.
                yield bytes(carry)
                carry.clear()
            try:
                chunk = read1(65536)
            except TimeoutError:
                # The timed-out recv consumed nothing, but SocketIO latches itself unreadable after
                # any timeout; clearing the latch resumes the same buffered stream safely for the
                # next bounded read of this deliberate poll cadence.
                raw_io._timeout_occurred = False  # noqa: SLF001 (documented CPython latch)  # pyright: ignore[reportAttributeAccessIssue]
                self._check_stream_frame(on_delta)
                last_poll = time.monotonic()
                if last_poll - silence_started >= self.timeout:
                    raise
                continue
            if not chunk:
                if carry:
                    yield bytes(carry)
                return
            carry += chunk
            silence_started = time.monotonic()
            # A trickle of partial-line bytes must not starve cancellation between line checkpoints.
            if silence_started - last_poll >= interval:
                self._check_stream_frame(on_delta)
                last_poll = time.monotonic()

    def _http_error_detail(
        self,
        error: urllib.error.HTTPError,
        observer: WireObserver | None,
    ) -> bytes:
        """Capture one complete bounded HTTP error body or an explicit missing/read/size gap."""
        if not error.fp:
            self._observe(
                observer,
                "capture_gap",
                self._capture_gap("http_error_body_missing", self._BODY_MAX_BYTES),
            )
            return b""
        try:
            detail = error.read(self._BODY_MAX_BYTES + 1)
        except Exception:
            self._observe(
                observer,
                "capture_gap",
                self._capture_gap("http_error_body_read_failed", self._BODY_MAX_BYTES),
            )
            return b""
        if not detail:
            self._observe(
                observer,
                "capture_gap",
                self._capture_gap("http_error_body_missing", self._BODY_MAX_BYTES),
            )
        elif len(detail) > self._BODY_MAX_BYTES:
            self._observe(
                observer,
                "capture_gap",
                self._capture_gap(
                    "http_error_body_limit_exceeded",
                    self._BODY_MAX_BYTES,
                    len(detail),
                ),
            )
        else:
            self._observe(observer, "http_error", detail)
        return detail[:self._BODY_MAX_BYTES]

    def _post(
        self,
        path: str,
        payload: dict[str, Any],
        *,
        wire_observer: WireObserver | None = None,
    ) -> dict[str, Any]:
        """Returns parsed JSON dict; DENIED_BACKEND_HTTP on 4xx/5xx post-retry, DENIED_BACKEND_UNAVAILABLE on transport failure."""
        data = json_text(payload).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(self.base_url + path, data=data, headers=headers)
        try:
            with http_open(req, timeout=self.timeout) as response:
                raw = response.read(self._BODY_MAX_BYTES + 1)
        except urllib.error.HTTPError as error:
            detail = self._http_error_detail(error, wire_observer).decode("utf-8", "replace")
            raise KaizenDenied(
                "DENIED_BACKEND_HTTP",
                {
                    "base_url": self.base_url,
                    "path": path,
                    "http_status": error.code,
                    "reason": detail[:500],
                    "required_action": word('core.manage.provider.http_failure'),
                },
                exit_code=2,
            ) from error
        except Exception as error:  # noqa: BLE001 (any transport failure means "unreachable")
            self._observe(
                wire_observer,
                "capture_gap",
                self._capture_gap("response_body_read_failed", self._BODY_MAX_BYTES),
            )
            raise KaizenDenied(
                "DENIED_BACKEND_UNAVAILABLE",
                {
                    "base_url": self.base_url,
                    "reason": shown_error(error),
                    "required_action": word('core.manage.provider.unavailable'),
                },
                exit_code=2,
            ) from error
        if len(raw) > self._BODY_MAX_BYTES:
            self._observe(
                wire_observer,
                "capture_gap",
                self._capture_gap("response_body_limit_exceeded", self._BODY_MAX_BYTES, len(raw)),
            )
            raise self._malformed(path, display.text('core.manage.backend_messages.response.limit'))
        self._observe(wire_observer, "response", raw)
        try:
            response = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise self._malformed(path, display.text('core.manage.backend_messages.response.json')) from error
        if not isinstance(response, dict):
            raise self._malformed(path, display.text('core.manage.backend_messages.response.object'))
        return response

    def _malformed(self, path: str, detail: str | display.Message) -> KaizenDenied:
        return _backend_denial(
            "DENIED_BACKEND_MALFORMED",
            {
                "base_url": self.base_url,
                "path": path,
                "reason": detail,
                "required_action": display.text('core.manage.backend_messages.response.action'),
            },
            exit_code=2,
        )

    @staticmethod
    def _validated_response_model(payload: dict[str, Any], selected_model: str) -> str:
        """Accept an absent provider identity, but fail closed on every present non-exact value."""

        if "model" not in payload:
            return selected_model
        response_model = payload["model"]
        if not isinstance(response_model, str) or response_model != selected_model:
            raise _backend_denial(
                "DENIED_MODEL_MISMATCH",
                {
                    "required_action": display.text('core.manage.backend_messages.response.model'),
                },
                exit_code=2,
            )
        return response_model

    def _normalized_thinking(self, message: dict[str, Any], path: str) -> str:
        """Return one bounded reasoning channel without merging it into completion text."""

        values = [message.get(key) for key in ("reasoning", "reasoning_content", "thinking")]
        present = [value for value in values if value is not None]
        if not present:
            return ""
        if len(present) != 1 or not isinstance(present[0], str):
            raise self._malformed(path, display.text('core.manage.backend_messages.reasoning.type'))
        thinking = present[0]
        if len(thinking.encode("utf-8")) > self._THINKING_MAX_BYTES:
            raise self._malformed(path, display.text('core.manage.backend_messages.reasoning.limit'))
        return thinking

    def _normalized_tool_calls(self, message: dict[str, Any], path: str) -> list[dict[str, Any]]:
        """Validate native function calls while leaving their arguments untrusted for ToolGateway."""

        value = message.get("tool_calls")
        if value is None:
            return []
        if not isinstance(value, list) or len(value) > self._TOOL_CALL_MAX_COUNT:
            raise self._malformed(path, "tool_calls must be a bounded list")
        normalized: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for item in value:
            if not isinstance(item, dict) or item.get("type") not in (None, "function"):
                raise self._malformed(path, "tool call must be a function object")
            call_id = item.get("id")
            function = item.get("function")
            if not isinstance(call_id, str) or not call_id or call_id in seen_ids \
                    or len(call_id.encode("utf-8")) > self._TOOL_CALL_ID_MAX_BYTES:
                raise self._malformed(path, "tool call id is invalid or duplicated")
            if not isinstance(function, dict):
                raise self._malformed(path, "tool call function is missing")
            name = function.get("name")
            arguments = function.get("arguments")
            if not isinstance(name, str) or not name \
                    or len(name.encode("utf-8")) > self._TOOL_NAME_MAX_BYTES:
                raise self._malformed(path, "tool call name is invalid")
            if not isinstance(arguments, str) \
                    or len(arguments.encode("utf-8")) > self._TOOL_ARGUMENTS_MAX_BYTES:
                raise self._malformed(path, "tool call arguments are invalid or oversized")
            try:
                parsed_arguments = json.loads(arguments)
            except (TypeError, ValueError) as error:
                raise self._malformed(path, "tool call arguments are not JSON") from error
            if not isinstance(parsed_arguments, dict):
                raise self._malformed(path, "tool call arguments must decode to an object")
            seen_ids.add(call_id)
            normalized.append({
                "id": call_id,
                "type": "function",
                "function": {"name": name, "arguments": arguments},
            })
        return normalized

    def embeddings(self, texts: list[str], model: str) -> list[list[float]]:
        """Order-preserving one-vector-per-text; raises _malformed on wrong data/embedding shape; element type unchecked."""
        resp = self._post("/embeddings", {"model": model, "input": texts})
        data = resp.get("data") if isinstance(resp, dict) else None
        if not isinstance(data, list):
            raise self._malformed("/embeddings", "missing 'data' list in response")
        vectors: list[list[float]] = []
        for item in data:
            if not isinstance(item, dict) or not isinstance(item.get("embedding"), list):
                raise self._malformed("/embeddings", "item without an 'embedding' list in response data")
            vector = item["embedding"]
            if not all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in vector):
                raise self._malformed("/embeddings", "embedding values must be numeric")
            vectors.append([float(value) for value in vector])
        return vectors
