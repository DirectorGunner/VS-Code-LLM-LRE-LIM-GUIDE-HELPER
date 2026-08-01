"""Bounded ClaudeSdkAdapter implementation fragment."""

from __future__ import annotations

from ..claude_sdk_support import (
    DENIED_MODEL_IO_PERSISTENCE,
    DENIED_MODEL_IO_REPLAY_MISMATCH,
    DENIED_WORKER_OVERSIZE,
    DENIED_WORKER_PROTOCOL,
    DENIED_WORKFLOW_CONTROL_LOST,
    DENIED_WORKFLOW_UNAVAILABLE,
    DENIED_WORKSPACE_RECOVERY_REQUIRED,
    WORKER_DIED,
    WORKFLOW_PROBE_NAME,
    ClaudeSdkAdapterError,
    Mapping,
    TurnResult,
    WorkerProtocolError,
    WorkflowServiceError,
    _INTERRUPT_TIMEOUT_SECONDS,
    _REQUEST_TIMEOUT_SECONDS,
    _WORKFLOW_RELAUNCH_STAGE_TIMEOUT_SECONDS,
    _public_value,
    copy,
    secrets,
    threading,
    time,
    workflow_probe_input_sha256,
)


class ClaudeSdkAdapterTurnsPart:

    def _settle_workflow_relaunch_stage(self, stage: Mapping[str, Any]) -> bool:
        """Move one detached prepared relaunch control to uncertainty and report durable completion."""

        prepared = stage.get("prepared")
        ack = prepared.get("ack") if isinstance(prepared, Mapping) else None
        if not isinstance(ack, Mapping):
            return False
        try:
            self._transition_outbound(ack, "uncertain")
            return True
        except ClaudeSdkAdapterError:
            return False

    def run_turn(self, prompt: str) -> TurnResult:
        """Persist one exact user envelope before SDK delivery and wait for its committed terminal boundary."""
        if self._child is None or self._closed:
            return TurnResult("FAILED", error_code=WORKER_DIED, fatal=True)
        if not isinstance(prompt, str) or not prompt:
            with self._state_lock:
                staged_latch_id = self._workflow_relaunch_stage.get("latch_id") \
                    if isinstance(self._workflow_relaunch_stage, Mapping) else None
            if isinstance(staged_latch_id, str):
                canceled = self.cancel_workflow_relaunch(staged_latch_id)
                if canceled.get("status") != "OK":
                    return TurnResult("FAILED", error_code=DENIED_WORKSPACE_RECOVERY_REQUIRED, fatal=True)
                return TurnResult("FAILED", error_code="DENIED_WORKFLOW_EVENT_INVALID", fatal=False)
            return TurnResult("FAILED", error_code=DENIED_WORKER_PROTOCOL, fatal=True)
        expired_stage: Mapping[str, Any] | None = None
        with self._state_lock:
            if self._active_turn is not None:
                return TurnResult("FAILED", error_code="DENIED_SESSION_NOT_IDLE", fatal=False)
            stage = self._workflow_relaunch_stage
            if isinstance(stage, Mapping) and not isinstance(stage.get("prepared"), Mapping):
                return TurnResult("FAILED", error_code="DENIED_SESSION_NOT_IDLE", fatal=False)
            if isinstance(stage, Mapping) \
                    and time.monotonic() - float(stage["staged_at"]) > _WORKFLOW_RELAUNCH_STAGE_TIMEOUT_SECONDS:
                expired_stage = stage
                self._workflow_relaunch_stage = None
                stage = None
            else:
                self._workflow_relaunch_stage = None
            turn_id = "ct-" + secrets.token_hex(12)
            if expired_stage is None:
                self._active_turn = turn_id
                self._turn_result = None
                self._workspace_recovery_paths = ()
                self._tool_authorization_cache.clear()
                self._turn_done.clear()
                if isinstance(stage, dict):
                    stage["turn_id"] = turn_id
                    stage["state"] = "starting"
                    self._workflow_relaunch_active = stage
        if expired_stage is not None:
            proven = self._settle_workflow_relaunch_stage(expired_stage)
            self._fail_workflow_relaunch_stage(
                expired_stage,
                "DENIED_WORKFLOW_ROUTE_UNPROVEN" if proven else DENIED_WORKSPACE_RECOVERY_REQUIRED,
            )
            return TurnResult(
                "FAILED",
                error_code="DENIED_WORKFLOW_ROUTE_UNPROVEN" if proven else DENIED_WORKSPACE_RECOVERY_REQUIRED,
                fatal=not proven,
            )
        attachments = self._consume_attachments()
        envelope = {"prompt": self._neutralize_prompt(prompt), "contexts": [], "images": attachments}
        prepared: dict[str, Any] | None = None
        relaunch_prepared = stage.get("prepared") if isinstance(stage, Mapping) else None
        had_relaunch = isinstance(relaunch_prepared, Mapping)
        delivery_attempted = False
        try:
            prepared = self._prepare_outbound("user_message", envelope, turn_id=turn_id)
            body = {"journal_id": prepared["journal_id"]}
            if isinstance(relaunch_prepared, Mapping):
                body["relaunch_journal_id"] = relaunch_prepared["journal_id"]
            delivery_attempted = True
            response = self._request(
                "turn.start", session_id=self._worker_session_id, turn_id=turn_id,
                body=body, timeout=_REQUEST_TIMEOUT_SECONDS,
            )
            if isinstance(relaunch_prepared, Mapping):
                expected_ready = {
                    "accepted": True,
                    "relaunch_ready": True,
                    "release_required": True,
                    "relaunch_journal_id": relaunch_prepared["journal_id"],
                }
                if response != expected_ready:
                    raise WorkerProtocolError(DENIED_MODEL_IO_REPLAY_MISMATCH, "turn.start.relaunch_ready")
            prepared["ack"] = self._transition_outbound(prepared["ack"], "accepted")
            self._track_turn_outbound(turn_id, prepared["ack"])
            prepared = None
            if isinstance(stage, dict):
                ready = {
                    "status": "OK", "ready": True,
                    "latch_id": stage["latch_id"],
                    "intent_model_io_id": stage["intent_model_io_id"],
                    "turn_id": turn_id,
                }
                with self._state_lock:
                    if self._workflow_relaunch_active is not stage or stage.get("state") != "starting":
                        raise WorkerProtocolError(DENIED_MODEL_IO_REPLAY_MISMATCH, "workflow.relaunch.state")
                    stage["state"] = "ready"
                    stage["ready"] = ready
                    stage["ready_event"].set()
            self._turn_done.wait()
            release_event = stage.get("release_event") if isinstance(stage, Mapping) else None
            if isinstance(release_event, threading.Event):
                release_event.wait(_REQUEST_TIMEOUT_SECONDS)
            with self._state_lock:
                result = self._turn_result
                fatal = self._fatal_code
            if result is not None:
                return result
            return TurnResult("FAILED", vendor_turn_id=turn_id, error_code=fatal or WORKER_DIED, fatal=True)
        except ClaudeSdkAdapterError as error:
            if prepared is not None:
                self._mark_outbound_uncertain(prepared["ack"])
            relaunch_clean = True
            if isinstance(relaunch_prepared, Mapping):
                relaunch_clean = self._settle_workflow_relaunch_stage({"prepared": relaunch_prepared})
            if delivery_attempted:
                try:
                    self._settle_turn_outbound(turn_id, "uncertain")
                except ClaudeSdkAdapterError:
                    relaunch_clean = False
            with self._state_lock:
                result = self._turn_result
                fatal = self._fatal_code
            recoverable_relaunch = had_relaunch and not delivery_attempted and relaunch_clean
            failure = result or TurnResult(
                "FAILED",
                vendor_turn_id=turn_id,
                error_code=fatal or (
                    DENIED_WORKSPACE_RECOVERY_REQUIRED
                    if had_relaunch and (delivery_attempted or not relaunch_clean) else error.code
                ),
                fatal=not recoverable_relaunch,
            )
            if isinstance(stage, Mapping):
                self._fail_workflow_relaunch_stage(
                    stage, str(failure.error_code or DENIED_WORKSPACE_RECOVERY_REQUIRED),
                )
            return failure
        except WorkerProtocolError as error:
            if prepared is not None:
                self._mark_outbound_uncertain(prepared["ack"])
            relaunch_clean = True
            if isinstance(relaunch_prepared, Mapping):
                relaunch_clean = self._settle_workflow_relaunch_stage({"prepared": relaunch_prepared})
            recoverable_relaunch = had_relaunch and not delivery_attempted and relaunch_clean
            failure = TurnResult(
                "FAILED",
                vendor_turn_id=turn_id,
                error_code=DENIED_WORKSPACE_RECOVERY_REQUIRED
                if had_relaunch and (delivery_attempted or not relaunch_clean) else error.code,
                fatal=not recoverable_relaunch,
            )
            if isinstance(stage, Mapping):
                self._fail_workflow_relaunch_stage(
                    stage, str(failure.error_code or DENIED_WORKSPACE_RECOVERY_REQUIRED),
                )
            return failure
        finally:
            dangling_stage: Mapping[str, Any] | None = None
            with self._state_lock:
                if self._workflow_relaunch_active is stage:
                    if isinstance(stage, Mapping) and stage.get("state") not in {"released", "failed"}:
                        dangling_stage = stage
                    self._workflow_relaunch_active = None
                self._active_turn = None
            if isinstance(dangling_stage, Mapping):
                self._fail_workflow_relaunch_stage(dangling_stage, DENIED_WORKSPACE_RECOVERY_REQUIRED)

    def set_next_turn_artifacts(self, attachments: Sequence[Mapping[str, Any]]) -> None:
        staged: list[dict[str, Any]] = []
        for item in attachments:
            worker_ref = item.get("worker_ref") if isinstance(item, Mapping) else None
            if not isinstance(worker_ref, Mapping):
                raise ClaudeSdkAdapterError(DENIED_WORKER_PROTOCOL,
                                            required_action="stage attachment bytes through the host cache")
            staged.append(dict(worker_ref))
        with self._state_lock:
            if self._active_turn is not None:
                raise ClaudeSdkAdapterError(
                    DENIED_WORKER_PROTOCOL,
                    required_action="attach images only while the conversation is idle",
                )
            self._next_attachments = staged

    def clear_next_turn_artifacts(self) -> None:
        """Erase the one-turn envelope after any host-side prelaunch failure."""

        with self._state_lock:
            self._next_attachments = []

    def stage_attachment(self, content: bytes, *, media_type: str) -> dict[str, Any]:
        if not isinstance(content, bytes) or not (1 <= len(content) <= 4 * 1024 * 1024):
            raise ClaudeSdkAdapterError(DENIED_WORKER_OVERSIZE,
                                        required_action="stage an image no larger than 4 MiB")
        if media_type not in ("image/png", "image/jpeg", "image/webp", "image/gif"):
            raise ClaudeSdkAdapterError(DENIED_WORKER_PROTOCOL,
                                        required_action="stage a supported image media type")
        return self._stage_binary_artifact("attachments", content, media_type=media_type)

    def steer(self, text: str) -> Mapping[str, Any]:
        """Queue neutralized steering text for the active turn or return a stable denial map."""
        turn_id = self.active_turn_id
        if turn_id is None:
            return {"status": "DENIED", "code": "DENIED_NO_ACTIVE_TURN"}
        return self._steer_persisted(text, turn_id)

    def _steer_persisted(self, text: str, turn_id: str) -> Mapping[str, Any]:
        """Persist one neutralized steer envelope and retain its accepted occurrence until turn terminal."""

        envelope = {"prompt": self._neutralize_prompt(str(text)), "contexts": [], "images": []}
        prepared: dict[str, Any] | None = None
        try:
            prepared = self._prepare_outbound("user_message", envelope, turn_id=turn_id)
            self._request("turn.steer", session_id=self._worker_session_id, turn_id=turn_id,
                          body={"journal_id": prepared["journal_id"]})
            prepared["ack"] = self._transition_outbound(prepared["ack"], "accepted")
            self._track_turn_outbound(turn_id, prepared["ack"])
            return {"status": "OK", "queued": True, "turn_id": turn_id}
        except (ClaudeSdkAdapterError, WorkerProtocolError) as error:
            if prepared is not None:
                self._mark_outbound_uncertain(prepared["ack"])
            return {"status": "DENIED", "code": getattr(error, "code", DENIED_WORKER_PROTOCOL)}

    def interrupt(self) -> Mapping[str, Any]:
        """Interrupt the active turn and report whether fallback teardown was proven."""
        turn_id = self.active_turn_id
        if turn_id is None:
            return {"status": "DENIED", "code": "DENIED_NO_ACTIVE_TURN"}
        prepared: dict[str, Any] | None = None
        try:
            control = {"op": "turn.interrupt", "turn_id": turn_id}
            prepared = self._prepare_outbound("control_request", control, turn_id=turn_id)
            response = self._request("turn.interrupt", session_id=self._worker_session_id, turn_id=turn_id,
                                     body={"journal_id": prepared["journal_id"]},
                                     timeout=_public_value(
                                         "_INTERRUPT_TIMEOUT_SECONDS", _INTERRUPT_TIMEOUT_SECONDS,
                                     ))
            prepared["ack"] = self._transition_outbound(prepared["ack"], "accepted")
            result = self._take_inbound_journal(response.get("journal_id"))
            if result != {"op": "turn.interrupt", "turn_id": turn_id, "interrupted": True}:
                raise WorkerProtocolError(field="control_result")
            self._transition_outbound(prepared["ack"], "committed")
            prepared = None
            return {"status": "OK", "interrupted": True, "turn_id": turn_id}
        except Exception:
            if prepared is not None:
                self._mark_outbound_uncertain(prepared["ack"])
            tools_proven = self._cancel_gateway_tools()
            worker_proven = self._kill_tree()
            proven = tools_proven and worker_proven
            return {
                "status": "ERROR",
                "code": WORKER_DIED if proven else DENIED_WORKSPACE_RECOVERY_REQUIRED,
                "termination_proven": proven,
            }

    def stop_workflow(self, workflow_id: str) -> Mapping[str, Any]:
        """Persist and issue one idempotent Query.stopTask request for an owned proven workflow."""

        capabilities = self.workflow_capability_results()
        stop_route = next((item for item in capabilities["routes"] if item["route"] == "stop"), None)
        if not isinstance(stop_route, Mapping) or stop_route.get("available") is not True:
            return {"status": "DENIED", "code": stop_route.get("code", DENIED_WORKFLOW_UNAVAILABLE)
                    if isinstance(stop_route, Mapping) else DENIED_WORKFLOW_UNAVAILABLE}
        if self._session_id is None:
            return {"status": "DENIED", "code": DENIED_MODEL_IO_PERSISTENCE}
        try:
            with self._state_lock:
                decision = self._workflow_projection.request_stop(workflow_id, session_id=self._session_id)
        except WorkflowServiceError as error:
            return {"status": "DENIED", "code": error.code}
        if decision.get("invoke") is not True:
            return {
                "status": "OK",
                "invoked": False,
                **({"terminal": True} if decision.get("terminal") is True else {}),
                **({"idempotent": True} if decision.get("idempotent") is True else {}),
                "workflow": decision["workflow"],
            }
        occurrence = decision["workflow"]
        task_id = decision.get("provider_task_id")
        if not isinstance(task_id, str):
            return {"status": "DENIED", "code": DENIED_WORKFLOW_CONTROL_LOST}
        control = {"op": "workflow.stop", "workflow_id": workflow_id, "task_id": task_id}
        expected = {"op": "workflow.stop", "task_id": task_id, "accepted": True}
        return self._issue_workflow_stop(
            workflow_id,
            occurrence,
            control=control,
            expected_result=expected,
            source_kind="stop_accepted",
        )

    def probe_stop_workflow(
        self,
        workflow_id: str,
        *,
        probe_id: str,
        tool_use_id: str,
        task_id: str,
        input_sha256: str,
    ) -> Mapping[str, Any]:
        """Issue the one private P4A Stop only for a supervisor-validated canonical read-only probe occurrence."""

        if self._session_id is None:
            return {"status": "DENIED", "code": DENIED_MODEL_IO_PERSISTENCE}
        identifiers = (probe_id, workflow_id, tool_use_id, task_id)
        if any(
            not isinstance(value, str)
            or not 1 <= len(value) <= 256
            or any(character not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._:-" for character in value)
            for value in identifiers
        ) or not isinstance(input_sha256, str) or len(input_sha256) != 64 \
                or any(character not in "0123456789abcdef" for character in input_sha256):
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED"}
        with self._state_lock:
            occurrence = next(
                (item for item in self._workflow_projection.snapshot() if item.get("workflow_id") == workflow_id),
                None,
            )
            prior = copy.deepcopy(self._workflow_probe_stop_correlation)
        expected_occurrence = {
            "session_id": self._session_id,
            "agent_run_id": self._agent_run_id,
            "tool_use_id": tool_use_id,
            "provider_task_id": task_id,
            "input_sha256": input_sha256,
            "workflow_name": WORKFLOW_PROBE_NAME,
            "source_kind": "inline_script",
        }
        if not isinstance(occurrence, Mapping) or any(
            occurrence.get(field) != value for field, value in expected_occurrence.items()
        ) or input_sha256 != workflow_probe_input_sha256(probe_id):
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED"}
        correlation = {
            "probe_id": probe_id,
            "workflow_id": workflow_id,
            "tool_use_id": tool_use_id,
            "task_id": task_id,
            "input_sha256": input_sha256,
        }
        if prior is not None and any(prior.get(field) != value for field, value in correlation.items()):
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED"}
        try:
            with self._state_lock:
                decision = self._workflow_projection.request_stop(workflow_id, session_id=self._session_id)
        except WorkflowServiceError as error:
            return {"status": "DENIED", "code": error.code}
        if decision.get("invoke") is not True:
            if decision.get("idempotent") is True and prior is not None:
                return {
                    "status": "OK",
                    "invoked": False,
                    "idempotent": True,
                    "probe_id": probe_id,
                    "workflow": decision["workflow"],
                }
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED"}
        control = {"op": "workflow.probe_stop", **correlation}
        expected = {"operation": "workflow.probe_stop", **correlation, "accepted": True}
        return self._issue_workflow_stop(
            workflow_id,
            decision["workflow"],
            control=control,
            expected_result=expected,
            source_kind="probe_stop_accepted",
            probe_correlation=correlation,
            expected_response={"accepted": True, **correlation},
        )

    def _issue_workflow_stop(
        self,
        workflow_id: str,
        occurrence: Mapping[str, Any],
        *,
        control: Mapping[str, Any],
        expected_result: Mapping[str, Any],
        source_kind: str,
        probe_correlation: Mapping[str, Any] | None = None,
        expected_response: Mapping[str, Any] | None = None,
    ) -> Mapping[str, Any]:
        """Persist, issue, validate, and commit one already-admitted Workflow Stop request."""

        prepared: dict[str, Any] | None = None
        try:
            prepared = self._prepare_outbound("control_request", control, turn_id=occurrence.get("turn_id"))
            response = self._request(
                "workflow.stop",
                session_id=self._worker_session_id,
                body={"journal_id": prepared["journal_id"]},
            )
            prepared["ack"] = self._transition_outbound(prepared["ack"], "accepted")
            journal_id = response.get("journal_id")
            result, stop_result_model_io_id = self._take_inbound_journal_record(journal_id)
            if expected_response is not None and response != {**dict(expected_response), "journal_id": journal_id}:
                raise WorkerProtocolError(field="control_response")
            if result != dict(expected_result):
                raise WorkerProtocolError(field="control_result")
            with self._state_lock:
                committed_stop = self._workflow_projection.record_stop_result(
                    workflow_id,
                    session_id=self._session_id,
                    source_model_io_id=stop_result_model_io_id,
                )
            self._transition_outbound(prepared["ack"], "committed")
            prepared = None
            if probe_correlation is not None:
                with self._state_lock:
                    self._workflow_probe_stop_correlation = {
                        **copy.deepcopy(dict(probe_correlation)),
                        "stop_control_model_io_id": stop_result_model_io_id,
                    }
            self._publish_workflow(committed_stop, source_kind=source_kind)
            return {
                "status": "OK",
                "invoked": True,
                **({"probe_id": probe_correlation["probe_id"]} if probe_correlation is not None else {}),
                "workflow": committed_stop,
            }
        except (ClaudeSdkAdapterError, WorkerProtocolError, WorkflowServiceError) as error:
            if prepared is not None:
                self._mark_outbound_uncertain(prepared["ack"])
            try:
                with self._state_lock:
                    uncertain = self._workflow_projection.stop_failed(workflow_id, session_id=self._session_id)
                self._publish_workflow(uncertain)
            except WorkflowServiceError:
                uncertain = None
            return {
                "status": "DENIED",
                "code": getattr(error, "code", DENIED_WORKFLOW_CONTROL_LOST),
                **({"workflow": uncertain} if uncertain is not None else {}),
            }

