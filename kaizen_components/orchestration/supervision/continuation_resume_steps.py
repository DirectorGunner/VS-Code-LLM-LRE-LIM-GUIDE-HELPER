"""SupervisorContinuationResumeStepsPart: the steps of a driven conversation resume, on one shared resume state.

SupervisorContinuationResumePart checks eligibility, rebuilds the profile and the continuation prompt and builds a
ContinuationResume, then runs the vendor preflight, the attachment staging, the linked run claim and the launch
through the methods here. Every step either returns the response that ends the resume or None and leaves what it
resolved on the state.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from kaizen_components.language_text import word

from ..supervisor_core import (
    Any,
    DrivenSession,
    KaizenDenied,
    _ApprovalBrokerUnavailable,
    _MutationInterceptionUnavailable,
    session_receipts,
)
from ...db import new_id

if TYPE_CHECKING:
    from kaizen_components.orchestration.supervisor_shared import SupervisorShared
else:
    SupervisorShared = object


@dataclass
class ContinuationResume:
    """What a resume resolved before its vendor preflight, and what the later steps add to it."""

    agent_run_id: str
    prompt: str
    session_id: str
    engine: str
    permission_mode: str
    snapshot: Any
    snapshot_rebuilt: bool
    provider_target: dict[str, Any] | None
    streaming_enabled: bool
    image_attachments_enabled: bool
    governed_context_enabled: bool
    diff_snapshots_enabled: bool
    local_backend_flags: Any
    local_provider: Any
    vendor_root: str
    writer_claim: Any
    writer_claim_binding: Any
    materialized: Any
    adapter_prompt: str
    resume_fidelity: str
    omitted_message_count: int
    resume_metadata: Any
    transcript_seeded: bool
    eff_model: Any
    reasoning_effort: Any
    max_turns: int | None
    requested_model: Any
    requested_reasoning_effort: Any
    profile_hash: Any
    effective: Any
    requested: Any
    approval_timeout: float
    client_request_id: Any
    vendor_preopened: bool
    adapter: Any = None
    buffered_recorder: Any = None
    intent_id: str | None = None
    attachments_prepared: bool = False
    new_run_id: str | None = None
    claimed: dict[str, Any] = field(default_factory=dict)


class SupervisorContinuationResumeStepsPart(SupervisorShared):
    def _close_resume_intent(self, resume: ContinuationResume, termination_proven: bool) -> None:
        """Drop this request's intent once its preflight child is PROVEN reaped.

        An unproven teardown deliberately leaves the row standing: it is then the only durable
        evidence that a Codex child may still be running for a request that produced no record,
        and boot reconciliation is what answers for it.
        """

        if resume.intent_id is not None and termination_proven:
            try:
                session_receipts.discard_intent(resume.intent_id)
            except Exception as error:  # noqa: BLE001 (a retained intent reconciles at boot)
                self.log(f"resume intent discard failed ({resume.session_id}): {type(error).__name__}")

    def _reap_resume_adapter(self, resume: ContinuationResume) -> bool:
        """Reap the preflight child, when one exists, and answer whether its termination is proven."""

        if resume.adapter is None:
            return True
        self._clear_adapter_attachments(resume.adapter)
        termination_proven = self._kill_adapter_proven(resume.adapter)
        self._cleanup_vendor_runtime(resume.adapter)
        return termination_proven

    def _abandon_resume(self, resume: ContinuationResume, termination_proven: bool,
                        response: dict[str, Any]) -> dict[str, Any]:
        """Close the intent and release the claim after a reap, then answer the response."""

        self._close_resume_intent(resume, termination_proven)
        released = resume.writer_claim is None or self._release_claim(
            resume.writer_claim.claim_id, termination_proven=termination_proven,
        )
        if not termination_proven or not released:
            return self._writer_lease.recovery_denial()
        return response

    def _prepare_resume_vendor(self, resume: ContinuationResume) -> dict[str, Any] | None:
        """Open the Codex child before the linked run exists, and re-attach its vendor context when persisted."""

        if not resume.vendor_preopened:
            return None
        # Phase one. The receipt CANNOT move above the preflight, it commits with the
        # new linked run below, and that record does not exist until the conversation has been
        # rebuilt around the child this preflight opens. So the FACT of the request moves instead:
        # a daemon that dies between the spawn and the claim leaves an intent with no receipt,
        # which a retry is refused against rather than opening a second Codex child.
        try:
            resume.intent_id = session_receipts.open_intent(
                operation="session/turn",
                client_request_id=resume.client_request_id,
                request_sha256=session_receipts.turn_request_sha256(resume.session_id, resume.prompt),
                daemon_nonce=self.nonce,
            )
        except Exception as error:  # noqa: BLE001 (nothing external has started yet)
            released = resume.writer_claim is None or self._release_claim(
                resume.writer_claim.claim_id, termination_proven=True,
            )
            if not released:
                return self._writer_lease.recovery_denial()
            if isinstance(error, KaizenDenied):
                return error.payload()
            self.log(f"resume intent record failed ({resume.session_id}): {type(error).__name__}")
            return {"status": "ERROR", "code": "ERROR_SESSION_RECORD", "session_id": resume.session_id,
                    "required_action": word('daemon.session_remedy.run_record_repair')}
        preflight = self._vendor_preflight(
            resume.engine, resume.effective, resume.snapshot, resume.approval_timeout, resume.requested_model,
            resume.requested_reasoning_effort, resume.writer_claim_binding,
            expected_command_sha256=(
                resume.provider_target.get("_command_sha256") if resume.provider_target is not None else None
            ),
            streaming=resume.streaming_enabled,
        )
        if preflight.get("status") != "OK":
            termination_proven = bool(preflight.pop("_termination_proven", False))
            return self._abandon_resume(resume, termination_proven, preflight)
        resume.adapter = preflight["adapter"]
        resume.buffered_recorder = preflight["recorder"]
        resume.effective = dict(preflight["effective"])
        # The child now exists, so the intent gains what recovery needs to reach it. Best-effort:
        # the intent itself is already durable, and losing the identity costs the sweep its
        # cleanup, never its refusal.
        try:
            session_receipts.bind_intent_child(
                resume.intent_id,
                vendor_runtime_key=self._vendor_runtime_key(resume.adapter),
                child_pid=getattr(getattr(resume.adapter, "_child", None), "pid", None),
            )
        except Exception as error:  # noqa: BLE001 (the refusal does not depend on this)
            self.log(f"resume intent child binding failed ({resume.session_id}): {type(error).__name__}")
        if not resume.transcript_seeded:
            try:
                resume.adapter.adopt_vendor_session(resume.vendor_root)
            except Exception as error:  # noqa: BLE001 (refuse cleanly, reap the preflight child)
                self.log(f"resume adopt failed ({resume.session_id}): {type(error).__name__}")
                termination_proven = self._reap_resume_adapter(resume)
                return self._abandon_resume(resume, termination_proven, {
                    "status": "ERROR", "code": "ERROR_SESSION_RESUME", "agent_run_id": resume.agent_run_id,
                    "required_action": word('daemon.session_remedy.vendor_resume_failed'),
                })
        return None

    def _stage_resume_attachments(self, resume: ContinuationResume) -> dict[str, Any] | None:
        """Stage the request's attachments on the preflight child, reaping it when staging is refused."""

        if resume.adapter is None:
            return None
        attachment_denial = self._stage_adapter_attachments(resume.adapter, resume.materialized.attachments)
        if attachment_denial is not None:
            termination_proven = self._kill_adapter_proven(resume.adapter)
            self._cleanup_vendor_runtime(resume.adapter)
            return self._abandon_resume(resume, termination_proven, attachment_denial)
        resume.attachments_prepared = True
        return None

    def _open_linked_run(self, resume: ContinuationResume, conn: Any) -> tuple[str, str | None, str | None]:
        """The receipt-claimed turn and message of the new linked leg, on the claim's own write connection."""

        resume.new_run_id = new_id("run")
        receipt_turn_id: str | None = None
        if resume.client_request_id:
            from ... import session_message_records, session_turn_records

            receipt_turn = session_turn_records.create_session_turn_conn(
                conn,
                session_id=resume.session_id,
                client_request_id=str(resume.client_request_id),
                request_sha256=session_receipts.turn_request_sha256(resume.session_id, resume.prompt),
            )
            receipt_message = session_message_records.create_session_message_conn(
                conn,
                session_id=resume.session_id,
                turn_id=receipt_turn["id"],
                role="user",
            )
            for offset in range(0, len(resume.prompt), 16_384):
                session_message_records.append_session_message_text_conn(
                    conn, receipt_message["id"], resume.prompt[offset:offset + 16_384],
                )
            session_message_records.finalize_session_message_conn(
                conn, receipt_message["id"], terminal_state="complete",
            )
            receipt_turn_id = str(receipt_turn["id"])
        return resume.session_id, receipt_turn_id, None

    def _claim_resume_run(self, resume: ContinuationResume) -> dict[str, Any] | None:
        """Claim the receipt with the new linked leg in ONE transaction; a settled replay answers its identifiers.

        New linked leg under the SAME durable session (the leg identity is in-process only; the durable
        effect is the receipt-claimed turn and message). Rehydrating a restart-orphaned conversation is
        still one client session/turn, so its receipt claim commits in the SAME transaction as the new
        turn, the initial authoritative record effect of this request. The digest is keyed on the stable
        session identity, never on a replaceable runtime process or one invocation.
        """

        try:
            claimed = session_receipts.claim(
                operation="session/turn",
                client_request_id=resume.client_request_id,
                request_sha256=session_receipts.turn_request_sha256(resume.session_id, resume.prompt),
                effect=lambda conn: self._open_linked_run(resume, conn),
                intent_id=resume.intent_id,
            )
            if claimed["disposition"] == "replay":
                termination_proven = self._reap_resume_adapter(resume)
                return self._abandon_resume(resume, termination_proven, {
                    "status": "OK", "replayed": True, "session_id": claimed["session_id"],
                    "turn_id": claimed["turn_id"],
                    "model_execution_id": claimed["model_execution_id"],
                    "resumed_from": resume.agent_run_id,
                    "client_request_id": claimed["client_request_id"],
                    "receipt_state": claimed["state"],
                })
            if resume.new_run_id is None:
                raise RuntimeError("continuation claim did not create its runtime process")
        except Exception as error:  # noqa: BLE001 (no preflight child may survive a record failure)
            termination_proven = self._reap_resume_adapter(resume)
            self._close_resume_intent(resume, termination_proven)
            released = resume.writer_claim is None or self._release_claim(
                resume.writer_claim.claim_id, termination_proven=termination_proven,
            )
            self.log(f"resume run record failed ({resume.session_id}): {type(error).__name__}")
            if not termination_proven or not released:
                return self._writer_lease.recovery_denial()
            # The catch stays broad so the reaping above is unconditional, but a structured denial keeps
            # its OWN code: session_receipts.claim refuses a duplicate still in flight and a changed
            # request under a reused id, and a client told ERROR_SESSION_RECORD cannot tell either from
            # a real record fault. Cleanup first, then the denial.
            if isinstance(error, KaizenDenied):
                return error.payload()
            return {"status": "ERROR", "code": "ERROR_SESSION_RECORD", "session_id": resume.session_id,
                    "required_action": word('daemon.session_remedy.run_record_repair')}
        resume.claimed = claimed
        return None

    def _build_resume_adapter(self, resume: ContinuationResume) -> Any:
        """Build the driven adapter when the vendor preflight did not open one, and return it."""

        new_run_id = resume.new_run_id
        assert new_run_id is not None  # the claim step creates the run or the resume stops there
        adapter_kwargs: dict[str, Any] = {"engine_name": resume.engine, "model": resume.eff_model,
                                          "approval_timeout": resume.approval_timeout}
        if resume.provider_target is not None:
            adapter_kwargs["provider_target_id"] = resume.provider_target["id"]
            adapter_kwargs["transport_id"] = resume.provider_target["transport_id"]
            adapter_kwargs["_command_sha256"] = resume.provider_target.get("_command_sha256")
        if resume.local_provider is not None:
            adapter_kwargs["chat_provider"] = resume.local_provider
        if resume.engine == "local_llm":
            adapter_kwargs["backend_flags"] = dict(resume.local_backend_flags or {})
            adapter_kwargs["reasoning_effort"] = resume.reasoning_effort
        if resume.max_turns is not None:
            adapter_kwargs["max_turns"] = resume.max_turns
        resume.adapter = self._build_driven_adapter(
            new_run_id, adapter_kwargs, snapshot=resume.snapshot,
            writer_claim_binding=resume.writer_claim_binding,
        )
        return resume.adapter

    def _launch_resume(self, resume: ContinuationResume) -> dict[str, Any]:
        """Promote the claim, build and bind the adapter, register the leg, reopen the session and launch the turn."""

        session_id, new_run_id, engine = resume.session_id, resume.new_run_id, resume.engine
        assert new_run_id is not None  # the claim step creates the run or the resume stops there
        session: Any = None
        launched: dict[str, Any] | None = None
        try:
            if resume.writer_claim is not None:
                resume.writer_claim = self._writer_lease.promote(
                    resume.writer_claim.claim_id, session_id=session_id, agent_run_id=new_run_id,
                )
            self._record_ownership(new_run_id)
            if not self._emit_profile_event(
                new_run_id, resume.requested, resume.effective, resume.profile_hash,
                resume_metadata=resume.resume_metadata,
            ) and engine in ("claude", "local_llm"):
                raise RuntimeError("mandatory resume profile unavailable")
            adapter = resume.adapter
            if adapter is None:
                adapter = self._build_resume_adapter(resume)
            adapter.bind_session(session_id)
            # Identity-only binding: the adapter journal needs its run identity.
            binder = getattr(adapter, "bind_model_io", None)
            if callable(binder):
                binder(None, new_run_id)
            session = DrivenSession(
                session_id=session_id, agent_run_id=new_run_id, adapter=adapter,
                engine=engine, approval_timeout=resume.approval_timeout,
                permission_mode=resume.permission_mode, diff_snapshots=resume.diff_snapshots_enabled,
                image_attachments=resume.image_attachments_enabled,
                governed_context=resume.governed_context_enabled,
                streaming=resume.streaming_enabled, policy_snapshot=resume.snapshot,
                approval_recheck=self._driven_approval_recheck,
                writer_claim_binding=resume.writer_claim_binding,
            )
            if resume.writer_claim is not None:
                session.set_writer_claim(resume.writer_claim.claim_id)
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
                if not self._bind_mutation_guard(session, resume.snapshot) and self._adapter_factory is None:
                    raise _MutationInterceptionUnavailable("production adapter mutation guard unavailable")
            with self._driven_lock:
                self._driven[new_run_id] = session
            if resume.vendor_preopened:
                if resume.buffered_recorder is None:
                    raise RuntimeError("vendor preflight recorder missing")
                resume.buffered_recorder.flush_to(self._make_recorder(new_run_id))
            elif self._adapter_factory is not None:
                starter = getattr(adapter, "start_session", None)
                if callable(starter):
                    starter(cwd=str(self.workspace_root), profile=resume.effective)
                else:
                    adapter.open(resume.effective, resume.snapshot)
            else:
                adapter.open(resume.effective, resume.snapshot)
            # Reopen before the worker can finalize. This bookkeeping is required: a synchronous fatal
            # turn must close the session *after* reopen, never race with a later best-effort reopen to `open`.
            from ...session_record_store.session_lifecycle import session_reopen

            if not session_reopen(session_id):
                raise RuntimeError("resume reopen bookkeeping failed")
            launched = self._launch_driven_turn(
                session, resume.prompt, adapter_prompt=resume.adapter_prompt, materialized=resume.materialized,
                adapter_prompt_is_final=True, owned_claim=resume.writer_claim,
                attachments_prepared=resume.attachments_prepared,
                client_request_id=resume.client_request_id,
                receipt_claimed=True,
            )
            if launched.get("status") != "OK":
                raise RuntimeError(str(launched.get("code") or "turn launch refused"))
        except Exception as error:  # noqa: BLE001 (a post-insert resume failure must not dangle the run)
            return self._fail_resume(resume, error, session, launched)
        # The resumed request reached its accepted outcome: settle so a later retry replays this state
        # instead of blocking forever on an in-progress claim.
        session_receipts.settle(
            resume.client_request_id, state="accepted",
            session_id=session_id,
            turn_id=launched.get("turn_id"),
            model_execution_id=launched.get("model_execution_id"),
            response_code="OK",
        )
        self.log(
            f"resumed driven conversation {session_id}: {resume.agent_run_id} -> {new_run_id}"
            + (" (transcript-seeded)" if resume.transcript_seeded else "")
            + (" (snapshot healed)" if resume.snapshot_rebuilt else "")
        )
        return {"status": "OK", "session_id": session_id, "agent_run_id": new_run_id,
                "resumed_from": resume.agent_run_id, "engine": engine,
                "workspace_root": str(self.workspace_root),
                "profile": self._public_effective_profile(resume.effective),
                "profile_hash": resume.profile_hash, "turn_state": session.turn_state,
                **({"client_request_id": resume.client_request_id} if resume.client_request_id else {}),
                "transcript_seeded": resume.transcript_seeded,
                "resume_fidelity": resume.resume_fidelity,
                "omitted_message_count": resume.omitted_message_count}

    def _fail_resume(self, resume: ContinuationResume, error: Exception, session: Any,
                     launched: dict[str, Any] | None) -> dict[str, Any]:
        """Finalize the new leg failed after a post-insert resume failure and answer the structured error."""

        session_id, new_run_id = resume.session_id, resume.new_run_id
        assert new_run_id is not None  # only a launch of a claimed run fails here
        self.log(f"resume startup failed ({new_run_id}): {type(error).__name__}")
        termination_proven = self._reap_resume_adapter(resume)
        registered = self._get_driven(new_run_id) is not None
        self._finalize_driven(new_run_id, "failed", {
            "status": "FAILED", "error_code": "ERROR_SESSION_RESUME", "fatal": True,
        }, termination_proven=termination_proven)
        session_receipts.settle(
            resume.client_request_id, state="terminal",
            session_id=session_id,
            turn_id=launched.get("turn_id") if launched is not None else None,
            model_execution_id=launched.get("model_execution_id") if launched is not None else None,
            response_code="ERROR_SESSION_RESUME",
        )
        released = registered or resume.writer_claim is None or self._release_claim(
            resume.writer_claim.claim_id, termination_proven=termination_proven,
        )
        interception_failed = isinstance(error, (_MutationInterceptionUnavailable, _ApprovalBrokerUnavailable))
        broker_failed = isinstance(error, _ApprovalBrokerUnavailable)
        if not termination_proven or not released or self._writer_lease.recovery_required:
            return {
                **self._writer_lease.recovery_denial(), "agent_run_id": new_run_id,
                "session_id": session_id,
            }
        return {"status": "DENIED" if interception_failed else "ERROR",
                "code": "DENIED_WORKSPACE_RECOVERY_REQUIRED" if interception_failed else "ERROR_SESSION_RESUME",
                "agent_run_id": new_run_id,
                "resumed_from": resume.agent_run_id,
                "session_id": session_id,
                "turn_state": session.turn_state if session is not None else None,
                "required_action": (
                    word('daemon.session_remedy.broker_repair')
                    if broker_failed else
                    word('daemon.session_remedy.interception_repair')
                    if interception_failed else
                    word('daemon.session_remedy.resume_failed')
                )}
