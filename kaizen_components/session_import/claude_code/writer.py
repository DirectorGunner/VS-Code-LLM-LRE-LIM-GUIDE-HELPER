"""Write a parsed Claude transcript into the eleven Claude tables.

Every column named in the table specification has a producer here. A column left NULL is left NULL
because the source genuinely lacks the field, never because the writer skipped it, which is what
lets the coverage report tell those two cases apart.

Import is incremental. Records already imported are identified by ``(claude_session_id, line)`` and
skipped, so reconciling an unchanged transcript inserts nothing and reconciling a grown one inserts
only what was appended.
"""

from __future__ import annotations

from typing import Any

from ..parsed import ParsedRecord, ParsedSession
from ..writer_support import insert_row, pick, update_row

SESSION_COLUMNS = (
    "native_session_id", "transcript_path", "provider", "parser_version",
    "controller_classification", "source_machine_id_hash", "observed_byte_length",
    "verified_prefix_bytes", "verified_prefix_sha256", "custom_title", "ai_title", "mode",
    "permission_mode", "last_prompt", "last_prompt_leaf_uuid", "bridge_session_id",
    "bridge_last_sequence_num", "owner_account_uuid", "owner_organization_uuid", "entrypoint",
    "user_type", "client_version", "slug", "first_seen_at", "last_seen_at", "record_count",
    "state", "created_at", "parent_session_id", "agent_id",
)
RECORD_COLUMNS = (
    "native_subtype", "uuid", "parent_uuid", "logical_parent_uuid", "is_sidechain",
    "is_compact_summary", "is_meta", "request_id", "prompt_id", "agent_id",
    "source_tool_assistant_uuid", "prompt_source", "origin_kind", "model", "effort",
    "stop_reason", "cwd", "git_branch", "permission_mode",
)
PART_COLUMNS = ("part_index", "part_type", "tool_name", "tool_use_id", "value", "value_sha256",
                "value_bytes", "truncated")
ATTACHMENT_COLUMNS = ("hook_event", "hook_name", "command", "exit_code", "duration_ms",
                      "stdout_sha256", "stderr_sha256")
COMPACTION_COLUMNS = ("trigger", "pre_tokens", "post_tokens", "cumulative_dropped_tokens",
                      "preserved_messages", "duration_ms")
FILE_HISTORY_COLUMNS = ("entry_kind", "message_id", "snapshot_message_id", "tracking_path",
                        "backup_file_name", "backup_time", "real_parent_dir",
                        "is_snapshot_update", "occurred_at")
SUBAGENT_COLUMNS = ("agent_id", "run_key", "started_line", "result_line", "returned",
                    "output_shape")
OUTPUT_COLUMNS = ("output_kind", "output_index", "claim", "severity", "verdict", "file", "line",
                  "subplan", "question", "answer", "supersedes", "original", "replacement",
                  "rationale", "risk", "summary", "evidence", "body", "value_sha256",
                  "value_bytes", "truncated")
QUEUE_COLUMNS = ("operation", "content_sha256", "occurred_at", "source_line", "byte_start",
                 "byte_length")
USAGE_COLUMNS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens",
                 "output_tokens", "thinking_tokens", "cache_creation_ephemeral_5m",
                 "cache_creation_ephemeral_1h", "service_tier", "inference_geo",
                 "web_search_requests", "web_fetch_requests", "speed", "iteration_count")
ITERATION_COLUMNS = ("iteration_index", "iteration_type", "input_tokens", "output_tokens",
                     "cache_read_input_tokens", "cache_creation_input_tokens",
                     "cache_creation_ephemeral_5m", "cache_creation_ephemeral_1h")


