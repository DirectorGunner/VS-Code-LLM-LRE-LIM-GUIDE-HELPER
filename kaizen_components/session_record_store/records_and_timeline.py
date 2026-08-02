"""Bounded top-level function fragments for kaizen_components.session_records."""

from __future__ import annotations

from ..session_records_support import (
    KaizenDenied,
    _APPROVAL_STATES,
    _APPROVAL_TYPES,
    assert_redacted,
    fetch_all,
    fetch_one,
    new_id,
    now,
    utc_text_hash,
    validate_record,
    write_tx,
)
from .session_lifecycle import (
    _fetch_session,
    _payload,
    _require,
    _session_fence,
    _text,
    insert_approval_conn,
    transition_approval_conn,
)
from ..legacy_test_rows import product_row_flag
def set_vendor_session_root(session_id: str, vendor_session_root_id: str) -> bool:
    """Trusted daemon bookkeeping: persist the driven conversation's vendor resume key on its C1 row,
    first-writer-wins (an already-set DIFFERENT root is never overwritten -- the caller's adapter
    init-mismatch check is the enforcement seam; this is durable recording only). Returns True when
    the row now carries this root id."""
    if not session_id or not vendor_session_root_id:
        return False

    def op(conn: Any, _attempt: int) -> None:
        conn.execute(
            "UPDATE agent_sessions SET vendor_session_root_id = ? "
            "WHERE id = ? AND is_test = 0 AND (vendor_session_root_id IS NULL OR vendor_session_root_id = '')",
            (vendor_session_root_id, session_id),
        )

    write_tx(op)
    row = fetch_one(
        "SELECT vendor_session_root_id FROM agent_sessions WHERE id = ? AND is_test = 0",
        (session_id,),
    )
    return bool(row and row[0] == vendor_session_root_id)
def instruction_add(args: Any) -> dict[str, Any]:
    """Append one gapless session instruction under the M10b owning-node fence.

    A foreign active-mode writer is denied ``DENIED_STALE_FENCE``; distribution-off mode supplies no
    fence and retains the legacy behavior. The ordinal is allocated on the same write connection.
    """
    is_test = product_row_flag(args)
    session_id = _require(args, "session_id", "DENIED_SESSION_ID_REQUIRED", "resubmit with --session-id")
    payload = _payload(args)
    instruction = _text(args, "body", payload.get("instruction", ""))
    if not instruction:
        raise KaizenDenied(
            "DENIED_INSTRUCTION_REQUIRED",
            {"required_action": "resubmit with --body (the instruction text)"},
            exit_code=2,
        )
    summary = _text(args, "summary", payload.get("summary", "")) or instruction[:120]
    clean = {"session_id": session_id, "instruction": instruction, "summary": summary}
    validate_record("user_instruction", clean)
    assert_redacted({"instruction": instruction, "summary": summary})
    record_id = new_id("ui")
    created = now()
    content_hash = utc_text_hash({"id": record_id, **clean})

    def op(conn: Any, _attempt: int) -> dict[str, Any]:
        if _fetch_session(conn, session_id) is None:
            raise KaizenDenied(
                "DENIED_SESSION_NOT_FOUND",
                {"session_id": session_id, "required_action": "open the session with C1 first"},
                exit_code=1,
            )
        # Single-writer libSQL: MAX+1 is a gapless per-session ordinal (same idiom as agent_events).
        seq = int(conn.execute(
            "SELECT COALESCE(MAX(seq), 0) FROM user_instructions WHERE session_id = ? AND is_test = 0",
            (session_id,),
        ).fetchone()[0]) + 1
        conn.execute(
            "INSERT INTO user_instructions "
            "(id, created_at, session_id, seq, instruction, summary, content_hash, is_test) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (record_id, created, session_id, seq, instruction, summary, content_hash, is_test),
        )
        return {"seq": seq}

    # M10b node fence: a foreign node mutating a node-owned session is refused DENIED_STALE_FENCE
    # (off-mode ⇒ session_fence None ⇒ no fence).
    result = write_tx(op, session_fence=_session_fence(session_id))
    return {"status": "OK", "id": record_id, "content_hash": content_hash, **result}
