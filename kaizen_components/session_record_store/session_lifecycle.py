"""Session start and reopen, the node fence, and the approval row writers."""

from __future__ import annotations

from typing import Any

from kaizen_components.language_text import word
from kaizen_components.message_display import capture, text
from kaizen_components.denial_display import attach_denial

from ..session_records_support import (
    AUTH_MODES,
    KaizenDenied,
    PERMISSION_MODES,
    _APPROVAL_STATES,
    _APPROVAL_TYPES,
    _FENCE_CREATION_EPOCH,
    assert_redacted,
    canonical_title,
    dist_mode,
    fetch_one,
    json,
    new_id,
    now,
    parse_controller,
    parse_session_mode,
    read_text_file,
    utc_text_hash,
    validate_record,
    write_tx,
)


_PUBLIC_SESSION_PAYLOAD_FIELDS = frozenset({
    "controller",
    "mode",
    "engine",
    "auth_mode",
    "requested_model",
    "requested_reasoning_effort",
    "permission_mode",
    "profile_hash",
    "profile_id",
    "harness_id",
    "title",
    "summary",
})
_INTERNAL_SESSION_PAYLOAD_FIELDS = frozenset({
    "state",
    "owning_node",
    "node_epoch",
    "vendor_session_root_id",
    "vendor_thread_id",
    "cwd",
    "git_branch",
    "policy_snapshot",
})


def _validate_public_session_payload(payload: dict[str, Any]) -> None:
    internal = sorted(set(payload) & _INTERNAL_SESSION_PAYLOAD_FIELDS)
    unknown = sorted(set(payload) - _PUBLIC_SESSION_PAYLOAD_FIELDS - _INTERNAL_SESSION_PAYLOAD_FIELDS)
    if internal or unknown:
        raise KaizenDenied(
            "DENIED_SESSION_PAYLOAD_FIELDS",
            {
                "internal_fields": internal,
                "unknown_fields": unknown,
                "allowed_fields": sorted(_PUBLIC_SESSION_PAYLOAD_FIELDS),
                "required_action": word('runtime.session_record_store.required_action.omit_record_state_ownership'),
            },
            exit_code=2,
        )


def _reject_session_task_id(args: Any, payload: dict[str, Any]) -> None:
    if getattr(args, "task_id", None) is not None or "task_id" in payload:
        raise KaizenDenied(
            "DENIED_SESSION_TASK_RELATIONSHIP_LEGACY",
            {
                "unsupported_fields": ["task_id"],
                "required_action": (
                    word('runtime.session_record_store.required_action.attach_session_exact_task')
                ),
            },
            exit_code=2,
        )


def _text(args: Any, name: str, default: str = "") -> str:
    """None falls back to <name>_file then default; an EXPLICIT "" returns as-is (no fallback)."""
    value = getattr(args, name, None)
    if value is None:
        file_value = getattr(args, f"{name}_file", None)
        if file_value:
            return read_text_file(file_value)
        return default
    return value
def _require(args: Any, name: str, code: str, action: str) -> str:
    """Denies exit 2 (code + required_action) when the attr is falsy; returns the value otherwise."""
    value = getattr(args, name, None)
    if not value:
        raise KaizenDenied(code, {"required_action": action}, exit_code=2)
    return value
def _payload(args: Any) -> dict[str, Any]:
    """Parses --payload-json / --payload-json-file to a dict; DENIED_PAYLOAD_TYPE on non-object; empty -> {}."""
    raw = getattr(args, "payload_json", None)
    if getattr(args, "payload_json_file", None):
        raw = read_text_file(args.payload_json_file)
    payload = json.loads(raw) if raw else {}
    if not isinstance(payload, dict):
        raise KaizenDenied(
            "DENIED_PAYLOAD_TYPE",
            {"required_action": word('runtime.session_record_store.required_action.input_json_payload_object')},
            exit_code=2,
        )
    return payload
def _fetch_session(conn: Any, session_id: str) -> tuple[Any, ...] | None:
    """Existence probe (id row or None) on the given write/read conn."""
    return conn.execute("SELECT id FROM kaizen_agent_sessions WHERE id = ?", (session_id,)).fetchone()
