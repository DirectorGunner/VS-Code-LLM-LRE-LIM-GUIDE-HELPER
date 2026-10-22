"""Project observed attachment context and metadata; hash source file and tool-schema bodies."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from .content import part

ATTACHMENT_FIELDS = {
    "agent_listing_delta": "addedLines addedTypes isInitial removedTypes showConcurrencyNote",
    "auto_mode": "autoModeConsentFlow bashFirst bashFirstSteer bypass steerOnly",
    "batching_reminder_sent": "model text",
    "command_permissions": "allowedTools",
    "compact_file_reference": "displayPath filename",
    "date": "date changed",
    "date_change": "newDate",
    "deferred_tools_delta": "addedLines addedNames failedMcpServers needsAuthMcpServers pendingMcpServers "
                            "readdedNames removedNames wireHiddenNames",
    "deferred_tools_record": "",
    "edited_text_file": "filename",
    "environment": "changes snapshot",
    "file": "filename displayPath",
    "goal_status": "condition durationMs iterations met reason sentinel tokens",
    "hook_additional_context": "content hookEvent hookName toolUseID",
    "hook_non_blocking_error": "command durationMs exitCode hookEvent hookName toolUseID",
    "hook_stopped_continuation": "hookEvent hookName message toolUseID",
    "hook_success": "command content durationMs exitCode hookEvent hookName toolUseID",
    "instructions": "changed reason",
    "invoked_skills": "",
    "model": "identity text",
    "nested_memory": "displayPath path",
    "plan_file_reference": "planFilePath",
    "plan_mode": "isSubAgent planExists planFilePath reminderType",
    "plan_mode_exit": "planExists planFilePath",
    "plan_mode_reentry": "planFilePath",
    "prompt_snapshot": "cliPrefix",
    "queued_command": "commandMode origin prompt source_uuid timestamp",
    "read_truncation_notice": "banner toolUseID",
    "remote_session_change": "commit managedCommit managedPr pr sendUserFileHint url",
    "session_context": "context changed reason",
    "silent_turn_reminder": "text",
    "skill_listing": "content isInitial names skillCount",
    "structured_output": "data toolUseID",
    "task_reminder": "content itemCount",
    "task_status": "deltaSummary description outputFilePath status taskId taskType",
    "thinking_stripped": "scope",
    "todo_reminder": "content itemCount",
    "total_tokens_reminder": "text",
    "ultra_effort_enter": "reminderType",
    "ultra_effort_exit": "",
    "ultrathink_effort": "",
    "workflow_keyword_request": "",
}
_HASH_FIELDS = {
    "edited_text_file": "snippet", "plan_file_reference": "planContent",
    "hook_success": "stdout stderr", "hook_non_blocking_error": "stdout stderr",
    "prompt_snapshot": "systemPrompt",
}
_REFERENCE_FIELDS = {
    "instructions": ("files", "path type"),
    "invoked_skills": ("skills", "name path"),
    "deferred_tools_record": ("entries", "name description defer_loading eager_input_streaming"),
    "prompt_snapshot": ("tools", "name description"),
}


def _projection(index: int, name: str, original: Any, visible: Any):
    source = part(index, name, original)
    bounded = part(index, name, visible)
    return replace(source, value=bounded.value if source.value is not None else None,
                   truncated=source.truncated or bounded.truncated)


def attachment_parts(body: Any, start: int = 0) -> list:
    """Preserve declared context fields and source hashes without copying attached files."""
    if not isinstance(body, dict):
        return []
    subtype = str(body.get("type") or "")
    built = [part(start, "attachment_type", subtype)]
    if subtype not in ATTACHMENT_FIELDS:
        built.append(replace(part(start + len(built), "attachment_source", body), value=None))
        return built
    for name in ATTACHMENT_FIELDS.get(subtype, "").split():
        if name in body:
            built.append(part(start + len(built), f"attachment_{name}", body[name]))
    for name in _HASH_FIELDS.get(subtype, "").split():
        if name in body:
            built.append(replace(part(start + len(built), f"attachment_{name}", body[name]), value=None))
    if subtype in _REFERENCE_FIELDS:
        name, keys = _REFERENCE_FIELDS[subtype]
        value = body.get(name)
        if isinstance(value, list):
            visible = [{key: entry[key] for key in keys.split() if key in entry}
                       for entry in value if isinstance(entry, dict)]
            built.append(_projection(start + len(built), f"attachment_{name}", value, visible))
    if subtype in {"file", "nested_memory"} and "content" in body:
        value = body["content"]
        visible = {}
        if isinstance(value, dict):
            metadata = value.get("file") if subtype == "file" else value
            if isinstance(metadata, dict):
                visible = {key: metadata[key] for key in (
                    "filePath", "numLines", "startLine", "totalLines", "path", "parent", "contentDiffersFromDisk")
                           if key in metadata}
        built.append(_projection(start + len(built), "attachment_file_metadata", value, visible))
    return built


__all__ = ["ATTACHMENT_FIELDS", "attachment_parts"]
