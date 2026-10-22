"""Compaction source-history metadata and bounded content without inferred links."""

from dataclasses import replace
from typing import Any

from .payloads import _retained_part, content_part, safe_value

HISTORY_FIELDS = ("type", "id", "role", "author", "recipient", "call_id", "name", "namespace", "phase", "status",
                  "internal_chat_message_metadata_passthrough")


def history_parts(payload: dict[str, Any], start: int) -> list:
    built = []
    for section in ("guardian_history", "replacement_history"):
        history = payload.get(section)
        if not isinstance(history, list):
            continue
        for index, item in enumerate(history):
            if not isinstance(item, dict):
                continue
            metadata = {key: item[key] for key in HISTORY_FIELDS if key in item}
            metadata["source_index"] = index
            retained = {key: safe_value(value) for key, value in metadata.items()}
            built.append(_retained_part(start + len(built), section + "_metadata", metadata, retained))
            fields = ("content", "input", "output", "arguments", "summary", "encrypted_content") \
                if section == "guardian_history" else ("encrypted_content",)
            for field in fields:
                if item.get(field) is None:
                    continue
                hidden = field == "encrypted_content" or item.get("type") == "reasoning"
                kind = "encrypted_content" if hidden else section + "_" + field
                part = content_part(start + len(built), kind, item[field])
                built.append(replace(part, part_type=section + "_" + field))
    return built
