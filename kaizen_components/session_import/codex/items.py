"""Named semantic projections for completed Codex timeline items."""

from dataclasses import replace
from typing import Any

from .payloads import content_part

ITEM_FIELDS = (
    "type", "kind", "status", "text", "content", "memory_citation", "phase", "client_id",
    "command", "cwd", "process_id", "parsed_cmd", "aggregated_output", "formatted_output",
    "exit_code", "duration", "durationMs", "changes", "stdout", "stderr", "query", "action",
    "results", "path", "tool", "sender_thread_id", "receiver_thread_ids", "receiver_agents",
    "agents_states", "agent_thread_id", "agent_path", "delivery", "source", "questions", "failure",
    "revisedPrompt", "savedPath", "transparentBackground",
)


def item_parts(payload: dict[str, Any], start: int) -> list:
    item = payload.get("item")
    if not isinstance(item, dict):
        return []
    built = []
    for field in ITEM_FIELDS:
        if item.get(field) is None:
            continue
        hidden = item.get("type") == "Reasoning" and field in ("text", "content")
        kind = "encrypted_content" if hidden else "item_" + field
        built.append(replace(content_part(start + len(built), kind, item[field]), part_type="item_" + field))
    for field in ("summary_text", "raw_content", "result"):
        if item.get(field) is not None:
            hidden = content_part(start + len(built), "encrypted_content", item[field])
            built.append(replace(hidden, part_type="item_" + field))
    for field in ("started_at_ms", "completed_at_ms"):
        if payload.get(field) is not None:
            built.append(content_part(start + len(built), field, payload[field]))
    return built
