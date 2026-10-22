"""Parse Claude transcript identities, source occurrences, and bounded searchable content.

Unknown record types produce a finding. User-record classification distinguishes human input
from tool-result transport using the record's own fields.
"""

from __future__ import annotations

import json
from typing import Any

from ..families import claude_user_family, family_for
from ..parsed import ParsedRecord, ParsedSession
from .attachments import ATTACHMENT_FIELDS, attachment_parts
from .content import part
from .events import EVENT_FIELDS, event_parts
from .identity import transcript_identity
from .messages import message_metadata
from .results import output_shape, subagent_outputs

# Types whose grain is the record and which therefore land in claude_session_record.
RECORD_TYPES = frozenset({
    "assistant", "user", "attachment", "system", "queue-operation", "atis-latch", "agent-name",
}) | EVENT_FIELDS.keys()
# Types whose grain is the whole session and which fold into claude_agent_sessions columns.
SESSION_TYPES = frozenset({
    "last-prompt", "ai-title", "custom-title", "mode", "permission-mode", "bridge-session",
})
CONTENT_PARTS = frozenset({"text", "tool_use", "tool_result", "thinking"})


def _lines(data: bytes):
    offset = 0
    number = 0
    for raw in data.split(b"\n"):
        number += 1
        if raw.strip():
            yield number, offset, raw
        offset += len(raw) + 1


