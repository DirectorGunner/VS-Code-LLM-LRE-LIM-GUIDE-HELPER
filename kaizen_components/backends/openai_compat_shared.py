"""The members the OpenAICompatClient parts share, declared once so a type checker can follow them from part to part.

Each part imports these declarations only under TYPE_CHECKING and has object as its base while the code
runs, so nothing here ever runs.
"""

from __future__ import annotations

import urllib.error
import urllib.request
from typing import Any, Callable, ClassVar, Iterator

from kaizen_components import message_display as display
from kaizen_components.backends.openai_compat_support import WireObserver
from kaizen_components.denials import KaizenDenied


class OpenAICompatClientShared:
    _STREAM_LINE_MAX_BYTES: ClassVar[int]
    _THINKING_MAX_BYTES: ClassVar[int]
    _TOOL_ARGUMENTS_MAX_BYTES: ClassVar[int]
    _TOOL_CALL_ID_MAX_BYTES: ClassVar[int]
    _TOOL_CALL_MAX_COUNT: ClassVar[int]
    _TOOL_NAME_MAX_BYTES: ClassVar[int]
    api_key: str | None
    base_url: str
    timeout: float

    @staticmethod
    def _capture_gap(reason: str, limit: int, observed_at_least: int=...) -> bytes: ...
    @staticmethod
    def _check_stream_frame(on_delta: Callable[[str], None]) -> None: ...
    @staticmethod
    def _emit_delta(on_delta: Callable[[str], None], fragment: str) -> None: ...
    def _http_error_detail(self, error: urllib.error.HTTPError, observer: WireObserver | None) -> bytes: ...
    def _malformed(self, path: str, detail: str | display.Message) -> KaizenDenied: ...
    def _normalized_thinking(self, message: dict[str, Any], path: str) -> str: ...
    def _normalized_tool_calls(self, message: dict[str, Any], path: str) -> list[dict[str, Any]]: ...
    @staticmethod
    def _observe(observer: WireObserver | None, kind: str, payload: bytes) -> None: ...
    @staticmethod
    def _observe_in_stream(observer: WireObserver | None, kind: str, payload: bytes) -> None: ...
    def _post(
        self,
        path: str,
        payload: dict[str, Any],
        *,
        wire_observer: WireObserver | None=...,
    ) -> dict[str, Any]: ...
    def _stream_lines(self, response: Any, on_delta: Callable[[str], None]) -> Iterator[bytes]: ...
    @staticmethod
    def _validated_response_model(payload: dict[str, Any], selected_model: str) -> str: ...
