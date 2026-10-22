"""Strict workflow projection codecs and pure external-history folding."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from collections.abc import Mapping
from typing import Any, NoReturn

from kaizen_components.language_text import word
from ..denials import KaizenDenied


WORKFLOW_PROJECTION_SCHEMA = "workflow_projection_v1"
EXTERNAL_WORKFLOW_PROJECTION_SCHEMA = "workflow_external_projection_v1"
MAX_WORKFLOW_EVENT_BYTES = 8 * 1024
MAX_WORKFLOW_HISTORY_EVENTS = 4096
MAX_WORKFLOW_HISTORY_ROWS = 1024
MAX_WORKFLOW_PAGE_ROWS = 100
MAX_WORKFLOW_PAGE_BYTES = 1024 * 1024

_EVENT_PREFIX = "workflow_projection:v1:"
_EVENT_SUMMARY = "Workflow projection committed."
_EXTERNAL_EVENT_PREFIX = "workflow_external_projection:v1:"
_EXTERNAL_EVENT_SUMMARY = "External workflow projection committed."
_IDENTIFIER = re.compile(r"^[A-Za-z0-9._:-]{1,256}$")
_SOURCE_KINDS = frozenset({
    "launching",
    "revision_recorded",
    "workflow_output",
    "task_started",
    "task_progress",
    "task_updated",
    "task_notification",
    "stop_accepted",
})
_SOURCE_BOUNDARIES = {
    "launching": "callback_input",
    "revision_recorded": "callback_input",
    "workflow_output": "sdk_message",
    "task_started": "sdk_message",
    "task_progress": "sdk_message",
    "task_updated": "sdk_message",
    "task_notification": "sdk_message",
    "stop_accepted": "control_result",
}
_STATES = frozenset({
    "launching",
    "pending",
    "running",
    "paused",
    "stopping",
    "completed",
    "failed",
    "killed",
    "failed_to_start",
    "control_lost",
})
_TERMINAL_STATES = frozenset({"completed", "failed", "killed", "failed_to_start"})
_CONTROL_CONFIDENCE = frozenset({"owning_query", "lost"})
_STOP_STATES = frozenset({"not_requested", "accepted", "uncertain"})
_REQUIRED_BODY_KEYS = frozenset({
    "schema",
    "source",
    "workflow_id",
    "session_id",
    "agent_run_id",
    "source_model_io_id",
    "source_kind",
    "state",
    "control_confidence",
    "stop_state",
})
_OPTIONAL_BODY_KEYS = frozenset({"tool_use_id", "provider_task_id", "provider_run_id"})
_REVISION_BODY_KEYS = frozenset({"source_revision_id", "revision_input_sha256", "revision_route"})
_REVISION_ROUTES = frozenset({"save", "edit"})
_RELAUNCH_REQUIRED_BODY_KEYS = frozenset({
    "predecessor_workflow_id",
    "relaunch_route",
    "relaunch_intent_model_io_id",
    "relaunch_intent_sha256",
    "relaunch_expected_input_sha256",
})
_RELAUNCH_OPTIONAL_BODY_KEYS = frozenset({"relaunch_source_revision_id"})
_RELAUNCH_BODY_KEYS = _RELAUNCH_REQUIRED_BODY_KEYS | _RELAUNCH_OPTIONAL_BODY_KEYS
_RELAUNCH_ROUTES = frozenset({"resume", "restart", "rerun"})
_TRANSITIONS = {
    "launching": frozenset({
        "launching", "pending", "running", "paused", "stopping", "completed", "failed", "killed",
        "failed_to_start", "control_lost",
    }),
    "pending": frozenset({"pending", "running", "paused", "stopping", "completed", "failed", "killed", "control_lost"}),
    "running": frozenset({"running", "paused", "stopping", "completed", "failed", "killed", "control_lost"}),
    "paused": frozenset({"paused", "running", "stopping", "completed", "failed", "killed", "control_lost"}),
    "stopping": frozenset({"stopping", "completed", "failed", "killed", "control_lost"}),
    "control_lost": frozenset({"control_lost", "completed", "failed", "killed"}),
}
_EXTERNAL_STATES = frozenset({"pending", "running", "paused", "completed", "failed", "killed"})
_EXTERNAL_TERMINAL_STATES = frozenset({"completed", "failed", "killed"})
_EXTERNAL_SOURCE_KINDS = frozenset({"task_started", "task_progress", "task_updated", "task_notification"})
_EXTERNAL_BASE_KEYS = frozenset({
    "schema",
    "source",
    "authority",
    "control_confidence",
    "controls",
    "record_kind",
    "workflow_id",
    "session_id",
    "agent_run_id",
    "observation_key",
    "root_fingerprint",
    "relative_path",
    "scope",
    "provider_task_id",
})
_EXTERNAL_SNAPSHOT_KEYS = frozenset({"state", "last_event_kind", "event_count", "snapshot_sha256"})
_EXTERNAL_OBSERVATION_METADATA_KEYS = frozenset({
    "description_sha256",
    "description_bytes",
    "workflow_name_sha256",
    "workflow_name_bytes",
    "task_type_sha256",
    "task_type_bytes",
    "summary_sha256",
    "summary_bytes",
    "usage_sha256",
    "usage_bytes",
    "last_tool_name_sha256",
    "last_tool_name_bytes",
    "end_time_sha256",
    "end_time_bytes",
    "error_sha256",
    "error_bytes",
    "total_paused_ms",
    "is_backgrounded",
})


def _deny(code: str, field: str, reason: str) -> NoReturn:
    """Raise a payload-free workflow-history denial."""

    raise KaizenDenied(
        code,
        {
            "field": field,
            "reason": reason,
            "required_action": word('runtime.orchestration.required_action.reject_workflow_projection_rebuild'),
        },
        exit_code=2,
    )


def _canonical_json(value: Any) -> str:
    """Return deterministic compact JSON or deny a non-finite/non-JSON value."""

    try:
        return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError, UnicodeError) as error:
        _deny("DENIED_WORKFLOW_EVENT_INVALID", "body", type(error).__name__)


def _identifier(value: Any, field: str) -> str:
    """Return one bounded identifier accepted by workflow and event transports."""

    if not isinstance(value, str) or _IDENTIFIER.fullmatch(value) is None:
        _deny("DENIED_WORKFLOW_EVENT_INVALID", field, "must be a 1-256 character bounded identifier")
    return value


def _workflow_uuid(value: Any) -> str:
    """Return one canonical UUIDv4 workflow identity."""

    if not isinstance(value, str):
        _deny("DENIED_WORKFLOW_EVENT_INVALID", "workflow_id", "must be a canonical UUIDv4 string")
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError) as error:
        _deny("DENIED_WORKFLOW_EVENT_INVALID", "workflow_id", type(error).__name__)
    if parsed.version != 4 or str(parsed) != value:
        _deny("DENIED_WORKFLOW_EVENT_INVALID", "workflow_id", "must be a canonical UUIDv4 string")
    return value


def _enum(value: Any, field: str, allowed: frozenset[str]) -> str:
    """Return one exact workflow projection enum value."""

    if not isinstance(value, str) or value not in allowed:
        _deny("DENIED_WORKFLOW_EVENT_INVALID", field, "value is outside the strict workflow projection enum")
    return value


def _event_source_id(body: Mapping[str, Any]) -> str:
    """Derive the stable dedup identity without incorporating mutable projection state or random creation UUIDs."""

    if body.get("source_kind") == "launching":
        identity: Any = body.get("tool_use_id")
    elif body.get("source_kind") == "revision_recorded":
        identity = [body.get("workflow_id"), body.get("source_revision_id"), body.get("revision_route")]
    else:
        identity = body.get("workflow_id")
    material = [body.get("agent_run_id"), body.get("source_model_io_id"), body.get("source_kind"), identity]
    digest = hashlib.sha256(_canonical_json(material).encode("utf-8")).hexdigest()
    return f"{_EVENT_PREFIX}{digest}"


def _validate_body(raw: Any) -> dict[str, Any]:
    """Parse and strictly validate one canonical metadata-only workflow projection body."""

    if not isinstance(raw, str) or len(raw.encode("utf-8")) > MAX_WORKFLOW_EVENT_BYTES:
        _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "body", "projection body is absent or exceeds 8192 bytes")
    try:
        value = json.loads(raw)
    except (json.JSONDecodeError, UnicodeError) as error:
        _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "body", type(error).__name__)
    if not isinstance(value, dict):
        _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "body", "projection body must be an object")
    if set(value) - (_REQUIRED_BODY_KEYS | _OPTIONAL_BODY_KEYS | _REVISION_BODY_KEYS | _RELAUNCH_BODY_KEYS) \
            or not _REQUIRED_BODY_KEYS.issubset(value):
        _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "body", "projection body keys do not match workflow_projection_v1")
    if _canonical_json(value) != raw:
        _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "body", "projection body is not canonical JSON")
    if value.get("schema") != WORKFLOW_PROJECTION_SCHEMA or value.get("source") != "kaizen":
        _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "schema", "projection schema or source is invalid")
    _workflow_uuid(value.get("workflow_id"))
    for field in ("session_id", "agent_run_id", "source_model_io_id"):
        _identifier(value.get(field), field)
    for field in _OPTIONAL_BODY_KEYS & value.keys():
        _identifier(value.get(field), field)
    source_kind = _enum(value.get("source_kind"), "source_kind", _SOURCE_KINDS)
    state = _enum(value.get("state"), "state", _STATES)
    control = _enum(value.get("control_confidence"), "control_confidence", _CONTROL_CONFIDENCE)
    stop_state = _enum(value.get("stop_state"), "stop_state", _STOP_STATES)
    if source_kind == "launching" and (state != "launching" or "tool_use_id" not in value):
        _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "launching", "creation requires a tool identity and launching state")
    revision_keys = _REVISION_BODY_KEYS & value.keys()
    if source_kind == "revision_recorded":
        if revision_keys != _REVISION_BODY_KEYS:
            _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "revision", "revision projection requires exact lineage metadata")
        _identifier(value.get("source_revision_id"), "source_revision_id")
        _sha256(value.get("revision_input_sha256"), "revision_input_sha256")
        _enum(value.get("revision_route"), "revision_route", _REVISION_ROUTES)
    elif revision_keys:
        _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "revision", "revision metadata requires revision_recorded source kind")
    relaunch_keys = _RELAUNCH_BODY_KEYS & value.keys()
    if relaunch_keys:
        if source_kind != "launching" or not _RELAUNCH_REQUIRED_BODY_KEYS.issubset(relaunch_keys):
            _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "relaunch", "relaunch lineage requires one complete launching projection")
        predecessor = _workflow_uuid(value.get("predecessor_workflow_id"))
        if predecessor == value["workflow_id"]:
            _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "predecessor_workflow_id", "successor cannot be its own predecessor")
        _enum(value.get("relaunch_route"), "relaunch_route", _RELAUNCH_ROUTES)
        _identifier(value.get("relaunch_intent_model_io_id"), "relaunch_intent_model_io_id")
        _sha256(value.get("relaunch_intent_sha256"), "relaunch_intent_sha256")
        _sha256(value.get("relaunch_expected_input_sha256"), "relaunch_expected_input_sha256")
        if "relaunch_source_revision_id" in value:
            _identifier(value.get("relaunch_source_revision_id"), "relaunch_source_revision_id")
    if source_kind == "workflow_output" and "tool_use_id" not in value:
        _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "tool_use_id", "WorkflowOutput requires its originating tool identity")
    if source_kind.startswith("task_") and "provider_task_id" not in value:
        _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "provider_task_id", "task events require a provider task identity")
    if source_kind == "task_notification" and state not in _TERMINAL_STATES:
        _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "state", "task_notification must be terminal")
    if source_kind == "stop_accepted" and ("provider_task_id" not in value or stop_state != "accepted"):
        _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "stop_state", "accepted Stop requires task identity and committed acceptance")
    if state == "control_lost" and control != "lost":
        _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "control_confidence", "control_lost requires lost confidence")
    return value


def _sha256(value: Any, field: str) -> str:
    """Return one lowercase SHA-256 digest or deny it without echoing the supplied value."""

    if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        _deny("DENIED_WORKFLOW_EVENT_INVALID", field, "must be one lowercase SHA-256 digest")
    return value


def _bounded_text(value: Any, field: str, maximum: int) -> str:
    """Return bounded metadata text without accepting absent, empty, or oversized values."""

    if not isinstance(value, str) or not value or len(value.encode("utf-8")) > maximum:
        _deny("DENIED_WORKFLOW_EVENT_INVALID", field, f"must be nonempty UTF-8 no larger than {maximum} bytes")
    return value


def _validate_external_body(raw: Any) -> dict[str, Any]:
    """Parse one exact canonical metadata-only external identity or snapshot projection."""

    if not isinstance(raw, str) or len(raw.encode("utf-8")) > MAX_WORKFLOW_EVENT_BYTES:
        _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "body", "external projection body is absent or exceeds 8192 bytes")
    try:
        value = json.loads(raw)
    except (json.JSONDecodeError, UnicodeError) as error:
        _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "body", type(error).__name__)
    if not isinstance(value, dict) or _canonical_json(value) != raw:
        _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "body", "external projection must be one canonical JSON object")
    record_kind = value.get("record_kind")
    allowed = _EXTERNAL_BASE_KEYS if record_kind == "identity" else _EXTERNAL_BASE_KEYS | _EXTERNAL_SNAPSHOT_KEYS
    if set(value) != allowed:
        _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "body", "external projection keys do not match its exact record kind")
    if (
        value.get("schema") != EXTERNAL_WORKFLOW_PROJECTION_SCHEMA
        or value.get("source") != "external"
        or value.get("authority") != "observational"
        or value.get("control_confidence") != "none"
        or value.get("controls") != {}
        or record_kind not in {"identity", "snapshot"}
    ):
        _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "authority", "external projection authority is invalid")
    _workflow_uuid(value.get("workflow_id"))
    for field in ("session_id", "agent_run_id", "provider_task_id"):
        _identifier(value.get(field), field)
    for field in ("observation_key", "root_fingerprint"):
        try:
            _sha256(value.get(field), field)
        except KaizenDenied as error:
            _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", field, error.code)
    _bounded_text(value.get("relative_path"), "relative_path", 1024)
    _bounded_text(value.get("scope"), "scope", 1024)
    if record_kind == "snapshot":
        _enum(value.get("state"), "state", _EXTERNAL_STATES)
        _enum(value.get("last_event_kind"), "last_event_kind", _EXTERNAL_SOURCE_KINDS)
        event_count = value.get("event_count")
        if isinstance(event_count, bool) or not isinstance(event_count, int) or not 1 <= event_count <= 512:
            _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "event_count", "must be an integer from 1 through 512")
        try:
            _sha256(value.get("snapshot_sha256"), "snapshot_sha256")
        except KaizenDenied as error:
            _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "snapshot_sha256", error.code)
    return value


def _external_identity_source(body: Mapping[str, Any]) -> str:
    """Derive one stable first-observation mapping source independent of its random UUID."""

    material = [body.get("session_id"), body.get("agent_run_id"), body.get("observation_key")]
    return f"{_EXTERNAL_EVENT_PREFIX}identity:{hashlib.sha256(_canonical_json(material).encode('utf-8')).hexdigest()}"


def _external_snapshot_source(body: Mapping[str, Any]) -> str:
    """Derive one exact snapshot dedup source from stable observation identity and folded evidence."""

    material = [
        body.get("session_id"),
        body.get("agent_run_id"),
        body.get("observation_key"),
        body.get("snapshot_sha256"),
    ]
    return f"{_EXTERNAL_EVENT_PREFIX}snapshot:{hashlib.sha256(_canonical_json(material).encode('utf-8')).hexdigest()}"


def _validate_external_observation(raw: Any) -> dict[str, Any]:
    """Validate one folded scanner row and reject every field capable of carrying provider text."""

    required = frozenset({
        "schema",
        "source",
        "authority",
        "control_confidence",
        "controls",
        "observation_key",
        "root_fingerprint",
        "relative_path",
        "scope",
        "provider_task_id",
        "state",
        "last_event_kind",
        "event_count",
        "snapshot_sha256",
    })
    if not isinstance(raw, Mapping) or not required.issubset(raw) or set(raw) - (required | _EXTERNAL_OBSERVATION_METADATA_KEYS):
        _deny("DENIED_WORKFLOW_EVENT_INVALID", "observation", "external observation keys are not metadata-only")
    value = dict(raw)
    if (
        value.get("schema") != EXTERNAL_WORKFLOW_PROJECTION_SCHEMA
        or value.get("source") != "external"
        or value.get("authority") != "observational"
        or value.get("control_confidence") != "none"
        or value.get("controls") != {}
    ):
        _deny("DENIED_WORKFLOW_EVENT_INVALID", "authority", "external observation cannot grant control authority")
    for field in ("observation_key", "root_fingerprint", "snapshot_sha256"):
        _sha256(value.get(field), field)
    relative_path = _bounded_text(value.get("relative_path"), "relative_path", 1024)
    if relative_path.startswith(("/", "\\")) or "\\" in relative_path or ".." in relative_path.split("/"):
        _deny("DENIED_WORKFLOW_EVENT_INVALID", "relative_path", "must remain a normalized contained relative path")
    _bounded_text(value.get("scope"), "scope", 1024)
    _identifier(value.get("provider_task_id"), "provider_task_id")
    _enum(value.get("state"), "state", _EXTERNAL_STATES)
    _enum(value.get("last_event_kind"), "last_event_kind", _EXTERNAL_SOURCE_KINDS)
    event_count = value.get("event_count")
    if isinstance(event_count, bool) or not isinstance(event_count, int) or not 1 <= event_count <= 512:
        _deny("DENIED_WORKFLOW_EVENT_INVALID", "event_count", "must be an integer from 1 through 512")
    for field in _EXTERNAL_OBSERVATION_METADATA_KEYS:
        if field not in value:
            continue
        item = value[field]
        if field.endswith("_sha256"):
            _sha256(item, field)
        elif field.endswith("_bytes") or field == "total_paused_ms":
            if isinstance(item, bool) or not isinstance(item, int) or not 0 <= item <= 32 * 1024 * 1024:
                _deny("DENIED_WORKFLOW_EVENT_INVALID", field, "metadata integer is outside its bounded range")
        elif field == "is_backgrounded" and not isinstance(item, bool):
            _deny("DENIED_WORKFLOW_EVENT_INVALID", field, "metadata boolean is invalid")
    calculated = hashlib.sha256(
        _canonical_json({key: item for key, item in value.items() if key != "snapshot_sha256"}).encode("utf-8")
    ).hexdigest()
    if calculated != value["snapshot_sha256"]:
        _deny("DENIED_WORKFLOW_EVENT_INVALID", "snapshot_sha256", "folded observation metadata changed")
    return value


def _validate_landed_event(row: tuple[Any, ...]) -> tuple[str, int, dict[str, Any]]:
    """Validate the event envelope and strict body, returning its identity, sequence, and projection."""

    event_id, sequence_no, source_event_id, correlation_id, event_kind, marker, summary, raw_body = row
    if (
        not isinstance(event_id, str)
        or not isinstance(sequence_no, int)
        or not isinstance(source_event_id, str)
        or event_kind != "verification"
        or marker != "point"
        or summary != _EVENT_SUMMARY
    ):
        _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "event", "workflow projection event envelope is invalid")
    body = _validate_body(raw_body)
    if correlation_id != body["workflow_id"] or source_event_id != _event_source_id(body):
        _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "event", "projection correlation or dedup identity changed")
    return event_id, sequence_no, body

def _validate_landed_external_event(row: tuple[Any, ...]) -> tuple[str, int, dict[str, Any]]:
    """Validate one external verification-point envelope and its exact metadata-only body."""

    event_id, sequence_no, source_event_id, correlation_id, event_kind, marker, summary, raw_body = row
    if (
        not isinstance(event_id, str)
        or not isinstance(sequence_no, int)
        or not isinstance(source_event_id, str)
        or event_kind != "verification"
        or marker != "point"
        or summary != _EXTERNAL_EVENT_SUMMARY
    ):
        _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "event", "external projection event envelope is invalid")
    try:
        body = _validate_external_body(raw_body)
    except KaizenDenied as error:
        if error.code == "DENIED_WORKFLOW_EVENT_INVALID":
            _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", error.fields.get("field", "body"), error.fields.get("reason", "invalid body"))
        raise
    expected_source = _external_identity_source(body) if body["record_kind"] == "identity" else _external_snapshot_source(body)
    if correlation_id != body["workflow_id"] or source_event_id != expected_source:
        _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "event", "external projection correlation or dedup identity changed")
    return event_id, sequence_no, body

def fold_external(
    events: list[tuple[Any, ...]],
    *,
    session_id: str,
    agent_run_id: str,
) -> list[dict[str, Any]]:
    """Fold external identity mappings and snapshots while freezing the first observed terminal state."""

    identities: dict[str, dict[str, Any]] = {}
    identity_by_workflow: dict[str, str] = {}
    workflows: dict[str, dict[str, Any]] = {}
    stable_keys = {
        "schema",
        "source",
        "authority",
        "control_confidence",
        "controls",
        "workflow_id",
        "session_id",
        "agent_run_id",
        "observation_key",
        "root_fingerprint",
        "relative_path",
        "scope",
        "provider_task_id",
    }
    for raw_event in events:
        event_id, sequence_no, body = _validate_landed_external_event(raw_event)
        if body["session_id"] != session_id or body["agent_run_id"] != agent_run_id:
            _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "scope", "external projection body is outside the requested session/run")
        observation_key = body["observation_key"]
        if body["record_kind"] == "identity":
            if observation_key in identities or body["workflow_id"] in identity_by_workflow:
                _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "observation_key", "external observation has multiple identity mappings")
            identities[observation_key] = body
            identity_by_workflow[body["workflow_id"]] = observation_key
            continue
        identity = identities.get(observation_key)
        if identity is None:
            _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "observation_key", "external snapshot precedes its identity mapping")
        if any(body.get(key) != identity.get(key) for key in stable_keys):
            _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "observation_key", "external snapshot identity metadata changed")
        current = workflows.get(body["workflow_id"])
        if current is not None and current["state"] in _EXTERNAL_TERMINAL_STATES:
            continue
        workflows[body["workflow_id"]] = {**body, "event_id": event_id, "sequence_no": sequence_no}
    result: list[dict[str, Any]] = []
    for row in workflows.values():
        view = dict(row)
        view.pop("record_kind", None)
        view.update({"freshness": "historical", "controls": {}, "authority": "observational", "control_confidence": "none"})
        result.append(view)
    return sorted(result, key=lambda row: (row["sequence_no"], row["workflow_id"]))
