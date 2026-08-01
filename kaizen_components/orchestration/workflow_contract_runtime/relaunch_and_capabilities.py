"""Bounded top-level function fragments for kaizen_components.orchestration.workflow_contract."""

from __future__ import annotations

from ..workflow_contract_support import (
    Mapping,
    PINNED_CLAUDE_SDK_VERSION,
    WORKFLOW_PROBE_NAME,
    WORKFLOW_PROBE_SCRIPT,
    WorkflowServiceError,
    _MODEL_MEDIATED_CONTROL_ROUTES,
    _NONCALLABLE_CONTROL_ROUTES,
    _ROUTES,
    _TERMINAL_STATES,
    copy,
    hashlib,
    json,
)
from .probe_validation import (
    _identifier,
    _route_proven,
    _workflow_run_id,
    validate_workflow_input,
    validate_workflow_probe,
    workflow_input_sha256,
)
def build_workflow_relaunch_intent(
    route: str,
    source_input: Any,
    occurrence: Mapping[str, Any],
    *,
    session_id: str,
) -> dict[str, Any]:
    """Build one deterministic immutable relaunch intent without claiming provider proof."""

    if route not in {"resume", "restart", "rerun"}:
        raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNSUPPORTED", "route")
    clean_session_id = _identifier(session_id, "session_id")
    if not isinstance(occurrence, Mapping) or occurrence.get("session_id") != clean_session_id:
        raise WorkflowServiceError("DENIED_WORKFLOW_SCOPE_MISMATCH", "workflow.session_id")
    if occurrence.get("source") == "external" or occurrence.get("authority") == "observational":
        raise WorkflowServiceError("DENIED_WORKFLOW_OBSERVATIONAL_ONLY", "workflow.source")
    workflow_id = _identifier(occurrence.get("workflow_id"), "workflow_id")
    source_model_io_id = _identifier(occurrence.get("source_model_io_id"), "source_model_io_id")
    clean_input = validate_workflow_input(source_input)
    if "scriptPath" in clean_input:
        raise WorkflowServiceError("DENIED_WORKFLOW_EVENT_INVALID", "workflow.input.scriptPath")
    source_sha256 = workflow_input_sha256(clean_input)
    source_revision_id = occurrence.get("source_revision_id")
    if source_revision_id is not None:
        source_revision_id = _identifier(source_revision_id, "source_revision_id")
        lineage_sha256 = occurrence.get("revision_input_sha256")
    else:
        lineage_sha256 = occurrence.get("input_sha256")
    if lineage_sha256 != source_sha256:
        raise WorkflowServiceError("DENIED_WORKFLOW_REVISION_LINEAGE", "workflow.input_sha256")
    state = occurrence.get("state")
    if state not in _TERMINAL_STATES:
        raise WorkflowServiceError("DENIED_WORKFLOW_RELAUNCH_REQUIRES_TERMINAL", "workflow.state")
    expected_input = copy.deepcopy(clean_input)
    expected_input.pop("resumeFromRunId", None)
    predecessor_run_id: str | None = None
    if route == "resume":
        if state != "killed":
            raise WorkflowServiceError("DENIED_WORKFLOW_RESUME_REQUIRES_STOPPED_RUN", "workflow.state")
        predecessor_run_id = _workflow_run_id(occurrence.get("provider_run_id"), "provider_run_id")
        expected_input["resumeFromRunId"] = predecessor_run_id
        expected_input = validate_workflow_input(expected_input)
    elif route == "rerun":
        predecessor_run_id = _workflow_run_id(occurrence.get("provider_run_id"), "provider_run_id")
        expected_input["resumeFromRunId"] = predecessor_run_id
        expected_input = validate_workflow_input(expected_input)
    expected_sha256 = workflow_input_sha256(expected_input)
    intent = {
        "schema": "workflow_relaunch_intent_v1",
        "route": route,
        "session_id": clean_session_id,
        "source_workflow_id": workflow_id,
        "source_model_io_id": source_model_io_id,
        **({"source_revision_id": source_revision_id} if source_revision_id is not None else {}),
        "source_input": clean_input,
        "source_input_sha256": source_sha256,
        "predecessor_state": state,
        **({"predecessor_run_id": predecessor_run_id} if predecessor_run_id is not None else {}),
        "expected_input": expected_input,
        "expected_input_sha256": expected_sha256,
    }
    return validate_workflow_relaunch_intent(intent)
