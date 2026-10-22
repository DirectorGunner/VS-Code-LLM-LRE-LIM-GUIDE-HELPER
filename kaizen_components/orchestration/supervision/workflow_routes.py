"""SupervisorWorkflowRoutesPart implementation fragment."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

from kaizen_components.language_text import word
from ..supervisor_core import (
    KaizenDenied,
    Mapping,
    WorkflowServiceError,
    _WORKFLOW_RELAUNCH_BOOTSTRAP,
    _WorkflowProbeStopBinding,
    _WorkflowProbeToken,
    canonical_workflow_probe_input,
    hashlib,
    json,
    os,
    project_workflow_capabilities,
    secrets,
    unavailable_workflow_capabilities,
    unsupported_workflow_control,
    validate_canonical_workflow_probe_input,
    validate_workflow_input,
    workflow_probe_input_sha256,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.session_drive_support import DrivenSession
    from kaizen_components.orchestration.supervisor_shared import SupervisorShared
else:
    SupervisorShared = object


class SupervisorWorkflowRoutesPart(SupervisorShared):
    def _workflow_routes(self, session: DrivenSession) -> dict[str, dict[str, Any]]:
        """Project the live adapter's exact per-route probe results; every malformed result stays dark."""

        getter = getattr(session.adapter, "workflow_capability_results", None)
        try:
            raw = getter() if callable(getter) else None
        except Exception:
            raw = None
        return self._project_truthful_workflow_routes(raw)

    @staticmethod
    def _project_truthful_workflow_routes(raw: Any) -> dict[str, dict[str, Any]]:
        """Project complete evidence while forcing routes with no callable pinned control implementation dark."""

        projected = project_workflow_capabilities(raw)
        unsupported = unsupported_workflow_control("pause")
        assert unsupported is not None
        projected["pause"] = {
            "available": False,
            "code": unsupported["code"],
            "reason": unsupported["reason"],
            "authority": "none",
        }
        direct_proven = all(projected[route].get("available") is True for route in ("launch", "status", "stop"))
        for route, code in _WORKFLOW_RELAUNCH_BOOTSTRAP.items():
            capability = projected[route]
            model_route = capability.get("authority") == "model_mediated_workflow"
            if model_route and (capability.get("available") is True or capability.get("code") == code):
                if direct_proven:
                    continue
                projected[route] = {
                    "available": False,
                    "code": "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED",
                    "reason": word('runtime.orchestration.supervision.answer.launch_status_stop_proof'),
                    "authority": "model_mediated_workflow",
                }
        return projected

    @staticmethod
    def _workflow_route_denial(route: str, capability: Mapping[str, Any]) -> dict[str, Any]:
        """Return one stable route-specific denial without provider payloads."""

        return {
            "status": "DENIED",
            "code": str(capability.get("code") or "DENIED_WORKFLOW_ROUTE_UNAVAILABLE"),
            "route": route,
            "required_action": str(capability.get("reason") or "the bounded runtime probe has not proven this route"),
        }

    def _mint_workflow_probe_stop_capability(
        self,
        *,
        agent_run_id: str,
        session_id: str,
        workflow_id: str,
        probe_id: str,
    ) -> dict[str, Any]:
        """The probe-stop capability proved its input against the retired
        model-I/O plane; the live-harness Stop path is retired with it."""

        del agent_run_id, session_id, workflow_id, probe_id
        return {
            "status": "DENIED",
            "code": "DENIED_LEGACY_EXECUTION_STREAM_RETIRED",
            "required_action": word('runtime.orchestration.supervision.required_action.live_probe_stop_capability'),
        }

    def _consume_workflow_probe_stop_capability(self, token: object) -> dict[str, Any]:
        """Consumption pairs with minting; both are retired."""

        del token
        return {
            "status": "DENIED",
            "code": "DENIED_LEGACY_EXECUTION_STREAM_RETIRED",
            "required_action": word('runtime.orchestration.supervision.required_action.live_probe_stop_capability'),
        }

    def _handle_workflow_list(self, args: dict[str, Any]) -> dict[str, Any]:
        """List detached live rows or bounded durable history for one exact conversation run."""

        agent_run_id = args.get("agent_run_id")
        if not isinstance(agent_run_id, str) or not agent_run_id or set(args) - {"agent_run_id", "session_id", "refresh"}:
            return {"status": "DENIED", "code": "DENIED_AGENT_RUN_REQUIRED", "required_action": word('runtime.orchestration.supervision.required_action.provide_active_agent_run')}
        if "refresh" in args and not isinstance(args.get("refresh"), bool):
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_FIELDS_REQUIRED", "required_action": word('runtime.orchestration.supervision.required_action.refresh_boolean')}
        session = self._get_driven(agent_run_id)
        if session is None:
            session_id = args.get("session_id")
            if not isinstance(session_id, str) or not session_id:
                return {"status": "DENIED", "code": "DENIED_WORKFLOW_SCOPE_MISMATCH", "required_action": word('runtime.orchestration.supervision.required_action.provide_exact_historical_session')}
            try:
                page = self._workflow_journal.page(session_id=session_id, agent_run_id=agent_run_id)
            except KaizenDenied as denied:
                return denied.payload()
            return {
                **page,
                "workflow_capabilities": unavailable_workflow_capabilities(
                    "DENIED_WORKFLOW_CONTROL_LOST",
                    "the owning provider query is no longer live; durable workflow history is read-only",
                ),
            }
        if args.get("session_id") is not None and args.get("session_id") != session.session_id:
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_SCOPE_MISMATCH", "required_action": word('runtime.orchestration.supervision.required_action.refresh_active_workflow_conversation')}
        refresh_result: dict[str, Any] | None = None
        if args.get("refresh") is True:
            refresher = getattr(session.adapter, "refresh_workflow_probe", None)
            if not callable(refresher):
                refresh_result = {"status": "DENIED", "code": "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED"}
            else:
                try:
                    refreshed = refresher()
                    refresh_result = {
                        "status": "OK" if isinstance(refreshed, Mapping) and refreshed.get("status") == "OK" else "DENIED",
                        **({"code": str(refreshed.get("code"))} if isinstance(refreshed, Mapping) and isinstance(refreshed.get("code"), str) else {}),
                    }
                except Exception as error:  # noqa: BLE001 (provider payloads never enter the diagnostic response)
                    refresh_result = {
                        "status": "DENIED",
                        "code": str(getattr(error, "code", "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED")),
                    }
        routes = self._workflow_routes(session)
        terminal = {"failed_to_start", "completed", "failed", "killed", "control_lost"}
        relaunch_terminal = {"failed_to_start", "completed", "failed", "killed"}
        workflows: list[dict[str, Any]] = []
        for occurrence in session.workflow_snapshot():
            external = occurrence.get("source") == "external"
            controls = {
                route: bool(capability.get("available") is True and not external and route != "launch")
                for route, capability in routes.items()
            }
            if occurrence.get("state") in terminal:
                controls["stop"] = False
                controls["pause"] = False
            provider_run_id = occurrence.get("provider_run_id")
            if occurrence.get("state") != "killed" or not isinstance(provider_run_id, str) or not provider_run_id:
                controls["resume"] = False
            if occurrence.get("state") not in relaunch_terminal:
                controls["restart"] = False
                controls["rerun"] = False
            elif not isinstance(provider_run_id, str) or not provider_run_id:
                controls["rerun"] = False
            workflows.append({
                **occurrence,
                "agent_run_id": agent_run_id,
                "source": "external" if external else "kaizen",
                "authority": "observational" if external else "owned",
                "controls": controls,
            })
        return {
            "status": "OK",
            "agent_run_id": agent_run_id,
            "session_id": session.session_id,
            "workflows": workflows,
            "workflow_capabilities": routes,
            **({"workflow_refresh": refresh_result} if refresh_result is not None else {}),
        }

    @staticmethod
    def _workflow_relaunch_denial(code: str, required_action: str, *, field: str | None = None) -> dict[str, Any]:
        """Return one payload-free relaunch denial with an optional stable field."""

        return {
            "status": "DENIED",
            "code": code,
            **({"field": field} if field is not None else {}),
            "required_action": required_action,
        }

    def _workflow_relaunch_source(
        self,
        session: DrivenSession,
        occurrence: Mapping[str, Any],
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """The committed Workflow source lived in the retired model-I/O
        plane; relaunch from recorded source is retired with it."""

        del session, occurrence
        return None, self._workflow_relaunch_denial(
            "DENIED_LEGACY_EXECUTION_STREAM_RETIRED",
            word('runtime.orchestration.supervision.required_action.workflow_relaunch_recorded_source'),
        )

    def _cancel_workflow_relaunch(self, session: DrivenSession, latch_id: str) -> bool:
        """Cancel one exact staged adapter latch and clear matching session correlation."""

        cancel = getattr(session.adapter, "cancel_workflow_relaunch", None)
        try:
            result = cancel(latch_id) if callable(cancel) else None
        except Exception:
            result = None
        cleared = isinstance(result, Mapping) and result.get("status") == "OK" \
            and result.get("canceled") is True and result.get("latch_id") == latch_id
        if cleared:
            session.clear_workflow_relaunch(latch_id)
        return cleared

    def _record_completed_workflow_relaunch_proof(self, session: DrivenSession) -> bool:
        """Brighten only a route whose completed successor has exact durable production evidence."""

        pending = session.workflow_relaunch_snapshot()
        if not isinstance(pending, Mapping):
            return False
        intent = pending.get("intent")
        successor_workflow_id = pending.get("successor_workflow_id")
        if not isinstance(intent, Mapping) or not isinstance(successor_workflow_id, str):
            return False
        route = intent.get("route")
        builder = getattr(self._workflow_journal, "build_relaunch_route_proof", None)
        recorder = getattr(session.adapter, "record_workflow_route_probe", None)
        if not isinstance(route, str) or not callable(builder) or not callable(recorder):
            return False
        try:
            proof = builder(
                session_id=session.session_id,
                agent_run_id=session.agent_run_id,
                successor_workflow_id=successor_workflow_id,
            )
            if not isinstance(proof, Mapping) or proof.get("route") != route:
                return False
            recorder(route, proof)
            return self._workflow_routes(session)[route].get("available") is True
        except Exception:
            return False

