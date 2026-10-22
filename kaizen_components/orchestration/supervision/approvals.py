"""SupervisorApprovalsPart implementation fragment."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

from kaizen_components.language_text import word
from ...paths import shown_error
from ..control_presentation import denial_payload

from ..supervisor_core import (
    KaizenDenied,
    Mapping,
    _validated_user_input_answers,
    policy,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.supervisor_shared import SupervisorShared
else:
    SupervisorShared = object


class SupervisorApprovalsPart(SupervisorShared):
    def _handle_approve(self, args: dict[str, Any]) -> dict[str, Any]:
        """Decide an approval over loopback (approval authority binds to the epoch-current
        controller). When the approval's session is FENCED (owning_node set), the decide rides
        write_tx(session_fence=(session, this-node, current-epoch)) so a STALE-epoch daemon refuses
        DENIED_STALE_FENCE. decision is approve|deny.

        Alternate key: a driven-session client approves by the RACE-FREE ``correlation_id`` from the
        approval/open stream event + ``session_id`` (the adapter emits the correlation_id BEFORE it
        persists the approval row (``LocalLlmAdapter._resolve_ask`` emits then calls ``record_ask``) so an approval_id-in-event races; correlation
        is the safe handle). When ``approval_id`` is absent we resolve it via policy._open_approval_id
        (the open row for that session+correlation). AFTER a successful approval decide we release the LIVE
        adapter waiter parked on that correlation, so the parked turn thread unblocks. Double-approve of
        an already-decided row surfaces DENIED_APPROVAL_ALREADY_DECIDED from the approval state machine."""
        approval_id = args.get("approval_id")
        decision = args.get("decision")
        correlation_id = args.get("correlation_id")
        session_id = args.get("session_id")
        agent_run_id = args.get("agent_run_id")
        if not decision:
            return {"status": "DENIED", "code": "DENIED_APPROVE_FIELDS_REQUIRED",
                    "required_action": word('runtime.orchestration.supervision.required_action.approve_needs_decision_deny')}
        broker_record: dict[str, Any] | None = None
        if not approval_id:
            if not (correlation_id and session_id):
                return {"status": "DENIED", "code": "DENIED_APPROVE_FIELDS_REQUIRED",
                        "required_action": word('runtime.orchestration.supervision.required_action.approve_needs_approval_id')}
            approval_id, broker_record, resolution_denial = self._resolve_approval_alt_key(
                str(session_id), str(correlation_id),
                str(agent_run_id) if agent_run_id is not None else None,
            )
            if resolution_denial is not None:
                return resolution_denial
            if approval_id is None:
                return {"status": "DENIED", "code": "DENIED_APPROVAL_NOT_FOUND",
                        "correlation_id": correlation_id, "session_id": session_id,
                        "required_action": word('runtime.orchestration.supervision.required_action.approval_session_correlation_id')}
        try:
            if broker_record is None:
                broker_record = self._approval_broker.get(str(approval_id))
            scope_denial = self._approval_scope_denial(
                broker_record, session_id=session_id, correlation_id=correlation_id,
                agent_run_id=agent_run_id,
            )
            if scope_denial is not None:
                return scope_denial
            if broker_record is not None and broker_record.get("broker_managed") is True:
                active = broker_record.get("active")
                if not isinstance(active, Mapping) or not isinstance(active.get("agent_run_id"), str):
                    return {"status": "DENIED", "code": "DENIED_APPROVAL_BODY_INVALID",
                            "required_action": word('runtime.orchestration.supervision.required_action.rerun_turn')}
                active_body = active.get("body")
                audit_approval = isinstance(active_body, Mapping) and active_body.get("audit_output") is True
                normalized_decision = str(decision).strip().lower()
                source_revision_id = args.get("source_revision_id")
                if source_revision_id is not None and (normalized_decision != "approve" or not audit_approval):
                    return {
                        "status": "DENIED",
                        "code": "DENIED_AUDIT_OUTPUT_REVISION",
                        "required_action": word('runtime.orchestration.supervision.required_action.select_revision_approving_pending'),
                    }
                if source_revision_id is not None and (not isinstance(source_revision_id, str) or not source_revision_id):
                    return {
                        "status": "DENIED",
                        "code": "DENIED_AUDIT_OUTPUT_REVISION",
                        "required_action": word('runtime.orchestration.supervision.required_action.provide_exact_nonempty_recorded'),
                    }
                if str(decision).strip().lower() == "approve" and active.get("negotiated") is True:
                    return self._resolve_diff_accept(
                        str(approval_id), str(active["agent_run_id"]), args,
                    )
                release_value = None
                if normalized_decision == "approve" and audit_approval:
                    from ..adapters import BrokerApprovalResult

                    live_session = self._get_driven(str(active["agent_run_id"]))
                    if live_session is None or live_session.session_id != broker_record.get("session_id"):
                        return {
                            "status": "DENIED",
                            "code": "DENIED_APPROVAL_STALE_RERUN_REQUIRED",
                            "required_action": word('runtime.orchestration.supervision.required_action.rerun_action_live_conversation'),
                        }
                    assert isinstance(active_body, Mapping)  # an audit approval reads its flag from a mapping body
                    try:
                        self._validated_audit_approval_body(live_session, active_body)
                        if source_revision_id is not None:
                            # The recorded-revision store retired with the
                            # model-I/O plane; only plain approval remains.
                            return {
                                "status": "DENIED",
                                "code": "DENIED_LEGACY_EXECUTION_STREAM_RETIRED",
                                "required_action": (
                                    word('runtime.orchestration.supervision.required_action.audit_output_revision_selection')
                                ),
                            }
                        release_value = BrokerApprovalResult("approved")
                    except KaizenDenied as denied:
                        return denial_payload(denied)
                if str(decision).strip().lower() == "approve" \
                        and broker_record.get("request_type") == "requestUserInput":
                    from ..adapters import BrokerApprovalResult

                    answers = _validated_user_input_answers(broker_record, args.get("answers"))
                    if answers is None:
                        return {
                            "status": "DENIED",
                            "code": "DENIED_USER_INPUT_ANSWER_REQUIRED",
                            "retryable": True,
                            "required_action": word('runtime.orchestration.supervision.required_action.submit_exact_non_empty'),
                        }
                    release_value = BrokerApprovalResult(
                        "approved",
                        updated_input={"answers": answers} if answers else None,
                    )
                return self._approval_broker.resolve(
                    str(approval_id),
                    str(active["agent_run_id"]),
                    str(decision),
                    expected_revision=args.get("expected_revision"),
                    snapshot_set_sha256=args.get("snapshot_set_sha256"),
                    metadata_confirmed=args.get("metadata_confirmed") is True,
                    decided_by="human",
                    release_value=release_value,
                    session_fence=self._approval_session_fence(str(approval_id)),
                )

            from ...session_record_store.records_and_timeline import decide_approval

            fence = self._approval_session_fence(approval_id)
            result = decide_approval(approval_id, decision, decided_by="human", session_fence=fence)
        except KaizenDenied as denied:
            return denial_payload(denied)
        except Exception as error:  # noqa: BLE001 (an approve error must not kill the accept loop)
            return {"status": "ERROR", "code": "ERROR_APPROVE", "message": shown_error(error)}
        # Release the LIVE driven waiter (if any) parked on this correlation so the turn thread unblocks.
        # Legacy rows have no broker run binding; keep their compatibility release session-scoped.
        record_session_id = broker_record.get("session_id") if broker_record is not None else session_id
        record_correlation = broker_record.get("correlation_id") if broker_record is not None else None
        released = self._release_driven_waiter(
            str(record_session_id) if record_session_id else None,
            str(record_correlation or correlation_id) if (record_correlation or correlation_id) else
            self._approval_correlation_id(str(approval_id)),
            decision,
        )
        return {**result, "waiter_released": released}

    def _resolve_approval_alt_key(
        self,
        session_id: str,
        correlation_id: str,
        agent_run_id: str | None,
    ) -> tuple[str | None, dict[str, Any] | None, dict[str, Any] | None]:
        """Resolve session+correlation broker-first; use a legacy approval only without a scoped live waiter."""

        with self._driven_lock:
            sessions = [session for session in self._driven.values() if session.session_id == session_id]
        live = [
            (session.agent_run_id, approval_id)
            for session in sessions
            if (approval_id := session.live_approval_id(correlation_id)) is not None
        ]
        scoped_live = [item for item in live if agent_run_id is None or item[0] == agent_run_id]
        if agent_run_id is None and len(scoped_live) > 1:
            return None, None, {
                "status": "DENIED", "code": "DENIED_APPROVAL_SCOPE_AMBIGUOUS", "retryable": False,
                "required_action": word('runtime.orchestration.supervision.required_action.retry_approval_id_agent'),
            }
        if len(scoped_live) == 1:
            live_run_id, live_id = scoped_live[0]
            record = self._approval_broker.get(live_id)
            active = record.get("active") if isinstance(record, Mapping) else None
            if not isinstance(record, Mapping) or record.get("broker_managed") is not True \
                    or not isinstance(active, Mapping) or active.get("agent_run_id") != live_run_id:
                self._writer_lease.require_recovery("live approval waiter lost its broker-managed run binding")
                return None, None, self._writer_lease.recovery_denial()
            return live_id, dict(record), None

        records = [
            record for approval_id in policy._approval_ids(session_id, correlation_id)
            if (record := self._approval_broker.get(approval_id)) is not None
        ]
        managed = [record for record in records if record.get("broker_managed") is True]
        if agent_run_id is not None:
            managed = [
                record for record in managed
                if isinstance(record.get("active"), Mapping)
                and record["active"].get("agent_run_id") == agent_run_id
            ]
        if len(managed) > 1:
            return None, None, {
                "status": "DENIED", "code": "DENIED_APPROVAL_SCOPE_AMBIGUOUS", "retryable": False,
                "required_action": word('runtime.orchestration.supervision.required_action.retry_approval_id'),
            }
        if managed:
            return str(managed[0]["id"]), managed[0], None
        if live or agent_run_id is not None:
            return None, None, {
                "status": "DENIED", "code": "DENIED_APPROVAL_SCOPE_MISMATCH", "retryable": False,
                "required_action": word('runtime.orchestration.supervision.required_action.refresh_approval_retry_exact'),
            }
        legacy = [record for record in records if record.get("broker_managed") is not True]
        if legacy:
            open_legacy = next((record for record in legacy if record.get("state") == "open"), None)
            selected = open_legacy or legacy[0]
            return str(selected["id"]), selected, None
        return None, None, None

    @staticmethod
    def _approval_scope_denial(
        record: Mapping[str, Any] | None,
        *,
        session_id: Any,
        correlation_id: Any,
        agent_run_id: Any,
    ) -> dict[str, Any] | None:
        """Returns a SCOPE_MISMATCH denial when record session/correlation/active-run disagrees with caller ids, else None."""
        if record is None:
            return None
        mismatch = (
            session_id is not None and record.get("session_id") != str(session_id)
        ) or (
            correlation_id is not None and record.get("correlation_id") != str(correlation_id)
        )
        active = record.get("active")
        if agent_run_id is not None:
            mismatch = mismatch or not isinstance(active, Mapping) \
                or active.get("agent_run_id") != str(agent_run_id)
        if not mismatch:
            return None
        return {
            "status": "DENIED", "code": "DENIED_APPROVAL_SCOPE_MISMATCH", "retryable": False,
            "required_action": word('runtime.orchestration.supervision.required_action.refresh_approval_retry_exact'),
        }

    def _approval_correlation_id(self, approval_id: str) -> str | None:
        """DB lookup of an approval row's correlation_id; None when absent/empty."""
        from ... import db

        row = db.fetch_one(
            "SELECT correlation_id FROM approval_requests WHERE id = ?",
            (approval_id,),
        )
        return row[0] if row and row[0] else None

    def _release_driven_waiter(self, session_id: str | None, correlation_hash: str | None,
                               decision: str) -> bool:
        """Release one legacy waiter by its complete public alternate key."""
        if not session_id or not correlation_hash:
            return False
        from ..adapters.local_llm import DECISION_APPROVED, DECISION_DENIED

        mapped = DECISION_APPROVED if str(decision).strip().lower() == "approve" else DECISION_DENIED
        with self._driven_lock:
            sessions = [session for session in self._driven.values() if session.session_id == session_id]
        for session in sessions:
            if session.resolve_waiter(correlation_hash, mapped):
                return True
        return False

    def _driven_approval_recheck(self, session_id: str, correlation_id: str) -> str | None:
        """On-park approval re-check (the race fix). Connect-per-call: is there an ALREADY-DECIDED approval row
        for (session_id, correlation_id)? Return the adapter decision string (approved/denied) so the
        parked waiter resolves instantly instead of stranding until approval_timeout when an approve
        landed between the adapter's approval decide and its park. Open/absent -> None (block normally). Any DB
        error -> None (fall through to normal parking; the fail-closed clock is unchanged)."""
        from ..adapters.local_llm import DECISION_APPROVED, DECISION_DENIED
        from ... import db

        try:
            row = db.fetch_one(
                "SELECT state FROM approval_requests WHERE session_id = ? AND correlation_id = ? "
                "ORDER BY created_at DESC LIMIT 1",
                (session_id, correlation_id),
            )
        except Exception:  # noqa: BLE001 (a recheck DB error must never crash the ask path)
            return None
        if row is None:
            return None
        state = row[0]
        if state == "approved":
            return DECISION_APPROVED
        if state == "denied":
            return DECISION_DENIED
        return None  # open (or another non-approve/deny terminal) -> block on the adapter clock

    def _approval_session_fence(self, approval_id: str) -> tuple[str, str | None, int | None] | None:
        """The CONCRETE-epoch session fence for deciding ``approval_id``. When the approval's
        session is FENCED (owning_node set), bind the decide to (session, this-node, the session's CURRENT
        epoch) so a stale-epoch daemon refuses. Off-mode / unfenced session ⇒ None (no fence)."""
        node_id = self._my_node_id()
        if node_id is None:
            return None
        from ... import db

        row = db.fetch_one(
            "SELECT s.owning_node, s.node_epoch FROM approval_requests a "
            "JOIN kaizen_agent_sessions s ON s.id = a.session_id "
            "WHERE a.id = ?",
            (approval_id,),
        )
        if row is None or row[0] is None:
            return None  # unknown approval (decide's own not-found handles it) or unfenced session
        # Bind to THIS node at the session's CURRENT epoch: a daemon whose node is not the owner, or whose
        # view of the epoch is stale, refuses DENIED_STALE_FENCE.
        return (self._approval_session_id(approval_id), node_id, int(row[1]) if row[1] is not None else None)

    def _approval_session_id(self, approval_id: str) -> str:
        """DB lookup of an approval's session_id; FALLS BACK to returning `approval_id` when the row is missing."""
        from ... import db

        row = db.fetch_one(
            "SELECT session_id FROM approval_requests WHERE id = ?",
            (approval_id,),
        )
        return row[0] if row else approval_id

