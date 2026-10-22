"""Explicit supplemental Codex fields observed in transcript structure inventories."""

from dataclasses import replace
from typing import Any

from .payloads import content_part
from .context import context_parts
from .history import history_parts
from .items import item_parts


def supplemental_parts(native_type: str, payload_type: str | None,
                       payload: dict[str, Any], start: int) -> list:
    fields = []
    if native_type == "session_meta":
        fields = ["git", "agent_nickname", "agent_path", "agent_role", "context_window",
                  "forked_from_id", "history_mode", "memory_mode", "timestamp", "subagent_history_start_ordinal"]
    elif native_type == "compacted":
        fields = ["message", "compaction_response_id", "retained_context", "latest_token_usage_record"]
    elif native_type == "token_usage_record":
        fields = ["response_id", "root_turn_id", "session_id", "thread_token_usage", "turn_token_usage"]
    elif native_type == "response_item" and payload_type in ("reasoning", "compaction"):
        fields = ["encrypted_content"]
    elif native_type == "response_item" and payload_type in ("function_call", "custom_tool_call"):
        fields = ["namespace", "status"]
    elif native_type == "event_msg":
        fields = {"agent_message": ["memory_citation"],
                  "task_complete": ["last_agent_message", "error"],
                  "token_count": ["rate_limits"],
                  "patch_apply_end": ["changes", "stdout", "stderr"],
                  "user_message": ["local_images", "local_audio", "text_elements", "client_id"],
                  "web_search_end": ["query", "action", "results"],
                  "thread_goal_updated": ["goal"],
                  "thread_settings_applied": ["thread_settings"]}.get(payload_type or "", [])
    built = [content_part(start + index, field, payload[field])
             for index, field in enumerate(fields) if payload.get(field) is not None]
    if native_type == "event_msg" and payload_type == "user_message":
        for field in ("images", "audio"):
            if payload.get(field) is not None:
                hidden = content_part(start + len(built), "encrypted_content", payload[field])
                built.append(replace(hidden, part_type=field))
    if native_type == "event_msg" and payload_type == "item_completed":
        built.extend(item_parts(payload, start + len(built)))
    if native_type == "compacted":
        built.extend(history_parts(payload, start + len(built)))
    built.extend(context_parts(native_type, payload, start + len(built)))
    return built