def insert_approval_conn(
    conn: Any,
    *,
    approval_id: str,
    session_id: str,
    correlation_id: str | None,
    request_type: str,
    state: str,
    summary: str,
    decided_by: str | None = None,
    rule_id: str | None = None,
    created_at: str | None = None,
) -> dict[str, Any]:
    """Insert one approval row on an existing write connection.

    The daemon approval broker can compose this typed approval record with related typed records in
    the same ``write_tx``. Callers remain responsible for their surrounding transaction and optional
    session fence.
    """
    if _fetch_session(conn, session_id) is None:
        raise KaizenDenied(
            "DENIED_SESSION_NOT_FOUND",
            {"session_id": session_id, "required_action": word('runtime.session_record_store.required_action.open_session_daemon_start')},
            exit_code=1,
        )
    if state not in _APPROVAL_STATES:
        raise KaizenDenied(
            "DENIED_APPROVAL_STATE_INVALID",
            {"state": state, "allowed": list(_APPROVAL_STATES), "required_action": word('runtime.session_record_store.required_action.use_allowed_approval_state')},
            exit_code=2,
        )
    if request_type not in _APPROVAL_TYPES:
        raise KaizenDenied(
            "DENIED_APPROVAL_TYPE_INVALID",
            {"request_type": request_type, "allowed": list(_APPROVAL_TYPES),
             "required_action": word('runtime.session_record_store.required_action.use_tool_approval_clarifying')},
            exit_code=2,
        )
    clean = {
        k: v
        for k, v in {
            "session_id": session_id, "correlation_id": correlation_id, "request_type": request_type,
            "state": state, "decided_by": decided_by, "rule_id": rule_id, "summary": summary,
        }.items()
        if v not in (None, "")
    }
    validate_record("approval_request", clean)
    assert_redacted({"summary": summary, "correlation_id": correlation_id or "", "rule_id": rule_id or ""})
    created = created_at or now()
    content_hash = utc_text_hash({"id": approval_id, **clean})
    conn.execute(
        "INSERT INTO approval_requests "
        "(id, created_at, updated_at, session_id, correlation_id, request_type, state, decided_by, "
        "rule_id, summary, content_hash) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (approval_id, created, created, session_id, correlation_id, request_type, state, decided_by,
         rule_id, summary, content_hash),
    )
    return {"id": approval_id, "session_id": session_id, "correlation_id": correlation_id,
            "request_type": request_type, "state": state, "summary": summary,
            "decided_by": decided_by, "rule_id": rule_id, "content_hash": content_hash}
