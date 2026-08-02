"""Bounded top-level function fragments for kaizen_components.agent_runs."""

from __future__ import annotations

from ..agent_runs_support import (
    AGENT_EVENT_KIND_MARKERS,
    KaizenDenied,
    _FINALIZE_MARKERS,
    _SPAN_KINDS,
    allocate_agent_event_sequence,
    assert_redacted,
    fetch_all,
    fetch_one,
    json,
    new_id,
    now,
    read_text_file,
    utc_text_hash,
    validate_record,
    write_tx,
)
from .reduction import (
    _payload,
    _refresh_cache,
    _validate_chat_message_body,
    _validate_policy_snapshot,
    _validate_profile_body,
    reduce_run,
    reduce_run_conn,
    run_blocks_completion,
)
from ..legacy_test_rows import product_row_flag
def _text(args: Any, name: str, default: str = "") -> str:
    """Resolve a text arg from --<name>, else --<name>-file, else default."""
    value = getattr(args, name, None)
    if value is None:
        file_value = getattr(args, f"{name}_file", None)
        if file_value:
            return read_text_file(file_value)
        return default
    return value
def _require(args: Any, name: str, code: str, action: str) -> str:
    """Return a required CLI arg or raise the given DENIED_* code (exit 2)."""
    value = getattr(args, name, None)
    if not value:
        raise KaizenDenied(code, {"required_action": action}, exit_code=2)
    return value
def agent_run_start(
    args: Any,
    *,
    _trusted_policy_snapshot: Any = None,
    _trusted_client_features: dict[str, bool] | None = None,
    _trusted_profile_continuation: bool = False,
) -> dict[str, Any]:
    """T5: open an authoritative agent-run envelope.

    The insert half lives in :func:`agent_run_start_conn` so the daemon can commit it in the SAME
    transaction as the C1 session and the ARC-068 request receipt; this entry point is that helper plus
    its own ``write_tx``, so every existing caller is unchanged."""
    return write_tx(lambda conn, _attempt: agent_run_start_conn(
        conn, args,
        _trusted_policy_snapshot=_trusted_policy_snapshot,
        _trusted_client_features=_trusted_client_features,
        _trusted_profile_continuation=_trusted_profile_continuation,
    ))