def goal_upsert(args: Any) -> dict[str, Any]:
    """C3: create a goal, or update one in place when --id names an existing goal. The Kaizen goal is
    the canonical cross-vendor goal (engines with no native goal store project here)."""
    is_test = product_row_flag(args)
    payload = _payload(args)
    goal_id = getattr(args, "id", None)
    summary = _text(args, "summary", payload.get("summary", ""))
    body = _text(args, "body", payload.get("body", ""))
    title = _text(args, "title", payload.get("title", ""))
    state = getattr(args, "status", None) or payload.get("state") or "open"

    if goal_id:
        row = fetch_one(
            "SELECT session_id, state, title, summary, body FROM goals WHERE id = ? AND is_test = 0",
            (goal_id,),
        )
        if row is None:
            raise KaizenDenied("DENIED_GOAL_NOT_FOUND", {"id": goal_id, "required_action": "check the id with C5"}, exit_code=1)
        session_id = row[0]
        title = title or row[2]
        summary = summary or row[3]
        body = body or row[4]
        clean = {"session_id": session_id, "state": state, "title": title, "summary": summary, "body": body}
        validate_record("goal", clean)
        assert_redacted({"title": title, "summary": summary, "body": body})
        updated = now()
        content_hash = utc_text_hash({"id": goal_id, **clean})

        def op_update(conn: Any, _attempt: int) -> None:
            existing = conn.execute(
                "SELECT session_id FROM goals WHERE id = ? AND is_test = 0",
                (goal_id,),
            ).fetchone()
            if existing is None or existing[0] != session_id:
                raise KaizenDenied(
                    "DENIED_RECORD_NOT_FOUND", {"id": goal_id, "table": "goals"}, exit_code=1,
                )
            conn.execute(
                "UPDATE goals SET updated_at = ?, state = ?, title = ?, summary = ?, body = ?, content_hash = ? "
                "WHERE id = ? AND is_test = 0",
                (updated, state, title, summary, body, content_hash, goal_id),
            )

        write_tx(op_update, session_fence=_session_fence(session_id))
        return {"status": "OK", "id": goal_id, "updated": True, "state": state, "content_hash": content_hash}

    session_id = _require(args, "session_id", "DENIED_SESSION_ID_REQUIRED", "resubmit with --session-id (or --id to update)")
    clean = {"session_id": session_id, "state": state, "title": title, "summary": summary, "body": body}
    validate_record("goal", clean)
    assert_redacted({"title": title, "summary": summary, "body": body})
    record_id = new_id("goal")
    created = now()
    content_hash = utc_text_hash({"id": record_id, **clean})

    def op_create(conn: Any, _attempt: int) -> None:
        if _fetch_session(conn, session_id) is None:
            raise KaizenDenied(
                "DENIED_SESSION_NOT_FOUND",
                {"session_id": session_id, "required_action": "open the session with C1 first"},
                exit_code=1,
            )
        conn.execute(
            "INSERT INTO goals "
            "(id, created_at, updated_at, session_id, state, title, summary, body, content_hash, is_test) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (record_id, created, created, session_id, state, title, summary, body, content_hash, is_test),
        )

    write_tx(op_create, session_fence=_session_fence(session_id))
    return {"status": "OK", "id": record_id, "updated": False, "state": state, "content_hash": content_hash}
