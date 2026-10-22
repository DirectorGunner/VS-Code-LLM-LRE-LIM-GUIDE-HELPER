"""SupervisorDiffApprovalsPart implementation fragment."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

from kaizen_components.language_text import word
from ..supervisor_core import (
    DiffSnapshotError,
    KaizenDenied,
    Mapping,
    _sanitize_user_input_questions,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.session_drive_support import DrivenSession
    from kaizen_components.orchestration.supervisor_shared import SupervisorShared
else:
    SupervisorShared = object


class SupervisorDiffApprovalsPart(SupervisorShared):
    def _resolve_diff_accept(
        self,
        approval_id: str,
        agent_run_id: str,
        args: Mapping[str, Any],
    ) -> dict[str, Any]:
        """Verify one negotiated Accept outside DB transactions, then persist or refresh atomically."""

        from ..adapters import BrokerApprovalResult
        from ..approvals import (
            DENIED_BODY_INVALID,
            DENIED_SNAPSHOT_INVALID,
            DENIED_STALE,
        )

        checked = self._approval_broker.check_accept(
            approval_id,
            agent_run_id,
            expected_revision=args.get("expected_revision"),
            snapshot_set_sha256=args.get("snapshot_set_sha256"),
            metadata_confirmed=args.get("metadata_confirmed") is True,
        )
        if checked.get("status") != "OK":
            if checked.get("code") in (DENIED_BODY_INVALID, DENIED_SNAPSHOT_INVALID):
                record = self._approval_broker.get(approval_id) or {}
                return self._approval_broker.deny_invalid(
                    session_id=str(record.get("session_id") or ""), agent_run_id=agent_run_id,
                    correlation_id=str(record.get("correlation_id") or ""),
                    denial_code=str(checked.get("code")), approval_id=approval_id,
                    session_fence=self._approval_session_fence(approval_id),
                )
            return checked
        if checked.get("negotiated") is not True:
            return self._approval_broker.resolve(
                approval_id, agent_run_id, "approve", decided_by="human",
                session_fence=self._approval_session_fence(approval_id),
            )
        session = self._get_driven(agent_run_id)
        if session is None:
            return self._approval_broker.resolve(
                approval_id, agent_run_id, "deny", decided_by="auto", denial_code=DENIED_STALE,
                session_fence=self._approval_session_fence(approval_id),
            )
        writer_denial = self._ensure_diff_writer_claim(session)
        if writer_denial is not None:
            return writer_denial
        outcome = self._diff_snapshots.validate_release({
            "approval_id": approval_id,
            "session_id": checked["record"]["session_id"],
            "agent_run_id": agent_run_id,
            "correlation_id": checked["record"]["correlation_id"],
            "approval": checked["approval"],
        })
        if outcome.get("status") == "REFRESH":
            refreshed = self._approval_broker.refresh(
                approval_id, agent_run_id, outcome["body"],
                session_fence=self._approval_session_fence(approval_id),
            )
            if refreshed.get("status") != "OK":
                return refreshed
            commit = outcome.get("commit")
            if callable(commit):
                commit()
            body = outcome["body"]
            return {
                "status": "DENIED", "code": "DENIED_APPROVAL_REVISION_MISMATCH",
                "retryable": True, "required_action": word('runtime.orchestration.supervision.required_action.refresh_preview'),
                "current_revision": body["approval_revision"],
                "current_snapshot_set_sha256": body["snapshot_set_sha256"],
                "metadata_confirmation_required": any(
                    change["preview_mode"] == "metadata" for change in body["file_changes"]
                ),
            }
        if outcome.get("status") != "OK":
            code = outcome.get("code")
            record = checked["record"]
            if code == DENIED_SNAPSHOT_INVALID:
                return self._approval_broker.deny_invalid(
                    session_id=str(record["session_id"]), agent_run_id=agent_run_id,
                    correlation_id=str(record["correlation_id"]),
                    denial_code=DENIED_SNAPSHOT_INVALID, approval_id=approval_id,
                    session_fence=self._approval_session_fence(approval_id),
                )
            return self._approval_broker.resolve(
                approval_id, agent_run_id, "deny", decided_by="auto", denial_code=DENIED_STALE,
                session_fence=self._approval_session_fence(approval_id),
            )
        release_value = BrokerApprovalResult(
            "approved",
            updated_input=outcome.get("updated_input") if isinstance(outcome.get("updated_input"), Mapping) else None,
            post_apply=outcome.get("post_apply") if callable(outcome.get("post_apply")) else None,
            approval_revision=outcome.get("approval_revision")
            if isinstance(outcome.get("approval_revision"), int) else None,
            snapshot_set_sha256=outcome.get("snapshot_set_sha256")
            if isinstance(outcome.get("snapshot_set_sha256"), str) else None,
            approved_bases=tuple(outcome["approved_bases"])
            if isinstance(outcome.get("approved_bases"), tuple) else None,
        )
        return self._approval_broker.resolve(
            approval_id,
            agent_run_id,
            "approve",
            expected_revision=args.get("expected_revision"),
            snapshot_set_sha256=args.get("snapshot_set_sha256"),
            metadata_confirmed=args.get("metadata_confirmed") is True,
            decided_by="human",
            release_value=release_value,
            session_fence=self._approval_session_fence(approval_id),
        )

    def _validated_audit_approval_body(
        self,
        session: DrivenSession,
        body: Mapping[str, Any],
    ) -> dict[str, Any]:
        """Prove a metadata-only audit card references this run's committed execute callback."""

        required = {"audit_output", "tool", "call_id", "callback", "original_model_io_id"}
        if set(body) != required or body.get("audit_output") is not True or body.get("callback") != "tool":
            raise KaizenDenied(
                "DENIED_AUDIT_OUTPUT_ORIGINAL",
                {"required_action": word('runtime.orchestration.supervision.required_action.refresh_committed_audit_request')},
                exit_code=2,
            )
        for field in ("tool", "call_id", "original_model_io_id"):
            value = body.get(field)
            if not isinstance(value, str) or not value or len(value) > 512 or "\x00" in value:
                raise KaizenDenied(
                    "DENIED_AUDIT_OUTPUT_ORIGINAL",
                    {"field": field, "required_action": word('runtime.orchestration.supervision.required_action.refresh_committed_audit_request')},
                    exit_code=2,
                )
        # Shape validation above is the gate.
        del session
        return {key: body[key] for key in sorted(required)}

    def _broker_adapter_approval(self, session: DrivenSession, request: Any) -> Any:
        """Atomic broker open, post-commit park, sole timeout, and terminal decision rendezvous."""

        from ..adapters.local_llm import DECISION_APPROVED, DECISION_DENIED

        if not isinstance(request, Mapping):
            return DECISION_DENIED
        correlation = request.get("correlation_id")
        if not isinstance(correlation, str) or not correlation:
            return DECISION_DENIED
        request_type = str(request.get("request_type") or "tool_approval")
        raw_body = request.get("approval_body", request.get("body"))
        body = raw_body if isinstance(raw_body, Mapping) else None
        audit_requested = isinstance(body, Mapping) and body.get("audit_output") is True
        if request_type == "requestUserInput":
            questions = _sanitize_user_input_questions(request.get("questions"))
            if questions is None:
                return {"decision": "denied", "code": "DENIED_APPROVAL_BODY_INVALID", "fatal": True}
            body = {"questions": questions}
        negotiated = session.diff_snapshots and request.get("negotiated") is True
        if audit_requested:
            if request_type != "tool_approval" or negotiated:
                return {"decision": "denied", "code": "DENIED_AUDIT_OUTPUT_ORIGINAL", "fatal": True}
            try:
                assert body is not None
                body = self._validated_audit_approval_body(session, body)
            except KaizenDenied as denied:
                return {"decision": "denied", "code": denied.payload().get("code", "DENIED_AUDIT_OUTPUT_ORIGINAL"), "fatal": True}
        summary = request.get("summary")
        if not isinstance(summary, str) or not summary:
            summary = "Approval required."
        prepared = None
        if negotiated:
            diff_request = request.get("diff_request")
            try:
                if not isinstance(diff_request, Mapping):
                    raise DiffSnapshotError("DENIED_APPROVAL_SNAPSHOT_INVALID")
                prepared = self._diff_snapshots.prepare_request(
                    session.engine, diff_request, scope_id=session.session_id,
                )
                self._diff_snapshots.stage(session.agent_run_id, correlation, prepared)
                body = prepared.body
            except DiffSnapshotError as error:
                try:
                    self._approval_broker.deny_invalid(
                        session_id=session.session_id, agent_run_id=session.agent_run_id,
                        correlation_id=correlation, denial_code=error.code,
                        request_type=str(request.get("request_type") or "tool_approval"),
                        session_fence=self._session_write_fence(session.session_id),
                    )
                except Exception as denied_error:  # noqa: BLE001 (no pending card may survive)
                    self.log(f"diff approval construction failed ({session.agent_run_id}): {type(denied_error).__name__}")
                return {"decision": "denied", "code": str(error.code), "fatal": True}
        try:
            opened = self._approval_broker.open(
                session_id=session.session_id,
                agent_run_id=session.agent_run_id,
                correlation_id=correlation,
                body=body,
                negotiated=negotiated,
                request_type=request_type,
                summary=summary,
                session_fence=self._session_write_fence(session.session_id),
            )
        except Exception as error:  # noqa: BLE001 (an uncommitted ask cannot park)
            self.log(f"approval broker open failed ({session.agent_run_id}): {type(error).__name__}")
            if prepared is not None:
                self._diff_snapshots.unstage(
                    session.agent_run_id, correlation, prepared.body["snapshot_set_sha256"],
                )
            return {"decision": "denied", "code": "ERROR_TOOL_APPROVAL_TRANSPORT", "fatal": True}
        if opened.get("status") != "OK" or opened.get("waiter_should_park") is not True:
            if prepared is not None:
                self._diff_snapshots.unstage(
                    session.agent_run_id, correlation, prepared.body["snapshot_set_sha256"],
                )
            return {"decision": "denied", "code": "DENIED_APPROVAL_BODY_INVALID", "fatal": True}
        approval_id = str(opened["id"])
        if prepared is not None:
            current = self._approval_broker.get(approval_id)
            active = current.get("active") if isinstance(current, Mapping) else None
            active_body = active.get("body") if isinstance(active, Mapping) else None
            if not isinstance(active_body, Mapping) \
                    or active_body.get("snapshot_set_sha256") != prepared.body["snapshot_set_sha256"]:
                self._diff_snapshots.unstage(
                    session.agent_run_id, correlation, prepared.body["snapshot_set_sha256"],
                )
                return {"decision": "denied", "code": "DENIED_APPROVAL_SNAPSHOT_INVALID", "fatal": True}
            self._diff_snapshots.register(
                approval_id, prepared, agent_run_id=session.agent_run_id,
            )
            self._diff_snapshots.unstage(
                session.agent_run_id, correlation, prepared.body["snapshot_set_sha256"],
            )
        if self._approval_before_park is not None:
            self._approval_before_park({
                "approval_id": approval_id, "session_id": session.session_id,
                "agent_run_id": session.agent_run_id, "correlation_id": correlation,
            })
        waiter = session.bind_broker_approval(correlation, approval_id)
        try:
            # Close approve-before-park: the broker commit may have won before the waiter mapping existed.
            current = self._approval_broker.get(approval_id)
            if current is not None and current.get("state") in ("approved", "denied"):
                if current["state"] == "approved":
                    with self._approved_broker_payloads_lock:
                        value = self._approved_broker_payloads.pop(
                            (session.agent_run_id, correlation), DECISION_APPROVED,
                        )
                    waiter.release(value)
                else:
                    waiter.release(DECISION_DENIED)
            decision, timed_out = waiter.wait_result(session.approval_timeout)
            if not timed_out:
                normalized = getattr(decision, "decision", decision)
                return decision if normalized == DECISION_APPROVED else DECISION_DENIED
            try:
                timeout = self._approval_broker.timeout(
                    approval_id,
                    session.agent_run_id,
                    session_fence=self._approval_session_fence(approval_id),
                )
            except Exception as error:  # noqa: BLE001 (leave open for finally reconciliation)
                self.log(f"approval timeout commit failed ({approval_id}): {type(error).__name__}")
                return {"decision": "denied", "code": "ERROR_TOOL_APPROVAL_TRANSPORT", "fatal": True}
            if timeout.get("code") == "DENIED_APPROVAL_ALREADY_DECIDED":
                current = self._approval_broker.get(approval_id)
                if current is not None and current.get("state") == "approved":
                    with self._approved_broker_payloads_lock:
                        return self._approved_broker_payloads.pop(
                            (session.agent_run_id, correlation), DECISION_APPROVED,
                        )
            return {"decision": "denied", "code": "DENIED_APPROVAL_TIMEOUT", "fatal": True}
        finally:
            with self._approved_broker_payloads_lock:
                self._approved_broker_payloads.pop((session.agent_run_id, correlation), None)
            session.clear_broker_approval(correlation, approval_id)

