"""Bounded top-level function fragments for kaizen_components.orchestration.session_reads."""

from __future__ import annotations

from ..session_reads_support import (
    HistoryService,
    Mapping,
    ModelIOStore,
    _CLAUDE_MAX_TURNS_CEILING,
    _CLIENT_REQUEST_ID_RE,
    _ENGINE_ALIASES,
    _IdentityValidatedSessionReads,
    _LOOPBACK_RESPONSE_BUDGET,
    build_session_list,
    json,
)
def _normalize_engine(engine: Any) -> str:
    """Map an input engine id (incl. the ``claude_cli`` alias) to its canonical wire id; others pass through."""
    text = str(engine or "").strip()
    return _ENGINE_ALIASES.get(text, text)
def _validate_list_request(args: dict[str, Any]) -> dict[str, Any] | None:
    """Validate ordinary history filters plus one optional exact durable request-receipt selector."""
    controller = args.get("controller")
    if controller is not None and controller not in ("driven", "observed"):
        return {"status": "DENIED", "code": "DENIED_LIST_CONTROLLER_INVALID", "controller": controller,
                "required_action": "controller must be driven|observed when present"}
    limit = args.get("limit")
    if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or limit < 1 or limit > 1000):
        return {"status": "DENIED", "code": "DENIED_LIST_LIMIT_INVALID",
                "required_action": "limit must be an integer 1..1000 when present"}
    client_request_id = args.get("client_request_id")
    if client_request_id is not None and (
        not isinstance(client_request_id, str) or _CLIENT_REQUEST_ID_RE.fullmatch(client_request_id) is None
    ):
        return {"status": "DENIED", "code": "DENIED_CLIENT_REQUEST_ID_INVALID",
                "required_action": "client_request_id must be 1..128 ASCII id characters"}
    return None
def _profile_event_max_turns(profile_body: Any, engine: str) -> int | None:
    """Read durable ``max_turns``; cap legacy Claude values at the current ceiling (mirrors the supervisor)."""
    if not isinstance(profile_body, Mapping):
        return None
    effective = profile_body.get("effective")
    value = effective.get("max_turns") if isinstance(effective, Mapping) else None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return None
    return min(value, _CLAUDE_MAX_TURNS_CEILING) if engine == "claude" else value
def _db_exists() -> bool:
    """True when the local DB file is already present. A zero-process READ must never initialize it.

    The default DB helpers and :class:`ModelIOStore` schema gate create a full schema when the DB file is
    absent. Callers check this first and return an empty/unavailable read shape instead of touching the store.
    """
    from ...paths import DB_PATH

    return DB_PATH.exists()
def _empty_session_list(args: dict[str, Any]) -> dict[str, Any]:
    """The session/list shape ``build_session_list`` returns against an empty DB: OK with zero sessions.

    Byte-identical to a validated request run against a DB that holds no sessions, so the missing-DB read
    is indistinguishable from an initialized-but-empty read.
    """
    return {
        "status": "OK", "sessions": [], "truncated": False,
        "sessions_returned": 0, "sessions_total": 0, "sessions_omitted": 0,
    }
def _model_io_unavailable(code: str = "DENIED_MODEL_IO_PERSISTENCE") -> dict[str, Any]:
    """Mirror the loopback ``_model_io_unavailable`` gate shape for an unavailable model-I/O plane.

    The daemon returns this DENIED shape whenever its D15 gate is not writable-and-verified (schema drift,
    integrity failure, or an absent plane). The zero-process C8 read maps the same conditions here so its
    output is indistinguishable from the loopback handler's. ``code`` carries the underlying gate code when
    known, defaulting to the loopback default.

    ``fallback_eligible`` publishes the half of this module's own classification that reaching this shape
    established (D-06): the denial reports the PLANE rather than the request, so an equivalent read through
    a path that does not consult the write gate may still answer. The per-request branch in
    :func:`session_model_io_read` labels itself False for the same reason, and the daemon's gate labels the
    same way, so a client keys on one field instead of on a list of gate codes it maintains itself.

    The daemon's gate envelope additionally names the domain it measured and the invariants that closed it
    (``supervision/runtime_registration.py``). A zero-process read runs no gate, so it names neither rather
    than inventing a verdict nobody reached (ARC-063); the classification above is the part both share.
    """
    return {
        "status": "DENIED",
        "code": code or "DENIED_MODEL_IO_PERSISTENCE",
        "fallback_eligible": True,
        "required_action": "run K1 integrity and reconcile only the authorized additive manifest drift before provider use",
    }