def approval_upsert(args: Any) -> dict[str, Any]:
    """C4: create an approval request, or update one in place when --id names an existing request.

    The C4 state machine: an approval already in a decided terminal state ({approved, denied, canceled,
    cleared_by_engine}) may not be re-decided (DENIED_APPROVAL_ALREADY_DECIDED). decided_by/rule_id are
    recorded on the transition to a decided state."""
    is_test = product_row_flag(args)
    payload = _payload(args)
    approval_id = getattr(args, "id", None)
    state = (getattr(args, "status", None) or payload.get("state") or "open").strip()
    decided_by = payload.get("decided_by")
    rule_id = payload.get("rule_id")
    summary = _text(args, "summary", payload.get("summary", ""))

    if state not in _APPROVAL_STATES:
        raise KaizenDenied(
            "DENIED_APPROVAL_STATE_INVALID",
            {"state": state, "allowed": list(_APPROVAL_STATES), "required_action": "use an allowed approval state"},
            exit_code=2,
        )

    if approval_id:
        # The preliminary read is only for selecting the session fence; the authoritative state check
        # and guarded UPDATE both run on the transaction connection in transition_approval_conn.
        row = fetch_one(
            "SELECT session_id FROM approval_requests WHERE id = ? AND is_test = 0",
            (approval_id,),
        )
        if row is None:
            raise KaizenDenied(
                "DENIED_APPROVAL_NOT_FOUND",
                {"id": approval_id, "required_action": "check the id with C5"},
                exit_code=1,
            )

        def op_update(conn: Any, _attempt: int) -> dict[str, Any]:
            return transition_approval_conn(
                conn, approval_id, state, decided_by=decided_by, rule_id=rule_id,
                summary=summary or None,
            )

        result = write_tx(op_update, session_fence=_session_fence(row[0]))
        return {"status": "OK", "id": approval_id, "updated": True, "state": result["state"],
                "content_hash": result["content_hash"]}

    session_id = _require(args, "session_id", "DENIED_SESSION_ID_REQUIRED", "resubmit with --session-id (or --id to update)")
    request_type = (payload.get("request_type") or "tool_approval").strip()
    if request_type not in _APPROVAL_TYPES:
        raise KaizenDenied(
            "DENIED_APPROVAL_TYPE_INVALID",
            {"request_type": request_type, "allowed": list(_APPROVAL_TYPES),
             "required_action": "use tool_approval|clarifying_question|plan_exit|requestUserInput"},
            exit_code=2,
        )
    correlation_id = payload.get("correlation_id")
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
    record_id = new_id("apr")
    created = now()

    def op_create(conn: Any, _attempt: int) -> dict[str, Any]:
        # Transaction-local replay check: ordinary duplicate asks reuse the durable open request; a
        # concurrent write conflict retries the operation and then observes the committed winner.
        if state == "open" and correlation_id:
            existing = conn.execute(
                "SELECT id, content_hash FROM approval_requests "
                "WHERE session_id = ? AND correlation_id = ? AND state = 'open' AND is_test = 0",
                (session_id, correlation_id),
            ).fetchone()
            if existing is not None:
                return {"id": existing[0], "content_hash": existing[1], "deduplicated": True}
        inserted = insert_approval_conn(
            conn, approval_id=record_id, session_id=session_id, correlation_id=correlation_id,
            request_type=request_type, state=state, decided_by=decided_by, rule_id=rule_id,
            summary=summary, created_at=created, is_test=bool(is_test),
        )
        return {"id": record_id, "content_hash": inserted["content_hash"], "deduplicated": False}

    result = write_tx(op_create, session_fence=_session_fence(session_id))
    return {"status": "OK", "id": result["id"], "updated": False, "state": state,
            "content_hash": result["content_hash"], "deduplicated": result["deduplicated"]}
def attach_session(
    session_id: str,
    *,
    new_owning_node: str,
    expected_owning_node: str,
    expected_node_epoch: int,
) -> dict[str, Any]:
    """M14 cross-machine attach (§B.5 / plan §5.3 M14 exit): the CONCRETE-epoch fence wiring.

    An operator on node B takes a session's ownership + bumps the epoch (serialized) to become the
    epoch-current controller. This rides ``write_tx(session_fence=(session_id, expected_owning_node,
    expected_node_epoch))`` -- a CONCRETE ``expected_node_epoch`` (unlike the C2/C3/C4 owning-node-only
    fence) -- wrapping ``UPDATE agent_sessions SET owning_node=new_owning_node,
    node_epoch=expected_node_epoch+1``. A STALE ``expected_node_epoch`` ⇒ ``DENIED_STALE_FENCE`` from the
    fence itself (the exit criterion: a stale attach is refused). A missing session ⇒ structured
    ``DENIED_SESSION_NOT_FOUND``. An UNFENCED (owning_node NULL) session attaches cleanly (the fence is
    a no-op for a legacy/off-mode row; the UPDATE stamps the new owner + epoch anyway).

    Returns ``{session_id, owning_node, node_epoch}`` (the NEW owner + bumped epoch)."""
    new_epoch = int(expected_node_epoch) + 1

    def op(conn: Any, _attempt: int) -> dict[str, Any]:
        row = conn.execute(
            "SELECT owning_node, node_epoch FROM agent_sessions WHERE id = ? AND is_test = 0",
            (session_id,),
        ).fetchone()
        if row is None:
            raise KaizenDenied(
                "DENIED_SESSION_NOT_FOUND",
                {"session_id": session_id, "required_action": "attach targets an existing session; check the id with C5"},
                exit_code=1,
            )
        conn.execute(
            "UPDATE agent_sessions SET owning_node = ?, node_epoch = ? WHERE id = ? AND is_test = 0",
            (new_owning_node, new_epoch, session_id),
        )
        return {"owning_node": new_owning_node, "node_epoch": new_epoch}

    # The CONCRETE-epoch fence: a stale expected_node_epoch refuses DENIED_STALE_FENCE inside write_tx
    # (on the write conn, no TOCTOU) BEFORE the UPDATE. The fence exempts an UNFENCED (owning_node NULL)
    # row, so attaching a legacy/off-mode session still runs the UPDATE.
    result = write_tx(op, session_fence=(session_id, expected_owning_node, int(expected_node_epoch)))
    return {"status": "OK", "session_id": session_id, **result}