def _load(raw: bytes) -> dict[str, Any] | None:
    try:
        record = json.loads(raw.decode("utf-8", "surrogatepass"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return record if isinstance(record, dict) else None


def _parts(message: dict[str, Any]) -> list:
    """Build bounded parts from a text value or a list of content blocks."""
    content = message.get("content")
    if isinstance(content, str):
        return [part(0, "text", content)]
    if not isinstance(content, list):
        return []
    built = []
    for index, element in enumerate(content):
        if not isinstance(element, dict):
            built.append(part(index, "text", element))
            continue
        kind = str(element.get("type") or "text")
        if kind not in CONTENT_PARTS:
            built.append(part(index, kind, element))
            continue
        if kind == "text":
            built.append(part(index, kind, element.get("text", "")))
        elif kind == "thinking":
            built.append(part(index, kind, element.get("thinking", "")))
        elif kind == "tool_use":
            built.append(part(index, kind, element.get("input"),
                              tool_name=str(element.get("name") or "") or None,
                              tool_use_id=str(element.get("id") or "") or None))
        else:
            built.append(part(index, kind, element.get("content"),
                              tool_use_id=str(element.get("tool_use_id") or "") or None))
    return built


def _usage(message: dict[str, Any]) -> dict[str, Any] | None:
    usage = message.get("usage")
    if not isinstance(usage, dict):
        return None
    creation = usage.get("cache_creation")
    creation = creation if isinstance(creation, dict) else {}
    details = usage.get("output_tokens_details")
    details = details if isinstance(details, dict) else {}
    server = usage.get("server_tool_use")
    server = server if isinstance(server, dict) else {}
    iterations = usage.get("iterations")
    iterations = iterations if isinstance(iterations, list) else []
    return {
        "input_tokens": usage.get("input_tokens") or 0,
        "cache_creation_input_tokens": usage.get("cache_creation_input_tokens") or 0,
        "cache_read_input_tokens": usage.get("cache_read_input_tokens") or 0,
        "output_tokens": usage.get("output_tokens") or 0,
        "thinking_tokens": details.get("thinking_tokens"),
        "cache_creation_ephemeral_5m": creation.get("ephemeral_5m_input_tokens"),
        "cache_creation_ephemeral_1h": creation.get("ephemeral_1h_input_tokens"),
        "service_tier": usage.get("service_tier"),
        "inference_geo": usage.get("inference_geo"),
        "web_search_requests": server.get("web_search_requests"),
        "web_fetch_requests": server.get("web_fetch_requests"),
        "speed": usage.get("speed"),
        "iteration_count": len(iterations),
        "iterations": [_iteration(index, entry) for index, entry in enumerate(iterations)
                       if isinstance(entry, dict)],
    }


def _iteration(index: int, entry: dict[str, Any]) -> dict[str, Any]:
    creation = entry.get("cache_creation")
    creation = creation if isinstance(creation, dict) else {}
    return {
        "iteration_index": index,
        "iteration_type": entry.get("type"),
        "input_tokens": entry.get("input_tokens"),
        "output_tokens": entry.get("output_tokens"),
        "cache_read_input_tokens": entry.get("cache_read_input_tokens"),
        "cache_creation_input_tokens": entry.get("cache_creation_input_tokens"),
        "cache_creation_ephemeral_5m": creation.get("ephemeral_5m_input_tokens"),
        "cache_creation_ephemeral_1h": creation.get("ephemeral_1h_input_tokens"),
    }


def _attachment(record: dict[str, Any]) -> dict[str, Any] | None:
    body = record.get("attachment")
    if not isinstance(body, dict):
        return None
    stdout, stderr = body.get("stdout"), body.get("stderr")
    return {
        "hook_event": body.get("hookEvent"),
        "hook_name": body.get("hookName"),
        "command": _text(body.get("command"), limit=2000),
        "exit_code": body.get("exitCode"),
        "duration_ms": body.get("durationMs"),
        "stdout_sha256": part(0, "text", stdout).value_sha256 if stdout is not None else None,
        "stderr_sha256": part(0, "text", stderr).value_sha256 if stderr is not None else None,
    }


def _preserved_count(value: Any) -> int | None:
    """How many messages survived a compaction verbatim.

    Claude writes this two ways: a plain count, or an object naming an anchor and the uuids it
    kept. The column stores the count either way, and the uuids are already the session's own
    records, so re-copying them would store the conversation twice.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, dict):
        uuids = value.get("uuids")
        return len(uuids) if isinstance(uuids, list) else None
    if isinstance(value, list):
        return len(value)
    return None


def _compaction(record: dict[str, Any]) -> dict[str, Any] | None:
    meta = record.get("compactMetadata")
    if not isinstance(meta, dict):
        return None
    return {
        "trigger": meta.get("trigger"),
        "pre_tokens": meta.get("preTokens"),
        "post_tokens": meta.get("postTokens"),
        "cumulative_dropped_tokens": meta.get("cumulativeDroppedTokens"),
        "preserved_messages": _preserved_count(meta.get("preservedMessages")),
        "duration_ms": meta.get("durationMs"),
    }


def _file_history(record: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    """A delta carries one tracked file; a snapshot carries the whole tracked set."""
    if kind == "file-history-delta":
        backup = record.get("backup")
        backup = backup if isinstance(backup, dict) else {}
        return [{
            "entry_kind": "delta",
            "message_id": str(record.get("messageId") or ""),
            "snapshot_message_id": record.get("snapshotMessageId"),
            "tracking_path": record.get("trackingPath"),
            "backup_file_name": backup.get("backupFileName"),
            "backup_time": backup.get("backupTime"),
            "real_parent_dir": backup.get("realParentDir"),
            "is_snapshot_update": 1 if record.get("isSnapshotUpdate") else 0,
            "occurred_at": backup.get("backupTime") or record.get("timestamp"),
        }]
    snapshot = record.get("snapshot")
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    message_id = str(snapshot.get("messageId") or record.get("messageId") or "")
    backups = snapshot.get("trackedFileBackups")
    rows = []
    if isinstance(backups, dict):
        for tracking_path, backup in backups.items():
            backup = backup if isinstance(backup, dict) else {}
            rows.append({
                "entry_kind": "snapshot",
                "message_id": message_id,
                "snapshot_message_id": None,
                "tracking_path": tracking_path,
                "backup_file_name": backup.get("backupFileName"),
                "backup_time": backup.get("backupTime"),
                "real_parent_dir": backup.get("realParentDir"),
                "is_snapshot_update": 1 if record.get("isSnapshotUpdate") else 0,
                "occurred_at": snapshot.get("timestamp") or record.get("timestamp"),
            })
    if not rows:
        rows.append({
            "entry_kind": "snapshot", "message_id": message_id, "snapshot_message_id": None,
            "tracking_path": None, "backup_file_name": None, "backup_time": None,
            "real_parent_dir": None, "is_snapshot_update": 0,
            "occurred_at": snapshot.get("timestamp") or record.get("timestamp"),
        })
    return rows


def _session_columns(record: dict[str, Any], kind: str, columns: dict[str, Any]) -> None:
    """Fold a session-grained record into the session row. Later records win, so the stored value
    is the session's current one."""
    if kind == "custom-title":
        columns["custom_title"] = _text(record.get("title") or record.get("customTitle"))
    elif kind == "ai-title":
        columns["ai_title"] = _text(record.get("title") or record.get("aiTitle"))
    elif kind == "mode":
        columns["mode"] = _text(record.get("mode"))
    elif kind == "permission-mode":
        columns["permission_mode"] = _text(record.get("permissionMode") or record.get("mode"))
    elif kind == "last-prompt":
        columns["last_prompt"] = _text(record.get("lastPrompt"))
        columns["last_prompt_leaf_uuid"] = record.get("leafUuid")
    elif kind == "bridge-session":
        columns["bridge_session_id"] = record.get("bridgeSessionId")
        columns["bridge_last_sequence_num"] = record.get("lastSequenceNum")
        columns["owner_account_uuid"] = record.get("ownerAccountUuid")
        columns["owner_organization_uuid"] = record.get("ownerOrganizationUuid")


def parse(data: bytes, transcript_path: str = "") -> ParsedSession:
    """Parse a whole Claude transcript. Never refuses on an unknown type."""
    columns: dict[str, Any] = {}
    records: list[ParsedRecord] = []
    file_history: list[dict[str, Any]] = []
    queue_events: list[dict[str, Any]] = []
    subagents: dict[str, dict[str, Any]] = {}
    findings: list[str] = []
    session_ids: set[str] = set()
    agent_ids: set[str] = set()
    journal_lines = other_lines = 0
    message_lines = agent_message_lines = sidechain_message_lines = 0
    first_seen = last_seen = ""

    for number, offset, raw in _lines(data):
        record = _load(raw)
        if record is None:
            findings.append(f"line {number}: unparsable JSON, skipped")
            continue
        if not isinstance(record.get("type", ""), (str, type(None))):
            findings.append(f"line {number}: type is not text, skipped")
            continue
        kind = str(record.get("type") or "")
        session = record.get("sessionId")
        if kind:
            if isinstance(session, str) and session:
                session_ids.add(session)
            agent = record.get("agentId")
            if isinstance(agent, str) and agent:
                agent_ids.add(agent)
            if kind in ("user", "assistant"):
                message_lines += 1
                if isinstance(agent, str) and agent:
                    agent_message_lines += 1
                    if record.get("isSidechain") is True:
                        sidechain_message_lines += 1
            if kind in ("started", "result") and record.get("key"):
                journal_lines += 1
            else:
                other_lines += 1
        stamp = record.get("timestamp")
        stamp = stamp if isinstance(stamp, str) else ""
        if stamp:
            first_seen = first_seen or stamp
            last_seen = max(last_seen, stamp)
        for column, key in (("entrypoint", "entrypoint"), ("user_type", "userType"),
                            ("client_version", "version"), ("slug", "slug")):
            if record.get(key) and not columns.get(column):
                columns[column] = record[key]

        if kind in SESSION_TYPES:
            _session_columns(record, kind, columns)
        if kind in ("file-history-snapshot", "file-history-delta"):
            file_history.extend(_file_history(record, kind))
            continue
        if kind in ("started", "result"):
            key = str(record.get("key") or "")
            run = subagents.setdefault(key, {
                "run_key": key, "agent_id": str(record.get("agentId") or ""),
                "started_line": None, "result_line": None, "returned": 0,
                "output_shape": None, "outputs": [],
            })
            if record.get("agentId"):
                run["agent_id"] = str(record["agentId"])
            if kind == "started":
                run["started_line"] = number
            else:
                run["result_line"] = number
                run["returned"] = 1
                payload = record.get("result")
                run["output_shape"] = None
                run["outputs"] = []
                if isinstance(payload, (dict, str)):
                    run["output_shape"] = output_shape(payload)
                    run["outputs"] = subagent_outputs(payload)
            continue
        if kind == "queue-operation":
            content = record.get("content")
            queue_events.append({
                "operation": str(record.get("operation") or "unknown"),
                "content_sha256": part(0, "text", content).value_sha256 if content is not None else None,
                "occurred_at": stamp,
                "source_line": number,
                "byte_start": offset,
                "byte_length": len(raw),
            })
        if kind not in RECORD_TYPES:
            findings.append(f"line {number}: unmapped Claude type {kind!r}, stored unclassified")

        message = record.get("message")
        message = message if isinstance(message, dict) else {}
        family = claude_user_family(record) if kind == "user" \
            else family_for("claude", kind, record.get("subtype"))
        children: dict[str, Any] = {}
        if kind == "attachment":
            children["attachment"] = _attachment(record)
        if kind == "system" and record.get("subtype") == "compact_boundary":
            children["compaction"] = _compaction(record)
        if kind == "assistant":
            children["token_usage"] = _usage(message)
        content_parts = _parts(message)
        if kind == "system" and "content" in record:
            content_parts.append(part(len(content_parts), "system_content", record["content"]))
        content_parts.extend(event_parts(record, len(content_parts)))
        content_parts.extend(message_metadata(record, len(content_parts)))
        if kind == "attachment":
            body = record.get("attachment")
            content_parts.extend(attachment_parts(body, len(content_parts)))
            if isinstance(body, dict) and body.get("type") not in ATTACHMENT_FIELDS:
                findings.append(f"line {number}: unmapped Claude attachment subtype")
        if kind == "atis-latch":
            content_parts = [part(0, "atis", record.get("atis"))]
        elif kind == "agent-name":
            content_parts = [part(0, "agent_name", record.get("agentName"))]
        records.append(ParsedRecord(
            native_type=kind or "unknown",
            kaizen_family=family,
            occurred_at=stamp,
            byte_start=offset,
            byte_length=len(raw),
            line=number,
            columns={
                "native_subtype": record.get("subtype"),
                "uuid": record.get("uuid"),
                "parent_uuid": record.get("parentUuid"),
                "logical_parent_uuid": record.get("logicalParentUuid"),
                "is_sidechain": _flag(record.get("isSidechain")),
                "is_compact_summary": _flag(record.get("isCompactSummary")),
                "is_meta": _flag(record.get("isMeta")),
                "request_id": record.get("requestId"),
                "prompt_id": record.get("promptId"),
                "agent_id": record.get("agentId"),
                "source_tool_assistant_uuid": record.get("sourceToolAssistantUUID"),
                "prompt_source": record.get("promptSource"),
                "origin_kind": _origin(record),
                "model": message.get("model"),
                "effort": record.get("effort") or record.get("perTurnEffort"),
                "stop_reason": message.get("stop_reason"),
                "cwd": record.get("cwd"),
                "git_branch": record.get("gitBranch"),
                "permission_mode": record.get("permissionMode"),
            },
            parts=tuple(content_parts),
            children=children,
        ))

    native_session_id, parent_session_id, agent_id = transcript_identity(
        transcript_path, session_ids, agent_ids, bool(journal_lines and not other_lines),
        payload_agent=bool(message_lines and sidechain_message_lines == message_lines),
        ambiguous_agent=bool(message_lines and agent_message_lines == message_lines))
    columns.update({
        "first_seen_at": first_seen or last_seen,
        "last_seen_at": last_seen or first_seen,
        "record_count": len(records),
        "transcript_path": transcript_path,
        "parent_session_id": parent_session_id,
        "agent_id": agent_id,
    })
    return ParsedSession(
        provider="claude",
        native_session_id=native_session_id,
        columns=columns,
        records=tuple(records),
        children={"file_history": file_history, "queue_event": queue_events,
                  "subagent": list(subagents.values())},
        findings=tuple(findings[:200]),
    )


def _flag(value: Any) -> int | None:
    return None if value is None else (1 if value else 0)


def _text(value: Any, limit: int = 4000) -> str | None:
    if value is None:
        return None
    bounded = part(0, "text", value).value
    return bounded[:limit] if bounded else None


def _origin(record: dict[str, Any]) -> Any:
    origin = record.get("origin")
    return origin.get("kind") if isinstance(origin, dict) else None


__all__ = ["CONTENT_PARTS", "RECORD_TYPES", "SESSION_TYPES", "parse"]
