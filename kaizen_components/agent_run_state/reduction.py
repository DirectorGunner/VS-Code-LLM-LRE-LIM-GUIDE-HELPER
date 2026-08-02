"""Bounded top-level function fragments for kaizen_components.agent_runs."""

from __future__ import annotations

from ..agent_runs_support import (
    KaizenDenied,
    SessionProtocolError,
    _APPROVAL_CLOSE,
    _CHAT_MESSAGE_BODY_KEYS,
    _CHAT_MESSAGE_ROLES,
    _CHAT_MESSAGE_SOURCES,
    _CHAT_MESSAGE_TEXT_MAX,
    _FAILURE_POINT_KINDS,
    _POLICY_SNAPSHOT_MAX_BYTES,
    _SPAN_CLOSE,
    _SPAN_KINDS,
    assert_redacted,
    fetch_all,
    json,
    read_text_file,
    scan_for_secrets,
    validate_durable_context_refs,
    validate_image_refs,
    validate_resume_metadata,
)
def _validate_policy_snapshot(value: Any, expected_hash: Any, expected_engine: Any, expected_mode: Any) -> str:
    """Validate one bounded packed per-run policy snapshot before hashing or persistence."""

    if not isinstance(value, str) or not value or len(value.encode("utf-8")) > _POLICY_SNAPSHOT_MAX_BYTES:
        raise KaizenDenied(
            "DENIED_POLICY_SNAPSHOT_INVALID",
            {"required_action": "policy_snapshot must be one bounded canonical JSON object"},
            exit_code=2,
        )
    try:
        payload = json.loads(value)
        from ..orchestration import policy

        snapshot = policy.snapshot_from_json(value)
        canonical_snapshot = policy.snapshot_to_json(snapshot)
        canonical_fields = json.loads(canonical_snapshot)
        supplied_snapshot = json.dumps(
            {key: payload[key] for key in canonical_fields}, ensure_ascii=True, sort_keys=True,
        )
        computed = policy.compute_profile_hash(
            snapshot.engine,
            snapshot.permission_mode,
            snapshot.workspace_root,
            snapshot.designated_write_roots,
            snapshot.rule_dicts(),
            permission_mode_version=snapshot.permission_mode_version,
            protected_path_version=snapshot.protected_path_version,
        )
    except (KeyError, TypeError, ValueError, UnicodeError) as error:
        raise KaizenDenied(
            "DENIED_POLICY_SNAPSHOT_INVALID",
            {"required_action": "policy_snapshot must be one valid immutable policy capture"},
            exit_code=2,
        ) from error
    allowed = {
        "engine", "permission_mode", "workspace_root", "designated_write_roots", "rules",
        "protected_paths", "vendor_config_paths", "permission_mode_version",
        "protected_path_version", "profile_hash", "client_features", "profile_continuation",
    }
    if not isinstance(payload, dict) or not set(payload).issubset(allowed) \
            or supplied_snapshot != canonical_snapshot \
            or computed != snapshot.profile_hash \
            or not isinstance(expected_hash, str) or expected_hash != snapshot.profile_hash \
            or not isinstance(expected_engine, str) or expected_engine != snapshot.engine \
            or not isinstance(expected_mode, str) or expected_mode != snapshot.permission_mode \
            or ("profile_continuation" in payload and payload["profile_continuation"] is not True):
        raise KaizenDenied(
            "DENIED_POLICY_SNAPSHOT_INVALID",
            {"required_action": "policy_snapshot must match the run profile hash and supported metadata"},
            exit_code=2,
        )
    features = payload.get("client_features")
    if features is not None and (
        not isinstance(features, dict)
        or any(not isinstance(key, str) or not isinstance(flag, bool) for key, flag in features.items())
    ):
        raise KaizenDenied(
            "DENIED_POLICY_SNAPSHOT_INVALID",
            {"required_action": "policy_snapshot client_features must contain only boolean flags"},
            exit_code=2,
        )
    # Policy paths intentionally preserve the exact cross-machine boundary, including path-prefix
    # rules. Reject every secret class except the two personal-path labels used by generic traces.
    redaction_payload = {
        "engine": snapshot.engine,
        "permission_mode": snapshot.permission_mode,
        "rules": snapshot.rule_dicts(),
        "client_features": features or {},
    }
    hits = sorted(set(scan_for_secrets(json.dumps(redaction_payload, ensure_ascii=True))) - {
        "user_home_path", "posix_home_path",
    })
    if hits:
        raise KaizenDenied(
            "DENIED_TRACE_REDACTION",
            {"fields": {"policy_snapshot": hits},
             "required_action": "remove secrets; policy path fields may remain exact"},
            exit_code=2,
        )
    return value