def transition_approval_conn(
    conn: Any,
    approval_id: str,
    target_state: str,
    *,
    decided_by: str | None = None,
    rule_id: str | None = None,
    summary: str | None = None,
) -> dict[str, Any]:
    """Atomically transition an open approval request on an existing write connection.

    The guarded UPDATE elects exactly one timeout, accept, or reject winner. A duplicate or late decision
    performs no write and returns the stable ``DENIED_APPROVAL_ALREADY_DECIDED`` denial. The post-update
    state and content-hash comparison is the final backstop proving this caller's exact transition landed.
    """
    if target_state not in _APPROVAL_STATES:
        raise KaizenDenied(
            "DENIED_APPROVAL_STATE_INVALID",
            {"state": target_state, "allowed": list(_APPROVAL_STATES), "required_action": word('runtime.session_record_store.required_action.use_allowed_approval_state')},
            exit_code=2,
        )
    row = conn.execute(
        "SELECT session_id, correlation_id, request_type, state, summary "
        "FROM approval_requests WHERE id = ?",
        (approval_id,),
    ).fetchone()
    if row is None:
        raise attach_denial(KaizenDenied(
            "DENIED_APPROVAL_NOT_FOUND",
            {"id": approval_id, "required_action": (text('runtime.manage.session_intake.approval.identity')).canonical},
            exit_code=1,
        ), required_action=text('runtime.manage.session_intake.approval.identity'))
    current_state = row[3]
    if current_state != "open":
        raise attach_denial(KaizenDenied(
            "DENIED_APPROVAL_ALREADY_DECIDED",
            {"id": approval_id, "current_state": current_state, "attempted_state": target_state,
             "required_action": (text('runtime.manage.session_intake.approval.once')).canonical},
            exit_code=2,
        ), required_action=text('runtime.manage.session_intake.approval.once'))
    resolved_summary = summary or row[4]
    clean = {
        k: v
        for k, v in {
            "session_id": row[0], "correlation_id": row[1], "request_type": row[2],
            "state": target_state, "decided_by": decided_by, "rule_id": rule_id,
            "summary": resolved_summary,
        }.items()
        if v not in (None, "")
    }
    validate_record("approval_request", clean)
    assert_redacted({"summary": resolved_summary, "correlation_id": row[1] or "", "rule_id": rule_id or ""})
    updated = now()
    content_hash = utc_text_hash({"id": approval_id, **clean})
    # Compare against the state read on this transaction's connection. Under a concurrent commit,
    # BEGIN IMMEDIATE retries the entire operation; the retry then observes the durable winner above.
    conn.execute(
        "UPDATE approval_requests SET updated_at = ?, state = ?, decided_by = ?, rule_id = ?, "
        "summary = ?, content_hash = ? WHERE id = ? AND state = ?",
        (updated, target_state, decided_by, rule_id, resolved_summary, content_hash, approval_id, current_state),
    )
    landed = conn.execute(
        "SELECT state, content_hash FROM approval_requests WHERE id = ?", (approval_id,)
    ).fetchone()
    if landed is None or landed[0] != target_state or landed[1] != content_hash:
        durable_state = landed[0] if landed else "missing"
        raise attach_denial(KaizenDenied(
            "DENIED_APPROVAL_ALREADY_DECIDED",
            {"id": approval_id, "current_state": durable_state, "attempted_state": target_state,
             "required_action": (text('runtime.manage.session_intake.approval.once')).canonical},
            exit_code=2,
        ), required_action=text('runtime.manage.session_intake.approval.once'))
    return {"id": approval_id, "session_id": row[0], "correlation_id": row[1],
            "request_type": row[2], "state": target_state, "summary": resolved_summary,
            "decided_by": decided_by, "rule_id": rule_id, "content_hash": content_hash}
def _validated_title(value: Any) -> str | None:
    """Validate an optional, already-canonical and redaction-safe session title."""

    if value is None:
        return None
    canonical = canonical_title(value)
    if canonical is None or canonical != value:
        raise KaizenDenied(
            "DENIED_TITLE_INVALID",
            {"required_action": word('runtime.session_record_store.required_action.title_nonempty_canonical_first')},
            exit_code=2,
        )
    try:
        assert_redacted({"title": value})
    except KaizenDenied as denied:
        raise KaizenDenied(
            "DENIED_TITLE_INVALID",
            {"required_action": word('runtime.session_record_store.required_action.omit_unsafe_title_content')},
            exit_code=2,
        ) from denied
    return value
def _dist_active() -> bool:
    return dist_mode() != "off"
def _my_node_id() -> str:
    """This process's fleet node id (lazy import: only reached when distribution is active, so an
    off-mode process never loads fleet.identity)."""
    from ..fleet import identity as fleet_identity

    return fleet_identity.node_id()
def _session_fence(session_id: str) -> tuple[str, str | None, int | None] | None:
    """The write_tx ``session_fence`` for a mutation targeting ``session_id`` when distribution is
    active, else None (off-mode ⇒ no fence). The honest shape asserts the owning-node axis only
    (``expected_node_epoch=None``): the fence proves THIS process owns the session; a real cross-node
    epoch is passed at the attach/steer handoff. A legacy NULL-owner row is exempted inside write_tx."""
    if not _dist_active():
        return None
    return (session_id, _my_node_id(), None)