def validate_workflow_relaunch_intent(value: Any) -> dict[str, Any]:
    """Return one exact immutable relaunch latch or deny altered lineage before delivery."""

    if not isinstance(value, Mapping):
        raise WorkflowServiceError("DENIED_WORKFLOW_EVENT_INVALID", "workflow_relaunch_intent")
    clean = copy.deepcopy(dict(value))
    route = clean.get("route")
    if route not in {"resume", "restart", "rerun"}:
        raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNSUPPORTED", "route")
    required = {
        "schema", "route", "session_id", "source_workflow_id", "source_model_io_id", "source_input",
        "source_input_sha256", "predecessor_state", "expected_input", "expected_input_sha256",
    }
    optional = {"source_revision_id"}
    if route in {"resume", "rerun"}:
        required.add("predecessor_run_id")
    if set(clean) - required - optional or not required <= set(clean) \
            or clean.get("schema") != "workflow_relaunch_intent_v1":
        raise WorkflowServiceError("DENIED_WORKFLOW_EVENT_INVALID", "workflow_relaunch_intent")
    for field in ("session_id", "source_workflow_id", "source_model_io_id"):
        _identifier(clean.get(field), field)
    if "source_revision_id" in clean:
        _identifier(clean.get("source_revision_id"), "source_revision_id")
    if clean.get("predecessor_state") not in _TERMINAL_STATES:
        raise WorkflowServiceError("DENIED_WORKFLOW_RELAUNCH_REQUIRES_TERMINAL", "workflow.state")
    source_input = validate_workflow_input(clean.get("source_input"))
    expected_input = validate_workflow_input(clean.get("expected_input"))
    if "scriptPath" in source_input or "scriptPath" in expected_input:
        raise WorkflowServiceError("DENIED_WORKFLOW_EVENT_INVALID", "workflow.input.scriptPath")
    if clean.get("source_input_sha256") != workflow_input_sha256(source_input):
        raise WorkflowServiceError("DENIED_WORKFLOW_REVISION_LINEAGE", "workflow.input_sha256")
    if clean.get("expected_input_sha256") != workflow_input_sha256(expected_input):
        raise WorkflowServiceError("DENIED_MODEL_IO_REPLAY_MISMATCH", "workflow.expected_input_sha256")
    replay_input = copy.deepcopy(source_input)
    replay_input.pop("resumeFromRunId", None)
    if route == "restart":
        if "predecessor_run_id" in clean or expected_input != replay_input:
            raise WorkflowServiceError("DENIED_MODEL_IO_REPLAY_MISMATCH", "workflow.expected_input")
    else:
        predecessor_run_id = _workflow_run_id(clean.get("predecessor_run_id"), "predecessor_run_id")
        replay_input["resumeFromRunId"] = predecessor_run_id
        if expected_input != replay_input:
            raise WorkflowServiceError("DENIED_MODEL_IO_REPLAY_MISMATCH", "workflow.expected_input")
        if route == "resume" and clean.get("predecessor_state") != "killed":
            raise WorkflowServiceError("DENIED_WORKFLOW_RESUME_REQUIRES_STOPPED_RUN", "workflow.state")
    return clean
