"""SupervisorSessionBindingsPart implementation fragment."""

from __future__ import annotations

from . import readiness
from ..supervisor_core import (
    Mapping,
    MaterializedTurn,
    WorkflowServiceError,
    _GENERATION_PROGRESS_MAX,
    _GENERATION_PROGRESS_STRIDE,
    _SOURCE_WRITER_MODES,
    hashlib,
    policy,
    validate_workflow_input,
    validate_workflow_relaunch_intent,
    workflow_relaunch_intent_sha256,
)


class SupervisorSessionBindingsPart:
    def _writer_apply_recovery_factory(
        self,
        binding: WriterClaimBinding,
    ) -> Callable[[], Callable[[Mapping[str, Any] | None], bool] | None]:
        """Snapshot the post-guard claim once; delayed callbacks can never journal a later claim."""

        def factory() -> Callable[[Mapping[str, Any] | None], bool] | None:
            claim_id = binding.current()
            if claim_id is None:
                return None

            def persist(state: Mapping[str, Any] | None, captured: str = claim_id) -> bool:
                return self._writer_lease.set_apply_recovery(captured, state)

            return persist

        return factory

    def _track_current_adapter_child(self, session: DrivenSession) -> dict[str, Any] | None:
        """Attach an already-running persistent vendor child to the session's current writer claim."""

        claim_id = session.writer_claim_token
        if claim_id is None:
            return None
        child = getattr(session.adapter, "_child", None)
        if child is None:
            return None
        pid = getattr(child, "pid", None)
        try:
            self._writer_lease.begin_spawn(claim_id)
            self._writer_lease.track_spawned_child(claim_id, pid)
        except Exception:  # noqa: BLE001 -- the durable marker already records recovery-required
            self._writer_lease.require_recovery("persistent vendor child could not attach to the current claim")
            return self._writer_lease.recovery_denial()
        return None

    def _bind_mutation_guard(self, session: DrivenSession, snapshot: policy.PolicySnapshot) -> bool:
        setter = getattr(session.adapter, "set_mutation_guard", None)
        if not callable(setter):
            return False
        try:
            setter(lambda action, s=session, snap=snapshot: self._guard_session_mutation(s, snap, action))
        except Exception:
            return False
        return True

    def _bind_approval_broker(self, session: DrivenSession) -> bool:
        setter = getattr(session.adapter, "set_approval_broker", None)
        if not callable(setter):
            return False
        try:
            setter(lambda request, s=session: self._broker_adapter_approval(s, request))
        except Exception:
            return False
        return True

    def _bind_audit_gate(self, session: DrivenSession) -> bool:
        """Bind Claude's pre-execution Audit Output gate without affecting other engines."""

        if session.engine != "claude":
            return True
        setter = getattr(session.adapter, "set_audit_gate", None)
        if not callable(setter):
            return False
        try:
            setter(lambda request, s=session: self._audit_adapter_approval(s, request))
        except Exception:
            return False
        return True

    @staticmethod
    def _context_manifest_inputs(
        snapshot: policy.PolicySnapshot,
        materialized: MaterializedTurn | None = None,
        *,
        ordered_payload_ids: tuple[str, ...] = (),
        ordered_revision_ids: tuple[str, ...] = (),
    ) -> dict[str, Any]:
        """Build the frozen root-owned inputs that the Claude adapter expands into query configuration."""

        artifacts = materialized or MaterializedTurn()
        artifact_hashes = [
            str(item["sha256"])
            for item in (*artifacts.attachments, *artifacts.context_refs)
        ]
        snapshot_bytes = policy.snapshot_to_json(snapshot).encode("utf-8")
        return {
            "ordered_payload_ids": list(ordered_payload_ids),
            "ordered_revision_ids": list(ordered_revision_ids),
            "artifact_hashes": artifact_hashes,
            "policy_snapshot_sha256": hashlib.sha256(snapshot_bytes).hexdigest(),
        }

    def _bind_context_manifest(
        self,
        adapter: Any,
        snapshot: policy.PolicySnapshot,
        materialized: MaterializedTurn | None,
        *,
        required: bool,
        ordered_payload_ids: tuple[str, ...] = (),
        ordered_revision_ids: tuple[str, ...] = (),
    ) -> bool:
        """Bind the exact context-manifest inputs before any Claude Query can be created."""

        setter = getattr(adapter, "bind_context_manifest", None)
        if not callable(setter):
            return not required
        try:
            setter(self._context_manifest_inputs(
                snapshot,
                materialized,
                ordered_payload_ids=ordered_payload_ids,
                ordered_revision_ids=ordered_revision_ids,
            ))
        except Exception:
            return False
        return True

    def _bind_workflow_services(self, session: DrivenSession) -> bool:
        """Bind committed workflow projection and frozen-policy authorization for Claude."""

        if session.engine != "claude":
            return True
        stream_setter = getattr(session.adapter, "on_workflow", None)
        authorizer_setter = getattr(session.adapter, "set_workflow_authorizer", None)
        if not callable(stream_setter) or not callable(authorizer_setter):
            return False
        try:
            stream_setter(lambda occurrence, s=session: self._record_workflow_projection(s, occurrence))
            authorizer_setter(lambda request, s=session: self._authorize_workflow(s, request))
        except Exception:
            return False
        return True

    def _record_workflow_projection(
        self,
        session: DrivenSession,
        occurrence: Mapping[str, Any],
    ) -> dict[str, Any]:
        """Commit one ModelIO-backed workflow event before exposing its detached live projection."""

        clean = dict(occurrence)
        source_kind = clean.pop("projection_kind", None)
        if not isinstance(source_kind, str):
            session.update_workflow(clean)
            return clean
        source_model_io_id = clean.get("last_event_model_io_id")
        if not isinstance(source_model_io_id, str):
            raise WorkflowServiceError("DENIED_WORKFLOW_EVENT_INVALID", "last_event_model_io_id")
        pending = session.workflow_relaunch_snapshot()
        relaunch_lineage: dict[str, Any] = {}
        relaunch_intent_sha256: str | None = None
        if pending is not None:
            intent = pending.get("intent")
            if not isinstance(intent, Mapping):
                raise WorkflowServiceError("DENIED_MODEL_IO_REPLAY_MISMATCH", "workflow.relaunch_intent")
            relaunch_intent_sha256 = workflow_relaunch_intent_sha256(intent)
            if source_kind == "launching":
                prepared = session.prepare_workflow_relaunch_lineage(
                    clean,
                    source_kind=source_kind,
                    intent_sha256=relaunch_intent_sha256,
                )
                if prepared is None:
                    raise WorkflowServiceError("DENIED_MODEL_IO_REPLAY_MISMATCH", "workflow.relaunch_occurrence")
                relaunch_lineage = prepared
        ack = self._workflow_journal.record(
            session_id=session.session_id,
            agent_run_id=session.agent_run_id,
            source_model_io_id=source_model_io_id,
            source_kind=source_kind,
            state=str(clean.get("state")),
            workflow_id=None if source_kind == "launching" else str(clean.get("workflow_id")),
            tool_use_id=clean.get("tool_use_id") if isinstance(clean.get("tool_use_id"), str) else None,
            provider_task_id=clean.get("provider_task_id") if isinstance(clean.get("provider_task_id"), str) else None,
            provider_run_id=clean.get("provider_run_id") if isinstance(clean.get("provider_run_id"), str) else None,
            control_confidence=str(clean.get("control_confidence") or "owning_query"),
            stop_state="accepted" if source_kind in {"stop_accepted", "probe_stop_accepted"} else "not_requested",
            **relaunch_lineage,
        )
        projected = {
            **clean,
            **relaunch_lineage,
            "workflow_id": ack["workflow_id"],
            "event_id": ack["event_id"],
            "sequence_no": ack["sequence_no"],
            "schema": ack["projection"]["schema"],
        }
        if pending is not None:
            projected = session.correlate_workflow_relaunch(
                projected,
                source_kind=source_kind,
                intent_sha256=str(relaunch_intent_sha256),
            )
            if projected is None:
                raise WorkflowServiceError("DENIED_MODEL_IO_REPLAY_MISMATCH", "workflow.relaunch_occurrence")
        session.update_workflow(projected)
        return projected

    def _authorize_workflow(self, session: DrivenSession, request: Any) -> dict[str, Any]:
        """Route nested Workflow callbacks through the frozen policy, approval broker, and writer lease."""

        if not isinstance(request, Mapping) or session.policy_snapshot is None:
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_POLICY", "decision": "deny"}
        required = {"name", "input", "call_id", "phase", "turn_id", "original_model_io_id"}
        if set(request) != required or request.get("name") != "Workflow" or not isinstance(request.get("input"), Mapping):
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_POLICY", "decision": "deny"}
        if request.get("phase") not in {"canUseTool", "PreToolUse"}:
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_POLICY", "decision": "deny"}
        if any(not isinstance(request.get(field), str) or not request.get(field) for field in ("call_id", "turn_id", "original_model_io_id")):
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_POLICY", "decision": "deny"}
        pending = session.workflow_relaunch_snapshot()
        if pending is not None:
            intent = pending.get("intent")
            active_turn_id = getattr(session.adapter, "active_turn_id", None)
            try:
                clean_intent = validate_workflow_relaunch_intent(intent)
                clean_input = validate_workflow_input(request["input"])
            except WorkflowServiceError:
                return {"status": "DENIED", "code": "DENIED_MODEL_IO_REPLAY_MISMATCH", "decision": "deny"}
            if active_turn_id != request["turn_id"] or clean_input != clean_intent["expected_input"]:
                return {"status": "DENIED", "code": "DENIED_MODEL_IO_REPLAY_MISMATCH", "decision": "deny"}
        action = policy.RequestedAction(
            policy.Actor("claude", session.session_id, 0, str(request["turn_id"])),
            "spawn",
            targets=(str(self.workspace_root),),
            command="Workflow",
            raw={"cwd": str(self.workspace_root), "tool": "Workflow"},
        )
        try:
            decision = session.policy_snapshot.decide(action, 0)
        except Exception:
            return {"status": "DENIED", "code": "ERROR_TOOL_POLICY", "decision": "deny"}
        if decision.result == policy.DENY:
            return {
                "status": "DENIED",
                "code": decision.invariant_id or decision.rule_id or "DENIED_WORKFLOW_POLICY",
                "decision": "deny",
            }
        if decision.result == policy.ASK:
            broker = self._broker_adapter_approval(session, {
                "correlation_id": decision.correlation_hash,
                "request_type": "tool_approval",
                "summary": "Launch Claude Workflow",
                "body": {
                    "tool": "Workflow",
                    "call_id": request["call_id"],
                    "phase": request["phase"],
                    "original_model_io_id": request["original_model_io_id"],
                },
            })
            normalized = getattr(broker, "decision", broker)
            if normalized != "approved":
                code = broker.get("code") if isinstance(broker, Mapping) else "DENIED_TOOL_REJECTED"
                return {"status": "DENIED", "code": code, "decision": "deny"}
        mutation_denial = self._guard_session_mutation(session, session.policy_snapshot, action)
        if mutation_denial is not None:
            return {**mutation_denial, "decision": "deny"}
        if pending is not None and not session.authorize_workflow_relaunch_callback(
            tool_input=request["input"],
            call_id=str(request["call_id"]),
            turn_id=str(request["turn_id"]),
            source_model_io_id=str(request["original_model_io_id"]),
        ):
            return {"status": "DENIED", "code": "DENIED_MODEL_IO_REPLAY_MISMATCH", "decision": "deny"}
        return {"status": "OK", "decision": "allow"}

    def _audit_adapter_approval(self, session: DrivenSession, request: Any) -> Any:
        """Gate every Claude execute callback when the conversation explicitly enables audit mode."""

        from ..adapters import BrokerApprovalResult

        with session.lock:
            enabled = session.audit_output
        if not enabled:
            return BrokerApprovalResult("approved")
        if not readiness.domain_ready(self, "model_provider_writes"):
            return {
                "decision": "denied",
                "code": str(self._model_io_status.get("code") or "DENIED_MODEL_IO_PERSISTENCE"),
                "fatal": True,
            }
        if not isinstance(request, Mapping):
            return {"decision": "denied", "code": "DENIED_AUDIT_OUTPUT_ORIGINAL", "fatal": True}
        return self._broker_adapter_approval(session, request)

    def _bind_delta_stream(self, session: DrivenSession) -> bool:
        """Bind normalized adapter deltas only for an explicitly negotiated, proven feature."""

        if not session.streaming:
            return True
        setter = getattr(session.adapter, "on_delta", None)
        if not callable(setter):
            session.streaming = False
            return True  # optional lane fails closed without denying basic chat

        # UIX-017: a bounded, coarse generation-progress marker so a long streaming turn shows forward
        # motion in the strip without spamming the 200-entry ring per token. One marker every
        # _GENERATION_PROGRESS_STRIDE admitted deltas, hard-capped at _GENERATION_PROGRESS_MAX markers
        # per turn; the count is the sanitized parameter (EVENTS_<n>), never streamed text.
        progress_state: dict[str, int] = {"deltas": 0, "markers": 0}

        def sink(event: dict[str, Any]) -> None:
            if not isinstance(event, Mapping):
                return
            turn_id = event.get("turn_id")
            text = event.get("text")
            if isinstance(turn_id, str) and isinstance(text, str) and turn_id and text:
                cursor = session.append_delta(turn_id, text)
                progress_state["deltas"] += 1
                if (
                    progress_state["deltas"] % _GENERATION_PROGRESS_STRIDE == 0
                    and progress_state["markers"] < _GENERATION_PROGRESS_MAX
                    and cursor > 0
                ):
                    progress_state["markers"] += 1
                    self._progress_append(
                        f"turn:{session.agent_run_id}", "generation", "start",
                        f"EVENTS_{progress_state['deltas']}", 0,
                    )

        try:
            setter(sink)
        except Exception:
            session.streaming = False
            return True
        return True

    def _live_broker_approval_ids(self, *, exclude_run_ids: set[str] | None = None) -> set[str]:
        excluded = exclude_run_ids or set()
        with self._driven_lock:
            sessions = list(self._driven.values())
        live: set[str] = set()
        for session in sessions:
            if session.agent_run_id not in excluded:
                live.update(session.live_approval_ids())
        return live

    def _reconcile_approval_orphans(self, *, exclude_run_ids: set[str] | None = None) -> bool:
        try:
            self._approval_broker.reconcile_orphans(
                self._live_broker_approval_ids(exclude_run_ids=exclude_run_ids),
            )
            return True
        except Exception as error:  # noqa: BLE001 -- writer release must fail closed on DB uncertainty
            self.log(f"approval orphan reconciliation failed: {type(error).__name__}")
            self._writer_lease.require_recovery("approval orphan reconciliation did not commit")
            return False

    def _guard_session_mutation(self, session: DrivenSession, snapshot: policy.PolicySnapshot,
                                action: Any) -> dict[str, Any] | None:
        """Final adapter seam: verify a source claim or acquire Plan's first designated write claim."""

        token = session.writer_claim_token
        if session.permission_mode in _SOURCE_WRITER_MODES:
            return self._writer_lease.verify(token, agent_run_id=session.agent_run_id)
        if session.permission_mode != "plan" or not isinstance(action, policy.RequestedAction) \
                or action.verb != "file_write":
            return {
                "status": "DENIED", "code": "DENIED_WORKSPACE_RECOVERY_REQUIRED", "retryable": False,
                "required_action": "the adapter could not prove a governed Plan designated-root write",
            }
        targets = action.canonical_targets()
        if not targets or not all(
            any(policy.prefix_match(target, root) for root in snapshot.designated_write_roots)
            for target in targets
        ):
            return {
                "status": "DENIED", "code": "DENIED_WORKSPACE_RECOVERY_REQUIRED", "retryable": False,
                "required_action": "Plan writes require canonical targets inside designated roots",
            }
        if token is not None:
            return self._writer_lease.verify(token, agent_run_id=session.agent_run_id)
        claim, denial = self._acquire_writer_claim(
            "plan", session_id=session.session_id, agent_run_id=session.agent_run_id,
        )
        if denial is not None:
            return denial
        if claim is None:  # defensive: acquire returns exactly one of claim/denial
            return self._writer_lease.recovery_denial()
        session.set_writer_claim(claim.claim_id)
        return self._track_current_adapter_child(session)

    def _writer_turn_finally(self, session: DrivenSession, result: Any,
                             termination_proven: bool) -> bool:
        self._diff_snapshots.discard_run(session.agent_run_id)
        with self._approved_broker_payloads_lock:
            self._approved_broker_payloads = {
                key: value for key, value in self._approved_broker_payloads.items()
                if key[0] != session.agent_run_id
            }
        token = session.writer_claim_token
        reconciled = self._reconcile_approval_orphans(exclude_run_ids={session.agent_run_id})
        result_code = result.get("error_code") if isinstance(result, Mapping) \
            else getattr(result, "error_code", None)
        if result_code == "DENIED_WORKSPACE_RECOVERY_REQUIRED":
            if not self._writer_lease.apply_recovery_active:
                raw_paths = getattr(session.adapter, "workspace_recovery_paths", ())
                cleanup_paths = tuple(raw_paths) if isinstance(raw_paths, tuple) \
                    and all(isinstance(path, str) for path in raw_paths) else ()
                self._writer_lease.require_recovery(
                    "staged workspace mutation cleanup could not be proven",
                    cleanup_paths=cleanup_paths,
                )
        if token is None:
            return reconciled and not self._writer_lease.recovery_required
        released = self._release_claim(token, termination_proven=termination_proven and reconciled)
        if released:
            session.clear_writer_claim(token)
        return released

    # --- boot orphan-sweep (THE invariant) --------------------------------

