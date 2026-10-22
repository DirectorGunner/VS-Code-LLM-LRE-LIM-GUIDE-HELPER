"""Explicit Codex payload mappings with bounded text and omitted binary bodies."""

from dataclasses import replace
from typing import Any

from kaizen_components.json_text import json_text
from ..families import family_for
from ..parsed import HIDDEN_PART_TYPES, part, text_of

_BODY_TYPES = frozenset({"image", "input_image", "output_image", "image_url", "audio",
                        "input_audio", "file", "input_file", "document"})
_OMITTED_KEYS = HIDDEN_PART_TYPES | {"image_base64", "b64_json", "base64", "blob", "file_data",
                                    "developer_instructions"}
_KNOWN_FIELDS = {
    "web_search_call": ("action", "status"),
    "tool_search_call": ("arguments", "execution", "status"),
    "tool_search_output": ("tools", "execution", "status"),
    "mcp_tool_call_end": ("invocation", "result", "duration", "action_name", "app_name",
                          "connector_id", "link_id"),
    "image_generation_call": ("revised_prompt", "status"),
    "image_generation_end": ("revised_prompt", "status", "saved_path"),
}
_KNOWN_FAMILIES = {
    ("response_item", "web_search_call"): "web_access",
    ("response_item", "tool_search_call"): "tool_call",
    ("response_item", "tool_search_output"): "tool_result",
    ("event_msg", "mcp_tool_call_end"): "tool_result",
    ("response_item", "image_generation_call"): "tool_call",
    ("event_msg", "image_generation_end"): "tool_result",
    ("response_item", "compaction"): "compaction",
    ("token_usage_record", None): "token_usage",
}
ITEM_FAMILIES = {
    "AgentMessage": "model_message", "UserMessage": "human_input", "Reasoning": "reasoning",
    "CommandExecution": "tool_result", "FileChange": "file_effect", "WebSearch": "web_access",
    "ImageView": "tool_result", "CollabAgentToolCall": "subagent", "SubAgentActivity": "subagent",
    "ContextCompaction": "compaction", "Extension": "system_event", "Plan": "system_event",
}


def omitted(value: Any) -> dict[str, Any]:
    built = part(0, "encrypted_content", value)
    return {"sha256": built.value_sha256, "bytes": built.value_bytes, "omitted": True}


def safe_value(value: Any) -> Any:
    """Retain structured metadata while hashing reasoning and image bodies."""
    if isinstance(value, list):
        return [safe_value(item) for item in value]
    if isinstance(value, dict):
        kind = value.get("type")
        if isinstance(kind, str) and kind in (_BODY_TYPES | HIDDEN_PART_TYPES):
            return {"type": kind, **omitted(value)}
        return {key: omitted(item) if key in _OMITTED_KEYS else safe_value(item)
                for key, item in value.items()}
    if isinstance(value, str) and value.lower().startswith("data:image/"):
        return omitted(value)
    return value


def content_part(index: int, kind: str, value: Any, tool: str | None = None):
    if kind in _BODY_TYPES:
        return replace(part(index, "encrypted_content", value, tool_name=tool), part_type=kind)
    return _retained_part(index, kind, value, safe_value(value), tool)


def _retained_part(index: int, kind: str, original: Any, retained: Any, tool: str | None = None):
    built = part(index, kind, original, tool_name=tool)
    if built.value is None:
        return built
    safe = part(index, kind, retained, tool_name=tool)
    return replace(built, value=safe.value, truncated=built.truncated or safe.truncated)


def replacement_part(index: int, content: Any):
    return _retained_part(index, "replacement", message_text(content), message_text(safe_value(content)))


def known_parts(native_type: str, payload_type: str, payload: dict[str, Any]) -> list:
    if (native_type, payload_type) not in _KNOWN_FAMILIES or payload_type not in _KNOWN_FIELDS:
        return []
    built = [content_part(index, key, payload[key])
             for index, key in enumerate(_KNOWN_FIELDS[payload_type]) if key in payload]
    if payload_type.startswith("image_generation") and payload.get("result") is not None:
        built.append(replace(part(len(_KNOWN_FIELDS[payload_type]), "encrypted_content",
                                  payload["result"]), part_type="image_body"))
    return built


def record_role(payload_type: str | None, payload: dict[str, Any]) -> str | None:
    role = payload.get("role")
    if isinstance(role, str) and role:
        return role
    item = payload.get("item")
    if payload_type == "item_completed" and isinstance(item, dict):
        item_type = item.get("type")
        if not isinstance(item_type, str):
            return None
        return {"UserMessage": "user", "AgentMessage": "assistant"}.get(item_type)
    return {"user_message": "user", "agent_message": "assistant"}.get(payload_type or "")


def record_family(native_type: str, payload_type: str | None, payload: dict[str, Any]) -> str:
    if native_type == "event_msg" and payload_type == "item_completed":
        item = payload.get("item")
        item_type = item.get("type") if isinstance(item, dict) else None
        return ITEM_FAMILIES.get(item_type, "unclassified") if isinstance(item_type, str) else "unclassified"
    if native_type == "response_item" and payload_type == "message":
        return {"user": "human_input", "assistant": "model_message", "system": "system_event",
                "developer": "system_event", "tool": "tool_result"}.get(
                    record_role(payload_type, payload) or "", "unclassified")
    return _KNOWN_FAMILIES.get((native_type, payload_type),
                               family_for("codex", native_type, payload_type))


def bounded_text(value: Any) -> str | None:
    if value is None:
        return None
    built = content_part(0, "metadata", value)
    if built.value is not None and built.truncated and isinstance(value, (dict, list)):
        return text_of({"truncated": True, "sha256": built.value_sha256, "bytes": built.value_bytes})
    return built.value


def message_text(content: Any) -> str:
    if not isinstance(content, list):
        return _raw_text(content)
    values = []
    for element in content:
        value = element
        if isinstance(value, dict) and isinstance(value.get("type"), str):
            value = value.get("text", value.get("content", value))
        values.append(_raw_text(value))
    return "\n".join(values)


def _raw_text(value: Any) -> str:
    if value is None:
        return ""
    return value if isinstance(value, str) else json_text(value, sort_keys=True, separators=(",", ":"))
