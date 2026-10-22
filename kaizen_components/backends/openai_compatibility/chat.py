"""Bounded OpenAICompatClient class fragment."""

from __future__ import annotations

from typing import Any, Callable, TYPE_CHECKING

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from kaizen_components import message_display as display
from kaizen_components.paths import shown_error

from ..openai_compat_support import (
    KaizenDenied,
    WireObserver,
    _CallbackFailure,
    http_open,
    json,
    urllib,
)

if TYPE_CHECKING:
    from kaizen_components.backends.openai_compat_shared import OpenAICompatClientShared
else:
    OpenAICompatClientShared = object


class OpenAICompatChat(OpenAICompatClientShared):

    def chat(
        self,
        messages: list[dict[str, Any]],
        model: str,
        _kaizen_wire_observer: WireObserver | None = None,
        **opts: Any,
    ) -> dict[str, Any]:
        """Non-stream single-turn preserving bounded completion, thinking, and native tool calls."""
        payload: dict[str, Any] = {**opts, "model": model, "messages": messages, "stream": False}
        resp = self._post(
            "/chat/completions",
            payload,
            wire_observer=_kaizen_wire_observer,
        )
        response_model = self._validated_response_model(resp, model)
        choices = resp.get("choices", [])
        if isinstance(choices, list) and len(choices) > 1:
            raise self._malformed("/chat/completions", display.text('core.manage.backend_messages.response.choices'))
        text = ""
        thinking = ""
        tool_calls: list[dict[str, Any]] = []
        if choices:
            first = choices[0] if isinstance(choices[0], dict) else {}
            message = first.get("message", {})
            content = message.get("content", "") if isinstance(message, dict) else ""
            text = content if isinstance(content, str) else ""
            if isinstance(message, dict):
                thinking = self._normalized_thinking(message, "/chat/completions")
                if opts.get("tools"):
                    tool_calls = self._normalized_tool_calls(message, "/chat/completions")
        usage = resp.get("usage", {})
        result = {
            "text": text,
            "usage": usage if isinstance(usage, dict) else {},
            "model": response_model,
        }
        if thinking:
            result["thinking"] = thinking
        if tool_calls:
            result["tool_calls"] = tool_calls
        return result

    def chat_stream(
        self,
        messages: list[dict[str, Any]],
        model: str,
        on_delta: Callable[[str], None],
        _kaizen_wire_observer: WireObserver | None = None,
        **opts: Any,
    ) -> dict[str, Any]:
        """Stream OpenAI SSE or Ollama-style JSONL and return the normalized complete reply.

        Connection/open failures may retry only before response-body bytes are consumed. Once streaming begins,
        failures are not replayed; exceptions from ``on_delta`` propagate immediately and stop the stream.
        """

        path = "/chat/completions"
        payload: dict[str, Any] = {"model": model, "messages": messages, **opts, "stream": True}
        data = json_text(payload).encode("utf-8")
        headers = {"Content-Type": "application/json", "Accept": "text/event-stream"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(self.base_url + path, data=data, headers=headers)
        text_parts: list[str] = []
        thinking_parts: list[str] = []
        tool_call_parts: dict[int, dict[str, str]] = {}
        usage: dict[str, Any] = {}
        response_model = model
        saw_payload = False
        try:
            # Retry only the connect/open phase; once any response body is available it is never replayed.
            with http_open(req, timeout=self.timeout) as response:
                first_line = True
                for raw in self._stream_lines(response, on_delta):
                    if len(raw) > self._STREAM_LINE_MAX_BYTES:
                        self._observe_in_stream(
                            _kaizen_wire_observer,
                            "http_error",
                            raw,
                        )
                        self._observe_in_stream(
                            _kaizen_wire_observer,
                            "capture_gap",
                            self._capture_gap(
                                "stream_line_limit_exceeded",
                                self._STREAM_LINE_MAX_BYTES,
                                len(raw),
                            ),
                        )
                        self._check_stream_frame(on_delta)
                        raise self._malformed(path, "stream line exceeds 1 MiB")
                    self._observe_in_stream(_kaizen_wire_observer, "stream_line", raw)
                    self._check_stream_frame(on_delta)
                    try:
                        line = raw.decode("utf-8-sig" if first_line else "utf-8", "strict").strip()
                    except UnicodeDecodeError as error:
                        raise self._malformed(path, "invalid UTF-8 in streamed response") from error
                    first_line = False
                    if not line or line.startswith(":") or line.startswith("event:") or line.startswith("id:"):
                        continue
                    if line.startswith("data:"):
                        line = line[5:].strip()
                        if not line:
                            continue
                    if line == "[DONE]":
                        break
                    try:
                        event = json.loads(line)
                    except (TypeError, ValueError) as error:
                        raise self._malformed(path, "invalid JSON in streamed response") from error
                    if not isinstance(event, dict):
                        raise self._malformed(path, "non-object item in streamed response")
                    response_model = self._validated_response_model(event, model)
                    choices = event.get("choices")
                    if isinstance(choices, list) and len(choices) > 1:
                        raise self._malformed(path, "multiple choices are unsupported")
                    saw_payload = True
                    fragment = self._stream_text(event)
                    if fragment:
                        text_parts.append(fragment)
                        self._emit_delta(on_delta, fragment)
                    thinking_fragment = self._stream_thinking(event)
                    if thinking_fragment:
                        thinking_parts.append(thinking_fragment)
                        if len("".join(thinking_parts).encode("utf-8")) > self._THINKING_MAX_BYTES:
                            raise self._malformed(path, "reasoning exceeds 1 MiB")
                    if opts.get("tools"):
                        self._accumulate_stream_tool_calls(event, tool_call_parts, path)
                    event_usage = event.get("usage")
                    if isinstance(event_usage, dict):
                        usage = event_usage
                if first_line:
                    # EOF before any stream line: the empty response is still an exact occurrence.
                    self._observe_in_stream(_kaizen_wire_observer, "response", b"")
        except urllib.error.HTTPError as error:
            detail = self._http_error_detail(
                error,
                _kaizen_wire_observer,
            ).decode("utf-8", "replace")
            raise KaizenDenied(
                "DENIED_BACKEND_HTTP",
                {
                    "base_url": self.base_url,
                    "path": path,
                    "http_status": error.code,
                    "reason": detail[:500],
                    "required_action": word('runtime.backends.openai_compatibility.required_action.check_model_name_endpoint'),
                },
                exit_code=2,
            ) from error
        except _CallbackFailure as error:
            raise error.cause from error
        except KaizenDenied:
            raise
        except Exception as error:  # noqa: BLE001 (any transport failure means unreachable)
            self._observe(
                _kaizen_wire_observer,
                "capture_gap",
                self._capture_gap("stream_read_failed", self._STREAM_LINE_MAX_BYTES),
            )
            raise KaizenDenied(
                "DENIED_BACKEND_UNAVAILABLE",
                {
                    "base_url": self.base_url,
                    "reason": shown_error(error),
                    "required_action": word('runtime.backends.openai_compatibility.required_action.start_model_server_setup'),
                },
                exit_code=2,
            ) from error
        if not saw_payload:
            raise self._malformed(path, "empty streamed response")
        raw_tool_calls = [
            {
                "id": item.get("id", ""),
                "type": item.get("type", "function"),
                "function": {
                    "name": item.get("name", ""),
                    "arguments": item.get("arguments", ""),
                },
            }
            for _index, item in sorted(tool_call_parts.items())
        ]
        tool_calls = self._normalized_tool_calls({"tool_calls": raw_tool_calls}, path) \
            if raw_tool_calls else []
        result = {
            "text": "".join(text_parts),
            "usage": usage,
            "model": response_model,
        }
        thinking = "".join(thinking_parts)
        if thinking:
            result["thinking"] = thinking
        if tool_calls:
            result["tool_calls"] = tool_calls
        return result

    @staticmethod
    def _stream_message(event: dict[str, Any]) -> dict[str, Any]:
        """Return the one OpenAI delta/message or Ollama message object carried by an event."""

        choices = event.get("choices")
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            first = choices[0]
            delta = first.get("delta")
            if isinstance(delta, dict):
                return delta
            message = first.get("message")
            if isinstance(message, dict):
                return message
        message = event.get("message")
        return message if isinstance(message, dict) else {}

    def _stream_thinking(self, event: dict[str, Any]) -> str:
        """Extract one incremental reasoning fragment without displaying it as completion text."""

        return self._normalized_thinking(self._stream_message(event), "/chat/completions")

    def _accumulate_stream_tool_calls(
        self,
        event: dict[str, Any],
        accumulated: dict[int, dict[str, str]],
        path: str,
    ) -> None:
        """Accumulate OpenAI tool-call fragments by bounded provider index."""

        value = self._stream_message(event).get("tool_calls")
        if value is None:
            return
        if not isinstance(value, list) or len(value) > self._TOOL_CALL_MAX_COUNT:
            raise self._malformed(path, "stream tool_calls must be a bounded list")
        for fallback_index, item in enumerate(value):
            if not isinstance(item, dict):
                raise self._malformed(path, "stream tool call must be an object")
            index = item.get("index", fallback_index)
            if not isinstance(index, int) or isinstance(index, bool) \
                    or index < 0 or index >= self._TOOL_CALL_MAX_COUNT:
                raise self._malformed(path, "stream tool call index is invalid")
            state = accumulated.setdefault(index, {"id": "", "type": "function", "name": "", "arguments": ""})
            call_id = item.get("id")
            call_type = item.get("type")
            function = item.get("function")
            if call_id is not None:
                if not isinstance(call_id, str):
                    raise self._malformed(path, "stream tool call id is invalid")
                state["id"] += call_id
            if call_type is not None:
                if call_type != "function":
                    raise self._malformed(path, "stream tool call type is invalid")
                state["type"] = call_type
            if function is not None:
                if not isinstance(function, dict):
                    raise self._malformed(path, "stream tool call function is invalid")
                name = function.get("name")
                arguments = function.get("arguments")
                if name is not None:
                    if not isinstance(name, str):
                        raise self._malformed(path, "stream tool name fragment is invalid")
                    state["name"] += name
                if arguments is not None:
                    if not isinstance(arguments, str):
                        raise self._malformed(path, "stream tool arguments fragment is invalid")
                    state["arguments"] += arguments
            if len(state["id"].encode("utf-8")) > self._TOOL_CALL_ID_MAX_BYTES \
                    or len(state["name"].encode("utf-8")) > self._TOOL_NAME_MAX_BYTES \
                    or len(state["arguments"].encode("utf-8")) > self._TOOL_ARGUMENTS_MAX_BYTES:
                raise self._malformed(path, "stream tool call exceeds its byte limit")
        if len(accumulated) > self._TOOL_CALL_MAX_COUNT:
            raise self._malformed(path, "too many streamed tool calls")

    @staticmethod
    def _stream_text(event: dict[str, Any]) -> str:
        """Extract one incremental fragment from OpenAI SSE or Ollama JSONL shapes."""

        message = OpenAICompatChat._stream_message(event)
        if isinstance(message.get("content"), str):
            return message["content"]
        return event["response"] if isinstance(event.get("response"), str) else ""
