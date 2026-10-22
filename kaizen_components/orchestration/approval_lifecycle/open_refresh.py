"""Bounded ApprovalBroker implementation fragment."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

from kaizen_components.language_text import word
from ..approvals_support import (
    DEFAULT_TIMEOUT_SECONDS,
    DENIED_APPROVAL_CONFLICT,
    DENIED_BODY_INVALID,
    DENIED_SNAPSHOT_INVALID,
    DENIED_STALE,
    ApprovalValidationError,
    KaizenDenied,
    Mapping,
    PreReleaseValidator,
    WaiterRelease,
    _OPEN_SOURCE_RE,
    _active_open_conn,
    _assert_run_link,
    _denial_response,
    _insert_event_conn,
    _json_body,
    _load_body,
    _terminal_fixture,
    datetime,
    db,
    insert_approval_conn,
    timedelta,
    timezone,
    transition_approval_conn,
    validate_approval_open_body,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.approvals_shared import ApprovalBrokerShared
else:
    ApprovalBrokerShared = object


class ApprovalBrokerOpenRefreshPart(ApprovalBrokerShared):
    """One daemon's durable approval authority plus a post-commit waiter-release seam."""

    def __init__(
        self,
        release_waiter: WaiterRelease | None = None,
        pre_release_validator: PreReleaseValidator | None = None,
    ) -> None:
        self._release_waiter = release_waiter
        self._pre_release_validator = pre_release_validator

    def get(self, approval_id: str) -> dict[str, Any] | None:
        """Read one approval plus its broker-managed active preview metadata, if present.

        The active preview lives on the approval row itself."""
        def read(conn: Any) -> dict[str, Any] | None:
            row = conn.execute(
                "SELECT id, session_id, correlation_id, request_type, state, decided_by, rule_id, "
                "summary, created_at, updated_at, active_agent_run_id, active_body, "
                "active_revision, active_negotiated "
                "FROM approval_requests WHERE id = ?",
                (approval_id,),
            ).fetchone()
            if row is None:
                return None
            managed = row[11] is not None
            active: dict[str, Any] | None = None
            if managed:
                revision = int(row[12] or 1)
                active = {
                    "agent_run_id": row[10],
                    "source_event_id": f"approval:{approval_id}:open:{revision}",
                    "body": _load_body(row[11]),
                    "negotiated": bool(row[13]),
                    "revision": revision,
                }
            return {
                "id": row[0], "session_id": row[1], "correlation_id": row[2],
                "request_type": row[3], "state": row[4], "decided_by": row[5], "rule_id": row[6],
                "summary": row[7], "created_at": row[8], "updated_at": row[9],
                "broker_managed": managed, "active": active,
            }

        return db.read_retry(read)

    def _release(self, session_id: str, agent_run_id: str, correlation_id: str, decision: Any) -> bool:
        if self._release_waiter is None:
            return False
        try:
            return bool(self._release_waiter(session_id, agent_run_id, correlation_id, decision))
        except Exception:  # noqa: BLE001 (commit already won; reconciliation owns callback recovery)
            return False

    def open(
        self,
        *,
        session_id: str,
        agent_run_id: str,
        correlation_id: str,
        body: Mapping[str, Any] | None = None,
        negotiated: bool = False,
        request_type: str = "tool_approval",
        summary: str = "Approval required.",
        session_fence: Any = None,
    ) -> dict[str, Any]:
        """Atomically create a pending approval + approval/open, or a sanitized terminal denial on bad input."""
        approval_id = db.new_id("apr")
        opened_at = datetime.now(timezone.utc)
        created = opened_at.isoformat()
        revision = 1
        try:
            if negotiated:
                normalized_body = validate_approval_open_body(body)
                revision = normalized_body["approval_revision"]
                if revision != 1:
                    raise ApprovalValidationError(DENIED_BODY_INVALID)
                # The daemon owns the approval clock. A caller-supplied RFC3339 value is structural
                # input only; the durable card always receives exactly the locked five-minute budget.
                normalized_body["expires_at"] = (
                    opened_at + timedelta(seconds=DEFAULT_TIMEOUT_SECONDS)
                ).isoformat().replace("+00:00", "Z")
            else:
                normalized_body = dict(body or {})
            serialized_body = _json_body(normalized_body)
        except (ApprovalValidationError, KaizenDenied) as error:
            denial_code = error.denial_code if isinstance(error, ApprovalValidationError) else DENIED_BODY_INVALID
            return self.deny_invalid(
                session_id=session_id, agent_run_id=agent_run_id, correlation_id=correlation_id,
                denial_code=denial_code, approval_id=approval_id, request_type=request_type,
                session_fence=session_fence,
            )
        def op(conn: Any, _attempt: int) -> dict[str, Any]:
            _assert_run_link(conn, agent_run_id, session_id)
            existing_rows = conn.execute(
                "SELECT id, content_hash, request_type FROM approval_requests "
                "WHERE session_id = ? AND correlation_id = ? AND state = 'open' "
                "ORDER BY created_at",
                (session_id, correlation_id),
            ).fetchall()
            for existing in existing_rows:
                # A legacy/direct approval with the same correlation is not this broker's waiter/card. Only
                # reuse a row whose deterministic open event exists on this exact driven run and whose
                # immutable request is byte-for-byte equivalent. A conflicting replay must not capture
                # the original waiter or replace the visible preview.
                active = _active_open_conn(conn, existing[0], agent_run_id)
                if active is not None:
                    same_body = active["body"] == normalized_body
                    if negotiated and isinstance(active["body"], Mapping):
                        # The daemon replaces the caller's expiry with a fresh five-minute clock on
                        # every attempt. It is not part of request identity; the canonical manifest is.
                        same_body = {
                            key: value for key, value in active["body"].items() if key != "expires_at"
                        } == {
                            key: value for key, value in normalized_body.items() if key != "expires_at"
                        }
                    if (
                        active["negotiated"] == negotiated
                        and same_body
                        and existing[2] == request_type
                    ):
                        return {
                            "approval_id": existing[0], "content_hash": existing[1],
                            "deduplicated": True, "conflict": False,
                        }
                    return {
                        "approval_id": existing[0], "content_hash": existing[1],
                        "deduplicated": True, "conflict": True,
                    }
            inserted = insert_approval_conn(
                conn, approval_id=approval_id, session_id=session_id, correlation_id=correlation_id,
                request_type=request_type, state="open", summary=summary, created_at=created,
            )
            event = _insert_event_conn(
                conn, agent_run_id=agent_run_id, correlation_id=correlation_id, marker="open",
                source_event_id=f"approval:{approval_id}:open:{revision}", summary=summary,
                body=serialized_body, name="diff_snapshot" if negotiated else None,
            )
            return {"approval_id": approval_id, "content_hash": inserted["content_hash"],
                    "event": event, "deduplicated": False, "conflict": False}

        result = db.write_tx(op, session_fence=session_fence)
        if result["conflict"]:
            return {
                "status": "DENIED", "code": DENIED_APPROVAL_CONFLICT, "retryable": False,
                "required_action": word('runtime.orchestration.required_action.rerun_turn'), "id": result["approval_id"], "state": "open",
                "deduplicated": True, "expose": False, "waiter_should_park": False,
                "waiter_released": False,
            }
        return {
            "status": "OK", "id": result["approval_id"], "state": "open",
            "content_hash": result["content_hash"], "deduplicated": result["deduplicated"],
            "expose": True, "waiter_should_park": True, "waiter_released": False,
        }

    def refresh(
        self,
        approval_id: str,
        agent_run_id: str,
        body: Mapping[str, Any],
        *,
        session_fence: Any = None,
    ) -> dict[str, Any]:
        """Publish one immutable negotiated revision while keeping the approval row and waiter open.

        The original five-minute deadline is retained. A wrong next revision is a non-mutating refresh
        denial; an invalid snapshot body is terminalized through the same sanitized fail-closed fixture
        as initial materialization.
        """

        current = self.get(approval_id)
        if current is None:
            raise KaizenDenied(
                "DENIED_APPROVAL_NOT_FOUND",
                {"id": approval_id, "required_action": word('runtime.orchestration.required_action.check_approval_id')},
                exit_code=1,
            )
        active = current.get("active")
        if current.get("state") != "open" or not current.get("broker_managed") \
                or not isinstance(active, Mapping) or not active.get("negotiated"):
            return {
                "status": "DENIED", "code": "DENIED_APPROVAL_ALREADY_DECIDED", "retryable": False,
                "required_action": word('runtime.orchestration.required_action.refresh_preview'), "current_revision": None,
                "current_snapshot_set_sha256": None, "metadata_confirmation_required": False,
            }
        try:
            normalized = validate_approval_open_body(body)
        except ApprovalValidationError as error:
            return self.deny_invalid(
                session_id=str(current["session_id"]), agent_run_id=agent_run_id,
                correlation_id=str(current["correlation_id"]), denial_code=error.denial_code,
                approval_id=approval_id, session_fence=session_fence,
            )

        def op(conn: Any, _attempt: int) -> dict[str, Any]:
            row = conn.execute(
                "SELECT session_id, correlation_id, state FROM approval_requests WHERE id = ?",
                (approval_id,),
            ).fetchone()
            if row is None:
                raise KaizenDenied(
                    "DENIED_APPROVAL_NOT_FOUND",
                    {"id": approval_id, "required_action": word('runtime.orchestration.required_action.check_approval_id')},
                    exit_code=1,
                )
            session_id, correlation_id, state = row
            _assert_run_link(conn, agent_run_id, session_id)
            live = _active_open_conn(conn, approval_id, agent_run_id)
            if state != "open" or live is None or not live["negotiated"]:
                return {"denial": {
                    "status": "DENIED", "code": "DENIED_APPROVAL_ALREADY_DECIDED", "retryable": False,
                    "required_action": word('runtime.orchestration.required_action.refresh_preview'), "current_revision": None,
                    "current_snapshot_set_sha256": None, "metadata_confirmation_required": False,
                }}
            try:
                live_body = validate_approval_open_body(live["body"])
            except ApprovalValidationError:
                return {"invalid": True, "session_id": session_id, "correlation_id": correlation_id}
            current_revision = int(live_body["approval_revision"])
            requested_revision = int(normalized["approval_revision"])
            if requested_revision == current_revision \
                    and normalized["snapshot_set_sha256"] == live_body["snapshot_set_sha256"]:
                # Crash-after-commit replay: the immutable revision already landed. Return it without
                # appending a third open event or extending the original deadline.
                return {
                    "event": {"deduplicated": True}, "revision": current_revision,
                    "snapshot_set_sha256": live_body["snapshot_set_sha256"],
                    "expires_at": live_body["expires_at"], "deduplicated": True,
                }
            expected = current_revision + 1
            if requested_revision != expected:
                return {"denial": _denial_response(
                    "DENIED_APPROVAL_REVISION_MISMATCH", word('runtime.orchestration.required_action.refresh_preview'),
                    current_revision=current_revision,
                    current_hash=str(live_body["snapshot_set_sha256"]),
                    metadata_required=any(
                        change["preview_mode"] == "metadata" for change in live_body["file_changes"]
                    ),
                )}
            refreshed = dict(normalized)
            refreshed["expires_at"] = live_body["expires_at"]
            serialized = _json_body(refreshed)
            event = _insert_event_conn(
                conn, agent_run_id=agent_run_id, correlation_id=correlation_id, marker="open",
                source_event_id=f"approval:{approval_id}:open:{expected}",
                summary="approval preview refreshed", body=serialized, name="diff_snapshot",
            )
            return {
                "event": event, "revision": expected,
                "snapshot_set_sha256": refreshed["snapshot_set_sha256"],
                "expires_at": refreshed["expires_at"], "deduplicated": event["deduplicated"],
            }

        result = db.write_tx(op, session_fence=session_fence)
        if "denial" in result:
            return result["denial"]
        if result.get("invalid"):
            return self.deny_invalid(
                session_id=result["session_id"], agent_run_id=agent_run_id,
                correlation_id=result["correlation_id"], denial_code=DENIED_SNAPSHOT_INVALID,
                approval_id=approval_id, session_fence=session_fence,
            )
        return {
            "status": "OK", "id": approval_id, "state": "open", "expose": True,
            "waiter_should_park": False, "waiter_released": False,
            "current_revision": result["revision"],
            "current_snapshot_set_sha256": result["snapshot_set_sha256"],
            "expires_at": result["expires_at"], "deduplicated": result["deduplicated"],
        }

    def deny_invalid(
        self,
        *,
        session_id: str,
        agent_run_id: str,
        correlation_id: str,
        denial_code: str = DENIED_BODY_INVALID,
        approval_id: str | None = None,
        request_type: str = "tool_approval",
        session_fence: Any = None,
    ) -> dict[str, Any]:
        """Persist the sanitized invalid-body/snapshot terminal fixture, then release denied once."""
        if denial_code not in (DENIED_BODY_INVALID, DENIED_SNAPSHOT_INVALID, DENIED_STALE):
            denial_code = DENIED_BODY_INVALID
        approval_id = approval_id or db.new_id("apr")
        summary, terminal_body = _terminal_fixture(denial_code)
        created = db.now()

        def op(conn: Any, _attempt: int) -> dict[str, Any]:
            _assert_run_link(conn, agent_run_id, session_id)
            row = conn.execute(
                "SELECT state FROM approval_requests WHERE id = ?",
                (approval_id,),
            ).fetchone()
            if row is None:
                inserted = insert_approval_conn(
                    conn, approval_id=approval_id, session_id=session_id, correlation_id=correlation_id,
                    request_type=request_type, state="denied", decided_by="auto", summary=summary,
                    created_at=created,
                )
                winner = True
            elif row[0] == "open":
                inserted = transition_approval_conn(
                    conn, approval_id, "denied", decided_by="auto", summary=summary,
                )
                winner = True
            else:
                return {"winner": False, "state": row[0], "content_hash": None}
            event = _insert_event_conn(
                conn, agent_run_id=agent_run_id, correlation_id=correlation_id, marker="declined",
                source_event_id=f"approval:{approval_id}:terminal", summary=summary,
                body=terminal_body, code=denial_code,
            )
            return {"winner": winner, "state": "denied", "content_hash": inserted["content_hash"],
                    "event": event}

        result = db.write_tx(op, session_fence=session_fence)
        released = False
        if result["winner"]:
            released = self._release(session_id, agent_run_id, correlation_id, "denied")
        return {
            "status": "DENIED", "code": denial_code, "retryable": False,
            "required_action": word('runtime.orchestration.required_action.rerun_turn'), "id": approval_id, "state": result["state"],
            "expose": False, "waiter_should_park": False, "waiter_released": released,
        }

    def check_accept(
        self,
        approval_id: str,
        agent_run_id: str,
        *,
        expected_revision: int | None,
        snapshot_set_sha256: str | None,
        metadata_confirmed: bool,
    ) -> dict[str, Any]:
        """Read and validate the active negotiated Accept without mutating the approval or the event stream."""

        current = self.get(approval_id)
        if current is None:
            raise KaizenDenied(
                "DENIED_APPROVAL_NOT_FOUND",
                {"id": approval_id, "required_action": word('runtime.orchestration.required_action.check_approval_id')},
                exit_code=1,
            )
        active = current.get("active")
        if current.get("state") != "open":
            return {
                "status": "DENIED", "code": "DENIED_APPROVAL_ALREADY_DECIDED", "retryable": False,
                "required_action": word('runtime.orchestration.required_action.refresh_preview'), "current_revision": None,
                "current_snapshot_set_sha256": None, "metadata_confirmation_required": False,
            }
        if not current.get("broker_managed") or not isinstance(active, Mapping) \
                or active.get("agent_run_id") != agent_run_id:
            raise KaizenDenied(
                DENIED_BODY_INVALID,
                {"required_action": word('runtime.orchestration.required_action.active_broker_managed_approval')},
                exit_code=2,
            )
        if not active.get("negotiated"):
            return {"status": "OK", "negotiated": False, "record": current, "approval": None}
        try:
            structured = validate_approval_open_body(active.get("body"))
        except ApprovalValidationError as error:
            return {"status": "DENIED", "code": error.denial_code, "retryable": False,
                    "required_action": word('runtime.orchestration.required_action.rerun_turn'), "current_revision": None,
                    "current_snapshot_set_sha256": None, "metadata_confirmation_required": False}
        revision = structured["approval_revision"]
        current_hash = structured["snapshot_set_sha256"]
        metadata_required = any(change["preview_mode"] == "metadata" for change in structured["file_changes"])
        if expected_revision is None or isinstance(expected_revision, bool) \
                or not isinstance(expected_revision, int) or not isinstance(snapshot_set_sha256, str):
            return _denial_response(
                "DENIED_APPROVAL_CONFIRMATION_REQUIRED", word('runtime.orchestration.required_action.refresh_preview'),
                current_revision=revision, current_hash=current_hash,
                metadata_required=metadata_required,
            )
        if expected_revision != revision or snapshot_set_sha256 != current_hash:
            return _denial_response(
                "DENIED_APPROVAL_REVISION_MISMATCH", word('runtime.orchestration.required_action.refresh_preview'),
                current_revision=revision, current_hash=current_hash,
                metadata_required=metadata_required,
            )
        if metadata_required and metadata_confirmed is not True:
            return _denial_response(
                "DENIED_APPROVAL_CONFIRMATION_REQUIRED", word('runtime.orchestration.required_action.confirm_metadata'),
                current_revision=revision, current_hash=current_hash, metadata_required=True,
            )
        return {"status": "OK", "negotiated": True, "record": current, "approval": structured}

