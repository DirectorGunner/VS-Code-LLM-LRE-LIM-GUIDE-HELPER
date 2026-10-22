"""Retain safe visible content while hashing each complete original part value."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from .. import parsed

_OMITTED = object()
_HIDDEN_KINDS = parsed.HIDDEN_PART_TYPES | frozenset({
    "redacted_thinking", "image", "image_url", "input_image", "output_image", "document",
    "attachment", "audio", "input_audio", "output_audio", "video", "file", "base64",
})
_HIDDEN_KEYS = frozenset({
    "thinking", "reasoning", "encryptedcontent", "redactedthinking", "signature",
    "imageurl", "imagedata", "inputimage", "outputimage", "blob", "base64", "binary",
})


def _safe_value(value: Any) -> Any:
    if isinstance(value, str) and value.lower().startswith("data:image/"):
        return _OMITTED
    if isinstance(value, dict):
        if str(value.get("type") or "").casefold() in _HIDDEN_KINDS:
            return _OMITTED
        safe = {}
        for key, child in value.items():
            normalized = str(key).casefold().replace("_", "").replace("-", "")
            if normalized in _HIDDEN_KEYS:
                continue
            if normalized in {"image", "document", "audio", "video"} and isinstance(child, dict) \
                    and ({"data", "source", "media_type", "mime_type"} & child.keys()):
                continue
            retained = _safe_value(child)
            if retained is not _OMITTED:
                safe[key] = retained
        return safe if safe or not value else _OMITTED
    if isinstance(value, list):
        safe = [retained for child in value if (retained := _safe_value(child)) is not _OMITTED]
        return safe if safe or not value else _OMITTED
    return value


def visible_value(value: Any, field_name: str | None = None) -> tuple[bool, Any]:
    """Apply body exclusions in the original field context without conflating null and omission."""
    if field_name is None:
        safe = _safe_value(value)
    else:
        projected = _safe_value({field_name: value})
        safe = projected.get(field_name, _OMITTED) if isinstance(projected, dict) else _OMITTED
    return (False, None) if safe is _OMITTED else (True, safe)


def part(index: int, part_type: str, value: Any, *, tool_name: str | None = None,
         tool_use_id: str | None = None) -> parsed.ParsedPart:
    """Apply normal bounds and redaction, excluding nested media and hidden reasoning bodies."""
    original = parsed.part(index, part_type, value, tool_name=tool_name, tool_use_id=tool_use_id)
    if original.value is None or part_type.casefold() in _HIDDEN_KINDS:
        return replace(original, value=None)
    retained, safe = visible_value(value)
    if not retained:
        return replace(original, value=None)
    visible = parsed.part(index, part_type, safe)
    return replace(original, value=visible.value, truncated=original.truncated or visible.truncated)


__all__ = ["part", "visible_value"]