def workflow_relaunch_intent_sha256(value: Any) -> str:
    """Hash one validated relaunch intent as canonical sorted compact JSON."""

    payload = json.dumps(
        validate_workflow_relaunch_intent(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()
def workflow_relaunch_prompt(value: Any) -> str:
    """Return the deterministic model instruction whose callback is guarded by the staged latch."""

    intent = validate_workflow_relaunch_intent(value)
    encoded_input = json.dumps(
        intent["expected_input"], ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).replace("@", "\\u0040")
    return (
        "KAIZEN_WORKFLOW_RELAUNCH_V1\n"
        f"Route: {intent['route']}\n"
        "Call the top-level Workflow tool exactly once with the JSON object below. "
        "Do not call any other tool, emit another Workflow call, or alter any field. JSON escapes are data.\n"
        f"{encoded_input}"
    )
def unsupported_workflow_control(route: str) -> dict[str, str] | None:
    """Return the exact dark result for a route that has no truthful callable control implementation."""

    result = _NONCALLABLE_CONTROL_ROUTES.get(route)
    if result is None:
        return None
    return {"code": result[0], "reason": result[1]}
def canonical_workflow_probe_input(probe_id: str) -> dict[str, Any]:
    """Return the sole bounded read-only Workflow input eligible for private live proof."""

    clean_probe_id = _identifier(probe_id, "probe_id")
    return {
        "name": WORKFLOW_PROBE_NAME,
        "script": WORKFLOW_PROBE_SCRIPT,
        "args": {"kaizenProbeId": clean_probe_id},
    }
def workflow_probe_input_sha256(probe_id: str) -> str:
    """Return the cross-runtime canonical SHA-256 for the exact private live-probe input."""

    payload = json.dumps(
        canonical_workflow_probe_input(probe_id),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()
def validate_canonical_workflow_probe_input(value: Any, *, probe_id: str) -> dict[str, Any]:
    """Return the exact live-probe input or deny any extra, altered, or cross-probe field."""

    clean = validate_workflow_input(value)
    if clean != canonical_workflow_probe_input(probe_id):
        raise WorkflowServiceError("DENIED_WORKFLOW_LIVE_PROBE_REQUIRED", "workflow.input")
    return clean
def revision_route_proofs(*, probe_id: str) -> dict[str, dict[str, Any]]:
    """Reject synthetic Save/Edit proofs; only WorkflowJournal may derive durable revision evidence."""

    _identifier(probe_id, "probe_id")
    raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", "revision_lineage")
def workflow_capabilities(
    sdk_version: str,
    *,
    workflow_probe: Mapping[str, Any] | None = None,
    route_probes: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return every D10/D11 route explicitly, enabling only pinned-runtime semantics proven by exact bounded evidence."""

    pinned = sdk_version == PINNED_CLAUDE_SDK_VERSION
    workflow_proven = False
    if pinned and workflow_probe is not None:
        try:
            validate_workflow_probe(workflow_probe)
            workflow_proven = True
        except WorkflowServiceError:
            workflow_proven = False
    probes = route_probes if isinstance(route_probes, Mapping) else {}
    capabilities: list[dict[str, Any]] = []
    for route in _ROUTES:
        direct = route in {"launch", "status", "stop"}
        proven = workflow_proven if direct else pinned and _route_proven(route, probes.get(route))
        if route in _MODEL_MEDIATED_CONTROL_ROUTES:
            proven = workflow_proven and proven
        if not pinned:
            code = "DENIED_WORKFLOW_VERSION_UNSUPPORTED"
        elif direct and not workflow_proven:
            code = "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED"
        elif route in _NONCALLABLE_CONTROL_ROUTES:
            code = _NONCALLABLE_CONTROL_ROUTES[route][0]
        elif route in _MODEL_MEDIATED_CONTROL_ROUTES and not proven:
            code = _MODEL_MEDIATED_CONTROL_ROUTES[route][0]
        elif not direct and not proven:
            code = "DENIED_WORKFLOW_ROUTE_UNPROVEN"
        else:
            code = None
        if route in _NONCALLABLE_CONTROL_ROUTES:
            proven = False
        authority = "query.stopTask" if route == "stop" else "sdk_workflow" if route in {"launch", "status"} else "kaizen_revision" if route in {"save", "edit"} else "read_only_observation" if route in {"external_discovery", "private_transcript_scan"} else "model_mediated_workflow" if route in _MODEL_MEDIATED_CONTROL_ROUTES else "none"
        capabilities.append({
            "route": route,
            "available": proven,
            "authority": authority,
            **({"code": code} if code else {}),
            **({"reason": _NONCALLABLE_CONTROL_ROUTES[route][1]} if route in _NONCALLABLE_CONTROL_ROUTES else {}),
            **({"reason": _MODEL_MEDIATED_CONTROL_ROUTES[route][1]} if route in _MODEL_MEDIATED_CONTROL_ROUTES and not proven else {}),
        })
    return {"sdk_version": sdk_version, "configured": pinned, "workflows": workflow_proven, "routes": capabilities}