def _model_io_history_error() -> dict[str, Any]:
    """Mirror the loopback ``ERROR_MODEL_IO_HISTORY`` shape for an unexpected model-I/O read fault.

    Payload bytes never enter this error; it matches the daemon's ``_handle_session_model_io`` catch-all so
    an unexpected store fault surfaces identically instead of leaking as ``ERROR_UNEXPECTED``.
    """
    return {
        "status": "ERROR", "code": "ERROR_MODEL_IO_HISTORY",
        "required_action": "repair model-I/O integrity before replay",
    }
def session_list_read(args: dict[str, Any]) -> dict[str, Any]:
    """Return the byte-identical session/list JSON shape from a pure DB read (C7, zero processes).

    Contract: identical output to the loopback ``session/list`` handler for the same args, including
    thread_rating, rating_updated_at, runs, resumable, and fidelity fields. Live driven state is empty
    because no engine is running by definition on this path (any live daemon is reached over loopback
    instead). A missing DB file yields the empty-list OK shape WITHOUT initializing a DB (a zero-process
    read must not create one). Inputs: ``args`` (``{controller?, limit?}``). Output: the session/list
    response dict, or the validation denial. State: none. Failure: propagates DB read exceptions to the CLI
    error path.
    """
    from ... import db

    denial = _validate_list_request(args)
    if denial is not None:
        return denial
    # A validated request against an absent DB returns the empty list without touching ensure_schema (which
    # would initialize a DB on the missing-file branch), preserving the zero-process read invariant.
    if not _db_exists():
        return _empty_session_list(args)

    return build_session_list(
        _IdentityValidatedSessionReads(db),
        args,
        live_turn_states={},
        live_session_ids=set(),
        validate_list_request=_validate_list_request,
        profile_event_max_turns=_profile_event_max_turns,
        normalize_engine=_normalize_engine,
        response_budget=_LOOPBACK_RESPONSE_BUDGET,
    )
def session_model_io_read(args: dict[str, Any]) -> dict[str, Any]:
    """Return the byte-identical session/model-io metadata or chunk shape from a pure DB read (C8, zero processes).

    Contract: identical output to the loopback ``session/model-io`` handler (metadata page or one exact
    payload chunk) for the same args. Uses :class:`ModelIOStore` with identity-validated read primitives;
    no daemon, lock, or token is involved. An absent DB file yields the loopback's unavailable-plane shape WITHOUT initializing a DB
    (a zero-process read must not create one). Manifest-only drift stays readable; a fixed-identity mismatch
    maps to the unavailable shape, and any other unexpected read fault maps to ``ERROR_MODEL_IO_HISTORY`` --
    matching the daemon's three-way gate/denial/error handling rather than leaking a raw
    ``DENIED_SCHEMA_*`` code or ``ERROR_UNEXPECTED``. Inputs: ``args`` (``{agent_run_id, after_id?/limit?}`` for metadata, or
    ``{agent_run_id, model_io_id, index}`` for one chunk). Output: the model-I/O response dict, a per-request
    denial payload, or a mapped unavailable/error shape. State: none.
    """
    from ... import db
    from ...denials import KaizenDenied

    # An absent DB means the model-I/O plane is unavailable; return the loopback gate shape without letting
    # the store's ensure_schema initialize a DB on the missing-file branch (zero-process read invariant).
    if not _db_exists():
        return _model_io_unavailable()

    reads = _IdentityValidatedSessionReads(db)
    service = HistoryService(ModelIOStore(read_retry=reads.read_retry, ensure_schema=reads.ensure_schema))
    try:
        return service.list_model_io(args)
    except KaizenDenied as denied:
        # A fixed-identity failure maps to the unavailable model-I/O shape (carrying the gate code), while
        # per-request model-I/O denials (NOT_FOUND, LIMIT, CURSOR, ...) return their own payload. Each leg
        # now LABELS the split it takes rather than only shaping it (D-06): a per-request fault is
        # reproduced identically by every path reading this store, so it is not fallback-eligible.
        if denied.code.startswith("DENIED_MODEL_IO_"):
            return {**denied.payload(), "fallback_eligible": False}
        return _model_io_unavailable(denied.code)
    except Exception:  # noqa: BLE001 -- model payloads never enter logs or errors; mirror the daemon catch-all
        return _model_io_history_error()
