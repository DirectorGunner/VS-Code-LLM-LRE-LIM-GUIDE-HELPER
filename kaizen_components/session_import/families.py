"""Cross-provider record classification, so one timeline read spans both provider planes.

A family is derived from the provider's own native kind, never asserted by a caller. An unmapped
kind resolves to ``unclassified`` and is reported as a finding rather than refused: a new provider
record type must not break an import.

Claude's ``user`` kind is genuinely ambiguous at the type level (41,828 of 43,698 measured
records are tool results returning into the thread and only 1,169 are human input) so it resolves
through :func:`claude_user_family` against the fields the record actually carries.
"""

from __future__ import annotations

FAMILIES = (
    "human_input", "model_message", "tool_call", "tool_result", "reasoning",
    "compaction", "subagent", "queued_input", "permission_change", "session_meta",
    "token_usage", "file_effect", "web_access", "system_event",
)
UNCLASSIFIED = "unclassified"

# (native_type, native_payload_type) -> family. ``None`` as the payload slot means the provider
# writes no payload type at that position, which is itself the discriminator on Codex.
CLAUDE_FAMILY_MAP: dict[tuple[str, str | None], str] = {
    ("assistant", None): "model_message",
    ("user", None): "human_input",
    ("attachment", None): "system_event",
    ("last-prompt", None): "session_meta",
    ("ai-title", None): "session_meta",
    ("custom-title", None): "session_meta",
    ("bridge-session", None): "session_meta",
    ("queue-operation", None): "queued_input",
    ("mode", None): "permission_change",
    ("permission-mode", None): "permission_change",
    ("file-history-delta", None): "file_effect",
    ("file-history-snapshot", None): "file_effect",
    ("started", None): "subagent",
    ("result", None): "subagent",
    ("atis-latch", None): "system_event",
    ("agent-name", None): "session_meta",
    ("frame-link", None): "system_event",
    ("artifact-autoreact-ledger", None): "system_event",
    ("artifact-comment-monitor", None): "system_event",
    ("cost-state", None): "system_event",
    ("system", None): "system_event",
    ("system", "compact_boundary"): "compaction",
}

CODEX_FAMILY_MAP: dict[tuple[str, str | None], str] = {
    ("session_meta", None): "session_meta",
    ("turn_context", None): "session_meta",
    ("world_state", None): "system_event",
    ("compacted", None): "compaction",
    ("inter_agent_communication_metadata", None): "subagent",
    ("event_msg", "token_count"): "token_usage",
    ("event_msg", "sub_agent_activity"): "subagent",
    ("event_msg", "agent_message"): "model_message",
    ("event_msg", "user_message"): "human_input",
    ("event_msg", "patch_apply_end"): "file_effect",
    ("event_msg", "task_started"): "system_event",
    ("event_msg", "task_complete"): "system_event",
    ("event_msg", "turn_aborted"): "system_event",
    ("event_msg", "context_compacted"): "compaction",
    ("event_msg", "thread_settings_applied"): "session_meta",
    ("event_msg", "thread_goal_updated"): "session_meta",
    ("event_msg", "item_completed"): "system_event",
    ("event_msg", "web_search_end"): "web_access",
    ("response_item", "reasoning"): "reasoning",
    ("response_item", "message"): "model_message",
    ("response_item", "agent_message"): "model_message",
    ("response_item", "custom_tool_call"): "tool_call",
    ("response_item", "custom_tool_call_output"): "tool_result",
    ("response_item", "function_call"): "tool_call",
    ("response_item", "function_call_output"): "tool_result",
    ("response_item", "web_search_end"): "web_access",
}

_MAPS = {"claude": CLAUDE_FAMILY_MAP, "codex": CODEX_FAMILY_MAP}


def family_for(provider: str, native_type: str, payload_type: str | None = None) -> str:
    """Resolve one native kind to its family, falling back to ``unclassified``."""
    table = _MAPS.get(provider)
    if table is None:
        return UNCLASSIFIED
    if (native_type, payload_type) in table:
        return table[(native_type, payload_type)]
    return table.get((native_type, None), UNCLASSIFIED)


def claude_user_family(record: dict) -> str:
    """A Claude ``user`` record is a tool result whenever it names the assistant it answers.

    ``sourceToolAssistantUUID`` marks the record as transport for a tool result. ``promptSource``
    and ``origin`` mark genuine human input. Neither present is still human input, which is the
    conservative reading for the oldest records that predate both fields.
    """
    if record.get("sourceToolAssistantUUID") or record.get("toolUseResult") is not None:
        return "tool_result"
    return "human_input"


__all__ = ["CLAUDE_FAMILY_MAP", "CODEX_FAMILY_MAP", "FAMILIES", "UNCLASSIFIED",
           "claude_user_family", "family_for"]