def _deny_chat_message_body(field: str, required_action: str) -> NoReturn:
    """Raise the stable body-shape denial without echoing rejected metadata or content."""

    raise KaizenDenied(
        "DENIED_CHAT_MESSAGE_BODY",
        {"field": field, "required_action": required_action},
        exit_code=2,
    )
def _validate_chat_message_body(payload: dict[str, Any]) -> None:
    """v8 H2.1 per-kind body check for a chat_message event. body JSON must carry role in
    {user, assistant}, text (str), source in {driven, observed}, optional turn_id. text is redacted
    (redaction.py) BEFORE the size check; a secret hit or an oversize (>1 MiB) message REJECTS with a
    structured code (DENIED_CHAT_MESSAGE_*) so the caller writes an explicit placeholder event."""
    raw = payload.get("body")
    try:
        body = json.loads(raw) if isinstance(raw, str) and raw else raw
    except json.JSONDecodeError as error:
        raise KaizenDenied(
            "DENIED_CHAT_MESSAGE_BODY",
            {"required_action": "chat_message body must be a JSON object {role, text, source, turn_id?}"},
            exit_code=2,
        ) from error
    if not isinstance(body, dict):
        raise KaizenDenied(
            "DENIED_CHAT_MESSAGE_BODY",
            {"required_action": "chat_message body must be a JSON object {role, text, source, turn_id?}"},
            exit_code=2,
        )
    if not {"role", "text", "source"}.issubset(body) or not set(body).issubset(_CHAT_MESSAGE_BODY_KEYS):
        _deny_chat_message_body(
            "body",
            "chat_message body allows only role, text, source, turn_id, attachments, and context_refs",
        )
    role = body.get("role")
    source = body.get("source")
    text = body.get("text")
    if role not in _CHAT_MESSAGE_ROLES:
        raise KaizenDenied(
            "DENIED_CHAT_MESSAGE_ROLE",
            {"role": role, "allowed": list(_CHAT_MESSAGE_ROLES), "required_action": "role must be user|assistant"},
            exit_code=2,
        )
    if source not in _CHAT_MESSAGE_SOURCES:
        raise KaizenDenied(
            "DENIED_CHAT_MESSAGE_SOURCE",
            {"source": source, "allowed": list(_CHAT_MESSAGE_SOURCES), "required_action": "source must be driven|observed"},
            exit_code=2,
        )
    if not isinstance(text, str):
        raise KaizenDenied(
            "DENIED_CHAT_MESSAGE_TEXT",
            {"required_action": "chat_message body.text must be a string"},
            exit_code=2,
        )
    if "turn_id" in body and body["turn_id"] is not None and not isinstance(body["turn_id"], str):
        _deny_chat_message_body("turn_id", "chat_message turn_id must be a string or null when present")
    # Redaction BEFORE the size check (the redaction path as designed denies on a secret/personal-path
    # hit); the caller catches DENIED_CHAT_MESSAGE_REDACTED and writes the placeholder instead.
    try:
        assert_redacted({"chat_message_text": text})
    except KaizenDenied as denied:
        raise KaizenDenied(
            "DENIED_CHAT_MESSAGE_REDACTED",
            {"fields": denied.payload().get("fields"),
             "required_action": "message contains a secret/personal path; write the placeholder chat_message instead"},
            exit_code=2,
        ) from denied
    if len(text.encode("utf-8")) > _CHAT_MESSAGE_TEXT_MAX:
        raise KaizenDenied(
            "DENIED_CHAT_MESSAGE_OVERSIZE",
            {"limit_bytes": _CHAT_MESSAGE_TEXT_MAX,
             "required_action": "message exceeds 1 MiB; write the placeholder chat_message instead of truncating"},
            exit_code=2,
        )
    try:
        validate_image_refs(body.get("attachments"))
        validate_durable_context_refs(body.get("context_refs"))
    except SessionProtocolError as error:
        field = "attachments" if error.code.startswith("DENIED_ATTACHMENT_") else "context_refs"
        _deny_chat_message_body(
            field,
            "chat_message reference metadata must satisfy the bounded reference-only protocol",
        )