def _validate_events_request(args: dict[str, Any]) -> dict[str, Any] | None:
    """C10 accepts only one durable run cursor page; ephemeral wait/delta semantics stay loopback-only."""
    agent_run_id = args.get("agent_run_id")
    if not isinstance(agent_run_id, str) or not agent_run_id.strip() or len(agent_run_id) > 512 or "\x00" in agent_run_id:
        return {
            "status": "DENIED", "code": "DENIED_AGENT_RUN_REQUIRED",
            "required_action": "session/events needs a bounded agent_run_id",
        }
    if "wait" in args or "delta_since" in args:
        return {
            "status": "DENIED", "code": "DENIED_EVENTS_EPHEMERAL_UNSUPPORTED",
            "required_action": "C10 reads durable events only; omit wait and delta_since",
        }
    since = args.get("since", 0)
    if isinstance(since, bool) or not isinstance(since, int) or since < 0:
        return {
            "status": "DENIED", "code": "DENIED_EVENTS_CURSOR_INVALID",
            "required_action": "since must be a nonnegative integer",
        }
    limit = args.get("limit", 500)
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
        return {
            "status": "DENIED", "code": "DENIED_EVENTS_LIMIT_INVALID",
            "required_action": "limit must be a nonnegative integer",
        }
    return None
def _events_run_controller(reads: _IdentityValidatedSessionReads, agent_run_id: str) -> str | None:
    """Return the same replayable conversation controller as the live session/events boundary."""
    row = reads.fetch_one(
        "SELECT ar.surface, s.controller FROM agent_runs ar "
        "LEFT JOIN agent_sessions s ON s.id = ar.session_id "
        "WHERE ar.id = ? AND ar.is_test = 0 AND s.is_test = 0",
        (agent_run_id,),
    )
    if row and row[0] == "app-server":
        return "driven"
    if row and row[1] == "observed":
        return "observed"
    return None
def _durable_effective_profile(
    reads: _IdentityValidatedSessionReads, agent_run_id: str,
) -> dict[str, Any] | None:
    """Read one run's latest persisted effective profile without consulting mutable selectors."""
    row = reads.fetch_one(
        "SELECT body FROM agent_events WHERE agent_run_id = ? AND event_kind = 'profile' "
        "AND marker = 'point' AND EXISTS (SELECT 1 FROM agent_runs r "
        "WHERE r.id = agent_events.agent_run_id AND r.is_test = 0) "
        "ORDER BY sequence_no DESC LIMIT 1",
        (agent_run_id,),
    )
    try:
        body = json.loads(row[0]) if row and isinstance(row[0], str) else None
    except ValueError:
        return None
    effective = body.get("effective") if isinstance(body, Mapping) else None
    return dict(effective) if isinstance(effective, Mapping) else None
def _durable_reply_attribution(
    reads: _IdentityValidatedSessionReads, agent_run_id: str,
) -> dict[str, str] | None:
    """Project the live boundary's exact provider/model pair from durable T5/profile rows."""
    try:
        row = reads.fetch_one(
            "SELECT engine, model FROM agent_runs WHERE id = ? AND is_test = 0",
            (agent_run_id,),
        )
    except Exception:  # noqa: BLE001 -- optional attribution must not make durable replay unreadable
        return None
    if row is None:
        return None
    engine = _normalize_engine(row[0])
    model = row[1]
    if not engine or not isinstance(model, str) or not model or model != model.strip():
        return None
    provider: Any = engine
    if engine == "local_llm":
        try:
            effective = _durable_effective_profile(reads, agent_run_id)
        except Exception:  # noqa: BLE001 -- exact-unavailable is safer than guessed provenance
            return None
        if effective is None or effective.get("model") != model:
            return None
        provider = effective.get("platform")
    if not isinstance(provider, str) or not provider or provider != provider.strip():
        return None
    return {"provider": provider, "model": model}
