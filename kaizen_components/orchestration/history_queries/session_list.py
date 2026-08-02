"""Bounded top-level function fragments for kaizen_components.orchestration.history_service."""

from __future__ import annotations

from .. import session_receipts
from ..history_service_support import (
    Mapping,
    TURN_IDLE,
    TURN_TERMINAL,
    _CLAUDE_CAPABILITY_PROBE_SUMMARY,
    _LOCAL_PLATFORM_IDS,
    _SESSION_LIST_RUN_LIMIT,
    agent_runs,
    canonical_snippet,
    json,
    read_resume_metadata,
)
def _response_bytes(payload: Mapping[str, Any]) -> int:
    """Match loopback's ensure-ASCII JSON-Lines encoding, including its trailing newline."""

    return len((json.dumps(payload, ensure_ascii=True) + "\n").encode("utf-8"))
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
) -> dict[str, Any]:
    """Project the session/list wire shape from the DB, byte-identical to the loopback handler (P1R Task 5).

    This is the single source of the session/list row shape so the daemon loopback handler and the C7
    zero-process CLI read return the exact same JSON (thread_rating, rating_updated_at, runs, resumable,
    fidelity fields included). It performs pure DB reads through the injected ``db`` module (fetch_one /
    fetch_all): no lock claim, no daemon side effect, no token, and it works with zero processes running.

    Inputs: ``db`` (the ``kaizen_components.db`` module or a read-compatible shim); ``args`` (the validated
    session/list request); ``live_turn_states``/``live_session_ids`` (live driven state, empty for a
    zero-process read); and the supervisor-owned helpers/constants injected to avoid a supervisor import
    cycle (``validate_list_request``, ``profile_event_max_turns``, ``normalize_engine``,
    ``response_budget``). Output: the session/list response dict, or the validation denial when
    ``validate_list_request`` rejects ``args``. State: none (pure read). Failure: propagates DB read
    exceptions to the caller, matching the prior in-handler behavior.
    """
    denial = validate_list_request(args)
    if denial is not None:
        return denial

    requested_controller = args.get("controller")
    client_request_id = args.get("client_request_id")
    stored_controller = {"driven": "kaizen", "observed": "observed"}.get(requested_controller)
    limit = int(args.get("limit") or 100)
    # ARC-068: the receipt is a durable ROW keyed by client_request_id, not something derived on the
    # fly. Reading the row is authoritative and gives the caller the request's STATE, which the derived
    # form never had. The derived agent_events predicate is retained ONLY as the fallback for a
    # conversation that predates the table, so no existing thread stops being recoverable.
    receipt_row = session_receipts.read_through(db.fetch_one, client_request_id)
    probe_filter = "NOT (controller = 'kaizen' AND mode = 'observe' AND summary = ?)"
    derived_receipt_filter = (
        " AND EXISTS (SELECT 1 FROM agent_runs receipt_run "
        "JOIN agent_events receipt_event ON receipt_event.agent_run_id = receipt_run.id "
        "WHERE receipt_run.session_id = agent_sessions.id AND receipt_run.is_test = 0 "
        "AND receipt_event.event_kind = 'chat_message' AND receipt_event.marker = 'point' "
        "AND receipt_event.correlation_id = ? "
        "AND json_extract(CASE WHEN json_valid(receipt_event.body) THEN receipt_event.body ELSE '{}' END, '$.role') = 'user')"
    )
    receipt_filter = ""
    receipt_params: tuple[Any, ...] = ()
    if receipt_row is not None and receipt_row.get("session_id"):
        receipt_filter = " AND agent_sessions.id = ?"
        receipt_params = (str(receipt_row["session_id"]),)
    elif client_request_id:
        receipt_filter = derived_receipt_filter
        receipt_params = (client_request_id,)
    where = f" AND {probe_filter}" + (" AND controller = ?" if stored_controller else "") + receipt_filter
    filter_params: tuple[Any, ...] = (_CLAUDE_CAPABILITY_PROBE_SUMMARY,) + (
        (stored_controller,) if stored_controller else ()
    ) + receipt_params
    request_receipt_row = db.fetch_one(
        "SELECT e.correlation_id, r.session_id, r.id FROM agent_events e "
        "JOIN agent_runs r ON r.id = e.agent_run_id "
        "WHERE e.event_kind = 'chat_message' AND e.marker = 'point' AND e.correlation_id = ? "
        "AND r.is_test = 0 "
        "AND json_extract(CASE WHEN json_valid(e.body) THEN e.body ELSE '{}' END, '$.role') = 'user' "
        "ORDER BY e.created_at, e.sequence_no LIMIT 1",
        (client_request_id,),
    ) if client_request_id and receipt_row is None else None
    total_row = db.fetch_one(
        f"SELECT COUNT(*) FROM agent_sessions WHERE agent_sessions.is_test = 0{where}",
        filter_params,
    )
    total_sessions = int(total_row[0] if total_row else 0)
    params: tuple[Any, ...] = (*filter_params, limit)
    rows = db.fetch_all(
        "SELECT id, created_at, task_id, controller, mode, engine, auth_mode, state, "
        "requested_model, requested_reasoning_effort, permission_mode, profile_hash, summary, title, "
        "user_rating, user_rating_updated_at "
        f"FROM agent_sessions WHERE agent_sessions.is_test = 0{where} "
        "ORDER BY created_at DESC, id DESC LIMIT ?",
        params,
    )
    session_ids = [str(row[0]) for row in rows]
    run_rows_by_session: dict[str, list[tuple[Any, ...]]] = {session_id: [] for session_id in session_ids}
    run_totals: dict[str, int] = {session_id: 0 for session_id in session_ids}
    edge_runs_by_session: dict[str, dict[str, tuple[str, Any, Any]]] = {}
    for offset in range(0, len(session_ids), 400):
        chunk = session_ids[offset:offset + 400]
        placeholders = ",".join("?" for _ in chunk)
        ranked_rows = db.fetch_all(
            "WITH ranked AS ("
            "SELECT r.session_id, r.id, r.created_at, r.agent_type, r.surface, r.state, r.engine, "
            "r.auth_mode, r.model, r.requested_model, r.requested_reasoning_effort, "
            "r.reasoning_effort, r.permission_mode, r.profile_hash, r.summary, "
            "COUNT(*) OVER (PARTITION BY r.session_id) AS run_total, "
            "ROW_NUMBER() OVER (PARTITION BY r.session_id ORDER BY r.created_at DESC, r.id DESC) AS run_rank, "
            "ROW_NUMBER() OVER (PARTITION BY r.session_id ORDER BY r.created_at, r.id) AS started_rank "
            f"FROM agent_runs r WHERE r.session_id IN ({placeholders}) AND r.is_test = 0"
            "), edges AS (SELECT session_id, "
            "MAX(CASE WHEN started_rank = 1 THEN id END) AS started_run_id, "
            "MAX(CASE WHEN started_rank = 1 THEN engine END) AS started_engine, "
            "MAX(CASE WHEN started_rank = 1 THEN model END) AS started_model, "
            "MAX(CASE WHEN run_rank = 1 THEN id END) AS current_run_id, "
            "MAX(CASE WHEN run_rank = 1 THEN engine END) AS current_engine, "
            "MAX(CASE WHEN run_rank = 1 THEN model END) AS current_model "
            "FROM ranked GROUP BY session_id) "
            "SELECT ranked.session_id, ranked.id, ranked.created_at, ranked.agent_type, ranked.surface, "
            "ranked.state, ranked.engine, ranked.auth_mode, ranked.model, ranked.requested_model, "
            "ranked.requested_reasoning_effort, ranked.reasoning_effort, ranked.permission_mode, "
            "ranked.profile_hash, ranked.summary, edges.started_run_id, edges.started_engine, "
            "edges.started_model, edges.current_run_id, edges.current_engine, edges.current_model, "
            "ranked.run_total FROM ranked JOIN edges ON edges.session_id = ranked.session_id "
            "WHERE ranked.run_rank <= ? ORDER BY ranked.session_id, ranked.created_at, ranked.id",
            (*chunk, _SESSION_LIST_RUN_LIMIT),
        )
        for run_row in ranked_rows:
            session_id = str(run_row[0])
            run_rows_by_session[session_id].append(run_row)
            run_totals[session_id] = int(run_row[21])
            edge_runs_by_session.setdefault(session_id, {
                "started": (str(run_row[15]), run_row[16], run_row[17]),
                "current": (str(run_row[18]), run_row[19], run_row[20]),
            })

    returned_run_ids = [str(run_row[1]) for values in run_rows_by_session.values() for run_row in values]
    engine_by_run = {
        str(run_row[1]): normalize_engine(run_row[6])
        for values in run_rows_by_session.values() for run_row in values
    }
    edge_run_ids: list[str] = []
    for edges in edge_runs_by_session.values():
        for run_id, engine, _model in edges.values():
            edge_run_ids.append(run_id)
            engine_by_run[run_id] = normalize_engine(engine)
    event_run_ids = list(dict.fromkeys([*returned_run_ids, *edge_run_ids]))
    events_by_run: dict[str, list[dict[str, Any]]] = {run_id: [] for run_id in event_run_ids}
    resume_by_run: dict[str, dict[str, Any]] = {}
    max_turns_by_run: dict[str, int] = {}
    platform_by_run: dict[str, str] = {}
    provider_target_by_run: dict[str, str] = {}
    for offset in range(0, len(event_run_ids), 400):
        chunk = event_run_ids[offset:offset + 400]
        placeholders = ",".join("?" for _ in chunk)
        event_rows = db.fetch_all(
            "SELECT agent_run_id, id, created_at, sequence_no, event_kind, marker, correlation_id, code, "
            "CASE WHEN event_kind = 'profile' THEN body ELSE NULL END "
            f"FROM agent_events WHERE agent_run_id IN ({placeholders}) "
            "AND EXISTS (SELECT 1 FROM agent_runs r "
            "WHERE r.id = agent_events.agent_run_id AND r.is_test = 0) "
            "ORDER BY agent_run_id, sequence_no",
            tuple(chunk),
        )
        for event_row in event_rows:
            run_id = str(event_row[0])
            events_by_run[run_id].append({
                "id": event_row[1], "created_at": event_row[2], "sequence_no": event_row[3],
                "event_kind": event_row[4], "marker": event_row[5],
                "correlation_id": event_row[6], "code": event_row[7],
            })
            if event_row[4] == "profile" and isinstance(event_row[8], str):
                try:
                    profile_body = json.loads(event_row[8])
                except ValueError:
                    profile_body = None
                metadata = read_resume_metadata(profile_body)
                if metadata:
                    resume_by_run[run_id] = metadata
                selected_max = profile_event_max_turns(profile_body, engine_by_run.get(run_id, ""))
                if selected_max is not None:
                    max_turns_by_run[run_id] = selected_max
                effective = profile_body.get("effective") if isinstance(profile_body, Mapping) else None
                platform = effective.get("platform") if isinstance(effective, Mapping) else None
                if event_row[5] == "point" and engine_by_run.get(run_id) == "local_llm" \
                        and platform in _LOCAL_PLATFORM_IDS:
                    platform_by_run[run_id] = str(platform)
                provider_target_id = (
                    effective.get("provider_target_id") if isinstance(effective, Mapping) else None
                )
                if event_row[5] == "point" and isinstance(provider_target_id, str) \
                        and provider_target_id:
                    provider_target_by_run[run_id] = provider_target_id

    snippets: dict[str, Any] = {}
    last_reply_by_session: dict[str, Any] = {}
    errors_by_session: dict[str, bool] = {}
    for offset in range(0, len(session_ids), 400):
        chunk = session_ids[offset:offset + 400]
        placeholders = ",".join("?" for _ in chunk)
        fact_rows = db.fetch_all(
            "WITH first_user AS (SELECT session_id, message_text FROM ("
            "SELECT r.session_id, json_extract(CASE WHEN json_valid(e.body) THEN e.body ELSE '{}' END, "
            "'$.text') AS message_text, "
            "ROW_NUMBER() OVER (PARTITION BY r.session_id "
            "ORDER BY r.created_at, r.id, e.sequence_no) AS message_rank "
            "FROM agent_events e JOIN agent_runs r ON r.id = e.agent_run_id "
            f"WHERE r.session_id IN ({placeholders}) AND r.is_test = 0 AND e.event_kind = 'chat_message' "
            "AND json_extract(CASE WHEN json_valid(e.body) THEN e.body ELSE '{}' END, '$.role') = 'user'"
            ") WHERE message_rank = 1), session_facts AS ("
            "SELECT r.session_id, MAX(CASE WHEN e.event_kind = 'chat_message' "
            "AND json_extract(CASE WHEN json_valid(e.body) THEN e.body ELSE '{}' END, '$.role') = 'assistant' "
            "THEN e.created_at ELSE NULL END) AS last_reply_at, "
            "MAX(CASE WHEN e.event_kind IN ('turn','finalization') AND ("
            "e.marker = 'close_fail' OR e.code IN ('timed_out','ORPHAN_SWEEP_FINALIZED') "
            "OR substr(COALESCE(e.code, ''), 1, 7) = 'DENIED_') THEN 1 ELSE 0 END) AS has_errors "
            "FROM agent_runs r LEFT JOIN agent_events e ON e.agent_run_id = r.id "
            f"WHERE r.session_id IN ({placeholders}) AND r.is_test = 0 GROUP BY r.session_id) "
            "SELECT facts.session_id, first_user.message_text, facts.last_reply_at, facts.has_errors "
            "FROM session_facts facts LEFT JOIN first_user ON first_user.session_id = facts.session_id",
            (*chunk, *chunk),
        )
        for session_id, snippet, last_reply_at, has_errors in fact_rows:
            key = str(session_id)
            snippets[key] = snippet
            last_reply_by_session[key] = last_reply_at
            errors_by_session[key] = bool(has_errors)

    sessions: list[dict[str, Any]] = []
    response: dict[str, Any] = {
        "status": "OK", "sessions": sessions, "truncated": False,
        "sessions_returned": 0, "sessions_total": total_sessions,
        "sessions_omitted": total_sessions,
    }
    # A SUPERSET of the three keys clients already parse (`conversation-contracts.ts`
    # durableRequestReceipt): `state` and `operation` are added, nothing is removed or renamed, so an
    # older extension keeps working against a newer daemon.
    if receipt_row is not None:
        response["request_receipt"] = {
            "client_request_id": str(receipt_row["client_request_id"]),
            "session_id": str(receipt_row["session_id"] or ""),
            "agent_run_id": str(receipt_row["agent_run_id"] or ""),
            "state": str(receipt_row["state"]),
            "operation": str(receipt_row["operation"]),
            **({"code": str(receipt_row["response_code"])} if receipt_row.get("response_code") else {}),
        }
    elif request_receipt_row is not None:
        # Legacy conversation with no receipt row: the derived projection, unchanged.
        response["request_receipt"] = {
            "client_request_id": str(request_receipt_row[0]),
            "session_id": str(request_receipt_row[1]),
            "agent_run_id": str(request_receipt_row[2]),
        }
    base_bytes = _response_bytes(response)
    encoded_entries_bytes = 0
    for row in rows:
        session_id = str(row[0])
        controller = "driven" if row[3] == "kaizen" else "observed"
        run_rows = run_rows_by_session.get(session_id, [])
        run_total = run_totals.get(session_id, 0)
        runs: list[dict[str, Any]] = []
        for run_row in run_rows:
            run_id = str(run_row[1])
            reduced = agent_runs.reduce(events_by_run.get(run_id, []))
            terminal = bool(reduced.get("terminal"))
            terminal_state = reduced.get("terminal_state")
            turn_state = (
                live_turn_states.get(run_id, TURN_TERMINAL if terminal else TURN_IDLE)
                if controller == "driven" else (TURN_TERMINAL if terminal else "open")
            )
            run_profile = {
                "requested_model": run_row[9],
                "model": run_row[8],
                "requested_reasoning_effort": run_row[10],
                "reasoning_effort": run_row[11],
                "permission_mode": run_row[12],
                "auth_mode": run_row[7],
                "profile_hash": run_row[13],
            }
            if run_id in max_turns_by_run:
                run_profile["max_turns"] = max_turns_by_run[run_id]
            if run_id in platform_by_run:
                run_profile["platform"] = platform_by_run[run_id]
            if run_id in provider_target_by_run:
                run_profile["provider_target_id"] = provider_target_by_run[run_id]
            runs.append({
                "id": run_id,
                "created_at": run_row[2],
                "agent_type": run_row[3],
                "surface": run_row[4],
                "state": run_row[5],
                "engine": normalize_engine(run_row[6] or row[5]),
                "turn_state": turn_state,
                "terminal": terminal,
                "terminal_state": terminal_state,
                "profile": run_profile,
                "summary": run_row[14],
            })
        latest = runs[-1] if runs else None
        session_profile = dict(latest["profile"]) if latest is not None else {
            "requested_model": row[8],
            "requested_reasoning_effort": row[9],
            "permission_mode": row[10],
            "auth_mode": row[6],
            "profile_hash": row[11],
        }
        edges = edge_runs_by_session.get(session_id)

        def edge_attribution(name: str) -> dict[str, Any] | None:
            if edges is None:
                return None
            run_id, raw_engine, model = edges[name]
            engine = normalize_engine(raw_engine)
            provider = platform_by_run.get(run_id) if engine == "local_llm" else engine
            return {"engine": engine or None, "provider": provider or None,
                    "model": model if isinstance(model, str) else None}

        entry: dict[str, Any] = {
            "session_id": session_id,
            "thread_id": session_id,
            "created_at": row[1],
            "task_id": row[2],
            "controller": controller,
            "mode": row[4],
            "engine": latest["engine"] if latest is not None else normalize_engine(row[5]),
            "state": row[7],
            "profile": session_profile,
            "summary": row[12],
            "title": row[13] if isinstance(row[13], str) else None,
            "thread_rating": row[14] if row[14] in ("poor", "acceptable", "excellent") else None,
            "rating_updated_at": row[15] if isinstance(row[15], str) else None,
            "snippet": canonical_snippet(snippets.get(session_id)),
            "started_by": edge_attribution("started"),
            "current": edge_attribution("current"),
            "last_reply_at": last_reply_by_session.get(session_id),
            "has_errors": errors_by_session.get(session_id, False),
            "runs": runs,
            "runs_total": run_total,
            "runs_returned": len(runs),
            "runs_truncated": len(runs) < run_total,
            "latest_run_id": latest["id"] if latest else None,
            "latest_run_state": latest["turn_state"] if latest else None,
            "latest_terminal_state": latest["terminal_state"] if latest else None,
            # AUTHORITATIVE continuation verdict (owner 2026-07-11: no conversation dead-ends).
            # Any driven conversation whose latest leg is terminal and not live here continues --
            # the turn itself re-verifies everything including the engine gate.
            "resumable": (
                controller == "driven" and latest is not None and bool(latest["terminal"])
                and session_id not in live_session_ids
            ),
        }
        if latest is not None:
            entry.update(resume_by_run.get(str(latest["id"]), {}))
        entry_bytes = len(json.dumps(entry, ensure_ascii=True).encode("utf-8"))
        separator_bytes = 2 if sessions else 0
        while runs and (
            base_bytes + encoded_entries_bytes + separator_bytes + entry_bytes + 128
            > response_budget
        ):
            runs.pop(0)  # retain the newest linked legs; their order remains oldest-first
            entry.update({
                "runs_returned": len(runs), "runs_truncated": True,
            })
            entry_bytes = len(json.dumps(entry, ensure_ascii=True).encode("utf-8"))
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
