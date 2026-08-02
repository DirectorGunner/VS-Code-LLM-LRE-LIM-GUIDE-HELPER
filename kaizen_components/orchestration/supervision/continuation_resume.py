"""SupervisorContinuationResumePart implementation fragment."""

from __future__ import annotations

from ..supervisor_core import (
    CONTINUATION_MAX_BYTES,
    ContinuationTooLarge,
    DRIVEN_APPROVAL_TIMEOUT_DEFAULT,
    DrivenSession,
    KaizenDenied,
    WriterClaimBinding,
    _ApprovalBrokerUnavailable,
    _MutationInterceptionUnavailable,
    _Namespace,
    _SOURCE_WRITER_MODES,
    agent_runs,
    bind_model_io,
    build_continuation_prompt,
    compose_governed_prompt,
    json,
    normalize_engine,
    os,
    policy,
    read_session_client_features,
    session_receipts,
    validate_resume_metadata,
)


class SupervisorContinuationResumePart:
    def _resume_driven_conversation(
        self,
        agent_run_id: str,
        prompt: str,
        request_args: Mapping[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Continue ANY driven conversation as a NEW linked T5 under its C1 (owner decision 2026-07-11:
        no conversation dead-ends -- 'ended' is not a thing; closed/killed/legacy rows all continue).

        Eligibility (None -> the caller's standard denial): the run has a C1 link to a driven envelope;
        it is the LATEST leg (no forking older legs); that leg is TERMINAL (a live leg elsewhere means
        the conversation is not ours to touch); no live leg is registered on this daemon; the engine
        still gates drivable. Fidelity tiers, recorded honestly: a stored snapshot rehydrates VERBATIM
        (rule edits since never leak in); a legacy row without one gets a FRESH snapshot cut from
        current policy and HEALED onto the C1 only on the seeded repo/workspace binding; alternate-root
        daemons deny unattested legacy state. A vendor conversation with its persisted resume key re-attaches full vendor context;
        without one the first resumed turn is TRANSCRIPT-SEEDED (the durable chat history rides a
        context preamble). approval_timeout is not persisted. max_turns is recovered from the existing
        durable profile/point body (legacy Claude legs use the documented default)."""
        from ... import db

        run_row = db.fetch_one(
            "SELECT session_id, engine, auth_mode, permission_mode, model, reasoning_effort, "
            "requested_model, requested_reasoning_effort, profile_hash, policy_snapshot "
            "FROM agent_runs WHERE id = ? AND is_test = 0",
            (agent_run_id,),
        )
        if run_row is None or not run_row[0]:
            return None
        session_id = str(run_row[0])
        engine = normalize_engine(run_row[1])
        if not engine:
            return None
        session_row = db.fetch_one(
            "SELECT controller, state, vendor_session_root_id, policy_snapshot, auth_mode, "
            "permission_mode, profile_hash, requested_model, requested_reasoning_effort, engine "
            "FROM agent_sessions WHERE id = ? AND is_test = 0",
            (session_id,),
        )
        if session_row is None or session_row[0] != "kaizen":
            return None
        latest = db.fetch_one(
            "SELECT id FROM agent_runs WHERE session_id = ? AND is_test = 0 "
            "ORDER BY created_at DESC, id DESC LIMIT 1",
            (session_id,),
        )
        if latest is None or str(latest[0]) != agent_run_id:
            return None
        reduced = self._safe_reduce(agent_run_id)
        if reduced is None or not reduced.get("terminal"):
            return None  # a non-terminal leg is live somewhere (or dangling until the next boot sweep)
        with self._driven_lock:
            if any(live.session_id == session_id for live in self._driven.values()):
                return None
        auth_mode = str(run_row[2] or session_row[4] or "none")
        permission_mode = str(run_row[3] or session_row[5] or "plan")
        snapshot: policy.PolicySnapshot | None = None
        run_profile_hash = str(run_row[8] or "")
        run_snapshot_json = run_row[9]
        run_snapshot_present = run_snapshot_json is not None
        snapshot_json = run_snapshot_json if run_snapshot_present else session_row[3]
        c1_engine = normalize_engine(session_row[9])
        c1_mode = session_row[5]
        c1_hash = str(session_row[6] or "")
        legacy_envelope_matches = (
            engine == c1_engine
            and run_row[3] == c1_mode
            and bool(run_profile_hash)
            and run_profile_hash == c1_hash
            and (run_row[2] is None or run_row[2] == session_row[4])
            and (run_row[6] is None or run_row[6] == session_row[7])
            and (run_row[7] is None or run_row[7] == session_row[8])
        )
        snapshot_rebuilt = snapshot_json is None
        if snapshot_json is None:
            if os.path.normcase(str(self.workspace_root)) != os.path.normcase(str(self.repo_root)):
                return {
                    "status": "DENIED", "code": "DENIED_WORKSPACE_ROOT_UNATTESTED",
                    "workspace_root": str(self.workspace_root),
                    "required_action": "restart this pre-snapshot conversation only from its original seeded workspace daemon",
                }
            if not legacy_envelope_matches:
                return {
                    "status": "DENIED", "code": "DENIED_POLICY_SNAPSHOT_INVALID",
                    "required_action": "repair the legacy run/C1 profile envelope before continuing",
                }
            snapshot = self._build_session_snapshot(engine, permission_mode)
            client_features = {}
        else:
            try:
                if run_snapshot_present:
                    agent_runs._validate_policy_snapshot(
                        str(snapshot_json), run_profile_hash, engine, permission_mode,
                    )
                else:
                    agent_runs._validate_policy_snapshot(
                        str(snapshot_json), c1_hash, c1_engine, c1_mode,
                    )
                    if not legacy_envelope_matches:
                        raise ValueError("legacy T5 profile does not match its C1 snapshot")
                snapshot = policy.snapshot_from_json(str(snapshot_json))
            except (KaizenDenied, KeyError, TypeError, UnicodeError, ValueError):
                self.log(f"resume ({session_id}): stored policy snapshot invalid")
                return {
                    "status": "DENIED", "code": "DENIED_POLICY_SNAPSHOT_INVALID",
                    "required_action": "repair or restore the latest run policy snapshot before continuing",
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
        direct_claude_transport = target_resolution["direct_claude_transport"]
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
        except Exception:  # noqa: BLE001 -- unexpected materializer faults stay pre-record
            materialized, artifact_denial = None, {
                "status": "DENIED", "code": "DENIED_CONTEXT_INVALID",
                "required_action": "retry without invalid attachment or context references",
            }
        if artifact_denial is not None or materialized is None:
            if writer_claim is not None and not self._release_claim(writer_claim.claim_id):
                return self._writer_lease.recovery_denial()
            return artifact_denial or {
                "status": "DENIED", "code": "DENIED_CONTEXT_INVALID",
                "required_action": "retry without invalid attachment or context references",
            }
        if native_vendor_resume:
            adapter_prompt = compose_governed_prompt(prompt, materialized.runtime_context)
            if len(adapter_prompt.encode("utf-8")) > CONTINUATION_MAX_BYTES:
                if writer_claim is not None and not self._release_claim(writer_claim.claim_id):
                    return self._writer_lease.recovery_denial()
                return {
                    "status": "DENIED", "code": "DENIED_CONTEXT_TOO_LARGE", "field": "prompt",
                    "limit_bytes": CONTINUATION_MAX_BYTES,
                    "required_action": "reduce the prompt or current governed context before retrying",
                }
            resume_fidelity = "full"
            omitted_message_count = 0
            retained_payload_ids: tuple[str, ...] = ()
            retained_revision_ids: tuple[str, ...] = ()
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
                    "required_action": "reduce the prompt or current governed context before retrying",
                }
            adapter_prompt = continuation.adapter_prompt
            resume_fidelity = "reduced"
            omitted_message_count = continuation.omitted_message_count
            retained_payload_ids, retained_revision_ids = self._retained_context_ids(
                history, continuation.retained_message_count,
            )
        resume_metadata = validate_resume_metadata({
            "resume_fidelity": resume_fidelity,
            "omitted_message_count": omitted_message_count,
            "expired_artifacts": list(history.expired_artifacts),
        })
        if snapshot_rebuilt:
            try:
                from ... import session_records

                session_records.set_policy_snapshot(session_id, policy.snapshot_to_json(snapshot))
            except Exception as error:  # noqa: BLE001 -- healing is best-effort; the resume proceeds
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

        adapter: Any = None
        buffered_recorder: _BufferedRecorder | None = None
        vendor_preopened = engine == "codex"
        client_request_id = (request_args or {}).get("client_request_id")
        intent_id: str | None = None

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
                    self.log(f"resume intent discard failed ({session_id}): {type(error).__name__}")

        if vendor_preopened:
            # ARC-068 phase one. The receipt CANNOT move above the preflight -- it commits with the
            # new linked T5 below, and that record does not exist until the conversation has been
            # rebuilt around the child this preflight opens. So the FACT of the request moves instead:
            # a daemon that dies between the spawn and the claim leaves an intent with no receipt,
            # which a retry is refused against rather than opening a second Codex child.
            try:
                intent_id = session_receipts.open_intent(
                    operation="session/turn",
                    client_request_id=client_request_id,
                    request_sha256=session_receipts.turn_request_sha256(agent_run_id, prompt),
                    daemon_nonce=self.nonce,
                    is_test=False,
                )
            except Exception as error:  # noqa: BLE001 -- nothing external has started yet
                released = writer_claim is None or self._release_claim(
                    writer_claim.claim_id, termination_proven=True,
                )
                if not released:
                    return self._writer_lease.recovery_denial()
                if isinstance(error, KaizenDenied):
                    return error.payload()
                self.log(f"resume intent record failed ({session_id}): {type(error).__name__}")
                return {"status": "ERROR", "code": "ERROR_SESSION_RECORD", "session_id": session_id,
                        "required_action": "repair the agent-run record plane before retrying"}
            preflight = self._vendor_preflight(
                engine, effective, snapshot, approval_timeout, requested_model, requested_reasoning_effort,
                writer_claim_binding,
                expected_command_sha256=(
                    provider_target.get("_command_sha256") if provider_target is not None else None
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
                self.log(f"resume intent child binding failed ({session_id}): {type(error).__name__}")
            if not transcript_seeded:
                try:
                    adapter.adopt_vendor_session(vendor_root)
                except Exception as error:  # noqa: BLE001 -- refuse cleanly, reap the preflight child
                    self.log(f"resume adopt failed ({session_id}): {type(error).__name__}")
                    self._clear_adapter_attachments(adapter)
                    termination_proven = self._kill_adapter_proven(adapter)
                    self._cleanup_vendor_runtime(adapter)
                    close_intent(termination_proven)
                    released = writer_claim is None or self._release_claim(
                        writer_claim.claim_id, termination_proven=termination_proven,
                    )
                    if not termination_proven or not released:
                        return self._writer_lease.recovery_denial()
                    return {"status": "ERROR", "code": "ERROR_SESSION_RESUME", "agent_run_id": agent_run_id,
                            "required_action": "the conversation could not re-attach its vendor session; start a new conversation"}

        attachments_prepared = False
        if adapter is not None:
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

        # NEW linked T5 under the SAME C1 (the observed linked-run pattern, adopted for driven legs).
        try:
            run_payload: dict[str, Any] = {"agent_type": "other", "surface": "app-server",
                                           "session_id": session_id, "engine": engine,
                                           "auth_mode": auth_mode, "permission_mode": permission_mode,
                                           "profile_hash": profile_hash}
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
                summary=f"driven {engine} run (resumed leg)", body="", task_id=None,
                agent_type="other", surface="app-server", test=False,
            )
            # ARC-068: rehydrating a restart-orphaned conversation is still one client session/turn, so
            # its receipt claim commits in the SAME transaction as the new linked T5 -- the initial
            # authoritative record effect of this request. The digest is keyed on the run id the CLIENT
            # asked for, not the successor minted here, so the client's own retry replays cleanly.
            def open_linked_run(conn: Any) -> tuple[str, str]:
                return session_id, agent_runs.agent_run_start_conn(
                    conn, run_ns,
                    _trusted_policy_snapshot=snapshot,
                    _trusted_client_features=client_features,
                    _trusted_profile_continuation=self._is_profile_continuation_snapshot(snapshot_json),
                )["id"]

            claimed = session_receipts.claim(
                operation="session/turn",
                client_request_id=client_request_id,
                request_sha256=session_receipts.turn_request_sha256(agent_run_id, prompt),
                effect=open_linked_run,
                is_test=False,
                intent_id=intent_id,
            )
            if claimed["disposition"] == "replay":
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
                return {"status": "OK", "replayed": True, "session_id": claimed["session_id"],
                        "agent_run_id": claimed["agent_run_id"], "resumed_from": agent_run_id,
                        "client_request_id": claimed["client_request_id"],
                        "receipt_state": claimed["state"]}
            new_run_id = str(claimed["agent_run_id"])
        except Exception as error:  # noqa: BLE001 -- no preflight child may survive a record failure
            termination_proven = adapter is None
            if adapter is not None:
                self._clear_adapter_attachments(adapter)
                termination_proven = self._kill_adapter_proven(adapter)
                self._cleanup_vendor_runtime(adapter)
            close_intent(termination_proven)
            released = writer_claim is None or self._release_claim(
                writer_claim.claim_id, termination_proven=termination_proven,
            )
            self.log(f"resume run record failed ({session_id}): {type(error).__name__}")
            if not termination_proven or not released:
                return self._writer_lease.recovery_denial()
            # The catch stays broad so the reaping above is unconditional, but a structured denial keeps
            # its OWN code: session_receipts.claim refuses a duplicate still in flight and a changed
            # request under a reused id, and a client told ERROR_SESSION_RECORD cannot tell either from
            # a real record fault. Cleanup first, then the denial -- session_start.py:369-377.
            if isinstance(error, KaizenDenied):
                return error.payload()
            return {"status": "ERROR", "code": "ERROR_SESSION_RECORD", "session_id": session_id,
                    "required_action": "repair the agent-run record plane before retrying"}

        try:
            if writer_claim is not None:
                writer_claim = self._writer_lease.promote(
                    writer_claim.claim_id, session_id=session_id, agent_run_id=new_run_id,
                )
            self._record_ownership(new_run_id)
            if not self._emit_profile_event(
                new_run_id, requested, effective, profile_hash,
                resume_metadata=resume_metadata,
            ) and engine in ("claude", "local_llm"):
                raise RuntimeError("mandatory resume profile unavailable")
            if adapter is None:
                adapter_kwargs: dict[str, Any] = {"engine_name": engine, "model": eff_model,
                                                  "approval_timeout": approval_timeout}
                if provider_target is not None:
                    adapter_kwargs["provider_target_id"] = provider_target["id"]
                    adapter_kwargs["transport_id"] = provider_target["transport_id"]
                    adapter_kwargs["_command_sha256"] = provider_target.get("_command_sha256")
                if local_provider is not None:
                    adapter_kwargs["chat_provider"] = local_provider
                if engine == "local_llm":
                    adapter_kwargs["backend_flags"] = dict(local_backend_flags or {})
                    adapter_kwargs["reasoning_effort"] = reasoning_effort
                if max_turns is not None:
                    adapter_kwargs["max_turns"] = max_turns
                adapter = self._build_driven_adapter(
                    new_run_id, adapter_kwargs, snapshot=snapshot,
                    writer_claim_binding=writer_claim_binding,
                )
            adapter.bind_session(session_id)
            bind_model_io(
                adapter,
                self._model_io_store,
                agent_run_id=new_run_id,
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
                session_id=session_id, agent_run_id=new_run_id, adapter=adapter,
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
            with self._driven_lock:
                self._driven[new_run_id] = session
            if vendor_preopened:
                if engine == "codex":
                    self._register_codex_policy_gate(adapter, snapshot, new_run_id, session_id)
                if buffered_recorder is None:
                    raise RuntimeError("vendor preflight recorder missing")
                buffered_recorder.flush_to(self._make_recorder(new_run_id))
            elif self._adapter_factory is not None:
                starter = getattr(adapter, "start_session", None)
                if callable(starter):
                    starter(cwd=str(self.workspace_root), profile=effective)
                else:
                    adapter.open(effective, snapshot)
            else:
                adapter.open(effective, snapshot)
            # Reopen before the worker can finalize. This bookkeeping is required: a synchronous fatal
            # turn must close the C1 *after* reopen, never race with a later best-effort reopen to `open`.
            from ... import session_records

            if not session_records.session_reopen(session_id):
                raise RuntimeError("resume reopen bookkeeping failed")
            launched = self._launch_driven_turn(
                session, prompt, adapter_prompt=adapter_prompt, materialized=materialized,
                adapter_prompt_is_final=True, owned_claim=writer_claim,
                attachments_prepared=attachments_prepared,
                client_request_id=client_request_id,
                receipt_claimed=True,
            )
            if launched.get("status") != "OK":
                raise RuntimeError(str(launched.get("code") or "turn launch refused"))
        except Exception as error:  # noqa: BLE001 -- a post-insert resume failure must not dangle the run
            self.log(f"resume startup failed ({new_run_id}): {type(error).__name__}")
            termination_proven = adapter is None
            if adapter is not None:
                self._clear_adapter_attachments(adapter)
                termination_proven = self._kill_adapter_proven(adapter)
                self._cleanup_vendor_runtime(adapter)
            registered = self._get_driven(new_run_id) is not None
            self._finalize_driven(new_run_id, "failed", {
                "status": "FAILED", "error_code": "ERROR_SESSION_RESUME", "fatal": True,
            }, termination_proven=termination_proven)
            session_receipts.settle(
                client_request_id, state="terminal",
                session_id=session_id, agent_run_id=new_run_id, response_code="ERROR_SESSION_RESUME",
            )
            released = registered or writer_claim is None or self._release_claim(
                writer_claim.claim_id, termination_proven=termination_proven,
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
                    "resumed_from": agent_run_id,
                    "session_id": session_id,
                    "turn_state": session.turn_state,
                    "required_action": (
                        "repair the production adapter approval broker before retrying"
                        if broker_failed else
                        "repair the production adapter mutation interception before retrying"
                        if interception_failed else
                        "the conversation failed to resume; start a new conversation"
                    )}
        # The resumed request reached its accepted outcome: settle so a later retry replays this state
        # instead of blocking forever on an in-progress claim.
        session_receipts.settle(
            client_request_id, state="accepted",
            session_id=session_id, agent_run_id=new_run_id, response_code="OK",
        )
        self.log(
            f"resumed driven conversation {session_id}: {agent_run_id} -> {new_run_id}"
            + (" (transcript-seeded)" if transcript_seeded else "")
            + (" (snapshot healed)" if snapshot_rebuilt else "")
        )
        return {"status": "OK", "session_id": session_id, "agent_run_id": new_run_id,
                "resumed_from": agent_run_id, "engine": engine,
                "workspace_root": str(self.workspace_root), "profile": self._public_effective_profile(effective),
                "profile_hash": profile_hash, "turn_state": session.turn_state,
                **({"client_request_id": client_request_id} if client_request_id else {}),
                "transcript_seeded": transcript_seeded,
                "resume_fidelity": resume_fidelity,
                "omitted_message_count": omitted_message_count}