def _read_run_events(
    reads: _IdentityValidatedSessionReads, agent_run_id: str, since: int, limit: int,
) -> list[dict[str, Any]]:
    """Read one bounded durable page in the webview WireEvent shape."""
    rows = reads.fetch_all(
        "SELECT sequence_no, event_kind, marker, summary, correlation_id, code, body "
        "FROM agent_events WHERE agent_run_id = ? AND sequence_no > ? "
        "AND EXISTS (SELECT 1 FROM agent_runs r "
        "WHERE r.id = agent_events.agent_run_id AND r.is_test = 0) "
        "ORDER BY sequence_no LIMIT ?",
        (agent_run_id, since, max(0, limit)),
    )
    events: list[dict[str, Any]] = []
    assistant_messages: list[dict[str, Any]] = []
    for row in rows:
        event = {
            "sequence_no": row[0], "event_kind": row[1], "marker": row[2], "summary": row[3],
            "correlation_id": row[4], "code": row[5], "body": row[6],
        }
        if row[1] == "chat_message":
            try:
                message = json.loads(row[6]) if row[6] else {}
            except (TypeError, ValueError):
                message = {}
            if isinstance(message, Mapping) and message.get("role") == "assistant":
                assistant_messages.append(event)
        if row[1] == "turn":
            turn_id = row[4]
            try:
                body = json.loads(row[6]) if row[6] else {}
                if isinstance(body, Mapping) and isinstance(body.get("turn_id"), str):
                    turn_id = body["turn_id"]
            except (TypeError, ValueError):
                pass
            if isinstance(turn_id, str) and turn_id:
                event["turn_id"] = turn_id
        events.append(event)
    attribution = _durable_reply_attribution(reads, agent_run_id) if assistant_messages else None
    if attribution is not None:
        for event in assistant_messages:
            event.update(attribution)
    return events
def _events_payload(
    agent_run_id: str,
    events: list[dict[str, Any]],
    since: int,
    terminal: bool,
    terminal_state: str | None,
    controller: str,
) -> dict[str, Any]:
    """Apply the live transport budget while consuming an oversized legacy body gaplessly."""
    payload: dict[str, Any] = {
        "status": "OK", "agent_run_id": agent_run_id, "events": [],
        "cursor": since, "terminal": terminal, "controller": controller,
        "turn_state": "terminal" if terminal else ("idle" if controller == "driven" else "open"),
        "truncated": False,
    }
    if terminal_state is not None:
        payload["terminal_state"] = terminal_state
    batched: list[dict[str, Any]] = payload["events"]
    for event in events:
        candidate = {**payload, "events": [*batched, event], "cursor": event["sequence_no"]}
        if len((json.dumps(candidate, ensure_ascii=True) + "\n").encode("utf-8")) <= _LOOPBACK_RESPONSE_BUDGET:
            batched.append(event)
            payload["cursor"] = event["sequence_no"]
            continue
        if batched:
            payload["truncated"] = True
            break
        safe_event = {
            "sequence_no": event["sequence_no"],
            "event_kind": event.get("event_kind"),
            "marker": event.get("marker"),
            "summary": str(event.get("summary") or "")[:256],
            "correlation_id": event.get("correlation_id"),
            "code": event.get("code"),
            "body": None,
            "body_omitted": True,
            "body_omission_code": "PAYLOAD_TOO_LARGE",
        }
        batched.append(safe_event)
        payload["cursor"] = event["sequence_no"]
        payload["truncated"] = len(events) > 1
        payload["body_omitted"] = True
        break
    payload["events_remaining"] = max(0, len(events) - len(batched))
    return payload
def session_events_read(args: dict[str, Any]) -> dict[str, Any]:
    """Return one C10 durable session/events page from Turso without daemon, lock, token, wait, or deltas."""
    from ... import agent_runs, db

    denial = _validate_events_request(args)
    if denial is not None:
        return denial
    agent_run_id = args["agent_run_id"]
    if not _db_exists():
        return {
            "status": "DENIED", "code": "DENIED_AGENT_RUN_NOT_DRIVEN", "agent_run_id": agent_run_id,
            "required_action": "session/events accepts driven or observed conversation runs only",
        }
    reads = _IdentityValidatedSessionReads(db)
    controller = _events_run_controller(reads, agent_run_id)
    if controller is None:
        return {
            "status": "DENIED", "code": "DENIED_AGENT_RUN_NOT_DRIVEN", "agent_run_id": agent_run_id,
            "required_action": "session/events accepts driven or observed conversation runs only",
        }
    since = args.get("since", 0)
    limit = min(args.get("limit", 500), 500)
    events = _read_run_events(reads, agent_run_id, since, limit)
    state = reads.read_retry(lambda conn: agent_runs.reduce_run_conn(conn, agent_run_id))
    return _events_payload(
        agent_run_id, events, since, bool(state["terminal"]), state.get("terminal_state"), controller,
    )
