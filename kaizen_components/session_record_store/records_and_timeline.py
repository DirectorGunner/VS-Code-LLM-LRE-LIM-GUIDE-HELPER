"""Session instructions, approvals, attachment, vendor roots, and the session timeline read."""

from __future__ import annotations

from typing import Any

from kaizen_components.language_text import word
from kaizen_components.message_display import capture, text
from kaizen_components.denial_display import attach_denial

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
def set_vendor_session_root(session_id: str, vendor_session_root_id: str) -> bool:
    """Trusted daemon bookkeeping: persist the driven conversation's vendor resume key on its session row,
    first-writer-wins (an already-set DIFFERENT root is never overwritten, the caller's adapter
    init-mismatch check is the enforcement seam; this is durable recording only). Returns True when
    the row now carries this root id."""
    if not session_id or not vendor_session_root_id:
        return False

    def op(conn: Any, _attempt: int) -> None:
        conn.execute(
            "UPDATE kaizen_agent_sessions SET vendor_session_root_id = ? "
            "WHERE id = ? AND (vendor_session_root_id IS NULL OR vendor_session_root_id = '')",
            (vendor_session_root_id, session_id),
        )

    write_tx(op)
    row = fetch_one(
        "SELECT vendor_session_root_id FROM kaizen_agent_sessions WHERE id = ?",
        (session_id,),
    )
    return bool(row and row[0] == vendor_session_root_id)