def session_start_conn(conn: Any, args: Any, *, _trusted_internal: bool = False) -> dict[str, Any]:
    """Insert one ``kaizen_agent_sessions`` row on an existing write connection.

    The ``insert_approval_conn`` precedent, applied to session creation: the daemon composes typed
    session and request records in one ``write_tx``. Validation runs here rather than before the
    transaction because the caller owns the transaction; a ``KaizenDenied`` raised inside ``write_tx``
    is never retried (``db_retry.is_retryable`` short-circuits on it) and rolls the whole claim back.
    Callers remain responsible for the surrounding transaction and for the --id resume leg."""
    payload = _payload(args)
    _reject_session_task_id(args, payload)
    if not _trusted_internal:
        _validate_public_session_payload(payload)
    controller = parse_controller(getattr(args, "controller", None) or payload.get("controller"))
    mode = parse_session_mode(getattr(args, "mode", None) or payload.get("mode"))
    auth_raw = (getattr(args, "auth_mode", None) or payload.get("auth_mode") or "none").strip().lower()
    if auth_raw not in AUTH_MODES:
        raise KaizenDenied(
            "DENIED_AUTH_MODE_INVALID",
            {"auth_mode": auth_raw, "allowed": list(AUTH_MODES), "required_action": word('runtime.session_record_store.required_action.use_none_subscription_api')},
            exit_code=2,
        )
    summary = _text(args, "summary", payload.get("summary", ""))
    title_input = getattr(args, "title", None)
    title = _validated_title(title_input if title_input is not None else payload.get("title"))
    engine = getattr(args, "engine", None) or payload.get("engine")
    state = payload.get("state", "open")

    # conversation-profile fields (optional; validated only when present). permission_mode is the
    # UI plan|ask|agent|full ceiling; requested_* are the owner-selected model/effort; profile_hash is the
    # immutable snapshot hash. All NULL for a session without a conversation profile (which stays readable).
    permission_mode = (getattr(args, "permission_mode", None) or payload.get("permission_mode"))
    if permission_mode is not None:
        permission_mode = str(permission_mode).strip().lower()
        if permission_mode not in PERMISSION_MODES:
            raise KaizenDenied(
                "DENIED_PERMISSION_MODE_INVALID",
                {"permission_mode": permission_mode, "allowed": list(PERMISSION_MODES),
                 "required_action": word('runtime.session_record_store.required_action.use_plan_ask_agent')},
                exit_code=2,
            )
    requested_model = getattr(args, "requested_model", None) or payload.get("requested_model")
    requested_reasoning_effort = (
        getattr(args, "requested_reasoning_effort", None) or payload.get("requested_reasoning_effort")
    )
    profile_hash = getattr(args, "profile_hash", None) or payload.get("profile_hash")
    # Every session records exactly one profile, the built-in default when none is
    # selected. EXT-308: the reference is the profile's immutable id, so both ids fail
    # closed against their registries rather than storing a dangling reference. A
    # Kaizen-controlled loop is by definition controlled by the kaizen harness.
    profile_id = (getattr(args, "profile_id", None) or payload.get("profile_id")
                  or "default")
    harness_id = getattr(args, "harness_id", None) or payload.get("harness_id")
    if harness_id is None and controller == "kaizen_controlled":
        harness_id = "kaizen"
    if conn.execute("SELECT 1 FROM profile WHERE id = ?", (profile_id,)).fetchone() is None:
        raise attach_denial(KaizenDenied(
            "DENIED_PROFILE_UNKNOWN",
            {"profile_id": profile_id,
             "required_action": (text('runtime.manage.session_intake.lifecycle.profile')).canonical},
            exit_code=2,
        ), required_action=text('runtime.manage.session_intake.lifecycle.profile'))
    if harness_id is not None and conn.execute(
            "SELECT 1 FROM harness WHERE id = ?", (harness_id,)).fetchone() is None:
        raise attach_denial(KaizenDenied(
            "DENIED_HARNESS_UNKNOWN",
            {"harness_id": harness_id,
             "required_action": (text('runtime.manage.session_intake.lifecycle.harness', family=capture(text('family.manage')), area=capture(text('area.harness')), verb=capture(text('verb.search')))).canonical},
            exit_code=2,
        ), required_action=text('runtime.manage.session_intake.lifecycle.harness', family=capture(text('family.manage')), area=capture(text('area.harness')), verb=capture(text('verb.search'))))

    # when distribution is active, a session is node-owned. Default owning_node = this node and
    # node_epoch = 0 (epoch-at-creation; refined by the coordinator epoch wiring of attach) unless the
    # payload already carries them. dist_mode()=="off" ⇒ both stay None ⇒ byte-identical to the unfenced path.
    owning_node = payload.get("owning_node")
    node_epoch = payload.get("node_epoch")
    if _dist_active():
        if owning_node is None:
            owning_node = _my_node_id()
        if node_epoch is None:
            node_epoch = _FENCE_CREATION_EPOCH

    clean = {
        k: v
        for k, v in {
            "controller": controller,
            "mode": mode,
            "engine": engine,
            "auth_mode": auth_raw,
            "owning_node": owning_node,
            "node_epoch": node_epoch,
            "vendor_session_root_id": payload.get("vendor_session_root_id"),
            "vendor_thread_id": payload.get("vendor_thread_id"),
            "cwd": payload.get("cwd"),
            "git_branch": payload.get("git_branch"),
            "state": state,
            "requested_model": requested_model,
            "requested_reasoning_effort": requested_reasoning_effort,
            "permission_mode": permission_mode,
            "profile_hash": profile_hash,
            "profile_id": profile_id,
            "harness_id": harness_id,
            "title": title,
            "policy_snapshot": payload.get("policy_snapshot"),
            "summary": summary,
        }.items()
        if v not in (None, "")
    }
    validate_record("agent_session", clean)
    assert_redacted(
        {
            "summary": summary,
            "cwd": payload.get("cwd", "") or "",
            "git_branch": payload.get("git_branch", "") or "",
            "vendor_session_root_id": payload.get("vendor_session_root_id", "") or "",
            "vendor_thread_id": payload.get("vendor_thread_id", "") or "",
        }
    )
    record_id = new_id("as")
    created = now()
    content_hash = utc_text_hash({"id": record_id, **clean})
    conn.execute(
        "INSERT INTO kaizen_agent_sessions "
        "(id, created_at, task_id, controller, mode, engine, auth_mode, owning_node, node_epoch, "
        "vendor_session_root_id, vendor_thread_id, cwd, git_branch, state, "
        "requested_model, requested_reasoning_effort, permission_mode, profile_hash, policy_snapshot, "
        "profile_id, harness_id, "
        "title, summary, content_hash) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            record_id, created, None, controller, mode, engine, auth_raw,
            owning_node, node_epoch,
            payload.get("vendor_session_root_id"), payload.get("vendor_thread_id"),
            payload.get("cwd"), payload.get("git_branch"), state,
            requested_model, requested_reasoning_effort, permission_mode, profile_hash,
            payload.get("policy_snapshot"),
            profile_id, harness_id,
            title, summary, content_hash,
        ),
    )
    return {"status": "OK", "id": record_id, "resumed": False, "content_hash": content_hash}
