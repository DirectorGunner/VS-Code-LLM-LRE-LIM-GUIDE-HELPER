"""SupervisorSessionStartStepsPart: the steps of an admitted session start, on one shared start state.

SupervisorSessionStartPart validates the request and builds a SessionStart, then runs the vendor preflight, the
continuation closure, the record claim and the launch through the methods here. Every step either returns the
response that ends the start or None and leaves what it resolved on the state.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from kaizen_components.json_text import json_text
from ..control_presentation import denial_payload

from kaizen_components.language_text import word

from ..supervisor_core import (
    Any,
    DrivenSession,
    KaizenDenied,
    TURN_RUNNING,
    _ApprovalBrokerUnavailable,
    _MutationInterceptionUnavailable,
    _Namespace,
    pack_session_policy_snapshot,
    policy,
    session_receipts,
)
from ...db import new_id

if TYPE_CHECKING:
    from kaizen_components.orchestration.supervisor_shared import SupervisorShared
else:
    SupervisorShared = object


@dataclass
class SessionStart:
    """What an admitted start resolved before its vendor preflight, and what the later steps add to it."""

    args: dict[str, Any]
    engine: str
    prompt: str
    client_request_id: Any
    target: dict[str, Any] | None
    continuation_session_id: str | None
    continuation_run_id: str | None
    model: Any
    client_features: dict[str, Any]
    streaming_enabled: bool
    image_attachments_enabled: bool
    governed_context_enabled: bool
    diff_snapshots_enabled: bool
    session_title: Any
    eff_model: Any
    reasoning_effort: Any
    permission_mode: Any
    auth_mode: Any
    local_backend_flags: Any
    local_provider: Any
    max_turns: int | None
    approval_timeout: float
    snapshot: Any
    profile_hash: Any
    writer_claim: Any
    deferred_lineage_claim: Any
    writer_claim_binding: Any
    materialized: Any
    requested_model: Any
    requested_reasoning_effort: Any
    requested: Any
    effective: Any
    adapter_prompt: Any
    resume_metadata: Any
    request_sha256: str = ""
    adapter: Any = None
    buffered_recorder: Any = None
    vendor_preopened: bool = False
    attachments_prepared: bool = False
    intent_id: str | None = None
    agent_run_id: str | None = None
    session_id: str | None = None
    claimed: dict[str, Any] = field(default_factory=dict)


class SupervisorSessionStartStepsPart(SupervisorShared):
    def _close_start_intent(self, start: SessionStart, termination_proven: bool) -> None:
        """Drop this request's intent once its preflight child is PROVEN reaped.

        An unproven teardown deliberately leaves the row standing: it is then the only durable
        evidence that a Codex child may still be running for a request that produced no record,
        and boot reconciliation is what answers for it.
        """

        if start.intent_id is not None and termination_proven:
            try:
                session_receipts.discard_intent(start.intent_id)
            except Exception as error:  # noqa: BLE001 (a retained intent reconciles at boot)
                self.log(f"start intent discard failed: {type(error).__name__}")

    def _reap_start_adapter(self, start: SessionStart) -> bool:
        """Reap the preflight child, when one exists, and answer whether its termination is proven."""

        if start.adapter is None:
            return True
        self._clear_adapter_attachments(start.adapter)
        termination_proven = self._kill_adapter_proven(start.adapter)
        self._cleanup_vendor_runtime(start.adapter)
        return termination_proven

    def _abandon_session_start(self, start: SessionStart, response: dict[str, Any]) -> dict[str, Any]:
        """Reap the preflight state, close the intent and release the claim, then answer the response."""

        termination_proven = self._reap_start_adapter(start)
        self._close_start_intent(start, termination_proven)
        released = start.writer_claim is None or self._release_claim(
            start.writer_claim.claim_id, termination_proven=termination_proven,
        )
        if not termination_proven or not released:
            return self._writer_lease.recovery_denial()
        return response

    def _prepare_session_start_vendor(self, start: SessionStart) -> dict[str, Any] | None:
        """Preflight and stage Codex only while its source-mode writer claim is durably bound."""

        if not start.vendor_preopened:
            return None
        # Phase one. The receipt CANNOT move above the preflight, it commits with the session and
        # the run in one transaction, and those records freeze the EFFECTIVE profile this preflight
        # resolves. So the FACT of the request moves instead: a daemon that dies between the spawn
        # and the claim leaves an intent with no receipt, which a retry is refused against rather
        # than opening a second Codex child. A preflight that refuses in an orderly way and PROVES
        # its child reaped discards the intent again, so a clean denial still leaves zero rows.
        try:
            start.intent_id = session_receipts.open_intent(
                operation="session/start",
                client_request_id=start.client_request_id,
                request_sha256=start.request_sha256,
                daemon_nonce=self.nonce,
            )
        except Exception as error:  # noqa: BLE001 (nothing external has started yet)
            released = start.writer_claim is None or self._release_claim(
                start.writer_claim.claim_id, termination_proven=True,
            )
            if not released:
                return self._writer_lease.recovery_denial()
            if isinstance(error, KaizenDenied):
                return denial_payload(error)
            self.log(f"driven start intent record failed: {type(error).__name__}")
            return {"status": "ERROR", "code": "ERROR_SESSION_RECORD", "engine": start.engine,
                    "required_action": word('daemon.session_remedy.record_repair')}
        preflight = self._vendor_preflight(
            start.engine,
            start.effective,
            start.snapshot,
            start.approval_timeout,
            start.requested_model,
            start.requested_reasoning_effort,
            start.writer_claim_binding,
            expected_command_sha256=(
                start.target.get("_command_sha256") if start.target is not None else None
            ),
            streaming=start.streaming_enabled,
        )
        if preflight.get("status") != "OK":
            termination_proven = bool(preflight.pop("_termination_proven", False))
            self._close_start_intent(start, termination_proven)
            released = start.writer_claim is None or self._release_claim(
                start.writer_claim.claim_id, termination_proven=termination_proven,
            )
            if not termination_proven or not released:
                return self._writer_lease.recovery_denial()
            return preflight
        start.adapter = preflight["adapter"]
        start.buffered_recorder = preflight["recorder"]
        start.effective = dict(preflight["effective"])
        start.eff_model = start.effective.get("model")
        start.reasoning_effort = start.effective.get("reasoning_effort")
        # The child now exists, so the intent gains what recovery needs to reach it. Best-effort:
        # the intent itself is already durable, and losing the identity costs the sweep its
        # cleanup, never its refusal.
        try:
            session_receipts.bind_intent_child(
                start.intent_id,
                vendor_runtime_key=self._vendor_runtime_key(start.adapter),
                child_pid=getattr(getattr(start.adapter, "_child", None), "pid", None),
            )
        except Exception as error:  # noqa: BLE001 (the refusal does not depend on this)
            self.log(f"driven start intent child binding failed: {type(error).__name__}")
        attachment_denial = self._stage_adapter_attachments(start.adapter, start.materialized.attachments)
        if attachment_denial is not None:
            termination_proven = self._kill_adapter_proven(start.adapter)
            self._cleanup_vendor_runtime(start.adapter)
            self._close_start_intent(start, termination_proven)
            released = start.writer_claim is None or self._release_claim(
                start.writer_claim.claim_id, termination_proven=termination_proven,
            )
            if not termination_proven or not released:
                return self._writer_lease.recovery_denial()
            return attachment_denial
        start.attachments_prepared = True
        return None

    def _close_session_start_predecessor(self, start: SessionStart) -> dict[str, Any] | None:
        """Close the continued run and take over its lineage claim before the vendor opens."""

        if start.continuation_run_id is None:
            return None
        # A run lives only in the driven registry: one still there is closed first, one gone has ended.
        predecessor = self._get_driven(start.continuation_run_id)
        if predecessor is not None and predecessor.session_id != start.continuation_session_id:
            return self._abandon_session_start(start, {
                "status": "DENIED", "code": "DENIED_SESSION_IDENTITY_MISMATCH",
                "required_action": word('daemon.session_remedy.latest_run'),
            })
        if predecessor is not None:
            closed = self._handle_session_close({"agent_run_id": start.continuation_run_id})
            if closed.get("status") != "OK":
                return self._abandon_session_start(start, closed)
        predecessor_denial = self._validate_continuation_predecessor(
            start.continuation_session_id or "", start.continuation_run_id,
        )
        if predecessor_denial is not None:
            return self._abandon_session_start(start, predecessor_denial)
        if start.deferred_lineage_claim:
            writer_claim, writer_denial = self._acquire_writer_claim(
                start.permission_mode, session_id=start.continuation_session_id,
            )
            if writer_denial is not None or writer_claim is None:
                return self._abandon_session_start(start, writer_denial or self._writer_lease.recovery_denial())
            start.writer_claim = writer_claim
            start.writer_claim_binding.set(writer_claim.claim_id)
        return None

    def _open_session_start_records(self, start: SessionStart, conn: Any) -> tuple[str, str | None, str | None]:
        """The initial authoritative record effects, on the claim's own write connection."""

        from ...session_record_store.session_lifecycle import session_start_conn

        if start.continuation_session_id is not None:
            opened_session_id = start.continuation_session_id
        else:
            session_payload: dict[str, Any] = {"engine": start.engine}
            if start.eff_model:
                session_payload["model"] = start.eff_model
            # The original session snapshot remains immutable; every run also freezes its own copy.
            session_payload["policy_snapshot"] = pack_session_policy_snapshot(
                policy.snapshot_to_json(start.snapshot), start.client_features,
            )
            session_ns = _Namespace(
                payload_json=json_text(session_payload),
                controller="kaizen_controlled", mode="orchestrate", auth_mode=start.auth_mode, engine=start.engine,
                permission_mode=start.permission_mode, requested_model=start.requested_model,
                requested_reasoning_effort=start.requested_reasoning_effort, profile_hash=start.profile_hash,
                title=start.session_title, summary=f"driven {start.engine} session", id=None, task_id=None,
            )
            opened_session_id = session_start_conn(
                conn, session_ns, _trusted_internal=True,
            )["id"]
        # The durable envelope IS the kaizen_agent_sessions row written above
        # (engine, auth_mode, permission_mode, requested_*, profile_hash,
        # policy_snapshot). The run identity survives only as an in-process key
        # for the driven registry, ownership, and writer claims.
        start.agent_run_id = new_id("run")
        receipt_turn_id: str | None = None
        if start.client_request_id:
            from ... import session_message_records, session_turn_records

            receipt_turn = session_turn_records.create_session_turn_conn(
                conn,
                session_id=opened_session_id,
                client_request_id=str(start.client_request_id),
                request_sha256=start.request_sha256,
            )
            receipt_message = session_message_records.create_session_message_conn(
                conn,
                session_id=opened_session_id,
                turn_id=receipt_turn["id"],
                role="user",
            )
            for offset in range(0, len(start.prompt), 16_384):
                session_message_records.append_session_message_text_conn(
                    conn, receipt_message["id"], start.prompt[offset:offset + 16_384],
                )
            session_message_records.finalize_session_message_conn(
                conn, receipt_message["id"], terminal_state="complete",
            )
            receipt_turn_id = str(receipt_turn["id"])
        return opened_session_id, receipt_turn_id, None

    def _claim_session_start_records(self, start: SessionStart) -> dict[str, Any] | None:
        """Commit the receipt claim with the session and the run in ONE control transaction.

        A request can then never leave a session without its run, a run without its claim, or a claim
        without its records. An exact replay of a settled request answers its stored identifiers.
        """

        try:
            claimed = session_receipts.claim(
                operation="session/start",
                client_request_id=start.client_request_id,
                request_sha256=start.request_sha256,
                effect=lambda conn: self._open_session_start_records(start, conn),
                intent_id=start.intent_id,
            )
        except KaizenDenied as denied:
            # Nothing durable exists: the claim and both inserts share one transaction, so a denial (a replay refusal or a record-plane refusal alike)
            # rolled every row back together. The
            # preflight child does exist by now, so it is reaped before the refusal is returned.
            return self._abandon_session_start(start, denial_payload(denied))
        except Exception as error:  # noqa: BLE001 (a record-plane error leaves no half-open session)
            termination_proven = self._reap_start_adapter(start)
            self._close_start_intent(start, termination_proven)
            released = start.writer_claim is None or self._release_claim(
                start.writer_claim.claim_id, termination_proven=termination_proven,
            )
            self.log(f"driven session record start failed: {type(error).__name__}")
            if not termination_proven or not released:
                return self._writer_lease.recovery_denial()
            return {"status": "ERROR", "code": "ERROR_SESSION_RECORD", "engine": start.engine,
                    "required_action": word('daemon.session_remedy.record_repair')}
        if claimed["disposition"] == "replay":
            # An exact replay of a settled request returns its stored identifiers and starts nothing,
            # including the child this request's own preflight opened, which is reaped here.
            return self._abandon_session_start(start, {
                "status": "OK", "replayed": True, "engine": start.engine,
                "session_id": claimed["session_id"], "turn_id": claimed["turn_id"],
                "model_execution_id": claimed["model_execution_id"],
                "client_request_id": start.client_request_id,
                "receipt_state": claimed["state"],
                # The continuation identity assertion the extension makes on every start
                # acknowledgement must hold for a replayed one too.
                **({"resumed_from": start.continuation_run_id} if start.continuation_run_id else {}),
                **({"code": claimed["response_code"]} if claimed.get("response_code") else {}),
            })
        start.claimed = claimed
        start.session_id = str(claimed["session_id"])
        if start.agent_run_id is None:
            raise RuntimeError("initial session claim did not create its runtime process")
        return None

    def _build_session_start_adapter(self, start: SessionStart) -> Any:
        """Build the driven adapter when the vendor preflight did not open one, and return it."""

        agent_run_id = start.agent_run_id
        assert agent_run_id is not None  # the claim step creates the run or the start stops there
        adapter_kwargs: dict[str, Any] = {"engine_name": start.engine, "model": start.eff_model,
                                          "approval_timeout": start.approval_timeout}
        if start.target is not None:
            adapter_kwargs["provider_target_id"] = start.target["id"]
            adapter_kwargs["transport_id"] = start.target["transport_id"]
            adapter_kwargs["_command_sha256"] = start.target.get("_command_sha256")
        if start.local_provider is not None:
            adapter_kwargs["chat_provider"] = start.local_provider
        if start.engine == "local_llm":
            adapter_kwargs["backend_flags"] = dict(start.local_backend_flags or {})
            adapter_kwargs["reasoning_effort"] = start.reasoning_effort
        if start.max_turns is not None:
            adapter_kwargs["max_turns"] = start.max_turns
        start.adapter = self._build_driven_adapter(
            agent_run_id, adapter_kwargs, snapshot=start.snapshot,
            writer_claim_binding=start.writer_claim_binding,
        )
        return start.adapter

    def _launch_session_start(self, start: SessionStart) -> dict[str, Any]:
        """Promote the claim, build and bind the adapter, register the conversation and launch its first turn.

        COMPENSATING FINALIZATION: after the session/run inserts, the remaining startup steps (adapter build,
        bind, waiter wiring, start_session, registry insert, thread start) can fail. Any failure here
        would otherwise leave a dangling non-terminal run until the boot orphan sweep. Instead: finalize
        the run 'failed' (run-atomic, idempotent-tolerant, also denies any parked waiter, clears
        ownership, and deregisters via _finalize_driven), then return a structured ERROR rather than
        raising into the accept loop. A partially-registered session is torn down cleanly.
        """

        session_id, agent_run_id, engine = start.session_id, start.agent_run_id, start.engine
        # the claim step names the session and creates the run or the start stops there
        assert session_id is not None and agent_run_id is not None
        launched: dict[str, Any] | None = None
        try:
            if start.writer_claim is not None:
                start.writer_claim = self._writer_lease.promote(
                    start.writer_claim.claim_id, session_id=session_id, agent_run_id=agent_run_id,
                )
            # Ownership first makes every later post-insert failure sweepable. profile/point remains the
            # first durable event; vendor preflight diagnostics flush only after it.
            self._record_ownership(agent_run_id)
            if not self._emit_profile_event(
                agent_run_id, start.requested, start.effective, start.profile_hash,
                resume_metadata=start.resume_metadata,
            ) \
                    and engine == "local_llm":
                raise RuntimeError("local endpoint binding profile unavailable")

            adapter = start.adapter
            if adapter is None:
                adapter = self._build_session_start_adapter(start)
            adapter.bind_session(session_id)
            # Identity-only binding: the adapter journal needs its run identity.
            binder = getattr(adapter, "bind_model_io", None)
            if callable(binder):
                binder(None, agent_run_id)
            session = DrivenSession(
                session_id=session_id, agent_run_id=agent_run_id, adapter=adapter,
                engine=engine, approval_timeout=start.approval_timeout,
                permission_mode=start.permission_mode, diff_snapshots=start.diff_snapshots_enabled,
                image_attachments=start.image_attachments_enabled, governed_context=start.governed_context_enabled,
                streaming=start.streaming_enabled, policy_snapshot=start.snapshot,
                approval_recheck=self._driven_approval_recheck,
                writer_claim_binding=start.writer_claim_binding,
            )
            if start.writer_claim is not None:
                session.set_writer_claim(start.writer_claim.claim_id)
                child_denial = self._track_current_adapter_child(session)
                if child_denial is not None:
                    raise RuntimeError("persistent vendor child tracking failed")
            if engine != "claude":
                adapter.on_approval(session.on_approval)
            if not self._bind_delta_stream(session):
                raise RuntimeError("streaming adapter callback unavailable")
            if engine != "claude":
                if not self._bind_approval_broker(session) and self._adapter_factory is None:
                    raise _ApprovalBrokerUnavailable("production adapter approval broker unavailable")
                if not self._bind_audit_gate(session) and self._adapter_factory is None:
                    raise _ApprovalBrokerUnavailable("production adapter audit gate unavailable")
                if not self._bind_workflow_services(session) and self._adapter_factory is None:
                    raise _ApprovalBrokerUnavailable("production adapter workflow services unavailable")
                if not self._bind_mutation_guard(session, start.snapshot) and self._adapter_factory is None:
                    raise _MutationInterceptionUnavailable("production adapter mutation guard unavailable")
            # Register the live conversation before any post-record action so compensating finalization
            # can close both the session and the run. Vendor open already succeeded pre-record; local opens below.
            with self._driven_lock:
                self._driven[agent_run_id] = session
            if start.vendor_preopened:
                if start.buffered_recorder is None:
                    raise RuntimeError("vendor preflight recorder missing")
                start.buffered_recorder.flush_to(self._make_recorder(agent_run_id))
            elif self._adapter_factory is not None:
                # Injected adapters may expose either the legacy local seam or the production open contract.
                starter = getattr(adapter, "start_session", None)
                if callable(starter):
                    starter(cwd=str(self.workspace_root), profile=start.effective)
                else:
                    adapter.open(start.effective, start.snapshot)
            else:
                adapter.open(start.effective, start.snapshot)
            if start.continuation_session_id is not None:
                from ...session_record_store.session_lifecycle import session_reopen

                if not session_reopen(session_id):
                    raise RuntimeError("continuation reopen bookkeeping failed")
            launched = self._launch_driven_turn(
                session, start.prompt, adapter_prompt=start.adapter_prompt, materialized=start.materialized,
                adapter_prompt_is_final=start.adapter_prompt is not None, owned_claim=start.writer_claim,
                attachments_prepared=start.attachments_prepared,
                client_request_id=start.client_request_id,
                # The receipt was already claimed above, with the session and the run. Claiming again here would
                # make this request refuse its own first turn as an in-progress duplicate.
                receipt_claimed=True,
            )
            if launched.get("status") != "OK":
                raise RuntimeError(str(launched.get("code") or "turn launch refused"))
        except Exception as error:  # noqa: BLE001 (a post-insert startup failure must not dangle the run)
            return self._fail_session_start(start, error, launched)
        # The request reached its accepted outcome: settle the claim so a later retry replays this
        # state instead of blocking on an in-progress claim forever.
        session_receipts.settle(
            start.client_request_id, state="accepted", session_id=session_id,
            turn_id=launched.get("turn_id"),
            model_execution_id=launched.get("model_execution_id"),
            response_code="OK",
        )
        return {
            "status": "OK", "session_id": session_id, "agent_run_id": agent_run_id, "engine": engine,
            "workspace_root": str(self.workspace_root), "profile": self._public_effective_profile(start.effective),
            "profile_hash": start.profile_hash, "turn_state": TURN_RUNNING,
            **({"client_request_id": start.client_request_id} if start.client_request_id else {}),
            **({"provider_target_id": start.target["id"]} if start.target is not None else {}),
            **({
                "resumed_from": start.continuation_run_id,
                "transcript_seeded": True,
                "resume_fidelity": "reduced",
                "omitted_message_count": (
                    start.resume_metadata.get("omitted_message_count", 0) if start.resume_metadata else 0
                ),
            } if start.continuation_run_id else {}),
        }

    def _fail_session_start(
        self, start: SessionStart, error: Exception, launched: dict[str, Any] | None,
    ) -> dict[str, Any]:
        """Finalize the run failed after a post-insert startup failure and answer the structured error."""

        session_id, agent_run_id, engine = start.session_id, start.agent_run_id, start.engine
        assert agent_run_id is not None  # only a launch of a claimed run fails here
        error_type = type(error).__name__
        self.log(f"driven session start failed ({agent_run_id}): {error_type}")
        termination_proven = start.adapter is None
        if start.adapter is not None:
            self._clear_adapter_attachments(start.adapter)
            termination_proven = self._kill_adapter_proven(start.adapter)
            if not termination_proven:
                self.log(f"driven startup cleanup unproven ({agent_run_id})")
            self._cleanup_vendor_runtime(start.adapter)
        registered = self._get_driven(agent_run_id) is not None
        self._finalize_driven(agent_run_id, "failed", {
            "status": "FAILED", "error_code": "ERROR_SESSION_START", "fatal": True,
        }, termination_proven=termination_proven)
        session_receipts.settle(
            start.client_request_id, state="terminal", session_id=session_id,
            turn_id=launched.get("turn_id") if launched is not None else None,
            model_execution_id=launched.get("model_execution_id") if launched is not None else None,
            response_code="ERROR_SESSION_START",
        )
        released = registered or start.writer_claim is None or self._release_claim(
            start.writer_claim.claim_id, termination_proven=termination_proven,
        )
        interception_failed = isinstance(error, (_MutationInterceptionUnavailable, _ApprovalBrokerUnavailable))
        broker_failed = isinstance(error, _ApprovalBrokerUnavailable)
        continued = (
            {"resumed_from": start.continuation_run_id, "profile_hash": start.profile_hash}
            if start.continuation_run_id else {}
        )
        if not termination_proven or not released or self._writer_lease.recovery_required:
            return {
                **self._writer_lease.recovery_denial(), "agent_run_id": agent_run_id,
                "session_id": session_id, "engine": engine, **continued,
            }
        return {"status": "DENIED" if interception_failed else "ERROR",
                "code": "DENIED_WORKSPACE_RECOVERY_REQUIRED" if interception_failed else "ERROR_SESSION_START",
                "agent_run_id": agent_run_id,
                "session_id": session_id, "engine": engine, "message": word('daemon.session_remedy.adapter_start'),
                **continued,
                "required_action": (
                    word('daemon.session_remedy.broker_repair')
                    if broker_failed else
                    word('daemon.session_remedy.interception_repair')
                    if interception_failed else
                    word('daemon.session_remedy.start_failed')
                )}
