"""SupervisorSessionStartPart implementation fragment: the admission checks and preparation of a session start."""

from __future__ import annotations

from typing import TYPE_CHECKING

from kaizen_components.language_text import word

from ..supervisor_core import (
    Any,
    DRIVEN_APPROVAL_TIMEOUT_DEFAULT,
    Mapping,
    _CLAUDE_DEFAULT_MAX_TURNS,
    _CLAUDE_MAX_TURNS_CEILING,
    normalize_engine,
    parse_feature_flags,
    session_receipts,
)
from .session_start_steps import SessionStart, SupervisorSessionStartStepsPart

if TYPE_CHECKING:
    from kaizen_components.orchestration.supervisor_shared import SupervisorShared
else:
    SupervisorShared = object


class SupervisorSessionStartPart(SupervisorSessionStartStepsPart, SupervisorShared):
    def _handle_session_start_admitted(
        self,
        args: dict[str, Any],
        continuation: dict[str, str] | None,
    ) -> dict[str, Any]:
        """Start one capability-gated driven conversation and launch its first background turn.

        The ENGINE GATE fires FIRST, before any session/run write (so a denied/unknown engine leaves NO ledger
        rows). Local is always available; Codex/Claude consult their cached installed safety descriptor
        and return its exact denial code unless explicitly drivable. Unknown adapters return
        DENIED_UNKNOWN_ENGINE. ``claude_cli`` normalizes to canonical wire id ``claude``.

        Profile: an optional ``profile {model?, reasoning_effort?, permission_mode?, auth_mode?}`` +
        ``full_opt_in?`` gates the session. Deterministic profile/model/full validation runs BEFORE any
        session/run write (a denial leaves ZERO ledger rows). After validation an immutable per-session
        PolicySnapshot is cut (designated roots from the mode profile, rules from the DB) and drives the
        non-factory adapter; session/run persist the effective profile + snapshot hash; a profile/point event is
        emitted as the FIRST stream event after the run opens.

        Vendor ``open`` runs with a buffered recorder before session/run and never submits a prompt. After the
        rows exist: ownership -> profile/point -> bind approval/gate -> flush -> first turn. Local retains
        its established post-record open path."""
        engine = normalize_engine(args.get("engine"))
        prompt = args.get("prompt")
        if not engine:
            return {"status": "DENIED", "code": "DENIED_ENGINE_REQUIRED",
                    "required_action": word('daemon.session_remedy.engine_required')}
        if prompt is None or prompt == "":
            return {"status": "DENIED", "code": "DENIED_PROMPT_REQUIRED",
                    "required_action": word('daemon.session_remedy.prompt_required')}
        client_request_id = args.get("client_request_id")
        request_id_denial = self._validate_client_request_id(client_request_id)
        if request_id_denial is not None:
            return request_id_denial
        target, target_denial = self._resolve_provider_target(args.get("provider_target_id"), engine)
        if target_denial is not None:
            return target_denial
        args, target_profile_denial = self._normalize_session_start_target_args(
            args,
            engine,
            target,
        )
        if target_profile_denial is not None:
            return target_profile_denial
        workspace_denial = self._validate_session_workspace_root(args.get("workspace_root"))
        if workspace_denial is not None:
            return workspace_denial
        continuation_session_id: str | None = None
        continuation_run_id: str | None = None
        if continuation is not None:
            continuation_session_id = continuation["session_id"]
            continuation_run_id = continuation["agent_run_id"]
            predecessor_denial = self._validate_continuation_predecessor(
                continuation_session_id, continuation_run_id,
            )
            if predecessor_denial is not None:
                return predecessor_denial
        request_profile = args.get("profile")
        if engine != "local_llm" and isinstance(request_profile, Mapping) \
                and "platform" in request_profile:
            return {"status": "DENIED", "code": "DENIED_PROFILE_UNSUPPORTED", "field": "platform",
                    "required_action": word('daemon.profile.platform_unsupported')}
        gate = self._gate_driven_engine(engine, provider_target=target)
        if gate is not None:
            return gate  # engine denied BEFORE any session/run write (no ledger rows for a bad engine)

        # Deterministic arg validation BEFORE any session/run write: a malformed prompt/model/max_turns/
        # approval_timeout is DENIED here (structured, with required_action) so no half-open session/run
        # rows are ever written for bad input (mirrors the engine gate's zero-rows guarantee). This also
        # keeps the int()/float() coercions below from raising into the accept loop on garbage.
        model = args.get("model")
        denial = self._validate_driven_args(prompt, model, args.get("max_turns"), args.get("approval_timeout"))
        if denial is not None:
            return denial
        denial = self._validate_artifact_refs(args)
        if denial is not None:
            return denial
        session_title, denial = self._safe_session_title(str(prompt), args.get("title"))
        if denial is not None:
            return denial
        client_features = parse_feature_flags(args.get("client_features"))
        streaming_enabled = self._engine_feature(engine, "streaming")
        image_attachments_enabled = self._engine_feature(engine, "image_attachments")
        governed_context_enabled = self._engine_feature(engine, "governed_context")
        diff_snapshots_enabled = (
            client_features.get("diff_snapshots") is True
            and self._engine_feature(engine, "diff_snapshots")
        )
        client_features["diff_snapshots"] = diff_snapshots_enabled
        if engine == "codex" and args.get("max_turns") is not None:
            return {"status": "DENIED", "code": "DENIED_PROFILE_UNSUPPORTED", "field": "max_turns",
                    "required_action": word('daemon.session_remedy.codex_turn_limit')}
        if engine == "claude" and args.get("max_turns") is not None \
                and int(args["max_turns"]) > _CLAUDE_MAX_TURNS_CEILING:
            return {"status": "DENIED", "code": "MODEL_CALL_BUDGET_EXHAUSTED", "field": "max_turns",
                    "required_action": word('daemon.session_remedy.claude_turn_limit', limit=_CLAUDE_MAX_TURNS_CEILING)}

        # profile validation (also pre-session/run). Resolves the effective profile (model/reasoning_effort/
        # permission_mode/auth_mode) from the profile object + the legacy top-level model, rejecting a
        # conflict / unknown fields / an unsupported effort / a Full without opt-in. ZERO rows on denial.
        profile_resolution, profile_denial = self._prepare_session_start_profile(
            engine=engine,
            target=target,
            model=model,
            args=args,
            image_attachments_enabled=image_attachments_enabled,
        )
        if profile_denial is not None or profile_resolution is None:
            return profile_denial or self._writer_lease.recovery_denial()
        prof = profile_resolution["profile"]
        eff_model = profile_resolution["effective_model"]
        reasoning_effort = profile_resolution["reasoning_effort"]
        permission_mode = profile_resolution["permission_mode"]
        auth_mode = profile_resolution["auth_mode"]
        local_backend_flags = profile_resolution["local_backend_flags"]
        local_provider = profile_resolution["local_provider"]
        image_attachments_enabled = profile_resolution["image_attachments_enabled"]

        max_turns = int(args["max_turns"]) if args.get("max_turns") is not None \
            else _CLAUDE_DEFAULT_MAX_TURNS if engine == "claude" else None
        approval_timeout = (
            float(args["approval_timeout"]) if args.get("approval_timeout") is not None
            else DRIVEN_APPROVAL_TIMEOUT_DEFAULT
        )

        workspace_resolution, workspace_denial = self._prepare_session_start_workspace(
            engine=engine,
            permission_mode=permission_mode,
            continuation_session_id=continuation_session_id,
            continuation_run_id=continuation_run_id,
            args=args,
            image_attachments_enabled=image_attachments_enabled,
            governed_context_enabled=governed_context_enabled,
        )
        if workspace_denial is not None or workspace_resolution is None:
            return workspace_denial or self._writer_lease.recovery_denial()
        snapshot = workspace_resolution["snapshot"]
        profile_hash = workspace_resolution["profile_hash"]
        writer_claim = workspace_resolution["writer_claim"]
        deferred_lineage_claim = workspace_resolution["deferred_lineage_claim"]
        writer_claim_binding = workspace_resolution["writer_claim_binding"]
        materialized = workspace_resolution["materialized"]
        # requested reflects what the owner ASKED for (profile.model or the legacy top-level model);
        # effective is what actually drives the session (they coincide until a vendor reports a different
        # effective value).
        (
            requested_model,
            requested_reasoning_effort,
            requested,
            effective,
        ) = self._session_start_profile_views(
            profile=prof,
            model=model,
            permission_mode=permission_mode,
            auth_mode=auth_mode,
            max_turns=max_turns,
            effective_model=eff_model,
            reasoning_effort=reasoning_effort,
            target=target,
            engine=engine,
            local_backend_flags=local_backend_flags,
        )
        continuation_resolution, continuation_denial = (
            self._prepare_session_start_continuation(
                continuation_session_id=continuation_session_id,
                engine=engine,
                prompt=str(prompt),
                materialized=materialized,
                writer_claim=writer_claim,
            )
        )
        if continuation_denial is not None or continuation_resolution is None:
            return continuation_denial or self._writer_lease.recovery_denial()
        adapter_prompt = continuation_resolution["adapter_prompt"]
        resume_metadata = continuation_resolution["resume_metadata"]

        # Vendor launcher/credential/version/sandbox validation happens before session/run and without a
        # prompt. Local retains the stable post-record open path. Claude is drivable when its
        # installed probe (version/help/effort) passes; the installed Codex descriptor is still denied by
        # the earlier gate until an upgraded app-server build passes the bounded-read schema probe.
        start = SessionStart(
            args=args, engine=engine, prompt=str(prompt), client_request_id=client_request_id, target=target,
            continuation_session_id=continuation_session_id, continuation_run_id=continuation_run_id,
            model=model, client_features=client_features, streaming_enabled=streaming_enabled,
            image_attachments_enabled=image_attachments_enabled,
            governed_context_enabled=governed_context_enabled, diff_snapshots_enabled=diff_snapshots_enabled,
            session_title=session_title, eff_model=eff_model, reasoning_effort=reasoning_effort,
            permission_mode=permission_mode, auth_mode=auth_mode, local_backend_flags=local_backend_flags,
            local_provider=local_provider, max_turns=max_turns, approval_timeout=approval_timeout,
            snapshot=snapshot, profile_hash=profile_hash, writer_claim=writer_claim,
            deferred_lineage_claim=deferred_lineage_claim, writer_claim_binding=writer_claim_binding,
            materialized=materialized, requested_model=requested_model,
            requested_reasoning_effort=requested_reasoning_effort, requested=requested, effective=effective,
            adapter_prompt=adapter_prompt, resume_metadata=resume_metadata,
            vendor_preopened=engine == "codex",
        )
        start.request_sha256 = session_receipts.canonical_request_sha256("session/start", {
            "engine": engine, "prompt": str(prompt), "profile_hash": profile_hash,
            "permission_mode": permission_mode, "requested_model": requested_model,
            "requested_reasoning_effort": requested_reasoning_effort,
            "continuation": continuation_run_id,
        })
        predecessor_denial = self._close_session_start_predecessor(start)
        if predecessor_denial is not None:
            return predecessor_denial
        # Phase one is already durable, so the Codex child may open BEFORE session/run again: a refusal here
        # writes no ledger rows at all, and a crash after the spawn leaves the intent the boot sweep
        # reconciles. The records also freeze the EFFECTIVE profile this preflight resolves.
        vendor_denial = self._prepare_session_start_vendor(start)
        if vendor_denial is not None:
            return vendor_denial
        # The receipt claim and the initial authoritative record effects (session and run) commit
        # in ONE control transaction, so a request can never leave a session without its run, a run
        # without its claim, or a claim without its records.
        claim_response = self._claim_session_start_records(start)
        if claim_response is not None:
            return claim_response
        return self._launch_session_start(start)