def agent_run_start_conn(
    conn: Any,
    args: Any,
    *,
    _trusted_policy_snapshot: Any = None,
    _trusted_client_features: dict[str, bool] | None = None,
    _trusted_profile_continuation: bool = False,
) -> dict[str, Any]:
    """Insert one T5 ``agent_runs`` row on an existing write connection.

    The ``insert_approval_conn`` precedent. Validation runs here rather than before the transaction
    because the caller owns the transaction; a ``KaizenDenied`` raised inside ``write_tx`` is never
    retried (``db_retry.is_retryable`` short-circuits on it) and rolls the whole claim back."""
    payload = _payload(args)
    if "policy_snapshot" in payload:
        raise KaizenDenied(
            "DENIED_POLICY_SNAPSHOT_INVALID",
            {"required_action": "policy_snapshot is daemon-owned and cannot be supplied in a generic T5 payload"},
            exit_code=2,
        )
    if getattr(args, "task_id", None):
        payload.setdefault("task_id", args.task_id)
    if getattr(args, "agent_type", None):
        payload.setdefault("agent_type", args.agent_type)
    if getattr(args, "surface", None):
        payload.setdefault("surface", args.surface)
    payload["summary"] = _text(args, "summary", payload.get("summary", ""))
    payload["body"] = _text(args, "body", payload.get("body", ""))
    if _trusted_policy_snapshot is not None:
        from ..orchestration import policy

        if not isinstance(_trusted_policy_snapshot, policy.PolicySnapshot):
            raise KaizenDenied(
                "DENIED_POLICY_SNAPSHOT_INVALID",
                {"required_action": "trusted policy ingress requires a daemon-built PolicySnapshot object"},
                exit_code=2,
            )
        trusted_payload = json.loads(policy.snapshot_to_json(_trusted_policy_snapshot))
        if _trusted_client_features:
            trusted_payload["client_features"] = dict(_trusted_client_features)
        if _trusted_profile_continuation:
            trusted_payload["profile_continuation"] = True
        trusted_packed = json.dumps(trusted_payload, ensure_ascii=True, sort_keys=True)
        payload["policy_snapshot"] = _validate_policy_snapshot(
            trusted_packed, payload.get("profile_hash"), payload.get("engine"), payload.get("permission_mode"),
        )
    clean = {k: v for k, v in payload.items() if v not in (None, "")}
    validate_record("agent_run", clean)
    assert_redacted(
        {
            "summary": payload.get("summary", ""),
            "body": payload.get("body", ""),
            # path/version fields are untrusted envelope input: deny secrets and personal absolute
            # paths (C:\\Users\\..., /home/..., /Users/...). Callers/bridge pass repo-relative or
            # external:<name> forms for out-of-repo worktrees.
            "worktree_path": payload.get("worktree_path", "") or "",
            "cwd": payload.get("cwd", "") or "",
            "git_branch": payload.get("git_branch", "") or "",
            "git_commit": payload.get("git_commit", "") or "",
            "model": payload.get("model", "") or "",
            "extension_version": payload.get("extension_version", "") or "",
            "agent_version": payload.get("agent_version", "") or "",
        }
    )
    record_id = new_id("ar")
    created = now()
    content_hash = utc_text_hash({"id": record_id, **clean})
    is_test = product_row_flag(args)
    conn.execute(
        "INSERT INTO agent_runs "
        "(id, created_at, task_id, agent_type, surface, host, sandbox_mode, approval_mode, os, "
        "extension_version, agent_version, model, worktree_path, cwd, git_branch, git_commit, "
        "session_id, engine, auth_mode, requested_model, requested_reasoning_effort, reasoning_effort, "
        "permission_mode, profile_hash, policy_snapshot, "
        "state, failure_category, summary, body, content_hash, is_test) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            record_id, created, payload.get("task_id"), payload["agent_type"], payload["surface"],
            payload.get("host"), payload.get("sandbox_mode"), payload.get("approval_mode"), payload.get("os"),
            payload.get("extension_version"), payload.get("agent_version"), payload.get("model"),
            payload.get("worktree_path"), payload.get("cwd"), payload.get("git_branch"), payload.get("git_commit"),
            # v8 H2.1: session soft-link + per-run conversation profile (all NULL for a legacy run).
            payload.get("session_id"), payload.get("engine"), payload.get("auth_mode"),
            payload.get("requested_model"), payload.get("requested_reasoning_effort"),
            payload.get("reasoning_effort"), payload.get("permission_mode"), payload.get("profile_hash"),
            payload.get("policy_snapshot"),
            "started", None, payload["summary"], payload["body"], content_hash, is_test,
        ),
    )
    return {"status": "OK", "id": record_id, "content_hash": content_hash}
def agent_event_add(args: Any) -> dict[str, Any]:
    """T6: append one authoritative lifecycle event to a run (idempotent on source_event_id).

    The insert half lives in :func:`agent_event_add_conn` so a ``session/turn`` can commit its first
    user ``chat_message`` in the SAME transaction as the ARC-068 request receipt claim."""
    result = write_tx(lambda conn, attempt: agent_event_add_conn(conn, args))
    return {"status": "OK", **result}
