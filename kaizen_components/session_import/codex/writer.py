"""Persist Codex source occurrences and deterministic compaction relationships."""

from __future__ import annotations

from typing import Any

from ..parsed import ParsedRecord, ParsedSession
from ..writer_support import insert_row, pick, update_row

SESSION_COLUMNS = (
    "native_session_id", "transcript_path", "provider", "parser_version",
    "controller_classification", "source_machine_id_hash", "observed_byte_length",
    "verified_prefix_bytes", "verified_prefix_sha256", "thread_name", "thread_goal",
    "thread_settings", "cwd", "originator", "cli_version", "source", "thread_source",
    "model_provider", "base_instructions_sha256", "multi_agent_version", "first_seen_at",
    "last_seen_at", "updated_at", "record_count", "state", "created_at",
    "root_session_id", "parent_thread_id",
)
RECORD_COLUMNS = ("native_payload_type", "ordinal", "turn_id", "thread_id", "call_id", "item_id",
                  "role", "phase", "model", "message_sha256", "author", "recipient")
PART_COLUMNS = ("part_index", "part_type", "tool_name", "value", "value_sha256", "value_bytes",
                "truncated")
USAGE_COLUMNS = ("input_tokens", "cached_input_tokens", "output_tokens",
                 "reasoning_output_tokens", "total_tokens", "rate_limit_primary_used_percent",
                 "rate_limit_secondary_used_percent", "cache_write_input_tokens", "last_input_tokens",
                 "last_cached_input_tokens", "last_cache_write_input_tokens", "last_output_tokens",
                 "last_reasoning_output_tokens", "last_total_tokens", "model_context_window")
TURN_COLUMNS = ("turn_id", "model", "model_context_window", "collaboration_mode_kind",
                "started_at", "completed_at", "duration_ms", "time_to_first_token_ms",
                "turn_state", "abort_reason", "error")
WORLD_STATE_COLUMNS = ("trigger_turn", "cwd", "workspace_roots", "approval_policy",
                       "approvals_reviewer", "sandbox_policy", "permission_profile", "model",
                       "current_date", "timezone", "is_full")
PATCH_COLUMNS = ("call_id", "turn_id", "success", "status", "changed_path_count", "stdout_sha256",
                 "stderr_sha256")
SUBAGENT_COLUMNS = ("event_id", "agent_thread_id", "agent_path", "kind", "occurred_at_ms",
                    "source_line", "trigger_turn")
COMPACTION_COLUMNS = ("window_number", "window_id", "previous_window_id", "first_window_id",
                      "summary_message", "replacement_count")
MESSAGE_COLUMNS = ("message_index", "native_message_id", "role", "author", "recipient", "turn_id",
                   "codex_session_record_id", "value", "value_sha256", "value_bytes", "truncated")
WEB_SEARCH_COLUMNS = ("call_id", "query", "action_type", "action_url", "action_queries",
                      "action_pattern", "result_count")
WEB_RESULT_COLUMNS = ("result_index", "result_type", "ref_id", "title", "snippet", "domain",
                      "url", "thumbnail_url")


def upsert_session(conn: Any, session: ParsedSession, observed: dict[str, Any],
                   created_at: str) -> tuple[str, bool]:
    """Create the session row, or refresh the mutable half of an existing one."""
    row = conn.execute(
        "SELECT id FROM codex_agent_sessions WHERE native_session_id = ?",
        (session.native_session_id,),
    ).fetchone()
    values = pick({**session.columns, **observed,
                   "native_session_id": session.native_session_id,
                   "provider": "codex", "created_at": created_at}, SESSION_COLUMNS)
    values["state"] = observed.get("state", "active")
    if row is None:
        return insert_row(conn, "codex_agent_sessions", "xas", values), True
    session_id = str(row[0])
    mutable = {key: value for key, value in values.items()
               if key not in ("native_session_id", "provider", "created_at", "state")}
    update_row(conn, "codex_agent_sessions", session_id, mutable)
    return session_id, False


def imported_lines(conn: Any, session_id: str) -> set[int]:
    """Lines already stored, so a reconcile inserts only what was appended."""
    return {int(row[0]) for row in conn.execute(
        "SELECT line FROM codex_session_record WHERE codex_session_id = ?", (session_id,))}


def write_records(conn: Any, session_id: str, attempt_id: str, session: ParsedSession,
                  seen: set[int]) -> dict[str, int]:
    """Write every record-grained row: records, parts, usage, world state, patches, searches and compactions."""
    counts: dict[str, int] = {}
    pending_compactions: list[tuple[str, dict[str, Any]]] = []
    for record in session.records:
        if record.line in seen:
            counts["skipped"] = counts.get("skipped", 0) + 1
            continue
        record_id = insert_row(conn, "codex_session_record", "xsr", {
            "codex_session_id": session_id,
            "import_attempt_id": attempt_id,
            "native_type": record.native_type,
            "kaizen_family": record.kaizen_family,
            "occurred_at": record.occurred_at or "",
            "byte_start": record.byte_start,
            "byte_length": max(record.byte_length, 1),
            "line": record.line,
            **pick(record.columns, RECORD_COLUMNS),
        })
        counts["codex_session_record"] = counts.get("codex_session_record", 0) + 1
        _write_parts(conn, record_id, record, counts)
        compaction = _write_children(conn, session_id, record_id, record, counts)
        if compaction is not None:
            pending_compactions.append(compaction)

    # Full message hashes support bounded parts; line bounds exclude later source occurrences.
    if pending_compactions:
        index = _content_index(conn, session_id)
        for compaction_id, compaction in pending_compactions:
            _write_compaction_messages(conn, index, compaction_id, compaction, counts)
    return counts


