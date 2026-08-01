"""SupervisorSessionStartPart implementation fragment."""

from __future__ import annotations

from ..supervisor_core import (
    DRIVEN_APPROVAL_TIMEOUT_DEFAULT,
    DrivenSession,
    KaizenDenied,
    Mapping,
    TURN_RUNNING,
    _ApprovalBrokerUnavailable,
    _CLAUDE_DEFAULT_MAX_TURNS,
    _CLAUDE_MAX_TURNS_CEILING,
    _MutationInterceptionUnavailable,
    _Namespace,
    agent_runs,
    bind_model_io,
    json,
    normalize_engine,
    pack_session_policy_snapshot,
    parse_feature_flags,
    policy,
    session_receipts,
)


class SupervisorSessionStartPart:
    def _handle_session_start_admitted(
        self,
        args: dict[str, Any],
        continuation: dict[str, str] | None,
    ) -> dict[str, Any]:
        """Start one capability-gated driven conversation and launch its first background turn.

        The ENGINE GATE fires FIRST, before any C1/T5 write (so a denied/unknown engine leaves NO ledger
        rows). Local is always available; Codex/Claude consult their cached installed safety descriptor
        and return its exact denial code unless explicitly drivable. Unknown adapters return
        DENIED_UNKNOWN_ENGINE. ``claude_cli`` normalizes to canonical wire id ``claude``.

        H2.1 profile: an optional ``profile {model?, reasoning_effort?, permission_mode?, auth_mode?}`` +
        ``full_opt_in?`` gates the session. Deterministic profile/model/full validation runs BEFORE any
        C1/T5 write (a denial leaves ZERO ledger rows). After validation an immutable per-session
        PolicySnapshot is cut (designated roots from the mode profile, rules from the DB) and drives the
        non-factory adapter; C1/T5 persist the effective profile + snapshot hash; a profile/point event is
        emitted as the FIRST stream event after T5.

        Vendor ``open`` runs with a buffered recorder before C1/T5 and never submits a prompt. After the
        rows exist: ownership -> profile/point -> bind approval/gate -> flush -> first turn. Local retains
        its established post-record open path."""
        engine = normalize_engine(args.get("engine"))
        prompt = args.get("prompt")
        if not engine:
            return {"status": "DENIED", "code": "DENIED_ENGINE_REQUIRED",
                    "required_action": "session/start needs an engine"}
        if prompt is None or prompt == "":
            return {"status": "DENIED", "code": "DENIED_PROMPT_REQUIRED",
                    "required_action": "session/start needs a prompt"}
        client_request_id = args.get("client_request_id")
        request_id_denial = self._validate_client_request_id(client_request_id)
        if request_id_denial is not None:
            return request_id_denial
        target, target_denial = self._resolve_provider_target(args.get("provider_target_id"), engine)
        if target_denial is not None:
            return target_denial
        direct_claude_transport = bool(
            target is not None and target.get("transport_id") in ("claude-vscode", "claude-cli")
        )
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
                    "required_action": "profile.platform is supported only for local_llm"}
        gate = self._gate_driven_engine(engine, provider_target=target)
        if gate is not None:
            return gate  # engine denied BEFORE any C1/T5 write (no ledger rows for a bad engine)

        # Deterministic arg validation BEFORE any C1/T5 write: a malformed prompt/model/max_turns/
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
                    "required_action": "Codex conversations do not accept the Claude/local max_turns option"}
        if engine == "claude" and args.get("max_turns") is not None \
                and int(args["max_turns"]) > _CLAUDE_MAX_TURNS_CEILING:
            return {"status": "DENIED", "code": "MODEL_CALL_BUDGET_EXHAUSTED", "field": "max_turns",
                    "required_action": f"Claude max_turns must be an integer from 1 through {_CLAUDE_MAX_TURNS_CEILING}"}

        # H2.1 profile validation (also pre-C1/T5). Resolves the effective profile (model/reasoning_effort/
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
        # effective value, an H2.3/H2.4 concern).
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
        retained_payload_ids = continuation_resolution["retained_payload_ids"]
        retained_revision_ids = continuation_resolution["retained_revision_ids"]

        # Vendor launcher/credential/version/sandbox/hook validation happens before C1/T5 and without a
        # prompt. Local retains the stable H2.2 post-record open path. Claude may now be drivable when its
        # installed probe (version/help/effort) passes; the installed Codex descriptor is still denied by
        # the earlier gate until an upgraded app-server build passes the bounded-read schema probe.
        adapter: Any = None
        buffered_recorder: _BufferedRecorder | None = None
        vendor_preopened = engine == "codex"
        attachments_prepared = False
        intent_id: str | None = None
        request_sha256 = session_receipts.canonical_request_sha256("session/start", {
            "engine": engine, "prompt": str(prompt), "profile_hash": profile_hash,
            "permission_mode": permission_mode, "requested_model": requested_model,
            "requested_reasoning_effort": requested_reasoning_effort,
            "continuation": continuation_run_id,
        })

        def close_intent(termination_proven: bool) -> None:
            """Drop this request's intent once its preflight child is PROVEN reaped.

            An unproven teardown deliberately leaves the row standing: it is then the only durable
            evidence that a Codex child may still be running for a request that produced no record,
            and boot reconciliation is what answers for it.
            """

            if intent_id is not None and termination_proven:
                try:
                    session_receipts.discard_intent(intent_id)
                except Exception as error:  # noqa: BLE001 -- a retained intent reconciles at boot
                    self.log(f"start intent discard failed: {type(error).__name__}")

        def prepare_vendor() -> dict[str, Any] | None:
            """Preflight and stage Codex only while its source-mode writer claim is durably bound."""

            nonlocal adapter, buffered_recorder, effective, eff_model, reasoning_effort, \
                attachments_prepared, intent_id
            if not vendor_preopened:
                return None
            # ARC-068 phase one. The receipt CANNOT move above the preflight -- it commits with C1 and
            # T5 in one transaction, and those records freeze the EFFECTIVE profile this preflight
            # resolves. So the FACT of the request moves instead: a daemon that dies between the spawn
            # and the claim leaves an intent with no receipt, which a retry is refused against rather
            # than opening a second Codex child. A preflight that refuses in an orderly way and PROVES
            # its child reaped discards the intent again, so a clean denial still leaves zero rows.
            try:
                intent_id = session_receipts.open_intent(
                    operation="session/start",
                    client_request_id=client_request_id,
                    request_sha256=request_sha256,
                    daemon_nonce=self.nonce,
                    is_test=self._driven_test_records,
                )
            except Exception as error:  # noqa: BLE001 -- nothing external has started yet
                released = writer_claim is None or self._release_claim(
                    writer_claim.claim_id, termination_proven=True,
                )
                if not released:
                    return self._writer_lease.recovery_denial()
                if isinstance(error, KaizenDenied):
                    return error.payload()
                self.log(f"driven start intent record failed: {type(error).__name__}")
                return {"status": "ERROR", "code": "ERROR_SESSION_RECORD", "engine": engine,
                        "required_action": "repair the session record plane before retrying"}
            preflight = self._vendor_preflight(
                engine,
                effective,
                snapshot,
                approval_timeout,
                requested_model,
                requested_reasoning_effort,
                writer_claim_binding,
                expected_command_sha256=(
                    target.get("_command_sha256") if target is not None else None
                ),
                streaming=streaming_enabled,
            )
            if preflight.get("status") != "OK":
                termination_proven = bool(preflight.pop("_termination_proven", False))
                close_intent(termination_proven)
                released = writer_claim is None or self._release_claim(
                    writer_claim.claim_id, termination_proven=termination_proven,
                )
                if not termination_proven or not released:
                    return self._writer_lease.recovery_denial()
                return preflight
            adapter = preflight["adapter"]
            buffered_recorder = preflight["recorder"]
            effective = dict(preflight["effective"])
            eff_model = effective.get("model")
            reasoning_effort = effective.get("reasoning_effort")
            # The child now exists, so the intent gains what recovery needs to reach it. Best-effort:
            # the intent itself is already durable, and losing the identity costs the sweep its
            # cleanup, never its refusal.
            try:
                session_receipts.bind_intent_child(
                    intent_id,
                    vendor_runtime_key=self._vendor_runtime_key(adapter),
                    child_pid=getattr(getattr(adapter, "_child", None), "pid", None),
                )
            except Exception as error:  # noqa: BLE001 -- the refusal does not depend on this
                self.log(f"driven start intent child binding failed: {type(error).__name__}")
            attachment_denial = self._stage_adapter_attachments(adapter, materialized.attachments)
            if attachment_denial is not None:
                termination_proven = self._kill_adapter_proven(adapter)
                self._cleanup_vendor_runtime(adapter)
                close_intent(termination_proven)
                released = writer_claim is None or self._release_claim(
                    writer_claim.claim_id, termination_proven=termination_proven,
                )
                if not termination_proven or not released:
                    return self._writer_lease.recovery_denial()
                return attachment_denial
            attachments_prepared = True
            return None

        def abandon_continuation(response: dict[str, Any]) -> dict[str, Any]:
            """Reap new-profile preflight state without mutating the predecessor or writing a successor."""

            termination_proven = adapter is None
            if adapter is not None:
                self._clear_adapter_attachments(adapter)
                termination_proven = self._kill_adapter_proven(adapter)
                self._cleanup_vendor_runtime(adapter)
            released = writer_claim is None or self._release_claim(
                writer_claim.claim_id, termination_proven=termination_proven,
            )
            return response if termination_proven and released else self._writer_lease.recovery_denial()

        if continuation_run_id is not None:
            predecessor_state = self._safe_reduce(continuation_run_id)
            if predecessor_state is None:
                return abandon_continuation({
                    "status": "DENIED", "code": "DENIED_SESSION_IDENTITY_MISMATCH",
                    "required_action": "refresh conversation history and select its latest driven run",
                })
            if not predecessor_state.get("terminal"):
                closed = self._handle_session_close({"agent_run_id": continuation_run_id})
                if closed.get("status") != "OK":
                    return abandon_continuation(closed)
            predecessor_denial = self._validate_continuation_predecessor(
                continuation_session_id or "", continuation_run_id,
            )
            if predecessor_denial is not None:
                return abandon_continuation(predecessor_denial)
            if deferred_lineage_claim:
                writer_claim, writer_denial = self._acquire_writer_claim(
                    permission_mode, session_id=continuation_session_id,
                )
                if writer_denial is not None or writer_claim is None:
                    return abandon_continuation(writer_denial or self._writer_lease.recovery_denial())
                writer_claim_binding.set(writer_claim.claim_id)

        # Phase one is already durable, so the Codex child may open BEFORE C1/T5 again: a refusal here
        # writes no ledger rows at all, and a crash after the spawn leaves the intent the boot sweep
        # reconciles. The records also freeze the EFFECTIVE profile this preflight resolves.
        vendor_denial = prepare_vendor()
        if vendor_denial is not None:
            return vendor_denial

        # ARC-068: the receipt claim and the initial authoritative record effects -- C1 and T5 -- commit
        # in ONE control transaction, so a request can never leave a session without its run, a run
        # without its claim, or a claim without its records. This replaces two separate write_tx calls
        # in two modules whose split window the old C1-compensation code existed to paper over.
        def open_records(conn: Any) -> tuple[str, str]:
            """The initial authoritative record effects, on the claim's own write connection."""

            from ... import session_records

            if continuation_session_id is not None:
                opened_session_id = continuation_session_id
            else:
                session_payload: dict[str, Any] = {"engine": engine}
                if eff_model:
                    session_payload["model"] = eff_model
                # The original C1 snapshot remains immutable; every T5 also freezes its own copy.
                session_payload["policy_snapshot"] = pack_session_policy_snapshot(
                    policy.snapshot_to_json(snapshot), client_features,
                )
                session_ns = _Namespace(
                    payload_json=json.dumps(session_payload),
                    controller="kaizen", mode="orchestrate", auth_mode=auth_mode, engine=engine,
                    permission_mode=permission_mode, requested_model=requested_model,
                    requested_reasoning_effort=requested_reasoning_effort, profile_hash=profile_hash,
                    title=session_title, summary=f"driven {engine} session", id=None, task_id=None,
                    test=self._driven_test_records,
                )
                opened_session_id = session_records.session_start_conn(conn, session_ns)["id"]
            # T5 agent-run envelope (agent_type other, surface app-server -- validated enums). session_id
            # soft-links C1; engine is the wire id; model = the EFFECTIVE model; profile fields ride too.
            run_payload: dict[str, Any] = {"agent_type": "other", "surface": "app-server",
                                           "session_id": opened_session_id, "engine": engine,
                                           "auth_mode": auth_mode,
                                           "permission_mode": permission_mode, "profile_hash": profile_hash}
            if eff_model:
                run_payload["model"] = eff_model
            if requested_model is not None:
                run_payload["requested_model"] = requested_model
            if reasoning_effort:
                run_payload["reasoning_effort"] = reasoning_effort
            if requested_reasoning_effort is not None:
                run_payload["requested_reasoning_effort"] = requested_reasoning_effort
            run_ns = _Namespace(
                payload_json=json.dumps(run_payload),
                summary=f"driven {engine} run" + (" (profile continuation)" if continuation_run_id else ""),
                body="", task_id=None,
                agent_type="other", surface="app-server", test=self._driven_test_records,
            )
            opened_run_id = agent_runs.agent_run_start_conn(
                conn, run_ns,
                _trusted_policy_snapshot=snapshot,
                _trusted_client_features=client_features,
                _trusted_profile_continuation=continuation_run_id is not None,
            )["id"]
            return opened_session_id, opened_run_id

        try:
            claimed = session_receipts.claim(
                operation="session/start",
                client_request_id=client_request_id,
                request_sha256=request_sha256,
                effect=open_records,
                is_test=self._driven_test_records,
                intent_id=intent_id,
            )
        except KaizenDenied as denied:
            # Nothing durable exists: the claim and both inserts share one transaction, so a denial --
            # a replay refusal or a record-plane refusal alike -- rolled every row back together. The
            # preflight child does exist by now, so it is reaped before the refusal is returned.
            termination_proven = adapter is None
            if adapter is not None:
                self._clear_adapter_attachments(adapter)
                termination_proven = self._kill_adapter_proven(adapter)
                self._cleanup_vendor_runtime(adapter)
            close_intent(termination_proven)
            released = writer_claim is None or self._release_claim(
                writer_claim.claim_id, termination_proven=termination_proven,
            )
            if not termination_proven or not released:
                return self._writer_lease.recovery_denial()
            return denied.payload()
        except Exception as error:  # noqa: BLE001 -- a record-plane error leaves no half-open session
            termination_proven = adapter is None
            if adapter is not None:
                self._clear_adapter_attachments(adapter)
                termination_proven = self._kill_adapter_proven(adapter)
                self._cleanup_vendor_runtime(adapter)
            close_intent(termination_proven)
            released = writer_claim is None or self._release_claim(
                writer_claim.claim_id, termination_proven=termination_proven,
            )
            self.log(f"driven session record start failed: {type(error).__name__}")
            if not termination_proven or not released:
                return self._writer_lease.recovery_denial()
            return {"status": "ERROR", "code": "ERROR_SESSION_RECORD", "engine": engine,
                    "required_action": "repair the session record plane before retrying"}
        if claimed["disposition"] == "replay":
            # An exact replay of a settled request returns its stored identifiers and starts nothing --
            # including the child this request's own preflight opened, which is reaped here.
            termination_proven = adapter is None
            if adapter is not None:
                self._clear_adapter_attachments(adapter)
                termination_proven = self._kill_adapter_proven(adapter)
                self._cleanup_vendor_runtime(adapter)
            close_intent(termination_proven)
            released = writer_claim is None or self._release_claim(
                writer_claim.claim_id, termination_proven=termination_proven,
            )
            if not termination_proven or not released:
                return self._writer_lease.recovery_denial()
            return {"status": "OK", "replayed": True, "engine": engine,
                    "session_id": claimed["session_id"], "agent_run_id": claimed["agent_run_id"],
                    "client_request_id": client_request_id,
                    "receipt_state": claimed["state"],
                    # The continuation identity assertion the extension makes on every start
                    # acknowledgement must hold for a replayed one too.
                    **({"resumed_from": continuation_run_id} if continuation_run_id else {}),
                    **({"code": claimed["response_code"]} if claimed.get("response_code") else {})}
        session_id = str(claimed["session_id"])
        agent_run_id = str(claimed["agent_run_id"])

        # COMPENSATING FINALIZATION: after the C1/T5 inserts, the remaining startup steps (adapter build,
        # bind, waiter wiring, start_session, registry insert, thread start) can fail. Any failure here
        # would otherwise leave a dangling non-terminal run until the boot orphan sweep. Instead: finalize
        # the run 'failed' (T5-atomic, idempotent-tolerant -- also denies any parked waiter, clears
        # ownership, and deregisters via _finalize_driven), then return a structured ERROR rather than
        # raising into the accept loop. A partially-registered session is torn down cleanly.
        try:
            if writer_claim is not None:
                writer_claim = self._writer_lease.promote(
                    writer_claim.claim_id, session_id=session_id, agent_run_id=agent_run_id,
                )
            # Ownership first makes every later post-insert failure sweepable. profile/point remains the
            # first durable event; vendor preflight diagnostics flush only after it.
            self._record_ownership(agent_run_id)
            if not self._emit_profile_event(
                agent_run_id, requested, effective, profile_hash,
                resume_metadata=resume_metadata,
            ) \
                    and engine == "local_llm":
                raise RuntimeError("local endpoint binding profile unavailable")

            if adapter is None:
                adapter_kwargs: dict[str, Any] = {"engine_name": engine, "model": eff_model,
                                                  "approval_timeout": approval_timeout}
                if target is not None:
                    adapter_kwargs["provider_target_id"] = target["id"]
                    adapter_kwargs["transport_id"] = target["transport_id"]
                    adapter_kwargs["_command_sha256"] = target.get("_command_sha256")
                if local_provider is not None:
                    adapter_kwargs["chat_provider"] = local_provider
                if engine == "local_llm":
                    adapter_kwargs["backend_flags"] = dict(local_backend_flags or {})
                    adapter_kwargs["reasoning_effort"] = reasoning_effort
                if max_turns is not None:
                    adapter_kwargs["max_turns"] = max_turns
                adapter = self._build_driven_adapter(
                    agent_run_id, adapter_kwargs, snapshot=snapshot,
                    writer_claim_binding=writer_claim_binding,
                )
            adapter.bind_session(session_id)
            bind_model_io(
                adapter,
                self._model_io_store,
                agent_run_id=agent_run_id,
                required=(
                    (engine == "local_llm" or (engine == "claude" and not direct_claude_transport))
                    and self._adapter_factory is None
                ),
            )
            if not self._bind_context_manifest(
                adapter,
                snapshot,
                materialized,
                required=engine == "claude" and not direct_claude_transport
                and self._adapter_factory is None,
                ordered_payload_ids=retained_payload_ids,
                ordered_revision_ids=retained_revision_ids,
            ):
                raise RuntimeError("production adapter context manifest unavailable")

            session = DrivenSession(
                session_id=session_id, agent_run_id=agent_run_id, adapter=adapter,
                engine=engine, approval_timeout=approval_timeout,
                permission_mode=permission_mode, diff_snapshots=diff_snapshots_enabled,
                image_attachments=image_attachments_enabled, governed_context=governed_context_enabled,
                streaming=streaming_enabled, policy_snapshot=snapshot,
                approval_recheck=self._driven_approval_recheck,
                writer_claim_binding=writer_claim_binding,
            )
            if writer_claim is not None:
                session.set_writer_claim(writer_claim.claim_id)
                child_denial = self._track_current_adapter_child(session)
                if child_denial is not None:
                    raise RuntimeError("persistent vendor child tracking failed")
            if not direct_claude_transport:
                adapter.on_approval(session.on_approval)
            if not self._bind_delta_stream(session):
                raise RuntimeError("streaming adapter callback unavailable")
            if not direct_claude_transport:
                if not self._bind_approval_broker(session) and self._adapter_factory is None:
                    raise _ApprovalBrokerUnavailable("production adapter approval broker unavailable")
                if not self._bind_audit_gate(session) and self._adapter_factory is None:
                    raise _ApprovalBrokerUnavailable("production adapter audit gate unavailable")
                if not self._bind_workflow_services(session) and self._adapter_factory is None:
                    raise _ApprovalBrokerUnavailable("production adapter workflow services unavailable")
                if not self._bind_mutation_guard(session, snapshot) and self._adapter_factory is None:
                    raise _MutationInterceptionUnavailable("production adapter mutation guard unavailable")
            # Register the live conversation before any post-record action so compensating finalization
            # can close both C1 and T5. Vendor open already succeeded pre-record; local opens below.
            with self._driven_lock:
                self._driven[agent_run_id] = session
            if vendor_preopened:
                if engine == "codex":
                    self._register_codex_policy_gate(adapter, snapshot, agent_run_id, session_id)
                if buffered_recorder is None:
                    raise RuntimeError("vendor preflight recorder missing")
                buffered_recorder.flush_to(self._make_recorder(agent_run_id))
            elif self._adapter_factory is not None:
                # Injected adapters may expose either the legacy local seam or the production open contract.
                starter = getattr(adapter, "start_session", None)
                if callable(starter):
                    starter(cwd=str(self.workspace_root), profile=effective)
                else:
                    adapter.open(effective, snapshot)
            else:
                adapter.open(effective, snapshot)
            if continuation_session_id is not None:
                from ... import session_records

                if not session_records.session_reopen(session_id):
                    raise RuntimeError("continuation reopen bookkeeping failed")
            launched = self._launch_driven_turn(
                session, str(prompt), adapter_prompt=adapter_prompt, materialized=materialized,
                adapter_prompt_is_final=adapter_prompt is not None, owned_claim=writer_claim,
                attachments_prepared=attachments_prepared,
                client_request_id=client_request_id,
                # The receipt was already claimed above, with C1 and T5. Claiming again here would
                # make this request refuse its own first turn as an in-progress duplicate.
                receipt_claimed=True,
            )
            if launched.get("status") != "OK":
                raise RuntimeError(str(launched.get("code") or "turn launch refused"))
        except Exception as error:  # noqa: BLE001 -- a post-insert startup failure must not dangle the run
            error_type = type(error).__name__
            self.log(f"driven session start failed ({agent_run_id}): {error_type}")
            termination_proven = adapter is None
            if adapter is not None:
                self._clear_adapter_attachments(adapter)
                termination_proven = self._kill_adapter_proven(adapter)
                if not termination_proven:
                    self.log(f"driven startup cleanup unproven ({agent_run_id})")
                self._cleanup_vendor_runtime(adapter)
            registered = self._get_driven(agent_run_id) is not None
            self._finalize_driven(agent_run_id, "failed", {
                "status": "FAILED", "error_code": "ERROR_SESSION_START", "fatal": True,
            }, termination_proven=termination_proven)
            session_receipts.settle(
                client_request_id, state="terminal", session_id=session_id,
                agent_run_id=agent_run_id, response_code="ERROR_SESSION_START",
            )
            released = registered or writer_claim is None or self._release_claim(
                writer_claim.claim_id, termination_proven=termination_proven,
            )
            interception_failed = isinstance(error, (_MutationInterceptionUnavailable, _ApprovalBrokerUnavailable))
            broker_failed = isinstance(error, _ApprovalBrokerUnavailable)
            if not termination_proven or not released or self._writer_lease.recovery_required:
                return {
                    **self._writer_lease.recovery_denial(), "agent_run_id": agent_run_id,
                    "session_id": session_id, "engine": engine,
                    **({"resumed_from": continuation_run_id, "profile_hash": profile_hash}
                       if continuation_run_id else {}),
                }
            return {"status": "DENIED" if interception_failed else "ERROR",
                    "code": "DENIED_WORKSPACE_RECOVERY_REQUIRED" if interception_failed else "ERROR_SESSION_START",
                    "agent_run_id": agent_run_id,
                    "session_id": session_id, "engine": engine, "message": "adapter failed to start",
                    **({"resumed_from": continuation_run_id, "profile_hash": profile_hash}
                       if continuation_run_id else {}),
                    "required_action": (
                        "repair the production adapter approval broker before retrying"
                        if broker_failed else
                        "repair the production adapter mutation interception before retrying"
                        if interception_failed else
                        "the driven session failed to start; the run was finalized failed"
                    )}
        # The request reached its accepted outcome: settle the claim so a later retry replays this
        # state instead of blocking on an in-progress claim forever.
        session_receipts.settle(
            client_request_id, state="accepted", session_id=session_id, agent_run_id=agent_run_id,
            response_code="OK",
        )
        return {
            "status": "OK", "session_id": session_id, "agent_run_id": agent_run_id, "engine": engine,
            "workspace_root": str(self.workspace_root), "profile": self._public_effective_profile(effective),
            "profile_hash": profile_hash, "turn_state": TURN_RUNNING,
            **({"client_request_id": client_request_id} if client_request_id else {}),
            **({"provider_target_id": target["id"]} if target is not None else {}),
            **({
                "resumed_from": continuation_run_id,
                "transcript_seeded": True,
                "resume_fidelity": "reduced",
                "omitted_message_count": resume_metadata.get("omitted_message_count", 0) if resume_metadata else 0,
            } if continuation_run_id else {}),
        }