def _validate_profile_body(payload: dict[str, Any]) -> None:
    """v8 H2.1 per-kind body check for a profile event. body is NON-SECRET JSON (requested profile,
    effective profile, profile_hash, snapshot metadata): parseable JSON object, profile_hash a str when
    present. No redaction gate here -- a profile snapshot is non-secret by construction."""
    raw = payload.get("body")
    if raw in (None, ""):
        return
    if isinstance(raw, str):
        try:
            body = json.loads(raw)
        except json.JSONDecodeError as error:
            raise KaizenDenied(
                "DENIED_PROFILE_BODY",
                {"required_action": "profile body must be a JSON object of non-secret snapshot metadata"},
                exit_code=2,
            ) from error
    else:
        body = raw
    if not isinstance(body, dict):
        raise KaizenDenied(
            "DENIED_PROFILE_BODY",
            {"required_action": "profile body must be a JSON object of non-secret snapshot metadata"},
            exit_code=2,
        )
    try:
        assert_redacted({"profile_body": json.dumps(body, ensure_ascii=False, sort_keys=True)})
    except KaizenDenied as denied:
        raise KaizenDenied(
            "DENIED_PROFILE_BODY",
            {"fields": denied.payload().get("fields"), "required_action": "profile body must contain only non-secret snapshot metadata"},
            exit_code=2,
        ) from denied
    if "profile_hash" in body and not isinstance(body["profile_hash"], str):
        raise KaizenDenied(
            "DENIED_PROFILE_BODY",
            {"required_action": "profile body.profile_hash must be a string"},
            exit_code=2,
        )
    try:
        validate_resume_metadata(body)
    except SessionProtocolError as error:
        raise KaizenDenied(
            "DENIED_PROFILE_BODY",
            {"field": error.field,
             "required_action": "resume profile metadata must use validated fidelity, omission, and expired-artifact fields"},
            exit_code=2,
        ) from error
def _span_open(kind: str, markers: set[str]) -> bool:
    """OPEN iff open marker present and no close marker (approval uses _APPROVAL_CLOSE else _SPAN_CLOSE); order-independent."""
    closed = bool(markers & (_APPROVAL_CLOSE if kind == "approval" else _SPAN_CLOSE))
    return ("open" in markers) and not closed