def agent_event_add_conn(conn: Any, args: Any) -> dict[str, Any]:
    """Append one T6 event on an existing write connection; returns the landed row facts (no status).

    Validation runs here rather than before the transaction because the caller owns the transaction; a
    ``KaizenDenied`` raised inside ``write_tx`` is never retried and rolls the whole claim back."""
    agent_run_id = _require(args, "agent_run_id", "DENIED_AGENT_RUN_ID_REQUIRED", "resubmit with --agent-run-id")
    payload = _payload(args)
    payload["summary"] = _text(args, "summary", payload.get("summary", ""))
    payload["body"] = _text(args, "body", payload.get("body", ""))
    kind = payload.get("event_kind")
    if kind == "model_io":
        raise KaizenDenied(
            "DENIED_MODEL_IO_ATOMIC_WRITE_REQUIRED",
            {"required_action": "write model-I/O rows and correlated events atomically through ModelIOStore"},
            exit_code=2,
        )
    # v8 H2.1 chat_message/profile carry a JSON body that is NOT prose: chat_message a complete
    # conversation message (capped at 1 MiB, far above the generic 1000-word body limit), profile a
    # non-secret snapshot object. Their body is validated per-kind (below), so it is exempted from the
    # generic agent_event body word-limit / redaction (a chat secret must surface as
    # DENIED_CHAT_MESSAGE_REDACTED so the caller writes a placeholder, not the generic denial).
    _json_body_kind = kind in ("chat_message", "profile")
    clean = {k: v for k, v in payload.items() if v not in (None, "")}
    if _json_body_kind:
        clean_for_schema = {k: v for k, v in clean.items() if k != "body"}
        validate_record("agent_event", clean_for_schema)
    else:
        validate_record("agent_event", clean)

    marker = payload["marker"]
    allowed = AGENT_EVENT_KIND_MARKERS.get(kind, [])
    if marker not in allowed:
        raise KaizenDenied(
            "DENIED_EVENT_KIND_MARKER",
            {"event_kind": kind, "marker": marker, "allowed": allowed,
             "required_action": "use a marker valid for this event_kind"},
            exit_code=2,
        )
    correlation_id = payload.get("correlation_id")
    if kind in _SPAN_KINDS and not correlation_id:
        raise KaizenDenied(
            "DENIED_CORRELATION_ID_REQUIRED",
            {"event_kind": kind,
             "required_action": "span events (subagent/approval/turn/tool_call) need correlation_id to pair open/close"},
            exit_code=2,
        )
    if kind == "chat_message":
        _validate_chat_message_body(payload)
    elif kind == "profile":
        _validate_profile_body(payload)
    assert_redacted(
        {
            "summary": payload.get("summary", ""),
            # chat_message/profile body is JSON validated per-kind (redaction handled there for
            # chat_message); the generic prose-body redaction would mis-code a chat secret.
            "body": "" if _json_body_kind else payload.get("body", ""),
            "code": payload.get("code", "") or "",
            "name": payload.get("name", "") or "",
            "status_message": payload.get("status_message", "") or "",
            "correlation_id": correlation_id or "",
            "source_event_id": payload.get("source_event_id", "") or "",
        }
    )

    source_event_id = payload.get("source_event_id")
    record_id = new_id("ae")
    created = now()
    content_hash = utc_text_hash({"id": record_id, "agent_run_id": agent_run_id, **clean})
    if fetch_run(conn, agent_run_id) is None:
        raise KaizenDenied(
            "DENIED_AGENT_RUN_NOT_FOUND",
            {"agent_run_id": agent_run_id, "required_action": "open the run with T5 first"},
            exit_code=1,
        )
    if source_event_id is not None:
        existing = conn.execute(
            "SELECT id, sequence_no, content_hash FROM agent_events "
            "WHERE agent_run_id = ? AND source_event_id = ? "
            "AND EXISTS (SELECT 1 FROM agent_runs r "
            "WHERE r.id = agent_events.agent_run_id AND r.is_test = 0)",
            (agent_run_id, source_event_id),
        ).fetchone()
        if existing:
            return {"id": existing[0], "sequence_no": existing[1], "content_hash": existing[2], "deduplicated": True}
    # Assign after dedup so a rejected duplicate leaves no gap; the parent-row fence serializes
    # optimistic concurrent writers before MAX+1 is allowed to commit.
    seq = allocate_agent_event_sequence(conn, agent_run_id)
    insert = "INSERT OR IGNORE" if source_event_id is not None else "INSERT"
    conn.execute(
        f"{insert} INTO agent_events "
        "(id, created_at, agent_run_id, sequence_no, source_event_id, correlation_id, event_kind, "
        "marker, code, name, status_message, summary, body, content_hash) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            record_id, created, agent_run_id, seq, source_event_id, correlation_id, kind, marker,
            payload.get("code"), payload.get("name"), payload.get("status_message"),
            payload["summary"], payload["body"], content_hash,
        ),
    )
    # A concurrent writer may have won the partial-unique race; re-read the effective row.
    if source_event_id is not None:
        landed = conn.execute(
            "SELECT id, sequence_no, content_hash FROM agent_events "
            "WHERE agent_run_id = ? AND source_event_id = ? "
            "AND EXISTS (SELECT 1 FROM agent_runs r "
            "WHERE r.id = agent_events.agent_run_id AND r.is_test = 0)",
            (agent_run_id, source_event_id),
        ).fetchone()
        landed_id, landed_seq, landed_hash = landed
        deduplicated = landed_id != record_id
    else:
        landed_id, landed_seq, landed_hash, deduplicated = record_id, seq, content_hash, False
    _refresh_cache(conn, agent_run_id)
    return {"id": landed_id, "sequence_no": landed_seq, "content_hash": landed_hash, "deduplicated": deduplicated}