def upsert_session(conn: Any, session: ParsedSession, observed: dict[str, Any],
                   created_at: str) -> tuple[str, bool]:
    """Create the session row, or refresh the mutable half of an existing one.

    Returns ``(session_id, created)``. The observed columns and the session-grained titles, modes,
    and counters are refreshed on every reconcile because they describe the file's current state.
    """
    row = conn.execute(
        "SELECT id FROM claude_agent_sessions WHERE native_session_id = ?",
        (session.native_session_id,),
    ).fetchone()
    values = pick({**session.columns, **observed,
                   "native_session_id": session.native_session_id,
                   "provider": "claude", "created_at": created_at}, SESSION_COLUMNS)
    values["state"] = observed.get("state", "active")
    if row is None:
        return insert_row(conn, "claude_agent_sessions", "cas", values), True
    session_id = str(row[0])
    mutable = {key: value for key, value in values.items()
               if key not in ("native_session_id", "provider", "created_at", "state")}
    update_row(conn, "claude_agent_sessions", session_id, mutable)
    return session_id, False


def imported_lines(conn: Any, session_id: str) -> set[int]:
    """Lines already stored, so a reconcile inserts only what was appended."""
    return {int(row[0]) for row in conn.execute(
        "SELECT line FROM claude_session_record WHERE claude_session_id = ?", (session_id,))}


def write_records(conn: Any, session_id: str, attempt_id: str, session: ParsedSession,
                  seen: set[int]) -> dict[str, int]:
    """Write every record-grained row: records, parts, attachments, compactions and token usage."""
    counts: dict[str, int] = {}
    for record in session.records:
        if record.line in seen:
            counts["skipped"] = counts.get("skipped", 0) + 1
            continue
        record_id = insert_row(conn, "claude_session_record", "csr", {
            "claude_session_id": session_id,
            "import_attempt_id": attempt_id,
            "native_type": record.native_type,
            "kaizen_family": record.kaizen_family,
            "occurred_at": record.occurred_at or "",
            "byte_start": record.byte_start,
            "byte_length": max(record.byte_length, 1),
            "line": record.line,
            **pick(record.columns, RECORD_COLUMNS),
        })
        counts["claude_session_record"] = counts.get("claude_session_record", 0) + 1
        _write_parts(conn, record_id, record, counts)
        _write_children(conn, record_id, record, counts)
    return counts


def _write_parts(conn: Any, record_id: str, record: ParsedRecord,
                 counts: dict[str, int]) -> None:
    for element in record.parts:
        insert_row(conn, "claude_session_record_part", "crp", {
            "record_id": record_id,
            **pick({
                "part_index": element.part_index, "part_type": element.part_type,
                "tool_name": element.tool_name, "tool_use_id": element.tool_use_id,
                "value": element.value, "value_sha256": element.value_sha256,
                "value_bytes": element.value_bytes, "truncated": 1 if element.truncated else 0,
            }, PART_COLUMNS),
        })
        counts["claude_session_record_part"] = counts.get("claude_session_record_part", 0) + 1


def _write_children(conn: Any, record_id: str, record: ParsedRecord,
                    counts: dict[str, int]) -> None:
    attachment = record.children.get("attachment")
    if attachment:
        insert_row(conn, "claude_session_attachment", "cat",
                   {"record_id": record_id, **pick(attachment, ATTACHMENT_COLUMNS)})
        counts["claude_session_attachment"] = counts.get("claude_session_attachment", 0) + 1
    compaction = record.children.get("compaction")
    if compaction:
        insert_row(conn, "claude_session_compaction", "ccb",
                   {"record_id": record_id, **pick(compaction, COMPACTION_COLUMNS)})
        counts["claude_session_compaction"] = counts.get("claude_session_compaction", 0) + 1
    usage = record.children.get("token_usage")
    if usage:
        usage_id = insert_row(conn, "claude_session_token_usage", "ctu",
                              {"record_id": record_id, **pick(usage, USAGE_COLUMNS)})
        counts["claude_session_token_usage"] = counts.get("claude_session_token_usage", 0) + 1
        for iteration in usage.get("iterations") or []:
            insert_row(conn, "claude_session_token_iteration", "cti",
                       {"token_usage_id": usage_id, **pick(iteration, ITERATION_COLUMNS)})
            counts["claude_session_token_iteration"] = \
                counts.get("claude_session_token_iteration", 0) + 1


