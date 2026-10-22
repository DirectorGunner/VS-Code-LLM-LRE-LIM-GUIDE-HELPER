"""Bounded ApprovalBroker implementation fragment."""

from __future__ import annotations

from typing import Any, Collection, TYPE_CHECKING

from kaizen_components.language_text import word
from ..approvals_support import (
    DEFAULT_TIMEOUT_SECONDS,
    DENIED_BODY_INVALID,
    DENIED_SNAPSHOT_INVALID,
    DENIED_STALE,
    DENIED_TIMEOUT,
    ApprovalValidationError,
    KaizenDenied,
    _OPEN_SOURCE_RE,
    _active_open_conn,
    _assert_run_link,
    _denial_response,
    _insert_event_conn,
    _json_body,
    _load_body,
    _terminal_fixture,
    _utc_z,
    datetime,
    db,
    timedelta,
    timezone,
    transition_approval_conn,
    validate_approval_open_body,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.approvals_shared import ApprovalBrokerShared
else:
    ApprovalBrokerShared = object


class ApprovalBrokerResolveReconcilePart(ApprovalBrokerShared):

    def resolve(
        self,
        approval_id: str,
        agent_run_id: str,
        decision: str,
        *,
        expected_revision: int | None = None,
        snapshot_set_sha256: str | None = None,
        metadata_confirmed: bool = False,
        decided_by: str = "human",
        denial_code: str | None = None,
        release_value: Any = None,
        session_fence: Any = None,
    ) -> dict[str, Any]:
        """Resolve one broker-managed open request; one guarded approval update wins the terminal event."""
        normalized_decision = str(decision).strip().lower()
        if normalized_decision not in ("approve", "deny"):
            raise KaizenDenied(
                "DENIED_APPROVAL_DECISION_INVALID",
                {"decision": decision, "allowed": ["approve", "deny"],
                 "required_action": word('runtime.orchestration.required_action.decision_approve_deny')},
                exit_code=2,
            )
        target_state = "approved" if normalized_decision == "approve" else "denied"
        marker = "resolved" if target_state == "approved" else "declined"
        event_summary = "approval accepted" if target_state == "approved" else "approval declined"
        if target_state == "approved" and denial_code is not None:
            raise KaizenDenied(
                "DENIED_APPROVAL_DECISION_INVALID",
                {"required_action": word('runtime.orchestration.required_action.omit_denial_code_approving')},
                exit_code=2,
            )
        if denial_code is None:
            event_body = _json_body({"decision": target_state})
        else:
            event_summary, event_body = _terminal_fixture(denial_code)

        # Compatibility validator execution is deliberately outside write_tx. Production performs
        # filesystem preparation in the supervisor and leaves this callback unset.
        if normalized_decision == "approve" and self._pre_release_validator is not None:
            checked = self.check_accept(
                approval_id, agent_run_id, expected_revision=expected_revision,
                snapshot_set_sha256=snapshot_set_sha256, metadata_confirmed=metadata_confirmed,
            )
            if checked.get("status") != "OK":
                if checked.get("code") in (DENIED_BODY_INVALID, DENIED_SNAPSHOT_INVALID):
                    record = checked.get("record") or self.get(approval_id) or {}
                    return self.deny_invalid(
                        session_id=str(record.get("session_id") or ""), agent_run_id=agent_run_id,
                        correlation_id=str(record.get("correlation_id") or ""),
                        denial_code=str(checked.get("code")), approval_id=approval_id,
                        session_fence=session_fence,
                    )
                return checked
            if checked.get("negotiated"):
                try:
                    pre_release = self._pre_release_validator({
                        "approval_id": approval_id,
                        "session_id": checked["record"]["session_id"],
                        "agent_run_id": agent_run_id,
                        "correlation_id": checked["record"]["correlation_id"],
                        "approval": checked["approval"],
                    })
                except Exception:  # noqa: BLE001 (compatibility validator remains fail-closed)
                    pre_release = {"status": "DENIED"}
                if pre_release is not None:
                    record = checked["record"]
                    return self.deny_invalid(
                        session_id=str(record["session_id"]), agent_run_id=agent_run_id,
                        correlation_id=str(record["correlation_id"]),
                        denial_code=DENIED_SNAPSHOT_INVALID, approval_id=approval_id,
                        session_fence=session_fence,
                    )

        def op(conn: Any, _attempt: int) -> dict[str, Any]:
            row = conn.execute(
                "SELECT session_id, correlation_id, state FROM approval_requests "
                "WHERE id = ?",
                (approval_id,),
            ).fetchone()
            if row is None:
                raise KaizenDenied(
                    "DENIED_APPROVAL_NOT_FOUND",
                    {"id": approval_id, "required_action": word('runtime.orchestration.required_action.check_approval_id')},
                    exit_code=1,
                )
            session_id, correlation_id, current_state = row
            _assert_run_link(conn, agent_run_id, session_id)
            active = _active_open_conn(conn, approval_id, agent_run_id)
            if active is None:
                raise KaizenDenied(
                    DENIED_BODY_INVALID,
                    {"required_action": word('runtime.orchestration.required_action.broker_managed_driven_approval')},
                    exit_code=2,
                )
            if current_state != "open":
                return {"denial": {
                    "status": "DENIED", "code": "DENIED_APPROVAL_ALREADY_DECIDED", "retryable": False,
                    "required_action": word('runtime.orchestration.required_action.refresh_preview'), "current_revision": None,
                    "current_snapshot_set_sha256": None, "metadata_confirmation_required": False,
                }}
            structured: dict[str, Any] | None = None
            if active["negotiated"]:
                try:
                    structured = validate_approval_open_body(active["body"])
                except ApprovalValidationError as error:
                    invalid_summary, invalid_body = _terminal_fixture(error.denial_code)
                    transitioned = transition_approval_conn(
                        conn, approval_id, "denied", decided_by="auto", summary=invalid_summary,
                    )
                    _insert_event_conn(
                        conn, agent_run_id=agent_run_id, correlation_id=correlation_id, marker="declined",
                        source_event_id=f"approval:{approval_id}:terminal", summary=invalid_summary,
                        body=invalid_body, code=error.denial_code,
                    )
                    return {"winner": True, "session_id": session_id, "correlation_id": correlation_id,
                            "state": "denied", "content_hash": transitioned["content_hash"],
                            "decision": "denied", "denial_code": error.denial_code}
                current_revision = structured["approval_revision"]
                current_hash = structured["snapshot_set_sha256"]
                metadata_required = any(
                    change["preview_mode"] == "metadata" for change in structured["file_changes"]
                )
                if normalized_decision == "approve":
                    if (
                        expected_revision is None
                        or isinstance(expected_revision, bool)
                        or not isinstance(expected_revision, int)
                        or snapshot_set_sha256 is None
                        or not isinstance(snapshot_set_sha256, str)
                    ):
                        return {"denial": _denial_response(
                            "DENIED_APPROVAL_CONFIRMATION_REQUIRED", word('runtime.orchestration.required_action.refresh_preview'),
                            current_revision=current_revision, current_hash=current_hash,
                            metadata_required=metadata_required,
                        )}
                    if expected_revision != current_revision or snapshot_set_sha256 != current_hash:
                        return {"denial": _denial_response(
                            "DENIED_APPROVAL_REVISION_MISMATCH", word('runtime.orchestration.required_action.refresh_preview'),
                            current_revision=current_revision, current_hash=current_hash,
                            metadata_required=metadata_required,
                        )}
                    if metadata_required and metadata_confirmed is not True:
                        return {"denial": _denial_response(
                            "DENIED_APPROVAL_CONFIRMATION_REQUIRED", word('runtime.orchestration.required_action.confirm_metadata'),
                            current_revision=current_revision, current_hash=current_hash,
                            metadata_required=True,
                        )}
            transitioned = transition_approval_conn(
                conn, approval_id, target_state, decided_by=decided_by,
            )
            _insert_event_conn(
                conn, agent_run_id=agent_run_id, correlation_id=correlation_id, marker=marker,
                source_event_id=f"approval:{approval_id}:terminal", summary=event_summary,
                body=event_body, code=denial_code,
            )
            return {"winner": True, "session_id": session_id, "correlation_id": correlation_id,
                    "state": target_state, "content_hash": transitioned["content_hash"],
                    "decision": target_state, "denial_code": denial_code}

        result = db.write_tx(op, session_fence=session_fence)
        if "denial" in result:
            return result["denial"]
        waiter_value = release_value if result["decision"] == "approved" and release_value is not None \
            else result["decision"]
        released = self._release(result["session_id"], agent_run_id, result["correlation_id"], waiter_value)
        if result.get("denial_code"):
            return {
                "status": "DENIED", "code": result["denial_code"], "retryable": False,
                "required_action": word('runtime.orchestration.required_action.rerun_turn'), "id": approval_id, "state": result["state"],
                "waiter_released": released,
            }
        return {"status": "OK", "id": approval_id, "state": result["state"],
                "waiter_released": released, "content_hash": result["content_hash"]}

    def timeout(
        self,
        approval_id: str,
        agent_run_id: str,
        *,
        session_fence: Any = None,
    ) -> dict[str, Any]:
        """Persist the five-minute fail-closed timeout before releasing the waiter."""
        summary, body = _terminal_fixture(DENIED_TIMEOUT)

        def op(conn: Any, _attempt: int) -> dict[str, Any]:
            row = conn.execute(
                "SELECT session_id, correlation_id, state FROM approval_requests "
                "WHERE id = ?",
                (approval_id,),
            ).fetchone()
            if row is None:
                raise KaizenDenied(
                    "DENIED_APPROVAL_NOT_FOUND",
                    {"id": approval_id, "required_action": word('runtime.orchestration.required_action.check_approval_id')},
                    exit_code=1,
                )
            session_id, correlation_id, current_state = row
            _assert_run_link(conn, agent_run_id, session_id)
            if _active_open_conn(conn, approval_id, agent_run_id) is None:
                raise KaizenDenied(
                    DENIED_BODY_INVALID,
                    {"required_action": word('runtime.orchestration.required_action.broker_managed_driven_approval_time')},
                    exit_code=2,
                )
            if current_state != "open":
                return {"denial": {
                    "status": "DENIED", "code": "DENIED_APPROVAL_ALREADY_DECIDED", "retryable": False,
                    "required_action": word('runtime.orchestration.required_action.rerun_turn'), "current_revision": None,
                    "current_snapshot_set_sha256": None, "metadata_confirmation_required": False,
                }}
            transitioned = transition_approval_conn(
                conn, approval_id, "denied", decided_by="auto", summary=summary,
            )
            _insert_event_conn(
                conn, agent_run_id=agent_run_id, correlation_id=correlation_id, marker="timed_out",
                source_event_id=f"approval:{approval_id}:terminal", summary=summary, body=body,
                code=DENIED_TIMEOUT,
            )
            return {"session_id": session_id, "correlation_id": correlation_id,
                    "content_hash": transitioned["content_hash"]}

        result = db.write_tx(op, session_fence=session_fence)
        if "denial" in result:
            return result["denial"]
        released = self._release(result["session_id"], agent_run_id, result["correlation_id"], "denied")
        return {"status": "DENIED", "code": DENIED_TIMEOUT, "retryable": False,
                "required_action": word('runtime.orchestration.required_action.rerun_turn'), "id": approval_id, "state": "denied",
                "waiter_released": released, "content_hash": result["content_hash"]}

    def reconcile_orphans(
        self,
        live_approval_ids: Collection[str],
        *,
        at: datetime | None = None,
    ) -> dict[str, Any]:
        """Close broker-managed open approval rows that have no live waiter; ignore every legacy approval row.

        Broker management is proven by the active preview stored on the
        approval row itself."""
        live = set(live_approval_ids)
        rows = db.fetch_all(
            "SELECT id, session_id, correlation_id, created_at, active_agent_run_id, "
            "active_body, active_negotiated "
            "FROM approval_requests "
            "WHERE state = 'open' AND active_body IS NOT NULL "
            "ORDER BY id"
        )
        now_at = at or datetime.now(timezone.utc)
        outcomes: list[dict[str, Any]] = []
        for row in rows:
            approval_id = str(row[0])
            if approval_id in live:
                outcomes.append({"id": approval_id, "action": "live"})
                continue
            expires_at: datetime | None = None
            if bool(row[6]):
                parsed = _load_body(row[5])
                try:
                    expires_at = _utc_z(parsed.get("expires_at")) if parsed is not None else None
                except ApprovalValidationError:
                    expires_at = None
            if expires_at is None:
                try:
                    created = datetime.fromisoformat(str(row[3]).replace("Z", "+00:00"))
                    if created.tzinfo is None:
                        created = created.replace(tzinfo=timezone.utc)
                    expires_at = created + timedelta(seconds=DEFAULT_TIMEOUT_SECONDS)
                except ValueError:
                    expires_at = now_at
            if expires_at <= now_at:
                result = self.timeout(approval_id, str(row[4] or ""))
                outcomes.append({"id": approval_id, "action": "timed_out", "result": result})
            else:
                result = self.resolve(
                    approval_id, str(row[4] or ""), "deny", decided_by="auto", denial_code=DENIED_STALE,
                )
                outcomes.append({"id": approval_id, "action": "stale", "result": result})
        return {"status": "OK", "managed": len(rows), "outcomes": outcomes}


__all__ = [
    "ApprovalBrokerResolveReconcilePart",
]