def instruction_add(args: Any) -> dict[str, Any]:
    """Append one gapless session instruction under the owning-node fence.

    A foreign active-mode writer is denied ``DENIED_STALE_FENCE``; distribution-off mode supplies no
    fence and is not checked. The ordinal is allocated on the same write connection.
    """
    session_id = _require(args, "session_id", "DENIED_SESSION_ID_REQUIRED", word('runtime.session_record_store.required_action.resubmit_session_id'))
    payload = _payload(args)
    instruction = _text(args, "body", payload.get("instruction", ""))
    if not instruction:
        raise KaizenDenied(
            "DENIED_INSTRUCTION_REQUIRED",
            {"required_action": word('runtime.session_record_store.required_action.name_instruction_input_json')},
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
            raise attach_denial(KaizenDenied(
                "DENIED_SESSION_NOT_FOUND",
                {"session_id": session_id, "required_action": (text('runtime.manage.session_intake.lifecycle.open', daemon=capture(text('daemon.root.daemon')), session=capture(text('daemon.command.session')), start=capture(text('daemon.session.start')))).canonical},
                exit_code=1,
            ), required_action=text('runtime.manage.session_intake.lifecycle.open', daemon=capture(text('daemon.root.daemon')), session=capture(text('daemon.command.session')), start=capture(text('daemon.session.start'))))
        # Single-writer libSQL: MAX+1 is a gapless per-session ordinal.
        seq = int(conn.execute(
            "SELECT COALESCE(MAX(seq), 0) FROM user_instructions WHERE session_id = ?",
            (session_id,),
        ).fetchone()[0]) + 1
        conn.execute(
            "INSERT INTO user_instructions "
            "(id, created_at, session_id, seq, instruction, summary, content_hash) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (record_id, created, session_id, seq, instruction, summary, content_hash),
        )
        return {"seq": seq}

    # node fence: a foreign node mutating a node-owned session is refused DENIED_STALE_FENCE
    # (off-mode ⇒ session_fence None ⇒ no fence).
    result = write_tx(op, session_fence=_session_fence(session_id))
    return {"status": "OK", "id": record_id, "content_hash": content_hash, **result}
def approval_create(args: Any) -> dict[str, Any]:
    """Create an approval request for a session, reusing the open request that already carries the same
    correlation id."""
    payload = _payload(args)
    state = (getattr(args, "status", None) or payload.get("state") or "open").strip()
    decided_by = payload.get("decided_by")
    rule_id = payload.get("rule_id")
    summary = _text(args, "summary", payload.get("summary", ""))

    if state not in _APPROVAL_STATES:
        raise KaizenDenied(
            "DENIED_APPROVAL_STATE_INVALID",
            {"state": state, "allowed": list(_APPROVAL_STATES), "required_action": word('runtime.session_record_store.required_action.use_allowed_approval_state')},
            exit_code=2,
        )

    session_id = _require(args, "session_id", "DENIED_SESSION_ID_REQUIRED", word('runtime.session_record_store.required_action.name_session_approval_belongs'))
    request_type = (payload.get("request_type") or "tool_approval").strip()
    if request_type not in _APPROVAL_TYPES:
        raise KaizenDenied(
            "DENIED_APPROVAL_TYPE_INVALID",
            {"request_type": request_type, "allowed": list(_APPROVAL_TYPES),
             "required_action": word('runtime.session_record_store.required_action.use_tool_approval_clarifying')},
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
                "WHERE session_id = ? AND correlation_id = ? AND state = 'open'",
                (session_id, correlation_id),
            ).fetchone()
            if existing is not None:
                return {"id": existing[0], "content_hash": existing[1], "deduplicated": True}
        inserted = insert_approval_conn(
            conn, approval_id=record_id, session_id=session_id, correlation_id=correlation_id,
            request_type=request_type, state=state, decided_by=decided_by, rule_id=rule_id,
            summary=summary, created_at=created,
        )
        return {"id": record_id, "content_hash": inserted["content_hash"], "deduplicated": False}

    result = write_tx(op_create, session_fence=_session_fence(session_id))
    return {"status": "OK", "id": result["id"], "state": state,
            "content_hash": result["content_hash"], "deduplicated": result["deduplicated"]}
def attach_session(
    session_id: str,
    *,
    new_owning_node: str,
    expected_owning_node: str,
    expected_node_epoch: int,
) -> dict[str, Any]:
    """cross-machine attach: the CONCRETE-epoch fence wiring.

    An operator on node B takes a session's ownership + bumps the epoch (serialized) to become the
    epoch-current controller. This rides ``write_tx(session_fence=(session_id, expected_owning_node,
    expected_node_epoch))``, a CONCRETE ``expected_node_epoch`` (unlike the instruction, goal, and approval owning-node-only
    fence), wrapping ``UPDATE kaizen_agent_sessions SET owning_node=new_owning_node,
    node_epoch=expected_node_epoch+1``. A STALE ``expected_node_epoch`` ⇒ ``DENIED_STALE_FENCE`` from the
    fence itself (the exit criterion: a stale attach is refused). A missing session ⇒ structured
    ``DENIED_SESSION_NOT_FOUND``. An UNFENCED (owning_node NULL) session attaches cleanly (the fence is
    a no-op for an unowned row; the UPDATE stamps the new owner + epoch anyway).

    Returns ``{session_id, owning_node, node_epoch}`` (the NEW owner + bumped epoch)."""
    new_epoch = int(expected_node_epoch) + 1

    def op(conn: Any, _attempt: int) -> dict[str, Any]:
        row = conn.execute(
            "SELECT owning_node, node_epoch FROM kaizen_agent_sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
        if row is None:
            raise attach_denial(KaizenDenied(
                "DENIED_SESSION_NOT_FOUND",
                {"session_id": session_id,
                 "required_action": (text('runtime.manage.session_intake.lifecycle.attach', family=capture(text('family.manage')), area=capture(text('area.kaizen_session')), verb=capture(text('verb.check')), flag=capture(text('flag.by_session_id')))).canonical},
                exit_code=1,
            ), required_action=text('runtime.manage.session_intake.lifecycle.attach', family=capture(text('family.manage')), area=capture(text('area.kaizen_session')), verb=capture(text('verb.check')), flag=capture(text('flag.by_session_id'))))
        conn.execute(
            "UPDATE kaizen_agent_sessions SET owning_node = ?, node_epoch = ? WHERE id = ?",
            (new_owning_node, new_epoch, session_id),
        )
        return {"owning_node": new_owning_node, "node_epoch": new_epoch}

    # The CONCRETE-epoch fence: a stale expected_node_epoch refuses DENIED_STALE_FENCE inside write_tx
    # (on the write conn, no TOCTOU) BEFORE the UPDATE. The fence exempts an UNFENCED (owning_node NULL)
    # row, so attaching an unowned session still runs the UPDATE.
    result = write_tx(op, session_fence=(session_id, expected_owning_node, int(expected_node_epoch)))
    return {"status": "OK", "session_id": session_id, **result}
def decide_approval(approval_id: str, decision: str, *, decided_by: str = "human", session_fence: Any = None) -> dict[str, Any]:
    """Decide one open approval request for the supervisor's loopback ``approve``.

    ``decision`` is ``approve`` or ``deny``, mapped to the states approved and denied. An approval that is
    no longer open refuses ``DENIED_APPROVAL_ALREADY_DECIDED``, and a missing row refuses
    ``DENIED_APPROVAL_NOT_FOUND``.

    ``session_fence`` (default None) is passed straight to ``write_tx`` so the caller can bind the decide
    to the epoch-current controller (the supervisor passes the approval's session fenced to THIS node at
    the current epoch, so a stale-epoch daemon's decide refuses DENIED_STALE_FENCE)."""
    target_state = {"approve": "approved", "deny": "denied"}.get(str(decision).strip().lower())
    if target_state is None:
        raise KaizenDenied(
            "DENIED_APPROVAL_DECISION_INVALID",
            {"decision": decision, "allowed": ["approve", "deny"], "required_action": word('runtime.session_record_store.required_action.decision_approve_deny')},
            exit_code=2,
        )
    def op(conn: Any, _attempt: int) -> dict[str, Any]:
        return transition_approval_conn(
            conn, approval_id, target_state, decided_by=decided_by,
        )

    result = write_tx(op, session_fence=session_fence)
    return {"status": "OK", "id": approval_id, "session_id": result["session_id"],
            "state": result["state"], "decided_by": decided_by, "content_hash": result["content_hash"]}
def session_timeline(args: Any) -> dict[str, Any]:
    """Read one session plus its direct and exact derived provenance links. Read-only."""
    session_id = _require(args, "session_id", "DENIED_SESSION_ID_REQUIRED", word('runtime.session_record_store.required_action.resubmit_session_id'))
    session = fetch_one(
        "SELECT id, created_at, task_id, controller, mode, engine, auth_mode, owning_node, node_epoch, "
        "vendor_session_root_id, vendor_thread_id, cwd, git_branch, state, summary, "
        "requested_model, requested_reasoning_effort, permission_mode, profile_hash, title "
        "FROM kaizen_agent_sessions WHERE id = ?",
        (session_id,),
    )
    if session is None:
        raise KaizenDenied(
            "DENIED_SESSION_NOT_FOUND",
            {"session_id": session_id, "required_action": word('runtime.session_record_store.required_action.check_id_against_manage')},
            exit_code=1,
        )
    envelope = {
        "id": session[0], "created_at": session[1], "task_id": session[2], "controller": session[3],
        "mode": session[4], "engine": session[5], "auth_mode": session[6], "owning_node": session[7],
        "node_epoch": session[8], "vendor_session_root_id": session[9], "vendor_thread_id": session[10],
        "cwd": session[11], "git_branch": session[12], "state": session[13], "summary": session[14],
        # conversation-profile fields (NULL where the session recorded none -> rendered as unknown by the UI).
        "requested_model": session[15], "requested_reasoning_effort": session[16],
        "permission_mode": session[17], "profile_hash": session[18], "title": session[19],
    }
    instructions = [
        {"id": r[0], "seq": r[1], "created_at": r[2], "instruction": r[3], "summary": r[4]}
        for r in fetch_all(
            "SELECT id, seq, created_at, instruction, summary FROM user_instructions "
            "WHERE session_id = ? ORDER BY seq",
            (session_id,),
        )
    ]
    from ..session_attachment_operations import list_session_attachments

    attachment_projection = list_session_attachments(session_id)
    attachments = attachment_projection["attachments"]
    direct_relationships = attachment_projection["direct_relationships"]
    derived_relationships = attachment_projection["derived_relationships"]
    relationships = attachment_projection["relationships"]
    # Goals are not session-owned: this key carries only the exact goal-revision links
    # recorded for the session, and the authoritative direct view is attachments.
    goals = [item for item in attachments if item["attachment_type"] == "session_goal"]
    approvals = [
        {"id": r[0], "created_at": r[1], "updated_at": r[2], "correlation_id": r[3],
         "request_type": r[4], "state": r[5], "decided_by": r[6], "rule_id": r[7], "summary": r[8]}
        for r in fetch_all(
            "SELECT id, created_at, updated_at, correlation_id, request_type, state, decided_by, rule_id, summary "
            "FROM approval_requests WHERE session_id = ? ORDER BY created_at",
            (session_id,),
        )
    ]
    return {
        "status": "OK",
        "session": envelope,
        "instructions": instructions,
        "goals": goals,
        "attachments": attachments,
        "direct_relationships": direct_relationships,
        "derived_relationships": derived_relationships,
        "relationships": relationships,
        "approvals": approvals,
        "counts": {
            "instructions": len(instructions),
            "goals": len(goals),
            "attachments": len(attachments),
            "direct_relationships": len(direct_relationships),
            "derived_relationships": len(derived_relationships),
            "relationships": len(relationships),
            "approvals": len(approvals),
        },
    }
