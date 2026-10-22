"""Parse Codex rollout identity, source occurrences, bounded content, and relationships."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

from ..parsed import ParsedRecord, ParsedSession, sha256_text, text_of
from .payloads import (bounded_text, content_part, known_parts, message_text,
                       record_family, record_role, replacement_part)
from .metadata import supplemental_parts

# payload.type values whose payload carries conversational content worth normalizing.
CONTENT_PAYLOADS = {
    "message": "content", "agent_message": "content", "user_message": "message",
    "custom_tool_call": "input", "custom_tool_call_output": "output",
    "function_call": "arguments", "function_call_output": "output",
    "reasoning": "summary",
}
_TURN_KINDS = ("task_started", "task_complete", "turn_aborted")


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


def _passthrough(payload: dict[str, Any]) -> dict[str, Any]:
    meta = payload.get("internal_chat_message_metadata_passthrough")
    return meta if isinstance(meta, dict) else {}


def _parts(payload: dict[str, Any], payload_type: str) -> list:
    key = CONTENT_PAYLOADS.get(payload_type)
    if key is None:
        return []
    value = payload.get(key)
    if payload_type == "agent_message" and value is None:
        value = payload.get("message")
    if value is None:
        return []
    tool = payload.get("name")
    tool = str(tool) if isinstance(tool, str) and tool else None
    if isinstance(value, list):
        built = []
        for index, element in enumerate(value):
            if isinstance(element, dict) and isinstance(element.get("type"), str):
                inner = element.get("text", element.get("content", element))
                built.append(content_part(index, str(element["type"]), inner, tool))
            else:
                built.append(content_part(index, payload_type, element, tool))
        return built
    return [content_part(0, payload_type, value, tool)]


def _token_usage(payload: dict[str, Any]) -> dict[str, Any]:
    info = payload.get("info")
    info = info if isinstance(info, dict) else {}
    usage = info.get("total_token_usage") or info.get("last_token_usage") or info
    usage = usage if isinstance(usage, dict) else {}
    last = info.get("last_token_usage")
    last = last if isinstance(last, dict) else {}
    limits = payload.get("rate_limits")
    limits = limits if isinstance(limits, dict) else {}
    primary = limits.get("primary")
    primary = primary if isinstance(primary, dict) else {}
    secondary = limits.get("secondary")
    secondary = secondary if isinstance(secondary, dict) else {}
    return {
        "input_tokens": usage.get("input_tokens"),
        "cached_input_tokens": usage.get("cached_input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        "reasoning_output_tokens": usage.get("reasoning_output_tokens"),
        "total_tokens": usage.get("total_tokens"),
        "cache_write_input_tokens": usage.get("cache_write_input_tokens"),
        "last_input_tokens": last.get("input_tokens"),
        "last_cached_input_tokens": last.get("cached_input_tokens"),
        "last_cache_write_input_tokens": last.get("cache_write_input_tokens"),
        "last_output_tokens": last.get("output_tokens"),
        "last_reasoning_output_tokens": last.get("reasoning_output_tokens"),
        "last_total_tokens": last.get("total_tokens"),
        "model_context_window": info.get("model_context_window"),
        "rate_limit_primary_used_percent": primary.get("used_percent"),
        "rate_limit_secondary_used_percent": secondary.get("used_percent"),
    }


def _world_state(payload: dict[str, Any]) -> dict[str, Any]:
    roots = payload.get("workspace_roots")
    state = payload.get("state")
    environments = state.get("environments") if isinstance(state, dict) else None
    environments = environments if isinstance(environments, dict) else {}
    return {
        "trigger_turn": payload.get("trigger_turn"),
        "cwd": payload.get("cwd"),
        "workspace_roots": text_of(roots)[:4000] if roots is not None else None,
        "approval_policy": text_of(payload.get("approval_policy")) or None,
        "approvals_reviewer": text_of(payload.get("approvals_reviewer")) or None,
        "sandbox_policy": text_of(payload.get("sandbox_policy")) or None,
        "permission_profile": text_of(payload.get("permission_profile")) or None,
        "model": payload.get("model"),
        "current_date": payload.get("current_date", environments.get("current_date")),
        "timezone": payload.get("timezone", environments.get("timezone")),
        "is_full": 1 if payload.get("full") else 0,
    }


def _patch(payload: dict[str, Any]) -> dict[str, Any]:
    changes = payload.get("changes")
    stdout, stderr = payload.get("stdout"), payload.get("stderr")
    return {
        "call_id": payload.get("call_id"),
        "turn_id": payload.get("turn_id"),
        "success": 1 if payload.get("success") else 0,
        "status": payload.get("status"),
        "changed_path_count": len(changes) if isinstance(changes, (dict, list)) else None,
        "stdout_sha256": content_part(0, "stdout", stdout).value_sha256 if stdout is not None else None,
        "stderr_sha256": content_part(0, "stderr", stderr).value_sha256 if stderr is not None else None,
    }


def _web_search(payload: dict[str, Any]) -> dict[str, Any]:
    action = payload.get("action")
    action = action if isinstance(action, dict) else {}
    results = payload.get("results")
    results = results if isinstance(results, list) else []
    return {
        "call_id": payload.get("call_id"),
        "query": _bounded(payload.get("query"), 4000),
        "action_type": action.get("type") or payload.get("action_type"),
        "action_url": bounded_text(action.get("url")),
        "action_queries": bounded_text(action.get("queries")) if action.get("queries") else None,
        "action_pattern": bounded_text(action.get("pattern")),
        "result_count": len(results),
        "results": [_web_result(index, element) for index, element in enumerate(results)],
    }


def _web_result(index: int, element: Any) -> dict[str, Any]:
    element = element if isinstance(element, dict) else {"snippet": element}
    return {
        "result_index": index,
        "result_type": element.get("type"),
        "ref_id": element.get("ref_id"),
        "title": _bounded(element.get("title"), 1000),
        "snippet": _bounded(element.get("snippet"), 4000),
        "domain": bounded_text(element.get("domain")),
        "url": bounded_text(element.get("url")),
        "thumbnail_url": bounded_text(element.get("thumbnail_url")),
    }


def _compaction(payload: dict[str, Any]) -> dict[str, Any]:
    history = payload.get("replacement_history")
    history = history if isinstance(history, list) else []
    return {
        "window_number": payload.get("window_number"),
        "window_id": payload.get("window_id"),
        "previous_window_id": payload.get("previous_window_id"),
        "first_window_id": payload.get("first_window_id"),
        "summary_message": _bounded(payload.get("message"), 4000),
        "replacement_count": len(history),
        "messages": [_replacement(index, element) for index, element in enumerate(history)],
    }


def _replacement(index: int, element: Any) -> dict[str, Any]:
    element = element if isinstance(element, dict) else {"content": element}
    meta = element.get("internal_chat_message_metadata_passthrough")
    meta = meta if isinstance(meta, dict) else {}
    content = element.get("content", element.get("message"))
    built = replacement_part(index, content)
    return {
        "message_index": index,
        "native_message_id": element.get("id"),
        "role": element.get("role"),
        "author": element.get("author"),
        "recipient": element.get("recipient"),
        "turn_id": meta.get("turn_id"),
        "value": built.value,
        "value_sha256": built.value_sha256,
        "value_bytes": built.value_bytes,
        "truncated": 1 if built.truncated else 0,
    }


def _session_meta(payload: dict[str, Any], columns: dict[str, Any]) -> None:
    instructions = payload.get("instructions")
    if instructions is None:
        instructions = payload.get("base_instructions")
    for column, key in (("cwd", "cwd"), ("originator", "originator"),
                        ("cli_version", "cli_version"), ("source", "source"),
                        ("thread_source", "thread_source"),
                        ("model_provider", "model_provider"), ("multi_agent_version", "multi_agent_version")):
        if payload.get(key) is not None:
            columns[column] = bounded_text(payload[key])
    if instructions is not None:
        columns["base_instructions_sha256"] = content_part(0, "encrypted_content", instructions).value_sha256
    if isinstance(payload.get("session_id"), str) and payload["session_id"]:
        columns["root_session_id"] = payload["session_id"]
    source = payload.get("source")
    subagent = source.get("subagent") if isinstance(source, dict) else None
    spawn = subagent.get("thread_spawn") if isinstance(subagent, dict) else None
    parent = spawn.get("parent_thread_id") if isinstance(spawn, dict) else None
    if not isinstance(parent, str) or not parent:
        parent = payload.get("parent_thread_id")
    if isinstance(parent, str) and parent:
        columns["parent_thread_id"] = parent


def _subagent(native_type: str, payload_type: str | None, payload: dict[str, Any],
              line: int) -> dict[str, Any] | None:
    if native_type == "inter_agent_communication_metadata":
        if payload.get("trigger_turn") in (None, ""):
            return None
    elif payload_type != "sub_agent_activity":
        return None
    elif not any(payload.get(key) is not None for key in
                 ("event_id", "agent_thread_id", "agent_path", "kind", "occurred_at_ms")):
        return None
    return {
        "event_id": payload.get("event_id"), "agent_thread_id": payload.get("agent_thread_id"),
        "agent_path": bounded_text(payload.get("agent_path")),
        "kind": str(payload.get("kind") or native_type),
        "occurred_at_ms": payload.get("occurred_at_ms"),
        "trigger_turn": bounded_text(payload.get("trigger_turn")), "source_line": line,
    }


def _message_hash(payload_type: str | None, payload: dict[str, Any]) -> str | None:
    if payload_type not in ("message", "agent_message", "user_message"):
        return None
    return sha256_text(message_text(payload.get("content", payload.get("message"))))


def parse(data: bytes, transcript_path: str = "") -> ParsedSession:
    """Parse a whole Codex rollout. Never refuses on an unknown kind."""
    columns: dict[str, Any] = {}
    records: list[ParsedRecord] = []
    turns: dict[str, dict[str, Any]] = {}
    findings: list[str] = []
    native_session_id = ""
    turn_model: str | None = None
    first_seen = last_seen = ""

    for number, offset, raw in _lines(data):
        record = _load(raw)
        if record is None:
            findings.append(f"line {number}: unparsable JSON, skipped")
            continue
        if not isinstance(record.get("type", ""), (str, type(None))):
            findings.append(f"line {number}: type is not text, skipped")
            continue
        native_type = str(record.get("type") or "")
        payload = record.get("payload")
        payload = payload if isinstance(payload, dict) else {}
        payload_type = payload.get("type")
        payload_type = str(payload_type) if isinstance(payload_type, str) else None
        stamp = record.get("timestamp")
        stamp = stamp if isinstance(stamp, str) else ""
        if stamp:
            first_seen = first_seen or stamp
            last_seen = max(last_seen, stamp)

        if native_type == "session_meta":
            identity = payload.get("id")
            if isinstance(identity, str) and identity:
                native_session_id = native_session_id or identity
                if identity == native_session_id:
                    _session_meta(payload, columns)
        elif native_type == "turn_context":
            model = payload.get("model")
            turn_model = str(model) if isinstance(model, str) and model else turn_model
            turn = turns.setdefault(str(payload.get("turn_id") or ""), _blank_turn(
                str(payload.get("turn_id") or "")))
            turn["model"] = turn_model
            if payload.get("model_context_window") is not None:
                turn["model_context_window"] = payload["model_context_window"]
        elif payload_type == "thread_goal_updated":
            columns["thread_goal"] = _bounded(payload.get("goal"), 4000)
        elif payload_type == "thread_settings_applied":
            columns["thread_settings"] = _bounded(payload.get("thread_settings"), 4000)
        elif native_type == "world_state" and payload.get("multi_agent_version") is not None:
            columns["multi_agent_version"] = text_of(payload["multi_agent_version"])

        if payload_type in _TURN_KINDS:
            _fold_turn(turns, payload, payload_type)
        family = record_family(native_type, payload_type, payload)
        if family == "unclassified":
            findings.append(
                f"line {number}: unmapped Codex kind {native_type!r}/{payload_type!r}, "
                "stored unclassified")
        meta = _passthrough(payload)
        children: dict[str, Any] = {}
        if payload_type == "token_count":
            children["token_usage"] = _token_usage(payload)
        elif native_type == "token_usage_record":
            children["token_usage"] = _token_usage({"info": payload.get("usage")})
        elif native_type == "world_state":
            children["world_state"] = _world_state(payload)
        elif payload_type == "patch_apply_end":
            children["patch"] = _patch(payload)
        elif payload_type == "web_search_end":
            children["web_search"] = _web_search(payload)
        elif native_type == "compacted":
            children["compaction"] = _compaction(payload)
        subagent = _subagent(native_type, payload_type, payload, number)
        if subagent is not None:
            children["subagent"] = subagent
        parts = _parts(payload, payload_type or "") + known_parts(native_type, payload_type or "", payload)
        parts.extend(supplemental_parts(native_type, payload_type, payload, len(parts)))
        item = payload.get("item") if payload_type == "item_completed" else None
        item = item if isinstance(item, dict) else {}

        records.append(ParsedRecord(
            native_type=native_type or "unknown",
            kaizen_family=family,
            occurred_at=stamp,
            byte_start=offset,
            byte_length=len(raw),
            line=number,
            columns={
                "native_payload_type": payload_type,
                "ordinal": record.get("ordinal"),
                "turn_id": payload.get("turn_id") or meta.get("turn_id"),
                "thread_id": payload.get("thread_id") or payload.get("threadId"),
                "call_id": payload.get("call_id"),
                "item_id": payload.get("id") or item.get("id"),
                "role": record_role(payload_type, payload),
                "phase": payload.get("phase"),
                "model": payload.get("model") or turn_model,
                "message_sha256": _message_hash(payload_type, payload),
                "author": payload.get("author"),
                "recipient": payload.get("recipient"),
            },
            parts=tuple(replace(part, part_index=index) for index, part in enumerate(parts)),
            children=children,
        ))

    columns.update({
        "first_seen_at": first_seen or last_seen,
        "last_seen_at": last_seen or first_seen,
        "record_count": len(records),
        "transcript_path": transcript_path,
    })
    return ParsedSession(
        provider="codex",
        native_session_id=native_session_id,
        columns=columns,
        records=tuple(records),
        children={"turn": list(turns.values())},
        findings=tuple(findings[:200]),
    )


def _blank_turn(turn_id: str) -> dict[str, Any]:
    return {
        "turn_id": turn_id, "model": None, "model_context_window": None,
        "collaboration_mode_kind": None, "started_at": None, "completed_at": None,
        "duration_ms": None, "time_to_first_token_ms": None, "turn_state": "started",
        "abort_reason": None, "error": None,
    }


def _bounded(value: Any, limit: int) -> str | None:
    text = bounded_text(value)
    return text[:limit] if text else None


def _fold_turn(turns: dict[str, dict[str, Any]], payload: dict[str, Any], kind: str) -> None:
    turn = turns.setdefault(str(payload.get("turn_id") or ""),
                            _blank_turn(str(payload.get("turn_id") or "")))
    if payload.get("started_at") is not None:
        turn["started_at"] = payload["started_at"]
    if kind == "task_started":
        turn["model_context_window"] = payload.get("model_context_window") \
            or turn["model_context_window"]
        turn["collaboration_mode_kind"] = payload.get("collaboration_mode_kind")
    elif kind == "task_complete":
        turn["turn_state"] = "completed"
        turn["completed_at"] = payload.get("completed_at")
        turn["duration_ms"] = payload.get("duration_ms")
        turn["time_to_first_token_ms"] = payload.get("time_to_first_token_ms")
        turn["error"] = _bounded(payload.get("error"), 1000)
    else:
        turn["turn_state"] = "aborted"
        turn["completed_at"] = payload.get("completed_at")
        turn["duration_ms"] = payload.get("duration_ms")
        turn["abort_reason"] = _bounded(payload.get("reason"), 1000)


__all__ = ["CONTENT_PAYLOADS", "parse"]