def _write_parts(conn: Any, record_id: str, record: ParsedRecord,
                 counts: dict[str, int]) -> None:
    for element in record.parts:
        insert_row(conn, "codex_session_record_part", "xrp", {
            "record_id": record_id,
            **pick({
                "part_index": element.part_index, "part_type": element.part_type,
                "tool_name": element.tool_name, "value": element.value,
                "value_sha256": element.value_sha256, "value_bytes": element.value_bytes,
                "truncated": 1 if element.truncated else 0,
            }, PART_COLUMNS),
        })
        counts["codex_session_record_part"] = counts.get("codex_session_record_part", 0) + 1


def _write_children(conn: Any, session_id: str, record_id: str, record: ParsedRecord,
                    counts: dict[str, int]) -> tuple[str, dict[str, Any]] | None:
    """Write this record's child rows, returning a compaction awaiting its message list."""
    usage = record.children.get("token_usage")
    if usage:
        insert_row(conn, "codex_session_token_usage", "xtu",
                   {"record_id": record_id, **pick(usage, USAGE_COLUMNS)})
        counts["codex_session_token_usage"] = counts.get("codex_session_token_usage", 0) + 1
    world_state = record.children.get("world_state")
    if world_state:
        insert_row(conn, "codex_session_world_state", "xws",
                   {"record_id": record_id, **pick(world_state, WORLD_STATE_COLUMNS)})
        counts["codex_session_world_state"] = counts.get("codex_session_world_state", 0) + 1
    patch = record.children.get("patch")
    if patch:
        insert_row(conn, "codex_session_patch", "xsp",
                   {"record_id": record_id, **pick(patch, PATCH_COLUMNS)})
        counts["codex_session_patch"] = counts.get("codex_session_patch", 0) + 1
    search = record.children.get("web_search")
    if search:
        _write_web_search(conn, record_id, search, counts)
    subagent = record.children.get("subagent")
    if subagent:
        insert_row(conn, "codex_session_subagent", "xsa", {
            "codex_session_id": session_id, "record_id": record_id,
            **pick(subagent, SUBAGENT_COLUMNS),
        })
        counts["codex_session_subagent"] = counts.get("codex_session_subagent", 0) + 1
    compaction = record.children.get("compaction")
    if compaction:
        compaction_id = insert_row(conn, "codex_session_compaction", "xcc",
                                   {"record_id": record_id,
                                    **pick(compaction, COMPACTION_COLUMNS)})
        counts["codex_session_compaction"] = counts.get("codex_session_compaction", 0) + 1
        return compaction_id, {**compaction, "source_line": record.line}
    return None


def _write_web_search(conn: Any, record_id: str, search: dict[str, Any],
                      counts: dict[str, int]) -> None:
    search_id = insert_row(conn, "codex_session_web_search", "xwq",
                           {"record_id": record_id, **pick(search, WEB_SEARCH_COLUMNS)})
    counts["codex_session_web_search"] = counts.get("codex_session_web_search", 0) + 1
    for result in search.get("results") or []:
        insert_row(conn, "codex_session_web_search_result", "xwr",
                   {"web_search_id": search_id, **pick(result, WEB_RESULT_COLUMNS)})
        counts["codex_session_web_search_result"] = \
            counts.get("codex_session_web_search_result", 0) + 1


def _content_index(conn: Any, session_id: str) -> dict[tuple[str, str | None], tuple[str, int]]:
    """Map full message hashes and roles to their earliest source occurrence."""
    index: dict[tuple[str, str | None], tuple[str, int]] = {}
    for record_id, digest, role, line in conn.execute(
        "SELECT id, message_sha256, role, line FROM codex_session_record "
        "WHERE codex_session_id = ? AND message_sha256 IS NOT NULL ORDER BY line", (session_id,)):
        index.setdefault((str(digest), role), (str(record_id), int(line)))
    return index


def _write_compaction_messages(conn: Any,
                               index: dict[tuple[str, str | None], tuple[str, int]], compaction_id: str,
                               compaction: dict[str, Any], counts: dict[str, int]) -> None:
    for message in compaction.get("messages") or []:
        candidate = index.get((str(message.get("value_sha256") or ""), message.get("role")))
        held_by = candidate[0] if candidate and candidate[1] < compaction["source_line"] else None
        values = pick({**message, "codex_session_record_id": held_by}, MESSAGE_COLUMNS)
        if held_by:
            values["value"] = None
        insert_row(conn, "codex_session_compaction_message", "xcm",
                   {"compaction_id": compaction_id, **values})
        counts["codex_session_compaction_message"] = \
            counts.get("codex_session_compaction_message", 0) + 1


def write_session_children(conn: Any, session_id: str, session: ParsedSession,
                           counts: dict[str, int]) -> None:
    """Upsert session turns while preserving creation provenance and current hashes."""
    existing_turns = {str(row[0]): str(row[1]) for row in conn.execute(
        "SELECT turn_id, id FROM codex_session_turn WHERE codex_session_id = ?", (session_id,))}
    for turn in session.children.get("turn", []):
        turn_id = str(turn.get("turn_id") or "")
        if not turn_id:
            continue
        values = pick(turn, TURN_COLUMNS)
        if turn_id in existing_turns:
            mutable = {key: value for key, value in values.items() if key != "turn_id"}
            update_row(conn, "codex_session_turn", existing_turns[turn_id], mutable)
            continue
        existing_turns[turn_id] = insert_row(
            conn, "codex_session_turn", "xst", {"codex_session_id": session_id, **values})
        counts["codex_session_turn"] = counts.get("codex_session_turn", 0) + 1

__all__ = ["imported_lines", "upsert_session", "write_records", "write_session_children"]