def agent_run_inspect(args: Any) -> dict[str, Any]:
    """T7: read-only single-run reducer projection, recomputed from events (cache never trusted)."""
    agent_run_id = _require(args, "agent_run_id", "DENIED_AGENT_RUN_ID_REQUIRED", "resubmit with --agent-run-id")
    row = fetch_one(
        "SELECT id, created_at, task_id, agent_type, surface, host, sandbox_mode, approval_mode, os, "
        "extension_version, agent_version, model, worktree_path, cwd, git_branch, git_commit, state, "
        "failure_category, summary, session_id, engine, auth_mode, requested_model, "
        "requested_reasoning_effort, reasoning_effort, permission_mode, profile_hash "
        "FROM agent_runs WHERE id = ? AND is_test = 0",
        (agent_run_id,),
    )
    if row is None:
        raise KaizenDenied(
            "DENIED_AGENT_RUN_NOT_FOUND",
            {"agent_run_id": agent_run_id, "required_action": "check the id with T3/R0"},
            exit_code=1,
        )
    state = reduce_run(agent_run_id)
    envelope = {
        "id": row[0], "created_at": row[1], "task_id": row[2], "agent_type": row[3], "surface": row[4],
        "host": row[5], "sandbox_mode": row[6], "approval_mode": row[7], "os": row[8],
        "extension_version": row[9], "agent_version": row[10], "model": row[11], "worktree_path": row[12],
        "cwd": row[13], "git_branch": row[14], "git_commit": row[15], "cached_state": row[16],
        "cached_failure_category": row[17], "summary": row[18],
        # v8 H2.1 conversation-profile fields (NULL on legacy runs). model stays the EFFECTIVE model.
        "session_id": row[19], "engine": row[20], "auth_mode": row[21], "requested_model": row[22],
        "requested_reasoning_effort": row[23], "reasoning_effort": row[24],
        "permission_mode": row[25], "profile_hash": row[26],
    }
    return {
        "status": "OK",
        "agent_run_id": agent_run_id,
        "envelope": envelope,
        "state": state,
        "blocks_completion": run_blocks_completion(state),
    }
