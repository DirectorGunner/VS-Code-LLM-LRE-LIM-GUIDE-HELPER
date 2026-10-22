"""Explicit message and tool-envelope metadata alongside canonical message content."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from .content import part

RECORD_FIELDS = (
    "apiBlockIndex", "apiErrorStatus", "attributionAgent", "attributionSkill", "error", "errorDetails",
    "isApiErrorMessage", "perTurnEffort", "quotaLimits", "isVisibleInTranscriptOnly", "origin",
    "sourceToolUseID", "toolDenialKind", "toolEndsTurn", "turnCompanion", "queueSkipAttachments",
    "attributionMcpServer", "attributionMcpTool", "supersedesUuids",
)
MESSAGE_FIELDS = ("id", "role", "type", "stop_sequence")
TOOL_FIELDS = frozenset("""
agentId agentType annotations answers appliedLimit appliedOffset artifact_id assistantAutoBackgrounded
audience backgroundCwdHint backgroundTaskId bytes canReadOutputFile caption clampedDelaySeconds
code command commandName contract countIsComplete description display durationMs durationSeconds
filePath filenames gitOperation interrupted isAgent isAsync isImage liveSubscription localSent
matches memdirStamped message mode newTodos noOutputExpected numFiles numLines numMatches oldTodos
outputFile path persistedOutputPath persistedOutputSize persistent planWasEdited prompt pushSent
query questions replaceAll resolvedModel retrieval_status returnCodeInterpretation runId scheduledFor
scriptPath searchCount sentAt staleReadFileStateHint staleRecovered status success summary task
taskId taskType task_id task_type timedOutAfterMs timeoutMs title toolStats totalDurationMs totalFiles
totalLines totalMatches totalTokens totalToolUseCount total_deferred_tools transcriptDir truncated
type updated url usage userModified version wasClamped workflowName
""".split())
# Body-bearing return fields already have their canonical visible tool-result part. File and media
# representations are retained only as source hashes here, including complete original files.
TOOL_BODY_FIELDS = frozenset("""
attachments bashEditDiff codeText content file newString oldString originalFile plan result results
stderr stdout structuredPatch
""".split())


def message_metadata(record: dict[str, Any], start: int = 0) -> list:
    if record.get("type") not in {"assistant", "user"}:
        return []
    built = []
    for name in RECORD_FIELDS:
        if name in record:
            built.append(part(start + len(built), f"record_{name}", record[name]))
    message = record.get("message")
    if isinstance(message, dict):
        for name in MESSAGE_FIELDS:
            if name in message:
                built.append(part(start + len(built), f"message_{name}", message[name]))
        content = message.get("content")
        for index, block in enumerate(content if isinstance(content, list) else []):
            if isinstance(block, dict):
                for name in ("is_error", "caller", "title"):
                    if name in block:
                        built.append(part(start + len(built), f"content_{index}_{name}", block[name]))
    result = record.get("toolUseResult")
    if isinstance(result, dict):
        for name, value in result.items():
            if name in TOOL_FIELDS:
                built.append(part(start + len(built), f"tool_{name}", value))
            elif name in TOOL_BODY_FIELDS:
                built.append(replace(part(start + len(built), f"tool_{name}", value), value=None))
    return built


__all__ = ["MESSAGE_FIELDS", "RECORD_FIELDS", "TOOL_BODY_FIELDS", "TOOL_FIELDS", "message_metadata"]
