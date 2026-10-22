"""SupervisorWorkflowRevisionPart implementation fragment."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

from kaizen_components.language_text import word
from ..supervisor_core import (
    KaizenDenied,
    Mapping,
    PINNED_CLAUDE_SDK_VERSION,
    WorkflowServiceError,
    _public_value,
    discover_external_workflow_events,
    hashlib,
    json,
    observation_route_proofs,
    scan_external_claude_transcripts,
    secrets,
    validate_workflow_input,
    validate_workflow_route_probe,
    workflow_input_sha256,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.session_drive_support import DrivenSession
    from kaizen_components.orchestration.supervisor_shared import SupervisorShared
else:
    SupervisorShared = object


class SupervisorWorkflowRevisionPart(SupervisorShared):
    def _record_workflow_revision_proof(
        self,
        session: DrivenSession,
        revision_route: str,
        *,
        workflow_id: str,
        source_model_io_id: str,
        source_revision_id: str,
        revision_input_sha256: str,
        lineage_event_id: str,
        expected_source_revision_id: str | None,
    ) -> dict[str, str]:
        """Record a Save/Edit route only from reread immutable revision and journal evidence."""

        builder = getattr(self._workflow_journal, "build_revision_route_proof", None)
        recorder = getattr(session.adapter, "record_workflow_route_probe", None)
        if not callable(builder) or not callable(recorder):
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_ROUTE_UNPROVEN"}
        try:
            proof = builder(
                session_id=session.session_id,
                agent_run_id=session.agent_run_id,
                workflow_id=workflow_id,
                source_model_io_id=source_model_io_id,
                source_revision_id=source_revision_id,
                revision_input_sha256=revision_input_sha256,
                revision_route=revision_route,
                lineage_event_id=lineage_event_id,
                expected_source_revision_id=expected_source_revision_id,
            )
            clean = validate_workflow_route_probe(revision_route, proof)
            recorder(revision_route, clean)
        except Exception:
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_ROUTE_UNPROVEN"}
        capability = self._workflow_routes(session)[revision_route]
        if capability.get("available") is True:
            return {"status": "OK", "route": revision_route}
        return {"status": "DENIED", "code": str(capability.get("code") or "DENIED_WORKFLOW_ROUTE_UNPROVEN")}

    def _handle_workflow_revise(self, args: dict[str, Any], *, _locked: bool = False) -> dict[str, Any]:
        """Workflow revision storage rode the retired model-I/O plane."""

        del _locked
        if not isinstance(args, dict):
            args = {}
        return {
            "status": "DENIED",
            "code": "DENIED_LEGACY_EXECUTION_STREAM_RETIRED",
            "workflow_id": args.get("workflow_id"),
            "required_action": (
                word('runtime.orchestration.supervision.required_action.workflow_revision_recording_retired')
            ),
        }

    def _handle_workflow_discover(self, args: dict[str, Any]) -> dict[str, Any]:
        """Scan one explicit bounded transcript root and project observations without control authority."""

        agent_run_id = args.get("agent_run_id")
        root = args.get("root")
        if not isinstance(agent_run_id, str) or not agent_run_id or not isinstance(root, str) or not root:
            return {"status": "DENIED", "code": "DENIED_EXTERNAL_SCAN_ROOT", "required_action": word('runtime.orchestration.supervision.required_action.select_explicit_read_transcript')}
        if set(args) - {"agent_run_id", "session_id", "root"}:
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_FIELDS_REQUIRED", "required_action": word('runtime.orchestration.supervision.required_action.use_advertised_discovery_fields')}
        session = self._get_driven(agent_run_id)
        if session is None:
            return self._not_live_session_denial(agent_run_id)
        if args.get("session_id") is not None and args.get("session_id") != session.session_id:
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_SCOPE_MISMATCH", "required_action": word('runtime.orchestration.supervision.required_action.refresh_active_workflow_conversation')}
        if session.engine != "claude":
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_ROUTE_UNAVAILABLE", "required_action": word('runtime.orchestration.supervision.required_action.select_active_claude_conversation')}
        routes = self._workflow_routes(session)
        try:
            scanner = _public_value("scan_external_claude_transcripts", scan_external_claude_transcripts)
            discover = _public_value("discover_external_workflow_events", discover_external_workflow_events)
            scan = scanner(root, sdk_version=PINNED_CLAUDE_SDK_VERSION)
            observations = discover(scan)
            if any(routes[route].get("available") is not True for route in ("external_discovery", "private_transcript_scan")):
                recorder = getattr(session.adapter, "record_workflow_route_probe", None)
                if not callable(recorder):
                    return self._workflow_route_denial("external_discovery", routes["external_discovery"])
                proofs = observation_route_proofs(scan, probe_id="observation-" + secrets.token_hex(12))
                for route, proof in proofs.items():
                    recorder(route, proof)
                routes = self._workflow_routes(session)
                for route in ("external_discovery", "private_transcript_scan"):
                    if routes[route].get("available") is not True:
                        return self._workflow_route_denial(route, routes[route])
        except WorkflowServiceError as error:
            return {"status": "DENIED", "code": error.code, "field": error.field, "required_action": word('runtime.orchestration.supervision.required_action.select_bounded_pinned_version')}
        except Exception:
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_ROUTE_UNPROVEN", "required_action": word('runtime.orchestration.supervision.required_action.repair_bounded_discovery_proof')}
        workflows: list[dict[str, Any]] = []
        try:
            for observation in observations:
                recorded = self._workflow_journal.record_external(
                    session_id=session.session_id,
                    agent_run_id=agent_run_id,
                    observation=observation,
                )
                occurrence = dict(recorded["projection"])
                session.update_workflow(occurrence)
                workflows.append(occurrence)
        except KaizenDenied as denied:
            return denied.payload()
        return {"status": "OK", "workflows": workflows, "errors": scan.get("errors", []), "authority": "observational"}

