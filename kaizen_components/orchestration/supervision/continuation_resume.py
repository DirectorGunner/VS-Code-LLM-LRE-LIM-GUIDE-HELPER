"""SupervisorContinuationResumePart implementation fragment: eligibility, profile and prompt of a resume."""

from __future__ import annotations

from typing import TYPE_CHECKING

from kaizen_components.language_text import word

from ..supervisor_core import (
    Any,
    CONTINUATION_MAX_BYTES,
    ContinuationTooLarge,
    DRIVEN_APPROVAL_TIMEOUT_DEFAULT,
    KaizenDenied,
    Mapping,
    WriterClaimBinding,
    _SOURCE_WRITER_MODES,
    build_continuation_prompt,
    compose_governed_prompt,
    normalize_engine,
    os,
    policy,
    read_session_client_features,
    validate_resume_metadata,
)
from ...paths import shown_path
from ..policy_snapshot_validation import validate_policy_snapshot
from .continuation_resume_steps import ContinuationResume, SupervisorContinuationResumeStepsPart

if TYPE_CHECKING:
    from kaizen_components.orchestration.writer_lease_support import WriterClaim
    from kaizen_components.orchestration.supervisor_shared import SupervisorShared
else:
    SupervisorShared = object


class SupervisorContinuationResumePart(SupervisorContinuationResumeStepsPart, SupervisorShared):
    def _resume_driven_conversation(
        self,
        agent_run_id: str,
        prompt: str,
        request_args: Mapping[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Continue ANY driven conversation as a NEW linked run under its session (no conversation
        dead-ends, 'ended' is not a thing; closed and killed rows all continue).

        Eligibility (None -> the caller's standard denial): the run has a session link to a driven envelope;
        it is the LATEST leg (no forking older legs); that leg is TERMINAL (a live leg elsewhere means
        the conversation is not ours to touch); no live leg is registered on this daemon; the engine
        still gates drivable. Fidelity tiers, recorded honestly: a stored snapshot rehydrates VERBATIM
        (rule edits since never leak in); a row without one gets a FRESH snapshot cut from
        current policy and HEALED onto the session row only on the seeded repo/workspace binding; alternate-root
        daemons deny unattested state. A vendor conversation with its persisted resume key re-attaches full vendor context;
        without one the first resumed turn is TRANSCRIPT-SEEDED (the durable chat history rides a
        context preamble). approval_timeout is not persisted. max_turns is recovered from the existing
        durable profile/point body (a Claude leg without one uses the documented default)."""
        from ... import db

        # The durable conversation envelope is the kaizen_agent_sessions row alone.
        # The wire identifier resolves as a session id (run ids are in-process only,
        # so a post-restart continuation always names the durable session).
        session_row = db.fetch_one(
            "SELECT controller, state, vendor_session_root_id, policy_snapshot, auth_mode, "
            "permission_mode, profile_hash, requested_model, requested_reasoning_effort, engine "
            "FROM kaizen_agent_sessions WHERE id = ?",
            (agent_run_id,),
        )
        if session_row is None or session_row[0] != "kaizen_controlled":
            return None
        session_id = str(agent_run_id)
        engine = normalize_engine(session_row[9])
        if not engine:
            return None
        with self._driven_lock:
            if any(live.session_id == session_id for live in self._driven.values()):
                return None
        # Synthetic envelope in the per-leg row layout so the resume
        # profile plumbing below keeps one shape: (session_id, engine, auth_mode,
        # permission_mode, model, reasoning_effort, requested_model,
        # requested_reasoning_effort, profile_hash, policy_snapshot).
        run_row = (
            session_id, session_row[9], session_row[4], session_row[5], None, None,
            session_row[7], session_row[8], session_row[6], None,
        )
        auth_mode = str(session_row[4] or "none")
        permission_mode = str(session_row[5] or "plan")
        snapshot: policy.PolicySnapshot | None = None
        run_profile_hash = str(session_row[6] or "")
        snapshot_json = session_row[3]
        stored_engine = normalize_engine(session_row[9])
        stored_mode = session_row[5]
        stored_hash = str(session_row[6] or "")
        snapshot_rebuilt = snapshot_json is None
        if snapshot_json is None:
            if os.path.normcase(str(self.workspace_root)) != os.path.normcase(str(self.repo_root)):
                return {
                    "status": "DENIED", "code": "DENIED_WORKSPACE_ROOT_UNATTESTED",
                    "workspace_root": shown_path(self.workspace_root),
                    "required_action": word('daemon.session_remedy.workspace_unattested'),
                }
            snapshot = self._build_session_snapshot(engine, permission_mode)
            client_features = {}
        else:
            try:
                validate_policy_snapshot(
                    str(snapshot_json), stored_hash, stored_engine, stored_mode,
                )
                snapshot = policy.snapshot_from_json(str(snapshot_json))
            except (KaizenDenied, KeyError, TypeError, UnicodeError, ValueError):
                self.log(f"resume ({session_id}): stored policy snapshot invalid")
                return {
                    "status": "DENIED", "code": "DENIED_POLICY_SNAPSHOT_INVALID",
                    "required_action": word('daemon.session_remedy.snapshot_repair'),
                }
            client_features = read_session_client_features(snapshot_json)
        workspace_denial = self._validate_session_workspace_root(snapshot.workspace_root)
        if workspace_denial is not None:
            return workspace_denial
        durable_profile = self._durable_effective_profile(agent_run_id)
        target_resolution, target_denial = self._resolve_resume_provider_target(
            durable_profile=durable_profile,
            engine=engine,
            run_model=run_row[4],
            auth_mode=auth_mode,
            permission_mode=permission_mode,
        )
        if target_denial is not None or target_resolution is None:
            return target_denial or self._writer_lease.recovery_denial()
        provider_target = target_resolution["provider_target"]
        streaming_enabled = self._engine_feature(engine, "streaming")
        image_attachments_enabled = self._engine_feature(engine, "image_attachments")
        governed_context_enabled = self._engine_feature(engine, "governed_context")
        diff_snapshots_enabled = (
            client_features.get("diff_snapshots") is True
            and self._engine_feature(engine, "diff_snapshots")
        )

        local_resolution, local_denial = self._prepare_resume_local_profile(
            engine=engine,
            durable_profile=durable_profile,
            run_model=run_row[4],
            provider_target=provider_target,
            image_attachments_enabled=image_attachments_enabled,
        )
        if local_denial is not None or local_resolution is None:
            return local_denial or self._writer_lease.recovery_denial()
        durable_local_profile = local_resolution["durable_local_profile"]
        local_backend_flags = local_resolution["local_backend_flags"]
        local_provider = local_resolution["local_provider"]
        image_attachments_enabled = local_resolution["image_attachments_enabled"]

        vendor_root = str(session_row[2] or "")
        native_vendor_resume = (
            engine == "codex" and bool(vendor_root)
            and not self._is_profile_continuation_snapshot(snapshot_json)
        )
        history = self._driven_continuation_history(session_id, engine)

        writer_claim: WriterClaim | None = None
        if permission_mode in _SOURCE_WRITER_MODES:
            writer_claim, writer_denial = self._acquire_writer_claim(
                permission_mode, session_id=session_id,
            )
            if writer_denial is not None:
                return writer_denial
        writer_claim_binding = WriterClaimBinding(writer_claim.claim_id if writer_claim is not None else None)

        try:
            materialized, artifact_denial = self._materialize_request_artifacts(
                engine=engine, snapshot=snapshot, scope_id=session_id,
                args=request_args or {}, image_enabled=image_attachments_enabled,
                context_enabled=governed_context_enabled,
            )
        except Exception:  # noqa: BLE001 (unexpected materializer faults stay pre-record)
            materialized, artifact_denial = None, {
                "status": "DENIED", "code": "DENIED_CONTEXT_INVALID",
                "required_action": word('daemon.session_remedy.context_retry'),
            }
        if artifact_denial is not None or materialized is None:
            if writer_claim is not None and not self._release_claim(writer_claim.claim_id):
                return self._writer_lease.recovery_denial()
            return artifact_denial or {
                "status": "DENIED", "code": "DENIED_CONTEXT_INVALID",
                "required_action": word('daemon.session_remedy.context_retry'),
            }
        if native_vendor_resume:
            adapter_prompt = compose_governed_prompt(prompt, materialized.runtime_context)
            if len(adapter_prompt.encode("utf-8")) > CONTINUATION_MAX_BYTES:
                if writer_claim is not None and not self._release_claim(writer_claim.claim_id):
                    return self._writer_lease.recovery_denial()
                return {
                    "status": "DENIED", "code": "DENIED_CONTEXT_TOO_LARGE", "field": "prompt",
                    "limit_bytes": CONTINUATION_MAX_BYTES,
                    "required_action": word('daemon.session_remedy.context_reduce'),
                }
            resume_fidelity = "full"
            omitted_message_count = 0
        else:
            try:
                continuation = build_continuation_prompt(
                    history.messages, prompt, materialized.runtime_context,
                    already_omitted=history.invalid_message_count,
                )
            except ContinuationTooLarge:
                if writer_claim is not None and not self._release_claim(writer_claim.claim_id):
                    return self._writer_lease.recovery_denial()
                return {
                    "status": "DENIED", "code": "DENIED_CONTEXT_TOO_LARGE", "field": "prompt",
                    "limit_bytes": CONTINUATION_MAX_BYTES,
                    "required_action": word('daemon.session_remedy.context_reduce'),
                }
            adapter_prompt = continuation.adapter_prompt
            resume_fidelity = "reduced"
            omitted_message_count = continuation.omitted_message_count
        resume_metadata = validate_resume_metadata({
            "resume_fidelity": resume_fidelity,
            "omitted_message_count": omitted_message_count,
            "expired_artifacts": list(history.expired_artifacts),
        })
        if snapshot_rebuilt:
            try:
                from ...session_record_store.session_lifecycle import set_policy_snapshot

                set_policy_snapshot(session_id, policy.snapshot_to_json(snapshot))
            except Exception as error:  # noqa: BLE001 (healing is best-effort; the resume proceeds)
                self.log(f"resume snapshot healing failed ({session_id}): {type(error).__name__}")
        transcript_seeded = resume_fidelity == "reduced"

        profile_views = self._resume_profile_views(
            agent_run_id=agent_run_id,
            engine=engine,
            run_row=run_row,
            session_row=session_row,
            snapshot=snapshot,
            snapshot_rebuilt=snapshot_rebuilt,
            run_profile_hash=run_profile_hash,
            permission_mode=permission_mode,
            auth_mode=auth_mode,
            provider_target=provider_target,
            durable_local_profile=durable_local_profile,
            local_backend_flags=local_backend_flags,
        )
        eff_model = profile_views["effective_model"]
        reasoning_effort = profile_views["reasoning_effort"]
        max_turns = profile_views["max_turns"]
        requested_model = profile_views["requested_model"]
        requested_reasoning_effort = profile_views["requested_reasoning_effort"]
        profile_hash = profile_views["profile_hash"]
        effective = profile_views["effective"]
        requested = profile_views["requested"]
        approval_timeout = DRIVEN_APPROVAL_TIMEOUT_DEFAULT

        resume = ContinuationResume(
            agent_run_id=agent_run_id, prompt=prompt, session_id=session_id, engine=engine,
            permission_mode=permission_mode, snapshot=snapshot, snapshot_rebuilt=snapshot_rebuilt,
            provider_target=provider_target, streaming_enabled=streaming_enabled,
            image_attachments_enabled=image_attachments_enabled,
            governed_context_enabled=governed_context_enabled, diff_snapshots_enabled=diff_snapshots_enabled,
            local_backend_flags=local_backend_flags, local_provider=local_provider, vendor_root=vendor_root,
            writer_claim=writer_claim, writer_claim_binding=writer_claim_binding, materialized=materialized,
            adapter_prompt=adapter_prompt, resume_fidelity=resume_fidelity,
            omitted_message_count=omitted_message_count, resume_metadata=resume_metadata,
            transcript_seeded=transcript_seeded, eff_model=eff_model, reasoning_effort=reasoning_effort,
            max_turns=max_turns, requested_model=requested_model,
            requested_reasoning_effort=requested_reasoning_effort, profile_hash=profile_hash,
            effective=effective, requested=requested, approval_timeout=approval_timeout,
            client_request_id=(request_args or {}).get("client_request_id"),
            vendor_preopened=engine == "codex",
        )
        vendor_denial = self._prepare_resume_vendor(resume)
        if vendor_denial is not None:
            return vendor_denial
        attachment_denial = self._stage_resume_attachments(resume)
        if attachment_denial is not None:
            return attachment_denial
        claim_response = self._claim_resume_run(resume)
        if claim_response is not None:
            return claim_response
        return self._launch_resume(resume)
