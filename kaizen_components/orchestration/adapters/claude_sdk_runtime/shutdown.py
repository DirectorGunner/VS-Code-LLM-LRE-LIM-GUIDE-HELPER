"""Bounded ClaudeSdkAdapter implementation fragment."""

from __future__ import annotations

from ..claude_sdk_support import (
    DENIED_WORKSPACE_RECOVERY_REQUIRED,
    WORKER_DIED,
    ClaudeSdkAdapterError,
    Mapping,
    TurnResult,
    WorkerProtocolError,
    WorkspaceProposalExecutor,
    _CLOSE_TIMEOUT_SECONDS,
    _REQUEST_TIMEOUT_SECONDS,
    _public_value,
    copy,
)


class ClaudeSdkAdapterShutdownPart:

    def close(self) -> Mapping[str, Any]:
        """Close the worker fail-closed, reporting status, code, and termination proof."""
        tools_proven = self._cancel_gateway_tools()
        if not tools_proven:
            self._closed = True
            worker_proven = self._kill_tree()
            self._disconnect_workflows()
            return {
                "status": "ERROR",
                "closed": True,
                "code": DENIED_WORKSPACE_RECOVERY_REQUIRED,
                "termination_proven": tools_proven and worker_proven,
            }
        if self.active_turn_id is not None:
            return {"status": "DENIED", "code": "DENIED_SESSION_NOT_IDLE", "termination_proven": True}
        with self._state_lock:
            staged_relaunch = self._workflow_relaunch_stage
            if isinstance(staged_relaunch, Mapping) and not isinstance(staged_relaunch.get("prepared"), Mapping):
                return {"status": "DENIED", "code": "DENIED_SESSION_NOT_IDLE", "termination_proven": True}
            self._workflow_relaunch_stage = None
        if isinstance(staged_relaunch, Mapping) and not self._settle_workflow_relaunch_stage(staged_relaunch):
            self.kill()
            return {
                "status": "ERROR",
                "closed": True,
                "code": DENIED_WORKSPACE_RECOVERY_REQUIRED,
                "termination_proven": False,
            }
        if self._child is None:
            self._closed = True
            proven = self._close_gateway()
            self._disconnect_workflows()
            return {"status": "OK" if proven else "ERROR", "closed": True,
                    "termination_proven": proven}
        prepared: dict[str, Any] | None = None
        control_clean = False
        try:
            prepared = self._prepare_outbound("control_request", {"op": "session.close"})
            response = self._request(
                "session.close",
                session_id=self._worker_session_id,
                body={"journal_id": prepared["journal_id"]},
                timeout=_public_value("_CLOSE_TIMEOUT_SECONDS", _CLOSE_TIMEOUT_SECONDS),
            )
            prepared["ack"] = self._transition_outbound(prepared["ack"], "accepted")
            if self._take_inbound_journal(response.get("journal_id")) != {"op": "session.close", "closed": True}:
                raise WorkerProtocolError(field="control_result")
            self._transition_outbound(prepared["ack"], "committed")
            prepared = None
            control_clean = True
        except Exception as error:
            self._logger(
                "Claude session close control failed "
                f"type={type(error).__name__} "
                f"code={getattr(error, 'code', 'none')} "
                f"field={getattr(error, 'field', 'none')}"
            )
            if prepared is not None:
                self._mark_outbound_uncertain(prepared["ack"])
        with self._state_lock:
            self._closed = True
        self._worker_client.finish_close()
        proven = self._wait_or_kill(_public_value("_CLOSE_TIMEOUT_SECONDS", _CLOSE_TIMEOUT_SECONDS))
        proven = self._close_gateway() and proven
        self._disconnect_workflows()
        result = {"status": "OK" if proven and control_clean else "ERROR", "closed": True,
                  "termination_proven": proven}
        if not proven:
            result["code"] = DENIED_WORKSPACE_RECOVERY_REQUIRED
        elif not control_clean:
            result["code"] = WORKER_DIED
        return result

    def _supervisor_stopping(self) -> bool:
        """True when the owning supervisor is tearing down (fix glue-shutdown / PART B #3).

        The kill path consults this to SKIP the record-plane relaunch-stage/turn settlement transitions during
        shutdown: those writes must never delay teardown. A skipped settlement leaves the stage UNPROVEN (its
        durable recovery marker is retained), never falsely proven. A raising predicate is treated as not-stopping."""
        predicate = self._stop_condition
        if predicate is None:
            return False
        try:
            return bool(predicate())
        except Exception:  # noqa: BLE001 -- a broken stop predicate must not derail teardown; settle as before
            return False

    def kill(self) -> Mapping[str, Any]:
        """Force terminal teardown and report whether gateway and worker termination were proven."""
        with self._state_lock:
            self._closed = True
            staged_relaunch = self._workflow_relaunch_stage
            active_relaunch = self._workflow_relaunch_active
            active_turn = self._active_turn
            self._workflow_relaunch_stage = None
            self._workflow_relaunch_active = None
        self._worker_client.finish_close()
        # fix glue-shutdown / PART B #3: during shutdown, skip the record-plane relaunch-stage settlement (its
        # _transition_outbound write can delay teardown). The stage stays UNPROVEN (retained for recovery), never
        # falsely proven, so worker/gateway termination proof below still drives the honest overall result.
        stopping = self._supervisor_stopping()
        if stopping:
            relaunch_proven = not isinstance(staged_relaunch, Mapping)
        else:
            relaunch_proven = not isinstance(staged_relaunch, Mapping) \
                or self._settle_workflow_relaunch_stage(staged_relaunch)
        if isinstance(active_relaunch, Mapping):
            if active_relaunch.get("state") != "failed":
                self._fail_workflow_relaunch_stage(active_relaunch, WORKER_DIED)
            if active_relaunch.get("intent_accepted") is not True:
                if stopping:
                    relaunch_proven = False
                else:
                    relaunch_proven = self._settle_workflow_relaunch_stage(active_relaunch) and relaunch_proven
        if isinstance(active_turn, str) and not stopping:
            try:
                self._settle_turn_outbound(active_turn, "uncertain")
            except ClaudeSdkAdapterError:
                relaunch_proven = False
        elif isinstance(active_turn, str):
            relaunch_proven = False
        tools_proven = self._cancel_gateway_tools()
        worker_proven = self._kill_tree()
        gateway_proven = self._close_gateway() if tools_proven else False
        proven = relaunch_proven and tools_proven and worker_proven and gateway_proven
        with self._state_lock:
            self._fatal_code = WORKER_DIED
            if self._active_turn is not None and self._turn_result is None:
                self._turn_result = TurnResult("CANCELED", vendor_turn_id=self._active_turn,
                                               error_code=WORKER_DIED, fatal=True)
            self._turn_done.set()
        self._disconnect_workflows()
        return {"status": "OK" if proven else "ERROR", "killed": True, "termination_proven": proven}

    def _disconnect_workflows(self) -> None:
        """Publish control-loss projections once the sole owning Query is gone."""

        with self._state_lock:
            changed = self._workflow_projection.disconnect()
        for occurrence in changed:
            self._publish_workflow(occurrence)

    def _cancel_gateway_tools(self) -> bool:
        gateway = self._gateway
        cancel = getattr(gateway, "cancel_active_processes", None)
        if not callable(cancel):
            return self._tool_termination_proven
        try:
            outcome = cancel(_public_value("_CLOSE_TIMEOUT_SECONDS", _CLOSE_TIMEOUT_SECONDS))
            proven = isinstance(outcome, Mapping) and outcome.get("termination_proven") is True
        except Exception:
            proven = False
        with self._state_lock:
            self._tool_termination_proven = self._tool_termination_proven and proven
            return self._tool_termination_proven

    def _close_gateway(self) -> bool:
        close = getattr(self._gateway, "close", None)
        if not callable(close):
            return True
        try:
            return close() is True
        except Exception:
            return False

    def on_approval(self, callback: Callable[[dict[str, Any]], str]) -> None:
        self._approval_cb = callback

    def on_delta(self, callback: Callable[[dict[str, Any]], None]) -> None:
        self._delta_cb = callback

    def set_mutation_guard(self, callback: MutationGuard | None) -> None:
        self._mutation_guard = callback
        if self._gateway is not None and hasattr(self._gateway, "set_mutation_guard"):
            self._gateway.set_mutation_guard(callback)

    def set_approval_broker(self, callback: ApprovalBrokerCallback | None) -> None:
        self._approval_broker_cb = callback
        if self._gateway is not None and hasattr(self._gateway, "set_approval_broker"):
            self._gateway.set_approval_broker(callback)

    def set_audit_gate(self, callback: ApprovalBrokerCallback | None) -> None:
        """Bind the optional per-conversation Audit Output gate; ``None`` executes the committed original input."""

        self._audit_gate = callback

    def _make_gateway(self, snapshot: Any) -> Any:
        if self._gateway_factory is not None:
            gateway = self._gateway_factory(
                workspace_root=self._workspace_root, policy_snapshot=snapshot, spawner=self._spawner,
                approval_timeout=self._approval_timeout,
            )
        else:
            try:
                from ...tool_gateway import ToolGateway

                if snapshot is None or not hasattr(snapshot, "build_engine"):
                    return None
                engine = snapshot.build_engine()

                gateway = ToolGateway(
                    self._workspace_root,
                    decide=lambda action, epoch, authority=engine: authority.decide(action, current_epoch=epoch),
                    approval_broker=lambda request: self._approval_broker_cb(request)
                    if self._approval_broker_cb is not None else {
                        "decision": "denied", "code": "ERROR_TOOL_APPROVAL_TRANSPORT", "fatal": True,
                    },
                    mutation_guard=lambda action: self._mutation_guard(action)
                    if self._mutation_guard is not None else {
                        "status": "DENIED", "code": "DENIED_WORKSPACE_RECOVERY_REQUIRED",
                        "required_action": "bind the daemon writer lease before mutation",
                    },
                    proposal_executor=WorkspaceProposalExecutor(
                        self._workspace_root,
                        path_authority=self._workspace_path_authority,
                    ),
                    recovery_callback_factory=self._apply_recovery_callback_factory,
                    spawner=self._spawner,
                )
            except (ImportError, TypeError, ValueError):
                gateway = None
        if gateway is not None:
            if hasattr(gateway, "set_mutation_guard"):
                gateway.set_mutation_guard(self._mutation_guard)
            if hasattr(gateway, "set_approval_broker"):
                gateway.set_approval_broker(self._approval_broker_cb)
        return gateway

    def _require_model_io(self) -> tuple[Any, str, str]:
        """Delegate D15 authority validation to the composed model-I/O journal."""

        return self._model_io_journal.require_authority()

    def _prepare_outbound(
        self,
        boundary_kind: str,
        envelope: Mapping[str, Any],
        *,
        turn_id: str | None = None,
        context_sha256: str | None = None,
        source_revision_id: str | None = None,
    ) -> dict[str, Any]:
        """Persist outbound bytes through the composed journal before worker transfer."""

        return self._model_io_journal.prepare_outbound(
            boundary_kind,
            envelope,
            turn_id=turn_id,
            context_sha256=context_sha256,
            source_revision_id=source_revision_id,
        )

    def _transition_outbound(self, ack: Mapping[str, Any], delivery_state: str) -> dict[str, Any]:
        """Delegate one atomic outbound ACK transition to the composed journal."""

        return self._model_io_journal.transition_outbound(ack, delivery_state)

    def _send_oneway(self, op: str, *, body: Mapping[str, Any], turn_id: str | None = None) -> None:
        """Delegate an uncorrelated host response write to the composed worker client."""

        self._worker_client.send_oneway(op, body=body, turn_id=turn_id)

    def _commit_inbound_journal(self, frame: Mapping[str, Any], body: Mapping[str, Any]) -> None:
        """Delegate DB-first inbound persistence and post-commit ACK to the composed journal."""

        self._model_io_journal.commit_inbound(frame, body)

    def _take_inbound_journal(self, transfer_id: Any) -> dict[str, Any]:
        """Consume one committed inbound SDK object through the composed journal."""

        return self._model_io_journal.take_inbound(transfer_id)

    def _take_inbound_journal_record(self, transfer_id: Any) -> tuple[dict[str, Any], str]:
        """Consume one committed SDK object and its immutable model-I/O identity."""

        return self._model_io_journal.take_inbound_record(transfer_id)

    def _settle_turn_outbound(self, turn_id: str, delivery_state: str) -> None:
        """Settle every tracked turn occurrence through the composed journal."""

        self._model_io_journal.settle_turn_outbound(turn_id, delivery_state)

    def _track_turn_outbound(self, turn_id: str, ack: Mapping[str, Any]) -> None:
        """Track one accepted turn occurrence through the composed journal."""

        self._model_io_journal.track_turn_outbound(turn_id, ack)

    def _mark_outbound_uncertain(self, ack: Mapping[str, Any]) -> None:
        """Best-effort an unresolved occurrence through the composed journal."""

        self._model_io_journal.mark_outbound_uncertain(ack)

    @staticmethod
    def _neutralize_prompt(text: str) -> str:
        """Disable vendor @file expansion without changing any other user-visible text."""

        return text.replace("@", "\uff20")

    def _publish_workflow(self, occurrence: Mapping[str, Any], *, source_kind: str | None = None) -> None:
        """Project one detached workflow occurrence through the registered conversation callback."""

        callback = self._workflow_cb
        if callback is not None:
            view = self._workflow_view(occurrence)
            if source_kind is not None:
                view["projection_kind"] = source_kind
            landed = callback(view)
            landed_id = landed.get("workflow_id") if isinstance(landed, Mapping) else None
            current_id = occurrence.get("workflow_id")
            if isinstance(landed_id, str) and isinstance(current_id, str) and landed_id != current_id:
                self._workflow_projection.remap_workflow(current_id, landed_id)

    def _workflow_view(self, occurrence: Mapping[str, Any]) -> dict[str, Any]:
        """Attach conservative controls and explicit owned/live authority labels."""

        value = copy.deepcopy(dict(occurrence))
        route_map = {item["route"]: item.get("available") is True
                     for item in self.workflow_capability_results()["routes"]}
        terminal = value.get("state") in {"failed_to_start", "completed", "failed", "killed", "control_lost"}
        value.update({"authority": "owned", "source": "kaizen", "freshness": "committed"})
        value["controls"] = {
            "stop": route_map.get("stop", False) and not terminal and isinstance(value.get("provider_task_id"), str),
            **{route: route_map.get(route, False) and not terminal
               for route in ("pause", "resume", "restart", "save", "rerun")},
        }
        return value

    def _request(self, op: str, *, body: Mapping[str, Any], session_id: str | None = None,
                 turn_id: str | None = None, timeout: float = _REQUEST_TIMEOUT_SECONDS) -> dict[str, Any]:
        """Delegate correlated framed transport to the composed worker client."""

        return self._worker_client.request(
            op,
            body=body,
            session_id=session_id,
            turn_id=turn_id,
            timeout=timeout,
        )