def decide_approval(approval_id: str, decision: str, *, decided_by: str = "human", session_fence: Any = None) -> dict[str, Any]:
    """Programmatic decide of an OPEN C4 approval (the supervisor's loopback ``approve`` path).

    A thin, Namespace-free sibling of :func:`approval_upsert`'s update branch for in-process callers
    (the supervisor decides an approval over loopback, not via the CLI). ``decision`` is ``approve`` or
    ``deny`` (mapped to the C4 states approved|denied). The C4 state machine is preserved: an approval
    already in a DECIDED terminal state refuses ``DENIED_APPROVAL_ALREADY_DECIDED``; a missing row
    refuses ``DENIED_APPROVAL_NOT_FOUND``.

    ``session_fence`` (default None) is passed straight to ``write_tx`` so the caller can bind the decide
    to the epoch-current controller (the supervisor passes the approval's session fenced to THIS node at
    the current epoch, so a stale-epoch daemon's decide refuses DENIED_STALE_FENCE)."""
    target_state = {"approve": "approved", "deny": "denied"}.get(str(decision).strip().lower())
    if target_state is None:
        raise KaizenDenied(
            "DENIED_APPROVAL_DECISION_INVALID",
            {"decision": decision, "allowed": ["approve", "deny"], "required_action": "decision must be approve|deny"},
            exit_code=2,
        )
    def op(conn: Any, _attempt: int) -> dict[str, Any]:
        return transition_approval_conn(
            conn, approval_id, target_state, decided_by=decided_by, open_only=True,
        )

    result = write_tx(op, session_fence=session_fence)
    return {"status": "OK", "id": approval_id, "session_id": result["session_id"],
            "state": result["state"], "decided_by": decided_by, "content_hash": result["content_hash"]}
def session_timeline(args: Any) -> dict[str, Any]:
    """C5: read a session with its instructions, goals, and approvals joined in one read
    (ordered for a coherent timeline). Read-only."""
    session_id = _require(args, "session_id", "DENIED_SESSION_ID_REQUIRED", "resubmit with --session-id")
    session = fetch_one(
        "SELECT id, created_at, task_id, controller, mode, engine, auth_mode, owning_node, node_epoch, "
        "vendor_session_root_id, vendor_thread_id, cwd, git_branch, state, summary, "
        "requested_model, requested_reasoning_effort, permission_mode, profile_hash, title "
        "FROM agent_sessions WHERE id = ? AND is_test = 0",
        (session_id,),
    )
    if session is None:
        raise KaizenDenied(
            "DENIED_SESSION_NOT_FOUND",
            {"session_id": session_id, "required_action": "check the id with R0 or C1"},
            exit_code=1,
        )
    envelope = {
        "id": session[0], "created_at": session[1], "task_id": session[2], "controller": session[3],
        "mode": session[4], "engine": session[5], "auth_mode": session[6], "owning_node": session[7],
        "node_epoch": session[8], "vendor_session_root_id": session[9], "vendor_thread_id": session[10],
        "cwd": session[11], "git_branch": session[12], "state": session[13], "summary": session[14],
        # v8 H2.1 conversation-profile fields (NULL on legacy rows -> rendered as legacy/unknown by the UI).
        "requested_model": session[15], "requested_reasoning_effort": session[16],
        "permission_mode": session[17], "profile_hash": session[18], "title": session[19],
    }
    instructions = [
        {"id": r[0], "seq": r[1], "created_at": r[2], "instruction": r[3], "summary": r[4]}
        for r in fetch_all(
            "SELECT id, seq, created_at, instruction, summary FROM user_instructions "
            "WHERE session_id = ? AND is_test = 0 ORDER BY seq",
            (session_id,),
        )
    ]
    goals = [
        {"id": r[0], "created_at": r[1], "updated_at": r[2], "state": r[3], "title": r[4], "summary": r[5]}
        for r in fetch_all(
            "SELECT id, created_at, updated_at, state, title, summary FROM goals "
            "WHERE session_id = ? AND is_test = 0 ORDER BY created_at",
            (session_id,),
        )
    ]
    approvals = [
        {"id": r[0], "created_at": r[1], "updated_at": r[2], "correlation_id": r[3],
         "request_type": r[4], "state": r[5], "decided_by": r[6], "rule_id": r[7], "summary": r[8]}
        for r in fetch_all(
            "SELECT id, created_at, updated_at, correlation_id, request_type, state, decided_by, rule_id, summary "
            "FROM approval_requests WHERE session_id = ? AND is_test = 0 ORDER BY created_at",
            (session_id,),
        )
    ]
    return {
        "status": "OK",
        "session": envelope,
        "instructions": instructions,
        "goals": goals,
        "approvals": approvals,
        "counts": {
            "instructions": len(instructions),
            "goals": len(goals),
            "approvals": len(approvals),
        },
    }