def agent_run_finalize(args: Any) -> dict[str, Any]:
    """T8: terminalize a run. Success is denied while children/approvals are live; a failure
    conclusion force-terminates regardless, recording the leak as truth (the sole escape hatch)."""
    agent_run_id = _require(args, "agent_run_id", "DENIED_AGENT_RUN_ID_REQUIRED", "resubmit with --agent-run-id")
    conclusion = _require(args, "conclusion", "DENIED_CONCLUSION_REQUIRED", "resubmit with --conclusion")
    if conclusion not in _FINALIZE_MARKERS:
        raise KaizenDenied(
            "DENIED_FINALIZE_CONCLUSION",
            {"conclusion": conclusion, "allowed": sorted(_FINALIZE_MARKERS),
             "required_action": "use success|failed|canceled|timed_out"},
            exit_code=2,
        )
    summary = _text(args, "summary", "")
    body = _text(args, "body", "")
    if not summary:
        raise KaizenDenied("DENIED_SUMMARY_REQUIRED", {"required_action": "resubmit with --summary"}, exit_code=2)
    assert_redacted({"summary": summary, "body": body})
    marker = _FINALIZE_MARKERS[conclusion]
    finalization_code = getattr(args, "finalization_code", None) or conclusion
    if finalization_code not in (conclusion, "ORPHAN_SWEEP_FINALIZED"):
        raise KaizenDenied(
            "DENIED_FINALIZATION_CODE_INVALID",
            {"finalization_code": finalization_code, "required_action": "omit the internal finalization code"},
            exit_code=2,
        )
    record_id = new_id("ae")
    created = now()

    def op(conn: Any, _attempt: int) -> dict[str, Any]:
        if fetch_run(conn, agent_run_id) is None:
            raise KaizenDenied(
                "DENIED_AGENT_RUN_NOT_FOUND",
                {"agent_run_id": agent_run_id, "required_action": "open the run with T5 first"},
                exit_code=1,
            )
        state = reduce_run_conn(conn, agent_run_id)
        if state["terminal"]:
            raise KaizenDenied(
                "DENIED_AGENT_RUN_ALREADY_FINALIZED",
                {"agent_run_id": agent_run_id, "terminal_state": state["terminal_state"],
                 "required_action": "a run is finalized once; inspect with T7"},
                exit_code=2,
            )
        forced_close = len(state["open_children"]) + len(state["unresolved_approvals"])
        if conclusion == "success" and forced_close:
            raise KaizenDenied(
                "DENIED_AGENT_RUN_NOT_TERMINAL",
                {"agent_run_id": agent_run_id, "open_children": state["open_children"],
                 "unresolved_approvals": state["unresolved_approvals"],
                 "required_action": "resolve the children/approvals, or finalize as failed|canceled|timed_out"},
                exit_code=2,
            )
        child_leak = conclusion != "success" and bool(state["open_children"])
        final_body = body or (
            f"forced-close of {forced_close} open span(s) recorded" if conclusion != "success" and forced_close else ""
        )
        content_hash = utc_text_hash(
            {"id": record_id, "agent_run_id": agent_run_id, "marker": marker, "conclusion": conclusion}
        )
        seq = allocate_agent_event_sequence(conn, agent_run_id)
        conn.execute(
            "INSERT INTO agent_events "
            "(id, created_at, agent_run_id, sequence_no, source_event_id, correlation_id, event_kind, "
            "marker, code, name, status_message, summary, body, content_hash) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                record_id, created, agent_run_id, seq, None, None, "finalization", marker,
                finalization_code, None, None, summary, final_body, content_hash,
            ),
        )
        _refresh_cache(conn, agent_run_id)
        return {"forced_close": forced_close, "child_leak": child_leak, "content_hash": content_hash}

    result = write_tx(op)
    return {
        "status": "OK",
        "agent_run_id": agent_run_id,
        "conclusion": conclusion,
        "marker": marker,
        "event_id": record_id,
        **result,
    }
def fetch_run(conn: Any, agent_run_id: str) -> tuple[Any, ...] | None:
    """Existence probe returning the run's id row or None on the given connection (public; used by T6/T8)."""
    return conn.execute(
        "SELECT id FROM agent_runs WHERE id = ? AND is_test = 0",
        (agent_run_id,),
    ).fetchone()
def find_child_leaks(limit: int = 6) -> dict[str, Any]:
    """K1 invariant: terminal-SUCCESS runs that still have an open child. Not a REFERENCES orphan
    (that checks id existence); this is a structural consistency fault the completion gate exists to
    prevent but that crash-path/out-of-order/pre-gate data can still commit. Read-only."""
    run_ids = [r[0] for r in fetch_all("SELECT id FROM agent_runs WHERE is_test = 0")]
    violations: list[dict[str, Any]] = []
    for run_id in run_ids:
        state = reduce_run(run_id)
        if state["child_leak"]:
            violations.append({"agent_run_id": run_id, "open_children": state["open_children"]})
    return {
        "invariant": "parent_completed_with_live_children",
        "violations": len(violations),
        "sample": violations[:limit],
    }
