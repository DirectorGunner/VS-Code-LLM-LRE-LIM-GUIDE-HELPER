"""SupervisorWorkflowRelaunchPart implementation fragment."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

from kaizen_components.language_text import word
from ..supervisor_core import (
    Mapping,
    TURN_TERMINAL,
    WorkflowServiceError,
    _WORKFLOW_RELAUNCH_BOOTSTRAP,
    build_workflow_relaunch_intent,
    validate_workflow_relaunch_intent,
    workflow_relaunch_intent_sha256,
    workflow_relaunch_prompt,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.session_drive_support import DrivenSession
    from kaizen_components.orchestration.supervisor_shared import SupervisorShared
else:
    SupervisorShared = object


class SupervisorWorkflowRelaunchPart(SupervisorShared):
    def _terminalize_started_workflow_relaunch(
        self,
        session: DrivenSession,
        code: str,
    ) -> dict[str, Any]:
        """Fail one two-phase relaunch after thread start without allowing queued provider input to linger."""

        session.mark_terminal()
        attachments_cleared = self._clear_adapter_attachments(session.adapter)
        termination_proven = self._kill_adapter_proven(session.adapter)
        self._finalize_driven(session.agent_run_id, "failed", {
            "status": "FAILED", "error_code": code, "fatal": True,
        }, termination_proven=termination_proven)
        if not attachments_cleared or not termination_proven or self._writer_lease.recovery_required:
            return {
                **self._writer_lease.recovery_denial(),
                "agent_run_id": session.agent_run_id,
                "turn_state": TURN_TERMINAL,
            }
        return {
            "status": "DENIED" if code.startswith("DENIED_") else "ERROR",
            "code": code,
            "agent_run_id": session.agent_run_id,
            "turn_state": TURN_TERMINAL,
            "required_action": word('runtime.orchestration.supervision.required_action.start_new_conversation_staged'),
        }

    def _handle_workflow_relaunch(
        self,
        session: DrivenSession,
        occurrence: Mapping[str, Any],
        route: str,
    ) -> dict[str, Any]:
        """Stage one immutable relaunch before starting the ordinary governed model turn."""

        source_input, source_denial = self._workflow_relaunch_source(session, occurrence)
        if source_denial is not None or source_input is None:
            return source_denial or self._workflow_relaunch_denial(
                "DENIED_WORKFLOW_REVISION_LINEAGE", "refresh the committed Workflow source",
            )
        try:
            intent = build_workflow_relaunch_intent(
                route, source_input, occurrence, session_id=session.session_id,
            )
            prompt = workflow_relaunch_prompt(intent)
            intent_sha256 = workflow_relaunch_intent_sha256(intent)
        except WorkflowServiceError as error:
            return self._workflow_relaunch_denial(
                error.code, "refresh the selected terminal Workflow and its immutable source", field=error.field,
            )
        replay = next((
            item for item in session.workflow_snapshot()
            if item.get("predecessor_workflow_id") == occurrence.get("workflow_id")
            and item.get("relaunch_route") == route
            and item.get("relaunch_intent_sha256") == intent_sha256
        ), None)
        if replay is not None:
            return {
                "status": "OK",
                "route": route,
                "source_workflow_id": occurrence["workflow_id"],
                "relaunch_intent_sha256": intent_sha256,
                "invoked": False,
                "idempotent": True,
                "workflow": replay,
            }
        pending = session.workflow_relaunch_snapshot()
        if pending is not None:
            pending_intent = pending.get("intent")
            try:
                exact_pending = validate_workflow_relaunch_intent(pending_intent) == intent \
                    and workflow_relaunch_intent_sha256(pending_intent) == intent_sha256
            except WorkflowServiceError:
                exact_pending = False
            if exact_pending:
                return {
                    "status": "OK",
                    "route": route,
                    "source_workflow_id": occurrence["workflow_id"],
                    "relaunch_intent_sha256": intent_sha256,
                    "invoked": False,
                    "idempotent": True,
                    "in_flight": True,
                }
            return self._workflow_relaunch_denial(
                "DENIED_MODEL_IO_REPLAY_MISMATCH", "wait for the exact in-flight relaunch before retrying",
            )
        reservation, request_claim, reservation_denial = self._reserve_driven_turn(session)
        if reservation_denial is not None:
            return reservation_denial
        assert reservation is not None
        stage = getattr(session.adapter, "stage_workflow_relaunch", None)
        if not callable(stage):
            return self._cancel_reserved_turn(session, reservation, request_claim, self._workflow_relaunch_denial(
                _WORKFLOW_RELAUNCH_BOOTSTRAP[route], "refresh the pinned provider runtime relaunch adapter",
            ))
        try:
            staged = stage(intent)
        except Exception as error:
            raw_code = getattr(error, "code", None)
            code = raw_code if isinstance(raw_code, str) and raw_code.startswith("DENIED_") \
                else "DENIED_WORKFLOW_ROUTE_UNPROVEN"
            field = getattr(error, "field", None)
            return self._cancel_reserved_turn(session, reservation, request_claim, self._workflow_relaunch_denial(
                code,
                "repair relaunch intent persistence before retrying",
                field=str(field) if isinstance(field, str) else None,
            ))
        latch_id = staged.get("latch_id") if isinstance(staged, Mapping) else None
        valid_stage = isinstance(staged, Mapping) and set(staged) == {
            "status", "latch_id", "intent_model_io_id", "route", "expected_input_sha256",
        } and staged.get("status") == "OK" and isinstance(latch_id, str) and bool(latch_id) \
            and isinstance(staged.get("intent_model_io_id"), str) and bool(staged.get("intent_model_io_id")) \
            and staged.get("route") == route \
            and staged.get("expected_input_sha256") == intent["expected_input_sha256"]
        if not valid_stage:
            relaunch_cleared = isinstance(latch_id, str) and self._cancel_workflow_relaunch(session, latch_id)
            denial = self._workflow_relaunch_denial(
                "DENIED_MODEL_IO_REPLAY_MISMATCH", "repair the exact staged relaunch acknowledgement",
            )
            if not relaunch_cleared and isinstance(latch_id, str):
                return self._cancel_reserved_turn(
                    session, reservation, request_claim, denial, workflow_relaunch_latch_id=latch_id,
                )
            return self._cancel_reserved_turn(
                session,
                reservation,
                request_claim,
                denial,
                workflow_relaunch_uncertain=not isinstance(latch_id, str),
            )
        assert isinstance(latch_id, str) and isinstance(staged, Mapping)
        if not session.arm_workflow_relaunch(intent, latch_id, str(staged["intent_model_io_id"])):
            return self._cancel_reserved_turn(
                session,
                reservation,
                request_claim,
                self._workflow_relaunch_denial(
                    "DENIED_MODEL_IO_REPLAY_MISMATCH", "retry from one idle workflow control request",
                ),
                workflow_relaunch_latch_id=latch_id,
            )
        try:
            launched = self._launch_driven_turn(
                session,
                f"{route.capitalize()} workflow {occurrence['workflow_id']}",
                adapter_prompt=prompt,
                adapter_prompt_is_final=True,
                turn_reserved=True,
                reservation=reservation,
                request_claim=request_claim,
                workflow_relaunch_latch_id=latch_id,
            )
        except Exception as error:
            relaunch_cleared = self._cancel_workflow_relaunch(session, latch_id)
            session.mark_terminal()
            attachments_cleared = self._clear_adapter_attachments(session.adapter)
            termination_proven = self._kill_adapter_proven(session.adapter)
            self.log(f"workflow relaunch turn failed ({session.agent_run_id}): {type(error).__name__}")
            self._finalize_driven(session.agent_run_id, "failed", {
                "status": "FAILED", "error_code": "ERROR_SESSION_TURN", "fatal": True,
            }, termination_proven=termination_proven)
            if not relaunch_cleared or not attachments_cleared or not termination_proven \
                    or self._writer_lease.recovery_required:
                return {
                    **self._writer_lease.recovery_denial(),
                    "agent_run_id": session.agent_run_id,
                    "turn_state": TURN_TERMINAL,
                }
            return {
                "status": "ERROR",
                "code": "ERROR_SESSION_TURN",
                "agent_run_id": session.agent_run_id,
                "turn_state": TURN_TERMINAL,
                "required_action": word('runtime.orchestration.supervision.required_action.start_new_conversation_relaunch'),
            }
        if launched.get("status") != "OK":
            return self._terminalize_started_workflow_relaunch(
                session,
                str(launched.get("code") or "ERROR_SESSION_TURN"),
            )
        intent_model_io_id = str(staged["intent_model_io_id"])
        wait_ready = getattr(session.adapter, "wait_workflow_relaunch_ready", None)
        release = getattr(session.adapter, "release_workflow_relaunch", None)
        if not callable(wait_ready) or not callable(release):
            return self._terminalize_started_workflow_relaunch(
                session,
                "DENIED_WORKFLOW_ROUTE_UNPROVEN",
            )
        try:
            ready = wait_ready(latch_id, intent_model_io_id)
        except Exception:
            ready = None
        valid_ready = isinstance(ready, Mapping) and set(ready) == {
            "status", "ready", "latch_id", "intent_model_io_id", "turn_id",
        } and ready.get("status") == "OK" and ready.get("ready") is True \
            and ready.get("latch_id") == latch_id \
            and ready.get("intent_model_io_id") == intent_model_io_id \
            and isinstance(ready.get("turn_id"), str) and bool(ready.get("turn_id"))
        if not valid_ready:
            code = ready.get("code") if isinstance(ready, Mapping) else None
            return self._terminalize_started_workflow_relaunch(
                session,
                str(code) if isinstance(code, str) and code.startswith("DENIED_") \
                else "DENIED_MODEL_IO_REPLAY_MISMATCH",
            )
        assert isinstance(ready, Mapping)
        turn_id = str(ready["turn_id"])
        try:
            released = release(latch_id, intent_model_io_id, turn_id)
        except Exception:
            released = None
        valid_release = isinstance(released, Mapping) and set(released) == {
            "status", "released", "idempotent", "latch_id", "intent_model_io_id", "turn_id",
        } and released.get("status") == "OK" and released.get("released") is True \
            and isinstance(released.get("idempotent"), bool) \
            and released.get("latch_id") == latch_id \
            and released.get("intent_model_io_id") == intent_model_io_id \
            and released.get("turn_id") == turn_id
        if not valid_release:
            code = released.get("code") if isinstance(released, Mapping) else None
            return self._terminalize_started_workflow_relaunch(
                session,
                str(code) if isinstance(code, str) and code.startswith("DENIED_") \
                else "DENIED_WORKSPACE_RECOVERY_REQUIRED",
            )
        return {
            **launched,
            "route": route,
            "source_workflow_id": occurrence["workflow_id"],
            "relaunch_intent_sha256": intent_sha256,
            "invoked": True,
            "idempotent": False,
        }

    def _handle_workflow_control(self, args: dict[str, Any]) -> dict[str, Any]:
        """Invoke only an explicitly proven route through the query that owns the workflow."""

        agent_run_id = args.get("agent_run_id")
        action = args.get("action")
        if not isinstance(agent_run_id, str) or not agent_run_id or not isinstance(action, str):
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_FIELDS_REQUIRED", "required_action": word('runtime.orchestration.supervision.required_action.provide_agent_run_id')}
        allowed = {"agent_run_id", "session_id", "action"} if action == "status" else {
            "agent_run_id", "session_id", "workflow_id", "action",
        }
        if set(args) - allowed or (action != "status" and set(args) != allowed - {"session_id"} and set(args) != allowed):
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_FIELDS_REQUIRED", "required_action": word('runtime.orchestration.supervision.required_action.use_exact_fields_selected')}
        session = self._get_driven(agent_run_id)
        if session is None:
            return self._not_live_session_denial(agent_run_id)
        if args.get("session_id") is not None and args.get("session_id") != session.session_id:
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_SCOPE_MISMATCH", "required_action": word('runtime.orchestration.supervision.required_action.refresh_active_workflow_conversation')}
        routes = self._workflow_routes(session)
        capability = routes.get(action)
        if capability is None:
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_ROUTE_UNKNOWN", "route": action, "required_action": word('runtime.orchestration.supervision.required_action.select_advertised_workflow_route')}
        relaunch_bootstrap = action in _WORKFLOW_RELAUNCH_BOOTSTRAP \
            and capability.get("available") is not True \
            and capability.get("authority") == "model_mediated_workflow" \
            and capability.get("code") == _WORKFLOW_RELAUNCH_BOOTSTRAP[action]
        if capability.get("available") is not True and not relaunch_bootstrap:
            return self._workflow_route_denial(action, capability)
        if action == "launch":
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_DIRECT_LAUNCH_UNSUPPORTED", "route": action, "required_action": word('runtime.orchestration.supervision.required_action.launch_through_model_mediated')}
        if action in {"edit", "save"}:
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_USE_REVISION_ROUTE", "route": action, "required_action": word('runtime.orchestration.supervision.required_action.use_workflow_revise_immutable')}
        if action in {"external_discovery", "private_transcript_scan"}:
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_USE_DISCOVERY_ROUTE", "route": action, "required_action": word('runtime.orchestration.supervision.required_action.use_workflow_discover_explicit')}
        workflow_id = args.get("workflow_id")
        occurrence = next(
            (item for item in session.workflow_snapshot() if item.get("workflow_id") == workflow_id),
            None,
        ) if workflow_id is not None else None
        if isinstance(occurrence, Mapping) and occurrence.get("source") == "external":
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_OBSERVATIONAL_ONLY", "required_action": word('runtime.orchestration.supervision.required_action.external_observations_read')}
        if action != "status" and (not isinstance(workflow_id, str) or not workflow_id or occurrence is None):
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_UNKNOWN_TASK", "required_action": word('runtime.orchestration.supervision.required_action.refresh_owned_workflow_list')}
        if action in _WORKFLOW_RELAUNCH_BOOTSTRAP:
            if not callable(getattr(session.adapter, "stage_workflow_relaunch", None)):
                return self._workflow_route_denial(action, capability)
            assert isinstance(occurrence, Mapping)
            return self._handle_workflow_relaunch(session, occurrence, action)
        try:
            if action == "status":
                return self._handle_workflow_list({
                    "agent_run_id": agent_run_id,
                    **({"session_id": args["session_id"]} if "session_id" in args else {}),
                })
            if action == "stop":
                method = getattr(session.adapter, "stop_workflow", None)
                result = method(str(workflow_id)) if callable(method) else None
            else:
                method = getattr(session.adapter, f"{action}_workflow", None)
                result = method(str(workflow_id)) if callable(method) else None
        except Exception:
            result = None
        if not isinstance(result, Mapping):
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_ROUTE_UNAVAILABLE", "route": action, "required_action": word('runtime.orchestration.supervision.required_action.repair_proven_provider_control')}
        workflow = result.get("workflow")
        if isinstance(workflow, Mapping):
            session.update_workflow(workflow)
        return dict(result)

