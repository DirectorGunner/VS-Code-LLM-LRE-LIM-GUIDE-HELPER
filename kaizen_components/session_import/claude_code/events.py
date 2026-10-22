"""Named event metadata fields with bounded searchable values and original source hashes."""

from __future__ import annotations

from typing import Any

from .content import part

EVENT_FIELDS = {
    "last-prompt": "lastPrompt leafUuid",
    "ai-title": "title aiTitle",
    "custom-title": "title customTitle",
    "mode": "mode",
    "permission-mode": "permissionMode mode",
    "bridge-session": "bridgeSessionId lastSequenceNum ownerAccountUuid ownerOrganizationUuid",
    "queue-operation": "operation content reason",
    "frame-link": "artifactCount frameUrl path title",
    "artifact-autoreact-ledger": "v accountUuid",
    "artifact-comment-monitor": "v",
    "cost-state": "hasUnknownModelCost modelUsage startTime totalAPIDuration "
                  "totalAPIDurationWithoutRetries totalCostUSD totalDuration totalLinesAdded "
                  "totalLinesRemoved totalToolDuration",
}
SYSTEM_FIELDS = (
    "level", "preventContinuation", "error", "maxRetries", "retryAttempt", "retryInMs", "source",
    "apiRefusalCategory", "apiRefusalExplanation", "direction", "fallbackModel", "originalModel",
    "retractedMessageUuids", "trigger", "durationMs", "messageCount", "pendingWorkflowCount",
    "hasOutput", "hookAdditionalContext", "hookCount", "hookErrors", "hookInfos",
    "preventedContinuation", "stopReason", "toolUseID",
    "compactMetadata",
)
_ARTIFACT_FIELDS = {
    "artifact-autoreact-ledger": ("everBaselined", "everHadThreads", "savedAt", "stampHighWater",
                                 "threads", "turnTimestamps"),
    "artifact-comment-monitor": ("state", "title", "writtenAtMs"),
}


def event_parts(record: dict[str, Any], start: int = 0) -> list:
    """No relationship is inferred from a native artifact identifier or URL."""
    kind = record.get("type")
    kind = kind if isinstance(kind, str) else ""
    names = SYSTEM_FIELDS if kind == "system" else EVENT_FIELDS.get(kind, "").split()
    built = [part(start + index, f"event_{name}", record[name])
             for index, name in enumerate(name for name in names if name in record)]
    artifacts = record.get("artifacts")
    if kind in _ARTIFACT_FIELDS and isinstance(artifacts, dict):
        for identifier, metadata in artifacts.items():
            built.append(part(start + len(built), "artifact_id", identifier))
            if isinstance(metadata, dict):
                for name in _ARTIFACT_FIELDS[kind]:
                    if name in metadata:
                        built.append(part(start + len(built), f"artifact_{name}", metadata[name]))
    return built


__all__ = ["EVENT_FIELDS", "SYSTEM_FIELDS", "event_parts"]