def write_session_children(conn: Any, session_id: str, session: ParsedSession,
                           counts: dict[str, int]) -> None:
    """Write the session-grained children: file history, queue events and subagents."""
    existing_history = {row[0] for row in conn.execute(
        "SELECT message_id || '|' || COALESCE(tracking_path, '') FROM claude_session_file_history "
        "WHERE claude_session_id = ?", (session_id,))}
    for entry in session.children.get("file_history", []):
        key = f"{entry.get('message_id') or ''}|{entry.get('tracking_path') or ''}"
        if key in existing_history:
            continue
        existing_history.add(key)
        insert_row(conn, "claude_session_file_history", "cfh",
                   {"claude_session_id": session_id, **pick(entry, FILE_HISTORY_COLUMNS)})
        counts["claude_session_file_history"] = counts.get("claude_session_file_history", 0) + 1

    existing_queue = {row[0] for row in conn.execute(
        "SELECT source_line FROM claude_session_queue_event "
        "WHERE claude_session_id = ?", (session_id,))}
    for entry in session.children.get("queue_event", []):
        key = entry["source_line"]
        if key in existing_queue:
            continue
        existing_queue.add(key)
        insert_row(conn, "claude_session_queue_event", "cqe",
                   {"claude_session_id": session_id, **pick(entry, QUEUE_COLUMNS)})
        counts["claude_session_queue_event"] = counts.get("claude_session_queue_event", 0) + 1

    _write_subagents(conn, session_id, session, counts)


def _write_subagents(conn: Any, session_id: str, session: ParsedSession,
                     counts: dict[str, int]) -> None:
    existing = {str(row[0]): str(row[1]) for row in conn.execute(
        "SELECT run_key, id FROM claude_session_subagent WHERE claude_session_id = ?",
        (session_id,))}
    for run in session.children.get("subagent", []):
        run_key = str(run.get("run_key") or "")
        if not run_key:
            continue
        if run_key in existing:
            subagent_id = existing[run_key]
            update_row(conn, "claude_session_subagent", subagent_id, pick(run, SUBAGENT_COLUMNS))
        else:
            subagent_id = insert_row(conn, "claude_session_subagent", "csa",
                                     {"claude_session_id": session_id,
                                      **pick(run, SUBAGENT_COLUMNS)})
            existing[run_key] = subagent_id
            counts["claude_session_subagent"] = counts.get("claude_session_subagent", 0) + 1
        _sync_outputs(conn, subagent_id, run.get("outputs") or [], counts)


def _sync_outputs(conn: Any, subagent_id: str, outputs: list[dict[str, Any]],
                  counts: dict[str, int]) -> None:
    """Project the complete final result while retaining identities of surviving slots."""
    existing = {(row[1], row[2]): str(row[0]) for row in conn.execute(
        "SELECT id, output_kind, output_index FROM claude_session_subagent_output "
        "WHERE subagent_id = ?", (subagent_id,))}
    for output in outputs:
        key = (output["output_kind"], output["output_index"])
        output_id = existing.pop(key, None)
        values = pick(output, OUTPUT_COLUMNS)
        if output_id is not None:
            update_row(conn, "claude_session_subagent_output", output_id, values)
        else:
            insert_row(conn, "claude_session_subagent_output", "csao",
                       {"subagent_id": subagent_id, **values})
            counts["claude_session_subagent_output"] = \
                counts.get("claude_session_subagent_output", 0) + 1
    for output_id in existing.values():
        conn.execute("DELETE FROM claude_session_subagent_output WHERE id = ?", (output_id,))


__all__ = ["imported_lines", "upsert_session", "write_records", "write_session_children"]
