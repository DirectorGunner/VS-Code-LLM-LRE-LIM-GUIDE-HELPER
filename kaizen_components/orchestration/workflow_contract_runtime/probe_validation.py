"""Bounded top-level function fragments for kaizen_components.orchestration.workflow_contract."""

from __future__ import annotations

from typing import Any

from ..workflow_contract_support import (
    Mapping,
    PINNED_CLAUDE_SDK_VERSION,
    WorkflowServiceError,
    _DURABLE_REVISION_PROOF_TOKEN,
    _DurableRevisionRouteProof,
    _IDENTIFIER,
    _NONCALLABLE_CONTROL_ROUTES,
    _RELAUNCH_PROOF_COMMON,
    _RELAUNCH_PROOF_ROUTE_FIELDS,
    _RELAUNCH_ROUTES,
    _REVISION_PROOF_COMMON,
    _REVISION_PROOF_ROUTE_FIELDS,
    _ROUTES,
    _SHA256,
    _TERMINAL_STATES,
    _WORKFLOW_RUN_ID,
    copy,
    hashlib,
    json,
)
def _bind_durable_revision_route_proof(value: Mapping[str, Any]) -> dict[str, Any]:
    """Issue one Save/Edit proof after WorkflowJournal has reread and checked durable lineage."""

    route = value.get("route")
    if route not in _REVISION_PROOF_ROUTE_FIELDS:
        raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", "revision_lineage")
    return _validate_workflow_revision_route_probe(
        str(route),
        _DurableRevisionRouteProof(value, _DURABLE_REVISION_PROOF_TOKEN),
    )
def _identifier(value: Any, field: str) -> str:
    """Return one bounded provider identifier or raise a stable workflow denial."""

    if not isinstance(value, str) or _IDENTIFIER.fullmatch(value) is None:
        raise WorkflowServiceError("DENIED_WORKFLOW_EVENT_INVALID", field)
    return value
def _sha256(value: Any, field: str) -> str:
    """Return one lowercase SHA-256 value or deny the named field."""

    if not isinstance(value, str) or _SHA256.fullmatch(value) is None:
        raise WorkflowServiceError("DENIED_WORKFLOW_EVENT_INVALID", field)
    return value
def _workflow_run_id(value: Any, field: str) -> str:
    """Return one pinned Workflow run ID or deny before any resume intent is persisted."""

    if not isinstance(value, str) or _WORKFLOW_RUN_ID.fullmatch(value) is None:
        raise WorkflowServiceError("DENIED_WORKFLOW_EVENT_INVALID", field)
    return value
def _bounded_text(value: Any, field: str, maximum: int = 256) -> str:
    """Return nonempty UTF-8 text within the supplied byte ceiling or deny."""

    if not isinstance(value, str) or not value or len(value.encode("utf-8")) > maximum:
        raise WorkflowServiceError("DENIED_WORKFLOW_EVENT_INVALID", field)
    return value
def _bounded_integer(value: Any, field: str, maximum: int = 32 * 1024 * 1024) -> int:
    """Return a non-boolean integer in the inclusive bounded range or deny."""

    if isinstance(value, bool) or not isinstance(value, int) or value < 0 or value > maximum:
        raise WorkflowServiceError("DENIED_WORKFLOW_EVENT_INVALID", field)
    return value
def _copy_digest_metadata(target: dict[str, Any], source: Mapping[str, Any], field: str) -> None:
    """Copy one complete validated digest/byte pair, ignoring an entirely absent pair."""

    digest_key, bytes_key = f"{field}_sha256", f"{field}_bytes"
    present = digest_key in source or bytes_key in source
    if not present:
        return
    target[digest_key] = _sha256(source.get(digest_key), digest_key)
    target[bytes_key] = _bounded_integer(source.get(bytes_key), bytes_key)
