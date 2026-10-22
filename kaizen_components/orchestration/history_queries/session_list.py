"""Bounded top-level function fragments for kaizen_components.orchestration.history_service."""

from __future__ import annotations

from typing import Any, Callable

from kaizen_components.json_text import json_text
from .. import session_receipts
from ..history_service_support import (
    Mapping,
    TURN_IDLE,
    TURN_TERMINAL,
    _CLAUDE_CAPABILITY_PROBE_SUMMARY,
    canonical_snippet,
)


_TERMINAL_SESSION_STATES = ("closed", "canceled", "failed")


def _response_bytes(payload: Mapping[str, Any]) -> int:
    """Match loopback's ensure-ASCII JSON-Lines encoding, including its trailing newline."""

    return len((json_text(payload) + "\n").encode("utf-8"))


def build_session_list(
    db: Any,
    args: dict[str, Any],
    *,
    live_turn_states: dict[str, Any],
    live_session_ids: set,
    validate_list_request: Callable[[dict[str, Any]], dict[str, Any] | None],
    profile_event_max_turns: Callable[[Any, str], int | None],
    normalize_engine: Callable[[Any], str],
    response_budget: int,
    live_run_id_by_session: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Project the session/list wire shape from the typed session plane.

    The single source of the session/list row shape for the daemon loopback handler
    and the zero-process CLI session read. Pure DB reads through the injected ``db``
    module; no lock claim, no daemon side effect, no token. Each session projects exactly one
    synthetic run derived from the
    durable session envelope plus its typed turns, keyed by the live in-process run
    id when the conversation is live on this daemon and by the session id otherwise.

    ``live_turn_states`` is keyed by SESSION id;
    ``live_run_id_by_session`` maps live sessions to their in-process run ids so
    steer/interrupt/kill keep an addressable target.
    """
    denial = validate_list_request(args)
    if denial is not None:
        return denial

    live_run_id_by_session = live_run_id_by_session or {}
    requested_controller = args.get("controller")
    client_request_id = args.get("client_request_id")
    # The persisted session classification is canonical and never derived from a runtime or
    # billing label.
    stored_controller = requested_controller if requested_controller in (
        "kaizen_controlled", "externally_controlled") else None
    limit = int(args.get("limit") or 100)
    # The receipt row is the only request-replay authority. It links directly to the
    # stable session and typed turn.
    receipt_row = session_receipts.read_through(db.fetch_one, client_request_id)
    probe_filter = "NOT (controller = 'kaizen_controlled' AND mode = 'observe' AND summary = ?)"
    receipt_filter = ""
    receipt_params: tuple[Any, ...] = ()
    if receipt_row is not None and receipt_row.get("session_id"):
        receipt_filter = " AND kaizen_agent_sessions.id = ?"
        receipt_params = (str(receipt_row["session_id"]),)
    where = f" WHERE {probe_filter}" + (" AND controller = ?" if stored_controller else "") + receipt_filter
    filter_params: tuple[Any, ...] = (_CLAUDE_CAPABILITY_PROBE_SUMMARY,) + (
        (stored_controller,) if stored_controller else ()
    ) + receipt_params
    total_row = db.fetch_one(
        f"SELECT COUNT(*) FROM kaizen_agent_sessions{where}",
        filter_params,
    )
    total_sessions = int(total_row[0] if total_row else 0)
    params: tuple[Any, ...] = (*filter_params, limit)
    rows = db.fetch_all(
        "SELECT id, created_at, task_id, controller, mode, engine, auth_mode, state, "
        "requested_model, requested_reasoning_effort, permission_mode, profile_hash, summary, title, "
        "user_rating, user_rating_updated_at "
        f"FROM kaizen_agent_sessions{where} "
        "ORDER BY created_at DESC, id DESC LIMIT ?",
        params,
    )
    session_ids = [str(row[0]) for row in rows]

    turn_facts: dict[str, dict[str, Any]] = {}
    snippets: dict[str, Any] = {}
    last_reply_by_session: dict[str, Any] = {}
    for offset in range(0, len(session_ids), 400):
        chunk = session_ids[offset:offset + 400]
        placeholders = ",".join("?" for _ in chunk)
        for session_id, turn_count, failed_turns in db.fetch_all(
            "SELECT session_id, COUNT(*), "
            "SUM(CASE WHEN terminal_code IS NOT NULL THEN 1 ELSE 0 END) "
            f"FROM session_turn WHERE session_id IN ({placeholders}) GROUP BY session_id",
            tuple(chunk),
        ):
            turn_facts[str(session_id)] = {
                "turns": int(turn_count or 0),
                "failed": int(failed_turns or 0),
            }
        for session_id, snippet in db.fetch_all(
            "SELECT m.session_id, ("
            "SELECT COALESCE(GROUP_CONCAT(s.text, ''), '') "
            "FROM session_message_text_segment s WHERE s.message_id = m.id "
            "ORDER BY s.segment_number) "
            "FROM session_message m JOIN session_turn t ON t.id = m.turn_id "
            f"WHERE m.session_id IN ({placeholders}) AND m.role = 'user' "
            "GROUP BY m.session_id HAVING MIN(t.turn_number * 100000 + m.message_number)",
            tuple(chunk),
        ):
            snippets[str(session_id)] = snippet
        for session_id, last_reply_at in db.fetch_all(
            "SELECT session_id, MAX(created_at) FROM session_message "
            f"WHERE session_id IN ({placeholders}) AND role = 'assistant' GROUP BY session_id",
            tuple(chunk),
        ):
            last_reply_by_session[str(session_id)] = last_reply_at

    sessions: list[dict[str, Any]] = []
    response: dict[str, Any] = {
        "status": "OK", "sessions": sessions, "truncated": False,
        "sessions_returned": 0, "sessions_total": total_sessions,
        "sessions_omitted": total_sessions,
    }
    if receipt_row is not None:
        response["request_receipt"] = {
            "client_request_id": str(receipt_row["client_request_id"]),
            "session_id": str(receipt_row["session_id"] or ""),
            "turn_id": str(receipt_row["turn_id"] or ""),
            "state": str(receipt_row["state"]),
            "operation": str(receipt_row["operation"]),
            **(
                {"model_execution_id": str(receipt_row["model_execution_id"])}
                if receipt_row.get("model_execution_id") else {}
            ),
            **({"code": str(receipt_row["response_code"])} if receipt_row.get("response_code") else {}),
        }
    base_bytes = _response_bytes(response)
    encoded_entries_bytes = 0
    for row in rows:
        session_id = str(row[0])
        controller = row[3]
        engine = normalize_engine(row[5])
        live = session_id in live_session_ids
        session_state = str(row[7] or "")
        terminal = (not live) and session_state in _TERMINAL_SESSION_STATES
        terminal_state = session_state if terminal else None
        run_id = live_run_id_by_session.get(session_id, session_id)
        turn_state = (
            live_turn_states.get(session_id, TURN_TERMINAL if terminal else TURN_IDLE)
            if controller == "kaizen_controlled" else (TURN_TERMINAL if terminal else "open")
        )
        session_profile: dict[str, Any] = {
            "requested_model": row[8],
            "model": None,
            "requested_reasoning_effort": row[9],
            "reasoning_effort": None,
            "permission_mode": row[10],
            "auth_mode": row[6],
            "profile_hash": row[11],
        }
        max_turns = profile_event_max_turns(None, engine)
        if max_turns is not None:
            session_profile["max_turns"] = max_turns
        facts = turn_facts.get(session_id, {"turns": 0, "failed": 0})
        runs = [{
            "id": run_id,
            "created_at": row[1],
            "agent_type": "other",
            "surface": "app-server",
            "state": session_state,
            "engine": engine,
            "turn_state": turn_state,
            "terminal": terminal,
            "terminal_state": terminal_state,
            "profile": dict(session_profile),
            "summary": row[12],
        }]
        attribution = {
            "engine": engine or None,
            "provider": engine or None,
            "model": row[8] if isinstance(row[8], str) else None,
        }
        entry: dict[str, Any] = {
            "session_id": session_id,
            "thread_id": session_id,
            "created_at": row[1],
            "task_id": row[2],
            "controller": controller,
            "mode": row[4],
            "engine": engine,
            "state": session_state,
            "profile": session_profile,
            "summary": row[12],
            "title": row[13] if isinstance(row[13], str) else None,
            "thread_rating": row[14] if row[14] in ("poor", "acceptable", "excellent") else None,
            "rating_updated_at": row[15] if isinstance(row[15], str) else None,
            "snippet": canonical_snippet(snippets.get(session_id)),
            "started_by": attribution,
            "current": dict(attribution),
            "last_reply_at": last_reply_by_session.get(session_id),
            "has_errors": facts["failed"] > 0 or session_state == "failed",
            "runs": runs,
            "runs_total": 1,
            "runs_returned": 1,
            "runs_truncated": False,
            "latest_run_id": run_id,
            "latest_run_state": turn_state,
            "latest_terminal_state": terminal_state,
            # AUTHORITATIVE continuation verdict: no conversation dead-ends.
            # Any driven conversation not live on this daemon continues; the turn itself
            # re-verifies everything including the engine gate (the durable
            # envelope is the session row, so liveness is the only precondition).
            "resumable": controller == "kaizen_controlled" and not live,
        }
        entry_bytes = len(json_text(entry).encode("utf-8"))
        separator_bytes = 2 if sessions else 0
        if base_bytes + encoded_entries_bytes + separator_bytes + entry_bytes + 128 > response_budget:
            response["truncated"] = True
            break
        sessions.append(entry)
        encoded_entries_bytes += separator_bytes + entry_bytes
    response["sessions_returned"] = len(sessions)
    response["truncated"] = bool(response["truncated"] or len(sessions) < total_sessions)
    response["sessions_omitted"] = max(0, total_sessions - len(sessions))
    while sessions and _response_bytes(response) > response_budget:
        sessions.pop()
        response["truncated"] = True
        response["sessions_returned"] = len(sessions)
        response["sessions_omitted"] = max(0, total_sessions - len(sessions))
    return response