def set_policy_snapshot(session_id: str, snapshot_json: str) -> bool:
    """Trusted daemon bookkeeping (legacy healing): persist an immutable policy snapshot onto a session
    that predates snapshot storage. First-writer-wins, an existing snapshot is never overwritten."""
    if not session_id or not snapshot_json:
        return False

    def op(conn: Any, _attempt: int) -> bool:
        conn.execute(
            "UPDATE kaizen_agent_sessions SET policy_snapshot = ? "
            "WHERE id = ? AND (policy_snapshot IS NULL OR policy_snapshot = '')",
            (snapshot_json, session_id),
        )
        row = conn.execute(
            "SELECT policy_snapshot FROM kaizen_agent_sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
        return bool(row and row[0] == snapshot_json)

    return bool(write_tx(op))
def session_reopen(session_id: str) -> bool:
    """Trusted daemon bookkeeping (continuation): a closed/failed session whose conversation continues on a
    new linked leg returns to ``open``, 'ended' is not a terminal fate for a conversation."""
    if not session_id:
        return False

    def op(conn: Any, _attempt: int) -> None:
        conn.execute(
            "UPDATE kaizen_agent_sessions SET state = 'open' WHERE id = ? AND state != 'open'",
            (session_id,),
        )

    write_tx(op)
    row = fetch_one("SELECT state FROM kaizen_agent_sessions WHERE id = ?", (session_id,))
    return bool(row and row[0] == "open")