def reduce(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Pure projection of one run's events -> run state. `events` is a list of dicts with keys
    sequence_no, created_at, id, event_kind, marker, correlation_id, code. Safe under out-of-order,
    duplicate, and close-before-open input."""
    ordered = sorted(events, key=lambda e: (e.get("sequence_no") or 0, e.get("created_at") or "", e.get("id") or ""))
    spans: dict[tuple[str, Any], set[str]] = {}
    finalization_marker: str | None = None
    failure_category: str | None = None
    first_seen: str | None = None
    last_seen: str | None = None
    # The close marker of the LAST turn span to close, in event order. Distinguishes an idle-clean run
    # (a completed turn, no open work) from one whose last turn failed/canceled -- the shutdown path
    # uses it to finalize a successful conversation truthfully instead of blanket-canceling.
    last_turn_close: str | None = None
    turn_count = 0
    for event in ordered:
        kind = event.get("event_kind")
        marker = event.get("marker")
        created = event.get("created_at")
        if created:
            first_seen = first_seen or created
            last_seen = created
        if kind == "finalization":
            finalization_marker = marker
            continue
        if kind in _FAILURE_POINT_KINDS and marker == "point":
            failure_category = kind  # last failing category wins (ordered)
            continue
        if kind in _SPAN_KINDS:
            spans.setdefault((kind, event.get("correlation_id")), set()).add(marker)
            if kind == "turn":
                if marker == "open":
                    turn_count += 1
                elif marker in _SPAN_CLOSE:
                    last_turn_close = marker  # last close wins (ordered)

    def _open_of(kind: str) -> list[Any]:
        return [corr for (k, corr), markers in spans.items() if k == kind and _span_open(k, markers)]

    open_children = _open_of("subagent")
    unresolved_approvals = _open_of("approval")
    open_turns = _open_of("turn")
    open_tool_calls = _open_of("tool_call")
    terminal = finalization_marker is not None
    terminal_state = None
    if terminal:
        terminal_state = "success" if finalization_marker == "close_ok" else "failure"
    # idle_clean_success: a NON-terminal run that has proven a completed turn and has no open work.
    # The daemon-shutdown finalizer reads this to close such a run success/close_ok (truthful) rather
    # than canceled. A run with any open span, no closed turn, or a last turn that closed fail/canceled
    # is NOT idle-clean and keeps the canceled path.
    idle_clean_success = bool(
        not terminal
        and turn_count > 0
        and last_turn_close == "close_ok"
        and not open_turns
        and not open_tool_calls
        and not open_children
        and not unresolved_approvals
    )
    return {
        "open_children": open_children,
        "unresolved_approvals": unresolved_approvals,
        "open_turns": open_turns,
        "open_tool_calls": open_tool_calls,
        "terminal": terminal,
        "terminal_state": terminal_state,
        "last_turn_close": last_turn_close,
        "idle_clean_success": idle_clean_success,
        # child_leak is the K1 invariant target: a SUCCESS finalization written while a child was
        # still open (only reachable via crash-path/out-of-order/pre-gate data -- T8 blocks it live).
        "child_leak": bool(terminal and terminal_state == "success" and open_children),
        "failure_category": failure_category,
        "first_seen": first_seen,
        "last_seen": last_seen,
        "event_count": len(events),
    }
def run_blocks_completion(state: dict[str, Any]) -> bool:
    """True iff this run must block a parent's success-verification / terminal task-status write:
    a NON-terminal run with an open child or an unresolved approval. Terminal runs never block."""
    return (not state["terminal"]) and bool(state["open_children"] or state["unresolved_approvals"])
def _events_for_run(conn: Any, agent_run_id: str) -> list[dict[str, Any]]:
    """Fetch a run's raw events off the given (write) connection as reducer-shaped dicts."""
    rows = conn.execute(
        "SELECT id, created_at, sequence_no, event_kind, marker, correlation_id, code "
        "FROM agent_events WHERE agent_run_id = ? "
        "AND EXISTS (SELECT 1 FROM agent_runs WHERE id = ? AND is_test = 0)",
        (agent_run_id, agent_run_id),
    ).fetchall()
    return [
        {
            "id": r[0], "created_at": r[1], "sequence_no": r[2], "event_kind": r[3],
            "marker": r[4], "correlation_id": r[5], "code": r[6],
        }
        for r in rows
    ]
def reduce_run_conn(conn: Any, agent_run_id: str) -> dict[str, Any]:
    """Reduce a run's state on an OPEN write connection -- used by the atomic Q2/W2 gates and T6/T8
    so the check and the dependent write share one transaction (no TOCTOU window)."""
    return reduce(_events_for_run(conn, agent_run_id))
def reduce_run(agent_run_id: str) -> dict[str, Any]:
    """Read-only reduction of a run's state (own connection) -- used by T7, K1, and R0."""
    rows = fetch_all(
        "SELECT id, created_at, sequence_no, event_kind, marker, correlation_id, code "
        "FROM agent_events WHERE agent_run_id = ? "
        "AND EXISTS (SELECT 1 FROM agent_runs WHERE id = ? AND is_test = 0)",
        (agent_run_id, agent_run_id),
    )
    return reduce([
        {"id": r[0], "created_at": r[1], "sequence_no": r[2], "event_kind": r[3],
         "marker": r[4], "correlation_id": r[5], "code": r[6]}
        for r in rows
    ])
def task_live_orchestration(conn: Any, task_id: str) -> dict[str, Any] | None:
    """Recompute, on the write connection, whether any agent_run linked to `task_id` still has live
    work. Returns None when nothing blocks (fail-open: no linked run, or all terminal/idle -> allow),
    else the aggregate the gate reports. Recomputed from events; the cached run.state is never trusted."""
    rows = conn.execute(
        "SELECT id FROM agent_runs WHERE task_id = ? AND is_test = 0",
        (task_id,),
    ).fetchall()
    blocking_runs: list[str] = []
    live_children = 0
    unresolved_approvals = 0
    for (run_id,) in rows:
        state = reduce_run_conn(conn, run_id)
        if run_blocks_completion(state):
            blocking_runs.append(run_id)
            live_children += len(state["open_children"])
            unresolved_approvals += len(state["unresolved_approvals"])
    if not blocking_runs:
        return None
    return {
        "blocking_agent_runs": blocking_runs,
        "live_children": live_children,
        "unresolved_approvals": unresolved_approvals,
    }
def _cache_label(state: dict[str, Any]) -> str:
    """Map reduced state to the denormalized agent_runs.state label; display-only cache, never authoritative."""
    if state["terminal"]:
        return "completed" if state["terminal_state"] == "success" else "failed"
    if state["unresolved_approvals"]:
        return "waiting_approval"
    return "running"
def _refresh_cache(conn: Any, agent_run_id: str, state: dict[str, Any] | None = None) -> None:
    """Recompute/accept reduced state and write denormalized state/failure_category inside caller's write tx."""
    state = state or reduce_run_conn(conn, agent_run_id)
    conn.execute(
        "UPDATE agent_runs SET state = ?, failure_category = ? WHERE id = ? AND is_test = 0",
        (_cache_label(state), state["failure_category"], agent_run_id),
    )
def _payload(args: Any) -> dict[str, Any]:
    """Load + object-validate the --payload-json/--payload-json-file CLI payload; DENIED_PAYLOAD_TYPE if not an object."""
    raw = getattr(args, "payload_json", None)
    if getattr(args, "payload_json_file", None):
        raw = read_text_file(args.payload_json_file)
    payload = json.loads(raw) if raw else {}
    if not isinstance(payload, dict):
        raise KaizenDenied(
            "DENIED_PAYLOAD_TYPE",
            {"required_action": "--payload-json must be a JSON object"},
            exit_code=2,
        )
    return payload
