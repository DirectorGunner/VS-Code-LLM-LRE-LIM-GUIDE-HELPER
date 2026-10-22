"""Strict provider-visible capture event envelopes."""

from __future__ import annotations

from typing import Any, Mapping, NoReturn

from kaizen_components.language_text import word
from ..denials import KaizenDenied

MAX_DISPLAY_TEXT_BYTES = 1024 * 1024

TRANSPORT_PROVIDERS = {
    "codex-vscode": "codex",
    "claude-vscode": "claude",
    "codex-cli": "codex",
    "claude-cli": "claude",
    "ollama": "ollama",
    "llama-cpp": "llama.cpp",
}
CAPTURE_KINDS = frozenset({
    "user_prompt", "assistant_delta", "assistant_message", "assistant_final",
    "visible_reasoning_summary", "action_start", "action_progress", "action_result",
    "approval_request", "approval_result", "error", "status", "session_start",
    "session_end", "gap",
})
VISIBILITIES = frozenset({"displayed_to_user", "capture_gap"})
_EVENT_REQUIRED = frozenset({
    "type", "ingress_event_id", "provider", "transport_id", "vendor_session_root_id",
    "capture_kind", "visibility",
})
_EVENT_OPTIONAL = frozenset({
    "vendor_thread_id", "vendor_turn_id", "source_event_id", "source_sequence",
    "source_timestamp", "display_text", "supersedes_provider_io_id",
})


def _deny(code: str, field: str, action: str) -> NoReturn:
    raise KaizenDenied(code, {"field": field, "required_action": action}, exit_code=2)


def _bounded_identifier(value: Any, field: str, *, optional: bool = False) -> str | None:
    if value is None and optional:
        return None
    if not isinstance(value, str) or not value or "\x00" in value or len(value.encode("utf-8")) > 512:
        _deny("DENIED_PROVIDER_EVENT_INVALID", field, word('runtime.orchestration.required_action.bounded_nonempty_text', field=field))
    return value


def validate_provider_event(value: Any) -> dict[str, Any]:
    """Validate and normalize one provider-event-v1 metadata envelope without reading payload bytes."""

    if not isinstance(value, Mapping) or not _EVENT_REQUIRED.issubset(value) \
            or not set(value).issubset(_EVENT_REQUIRED | _EVENT_OPTIONAL):
        _deny(
            "DENIED_PROVIDER_EVENT_INVALID", "event",
            word('runtime.orchestration.required_action.event_contain_provider_v1'),
        )
    event = dict(value)
    if event.get("type") != "provider-event-v1":
        _deny("DENIED_PROVIDER_EVENT_INVALID", "type", word('runtime.orchestration.required_action.type_provider_event_v1'))
    for field in ("ingress_event_id", "vendor_session_root_id"):
        event[field] = _bounded_identifier(event.get(field), field)
    for field in (
        "vendor_thread_id", "vendor_turn_id", "source_event_id", "source_timestamp",
        "supersedes_provider_io_id",
    ):
        event[field] = _bounded_identifier(event.get(field), field, optional=True)
        if event[field] is None:
            event.pop(field, None)
    transport_id = event.get("transport_id")
    provider = event.get("provider")
    if transport_id not in TRANSPORT_PROVIDERS or TRANSPORT_PROVIDERS[transport_id] != provider:
        _deny(
            "DENIED_PROVIDER_EVENT_TRANSPORT", "transport_id",
            word('runtime.orchestration.required_action.transport_id_provider_match'),
        )
    if event.get("capture_kind") not in CAPTURE_KINDS:
        _deny("DENIED_PROVIDER_EVENT_KIND", "capture_kind", word('runtime.orchestration.required_action.use_supported_capture_kind'))
    if event.get("visibility") not in VISIBILITIES \
            or (event["capture_kind"] == "gap") != (event["visibility"] == "capture_gap"):
        _deny(
            "DENIED_PROVIDER_EVENT_VISIBILITY", "visibility",
            word('runtime.orchestration.required_action.gap_events_use_capture'),
        )
    sequence = event.get("source_sequence")
    if sequence is not None and (
        isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < 0
    ):
        _deny(
            "DENIED_PROVIDER_EVENT_INVALID", "source_sequence",
            word('runtime.orchestration.required_action.source_sequence_nonnegative_integer'),
        )
    display_text = event.get("display_text")
    if display_text is not None and (
        not isinstance(display_text, str)
        or len(display_text.encode("utf-8")) > MAX_DISPLAY_TEXT_BYTES
    ):
        _deny(
            "DENIED_PROVIDER_EVENT_OVERSIZE", "display_text",
            word('runtime.orchestration.required_action.display_text_utf_larger'),
        )
    return event


__all__ = [
    "CAPTURE_KINDS", "MAX_DISPLAY_TEXT_BYTES", "TRANSPORT_PROVIDERS", "VISIBILITIES",
    "validate_provider_event",
]