def validate_workflow_probe(value: Any) -> dict[str, Any]:
    from kaizen_components.orchestration.workflow_contract_runtime.relaunch_and_capabilities import (
        workflow_probe_input_sha256,
    )

    """Validate evidence that the pinned live runtime proved launch, task mapping, Stop, terminal events, and nested mediation."""

    if not isinstance(value, Mapping):
        raise WorkflowServiceError("DENIED_WORKFLOW_LIVE_PROBE_REQUIRED", "workflow_probe")
    required = {
        "status", "sdk_version", "probe_id", "enable_workflows", "workflow_tool_reported", "task_id_mapped",
        "stop_task_mapped", "terminal_event_seen", "nested_gateway_mediated", "bounded_read_only",
        "no_unauthorized_effects", "workflow_id", "tool_use_id", "task_id", "input_sha256",
    }
    if set(value) != required or value.get("status") != "proven" or value.get("sdk_version") != PINNED_CLAUDE_SDK_VERSION:
        raise WorkflowServiceError("DENIED_WORKFLOW_LIVE_PROBE_REQUIRED", "workflow_probe")
    probe_id = _identifier(value.get("probe_id"), "workflow_probe.probe_id")
    for field in ("workflow_id", "tool_use_id", "task_id"):
        _identifier(value.get(field), f"workflow_probe.{field}")
    if value.get("input_sha256") != workflow_probe_input_sha256(probe_id):
        raise WorkflowServiceError("DENIED_WORKFLOW_LIVE_PROBE_REQUIRED", "workflow_probe.input_sha256")
    identifiers = {"status", "sdk_version", "probe_id", "workflow_id", "tool_use_id", "task_id", "input_sha256"}
    for field in required - identifiers:
        if value.get(field) is not True:
            raise WorkflowServiceError("DENIED_WORKFLOW_LIVE_PROBE_REQUIRED", f"workflow_probe.{field}")
    return dict(value)
def validate_workflow_route_probe(route: str, value: Any) -> dict[str, Any]:
    """Return one exact route proof or deny incomplete, cross-route, or non-pinned evidence."""

    if route not in _ROUTES or route in {"launch", "status", "stop"}:
        raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", "route")
    if route in _NONCALLABLE_CONTROL_ROUTES:
        raise WorkflowServiceError(_NONCALLABLE_CONTROL_ROUTES[route][0], f"route_probes.{route}")
    if not isinstance(value, Mapping):
        raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}")
    if route in _RELAUNCH_ROUTES:
        return _validate_workflow_relaunch_route_probe(route, value)
    if route in _REVISION_PROOF_ROUTE_FIELDS:
        return _validate_workflow_revision_route_probe(route, value)
    common = {"status", "sdk_version", "route", "probe_id", "exact_input_replayed", "no_unauthorized_effects"}
    extra_by_route = {
        "external_discovery": {"read_only", "version_bounded", "concurrent_write_checked"},
        "private_transcript_scan": {"read_only", "version_bounded", "credential_paths_excluded"},
    }
    required = common | extra_by_route.get(route, set())
    if set(value) != required or value.get("status") != "proven" or value.get("sdk_version") != PINNED_CLAUDE_SDK_VERSION:
        raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}")
    if value.get("route") != route:
        raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}.route")
    _identifier(value.get("probe_id"), f"route_probes.{route}.probe_id")
    for field in required - {"status", "sdk_version", "route", "probe_id"}:
        if value.get(field) is not True:
            raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}.{field}")
    return dict(value)
def _validate_workflow_revision_route_probe(route: str, value: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Save/Edit capability to exact immutable revision and durable journal event identities."""

    if not isinstance(value, _DurableRevisionRouteProof) \
            or getattr(value, "_durable_revision_proof_token", None) is not _DURABLE_REVISION_PROOF_TOKEN:
        raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}.revision_lineage")
    required = _REVISION_PROOF_COMMON | _REVISION_PROOF_ROUTE_FIELDS[route]
    if set(value) != required or value.get("status") != "proven" \
            or value.get("sdk_version") != PINNED_CLAUDE_SDK_VERSION or value.get("route") != route:
        raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}")
    identifier_fields = (
        "probe_id", "session_id", "agent_run_id", "workflow_id", "source_model_io_id",
        "source_revision_id", "source_revision_event_id", "lineage_event_id",
    )
    for field in identifier_fields:
        _identifier(value.get(field), f"route_probes.{route}.{field}")
    if route == "edit":
        _identifier(value.get("expected_source_revision_id"), f"route_probes.{route}.expected_source_revision_id")
    hash_fields = (
        "source_revision_event_sha256", "source_revision_payload_sha256", "revision_input_sha256",
        "lineage_event_sha256",
    )
    for field in hash_fields:
        _sha256(value.get(field), f"route_probes.{route}.{field}")
    revision_sequence = _bounded_integer(
        value.get("source_revision_event_sequence_no"),
        f"route_probes.{route}.source_revision_event_sequence_no",
        2**63 - 1,
    )
    lineage_sequence = _bounded_integer(
        value.get("lineage_event_sequence_no"),
        f"route_probes.{route}.lineage_event_sequence_no",
        2**63 - 1,
    )
    if revision_sequence < 1 or lineage_sequence <= revision_sequence:
        raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}.lineage_event_sequence_no")
    if value.get("probe_id") != value.get("lineage_event_id") \
            or value.get("source_revision_event_id") == value.get("lineage_event_id") \
            or value.get("source_revision_id") == value.get("source_model_io_id"):
        raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}.lineage_event_id")
    if route == "edit" and value.get("expected_source_revision_id") in {
        value.get("source_model_io_id"), value.get("source_revision_id"),
    }:
        raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}.expected_source_revision_id")
    return _DurableRevisionRouteProof(value, _DURABLE_REVISION_PROOF_TOKEN)
def _validate_workflow_relaunch_route_probe(route: str, value: Mapping[str, Any]) -> dict[str, Any]:
    """Bind one relaunch proof to exact predecessor, intent, callback, successor, and terminal evidence."""

    required = _RELAUNCH_PROOF_COMMON | _RELAUNCH_PROOF_ROUTE_FIELDS[route]
    revision_fields = {"source_revision_id", "source_revision_input_sha256"}
    present_revision_fields = set(value) & revision_fields
    if present_revision_fields and present_revision_fields != revision_fields:
        raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}.source_revision_id")
    expected_fields = required | present_revision_fields
    if set(value) != expected_fields or value.get("status") != "proven" \
            or value.get("sdk_version") != PINNED_CLAUDE_SDK_VERSION or value.get("route") != route:
        raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}")
    _identifier(value.get("probe_id"), f"route_probes.{route}.probe_id")
    identifier_fields = (
        "source_workflow_id", "predecessor_workflow_id", "source_model_io_id", "predecessor_provider_task_id",
        "predecessor_terminal_source_model_io_id", "successor_workflow_id", "successor_source_model_io_id", "successor_provider_task_id",
        "relaunch_intent_model_io_id", "callback_source_model_io_id", "terminal_source_model_io_id",
    )
    for field in identifier_fields:
        _identifier(value.get(field), f"route_probes.{route}.{field}")
    predecessor_run_id = _workflow_run_id(
        value.get("predecessor_provider_run_id"), f"route_probes.{route}.predecessor_provider_run_id",
    )
    _workflow_run_id(value.get("successor_provider_run_id"), f"route_probes.{route}.successor_provider_run_id")
    hash_fields = (
        "relaunch_intent_sha256", "source_input_sha256", "expected_input_sha256", "replayed_input_sha256",
        "callback_input_sha256",
    )
    for field in hash_fields:
        _sha256(value.get(field), f"route_probes.{route}.{field}")
    if present_revision_fields:
        _identifier(value.get("source_revision_id"), f"route_probes.{route}.source_revision_id")
        revision_sha256 = _sha256(
            value.get("source_revision_input_sha256"), f"route_probes.{route}.source_revision_input_sha256",
        )
        if revision_sha256 != value.get("source_input_sha256"):
            raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}.source_revision_input_sha256")
    if value.get("source_workflow_id") != value.get("predecessor_workflow_id"):
        raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}.predecessor_workflow_id")
    distinct_pairs = (
        ("predecessor_workflow_id", "successor_workflow_id"),
        ("predecessor_provider_task_id", "successor_provider_task_id"),
        ("predecessor_provider_run_id", "successor_provider_run_id"),
        ("source_model_io_id", "successor_source_model_io_id"),
        ("source_model_io_id", "predecessor_terminal_source_model_io_id"),
        ("source_model_io_id", "relaunch_intent_model_io_id"),
        ("predecessor_terminal_source_model_io_id", "relaunch_intent_model_io_id"),
        ("predecessor_terminal_source_model_io_id", "successor_source_model_io_id"),
        ("relaunch_intent_model_io_id", "successor_source_model_io_id"),
        ("relaunch_intent_model_io_id", "terminal_source_model_io_id"),
        ("successor_source_model_io_id", "terminal_source_model_io_id"),
    )
    for predecessor_field, successor_field in distinct_pairs:
        if value.get(predecessor_field) == value.get(successor_field):
            raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}.{successor_field}")
    expected_sha256 = value.get("expected_input_sha256")
    if value.get("replayed_input_sha256") != expected_sha256 or value.get("callback_input_sha256") != expected_sha256:
        raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}.callback_input_sha256")
    if value.get("callback_source_model_io_id") != value.get("successor_source_model_io_id"):
        raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}.callback_source_model_io_id")
    sequence_fields = (
        "source_model_io_sequence_no", "predecessor_terminal_sequence_no", "relaunch_intent_sequence_no",
        "successor_callback_sequence_no", "successor_terminal_sequence_no",
    )
    sequences = [
        _bounded_integer(value.get(field), f"route_probes.{route}.{field}", 2**63 - 1)
        for field in sequence_fields
    ]
    if sequences[0] < 1 or any(left >= right for left, right in zip(sequences, sequences[1:])):
        raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}.successor_callback_sequence_no")
    if value.get("predecessor_state") not in _TERMINAL_STATES:
        raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}.predecessor_state")
    if value.get("successor_terminal_state") != "completed" or value.get("successor_terminal_success") is not True:
        raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}.successor_terminal_state")
    if _bounded_integer(value.get("workflow_tool_call_count"), f"route_probes.{route}.workflow_tool_call_count", 2**31 - 1) != 1 \
            or _bounded_integer(value.get("unauthorized_effect_count"), f"route_probes.{route}.unauthorized_effect_count", 2**31 - 1) != 0:
        raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}.unauthorized_effect_count")
    for field in {"exact_input_replayed", "no_unauthorized_effects"} | (
        _RELAUNCH_PROOF_ROUTE_FIELDS[route] - {
            "expected_resume_from_run_id", "predecessor_checkpoint_sha256", "successor_checkpoint_sha256",
            "predecessor_cached_results_sha256", "successor_cached_results_sha256",
            "predecessor_execution_sha256", "successor_execution_sha256", "predecessor_cached_result_count",
            "successor_cached_result_count", "resume_run_reference_count",
        }
    ):
        if value.get(field) is not True:
            raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}.{field}")
    if route in {"resume", "rerun"}:
        expected_run_id = _workflow_run_id(
            value.get("expected_resume_from_run_id"), f"route_probes.{route}.expected_resume_from_run_id",
        )
        if expected_run_id != predecessor_run_id or value.get("source_input_sha256") == expected_sha256:
            raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}.expected_resume_from_run_id")
        if route == "resume" and value.get("predecessor_state") != "killed":
            raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}.predecessor_state")
        predecessor_count = _bounded_integer(
            value.get("predecessor_cached_result_count"), f"route_probes.{route}.predecessor_cached_result_count", 2**31 - 1,
        )
        successor_count = _bounded_integer(
            value.get("successor_cached_result_count"), f"route_probes.{route}.successor_cached_result_count", 2**31 - 1,
        )
        if predecessor_count < 1 or successor_count != predecessor_count:
            raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}.successor_cached_result_count")
        if route == "resume":
            predecessor_checkpoint = _sha256(
                value.get("predecessor_checkpoint_sha256"), f"route_probes.{route}.predecessor_checkpoint_sha256",
            )
            successor_checkpoint = _sha256(
                value.get("successor_checkpoint_sha256"), f"route_probes.{route}.successor_checkpoint_sha256",
            )
            if successor_checkpoint != predecessor_checkpoint:
                raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}.successor_checkpoint_sha256")
        else:
            predecessor_results = _sha256(
                value.get("predecessor_cached_results_sha256"), f"route_probes.{route}.predecessor_cached_results_sha256",
            )
            successor_results = _sha256(
                value.get("successor_cached_results_sha256"), f"route_probes.{route}.successor_cached_results_sha256",
            )
            if successor_results != predecessor_results:
                raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}.successor_cached_results_sha256")
    else:
        predecessor_execution = _sha256(
            value.get("predecessor_execution_sha256"), f"route_probes.{route}.predecessor_execution_sha256",
        )
        successor_execution = _sha256(
            value.get("successor_execution_sha256"), f"route_probes.{route}.successor_execution_sha256",
        )
        resume_reference_count = _bounded_integer(
            value.get("resume_run_reference_count"), f"route_probes.{route}.resume_run_reference_count", 2**31 - 1,
        )
        if value.get("source_input_sha256") != expected_sha256 or predecessor_execution == successor_execution \
                or resume_reference_count != 0:
            raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", f"route_probes.{route}.fresh_execution")
    return dict(value)
def _route_proven(route: str, value: Any) -> bool:
    """Return whether one route-specific bounded probe proves every semantic required by that route."""

    try:
        validate_workflow_route_probe(route, value)
        return True
    except WorkflowServiceError:
        return False
def observation_route_proofs(scan: Mapping[str, Any], *, probe_id: str) -> dict[str, dict[str, Any]]:
    """Derive exact read-only discovery proofs from one completed pinned-version, identity-checked scan."""

    if scan.get("source") != "claude_private_read_only" or scan.get("authority") != "observational" \
            or scan.get("sdk_version") != PINNED_CLAUDE_SDK_VERSION:
        raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", "scan")
    _sha256(scan.get("root_fingerprint"), "root_fingerprint")
    _identifier(probe_id, "probe_id")
    if isinstance(scan.get("scanned_bytes"), bool) or not isinstance(scan.get("scanned_bytes"), int) \
            or isinstance(scan.get("event_count"), bool) or not isinstance(scan.get("event_count"), int) \
            or not isinstance(scan.get("observations"), list) or not isinstance(scan.get("errors"), list):
        raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", "scan")
    common = {
        "status": "proven",
        "sdk_version": PINNED_CLAUDE_SDK_VERSION,
        "probe_id": probe_id,
        "exact_input_replayed": True,
        "no_unauthorized_effects": True,
    }
    proofs = {
        "external_discovery": {
            **common,
            "route": "external_discovery",
            "read_only": True,
            "version_bounded": True,
            "concurrent_write_checked": True,
        },
        "private_transcript_scan": {
            **common,
            "route": "private_transcript_scan",
            "read_only": True,
            "version_bounded": True,
            "credential_paths_excluded": True,
        },
    }
    return {route: validate_workflow_route_probe(route, proof) for route, proof in proofs.items()}
def validate_workflow_input(value: Any) -> dict[str, Any]:
    """Return one bounded Workflow input or deny unknown fields, invalid types, and missing source authority."""

    if not isinstance(value, Mapping):
        raise WorkflowServiceError("DENIED_WORKFLOW_EVENT_INVALID", "workflow.input")
    allowed = {"script", "name", "description", "title", "args", "scriptPath", "resumeFromRunId"}
    if set(value) - allowed:
        raise WorkflowServiceError("DENIED_WORKFLOW_EVENT_INVALID", "workflow.input")
    clean = copy.deepcopy(dict(value))
    if "script" in clean and (not isinstance(clean["script"], str) or len(clean["script"].encode("utf-8")) > 4 * 1024 * 1024):
        raise WorkflowServiceError("DENIED_WORKFLOW_EVENT_INVALID", "workflow.input.script")
    for field, maximum in (("name", 256), ("title", 256), ("description", 4096), ("scriptPath", 4096)):
        if field in clean:
            _bounded_text(clean[field], f"workflow.input.{field}", maximum)
    if "resumeFromRunId" in clean:
        _workflow_run_id(clean["resumeFromRunId"], "workflow.input.resumeFromRunId")
    if "args" in clean and not isinstance(clean["args"], Mapping):
        raise WorkflowServiceError("DENIED_WORKFLOW_EVENT_INVALID", "workflow.input.args")
    if not any(field in clean for field in ("script", "name", "scriptPath")):
        raise WorkflowServiceError("DENIED_WORKFLOW_EVENT_INVALID", "workflow.input.source")
    return clean
def workflow_input_sha256(value: Any) -> str:
    """Return the cross-runtime sorted compact JSON digest for one validated Workflow input."""

    clean = validate_workflow_input(value)
    payload = json.dumps(clean, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()
