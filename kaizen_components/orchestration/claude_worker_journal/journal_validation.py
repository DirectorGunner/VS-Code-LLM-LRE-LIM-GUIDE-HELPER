"""Bounded top-level function fragments for kaizen_components.orchestration.claude_worker_protocol."""

from __future__ import annotations

from ..claude_worker_support import (
    CAPABILITY_PROBE_EVIDENCE,
    CAPABILITY_PROBE_FEATURES,
    CAPABILITY_PROBE_VERSION,
    HOST_OPERATIONS,
    JOURNAL_CHUNK_BYTES,
    MAX_FRAME_BYTES,
    MAX_JOURNAL_PAYLOAD_BYTES,
    MAX_TURNS_MAX,
    MAX_TURNS_MIN,
    Mapping,
    OPTIONAL_TURN_OPERATIONS,
    PROTOCOL_VERSION,
    Sequence,
    TURN_EVENTS,
    WORKER_EVENTS,
    WorkerProtocolError,
    _BOUNDARY_KINDS,
    _ID_RE,
    _MAX_EFFORTS_PER_MODEL,
    _MAX_EFFORT_LENGTH,
    _MEDIA_TYPES,
    _SHA256_RE,
    _WORKFLOW_ID_RE,
    b64decode,
    b64encode,
    binascii,
    copy,
    json,
    re,
    sha256,
)
def canonical_sdk_json(value: Any) -> bytes:
    """Serialize one SDK boundary value deterministically as UTF-8 JSON and enforce the 32 MiB ceiling."""

    try:
        payload = json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    except (TypeError, ValueError) as error:
        raise WorkerProtocolError(field="journal.payload") from error
    if len(payload) > MAX_JOURNAL_PAYLOAD_BYTES:
        raise WorkerProtocolError("DENIED_WORKER_OVERSIZE", "journal.payload_bytes")
    return payload
def validate_workflow_relaunch_intent(value: Any) -> dict[str, Any]:
    """Validate one existing workflow_relaunch_intent_v1 before staging it for the private worker."""

    from ..workflow_contract import WorkflowServiceError, validate_workflow_input, workflow_input_sha256

    if not isinstance(value, Mapping):
        raise WorkerProtocolError("DENIED_WORKFLOW_EVENT_INVALID", "workflow.relaunch")
    route = value.get("route")
    if route not in {"resume", "restart", "rerun"}:
        raise WorkerProtocolError("DENIED_WORKFLOW_EVENT_INVALID", "workflow.relaunch.route")
    required = {
        "schema", "route", "session_id", "source_workflow_id", "source_model_io_id",
        "source_input", "source_input_sha256", "predecessor_state", "expected_input",
        "expected_input_sha256",
    }
    if route in {"resume", "rerun"}:
        required.add("predecessor_run_id")
    allowed = required | {"source_revision_id"}
    if set(value) != allowed and set(value) != required:
        raise WorkerProtocolError("DENIED_WORKFLOW_EVENT_INVALID", "workflow.relaunch")
    if value.get("schema") != "workflow_relaunch_intent_v1":
        raise WorkerProtocolError("DENIED_WORKFLOW_EVENT_INVALID", "workflow.relaunch.schema")
    for field in ("session_id", "source_workflow_id", "source_model_io_id"):
        item = value.get(field)
        if not isinstance(item, str) or _WORKFLOW_ID_RE.fullmatch(item) is None:
            raise WorkerProtocolError("DENIED_WORKFLOW_EVENT_INVALID", f"workflow.relaunch.{field}")
    source_revision_id = value.get("source_revision_id")
    if source_revision_id is not None \
            and (not isinstance(source_revision_id, str) or _WORKFLOW_ID_RE.fullmatch(source_revision_id) is None):
        raise WorkerProtocolError("DENIED_WORKFLOW_EVENT_INVALID", "workflow.relaunch.source_revision_id")
    predecessor_state = value.get("predecessor_state")
    if predecessor_state not in {"failed_to_start", "completed", "failed", "killed"} \
            or route == "resume" and predecessor_state != "killed":
        raise WorkerProtocolError("DENIED_WORKFLOW_EVENT_INVALID", "workflow.relaunch.predecessor_state")
    predecessor_run_id = value.get("predecessor_run_id")
    if route in {"resume", "rerun"}:
        if not isinstance(predecessor_run_id, str) or re.fullmatch(r"wf_[a-z0-9-]{6,256}", predecessor_run_id) is None:
            raise WorkerProtocolError("DENIED_WORKFLOW_EVENT_INVALID", "workflow.relaunch.predecessor_run_id")
    elif predecessor_run_id is not None:
        raise WorkerProtocolError("DENIED_WORKFLOW_EVENT_INVALID", "workflow.relaunch.predecessor_run_id")
    try:
        source_input = validate_workflow_input(value.get("source_input"))
        expected_input = validate_workflow_input(value.get("expected_input"))
    except WorkflowServiceError as error:
        raise WorkerProtocolError(error.code, error.field) from error
    if "scriptPath" in source_input or "scriptPath" in expected_input:
        raise WorkerProtocolError("DENIED_WORKFLOW_EVENT_INVALID", "workflow.input.scriptPath")
    if value.get("source_input_sha256") != workflow_input_sha256(source_input) \
            or value.get("expected_input_sha256") != workflow_input_sha256(expected_input):
        raise WorkerProtocolError("DENIED_MODEL_IO_REPLAY_MISMATCH", "workflow.relaunch.input_sha256")
    replay = copy.deepcopy(source_input)
    replay.pop("resumeFromRunId", None)
    if route in {"resume", "rerun"}:
        replay["resumeFromRunId"] = predecessor_run_id
    if expected_input != replay:
        raise WorkerProtocolError("DENIED_MODEL_IO_REPLAY_MISMATCH", "workflow.relaunch.expected_input")
    clean = copy.deepcopy(dict(value))
    clean["source_input"] = source_input
    clean["expected_input"] = expected_input
    return clean
def journal_chunks(
    payload: bytes,
    *,
    journal_id: str,
    boundary_kind: str,
    source_event_id: str,
) -> list[dict[str, Any]]:
    """Return strict ordered base64 chunk bodies for one in-memory model-I/O transfer."""

    if not isinstance(payload, bytes) or len(payload) > MAX_JOURNAL_PAYLOAD_BYTES:
        raise WorkerProtocolError("DENIED_WORKER_OVERSIZE", "journal.payload")
    _identifier(journal_id, "journal_id")
    _identifier(source_event_id, "source_event_id")
    if boundary_kind not in _BOUNDARY_KINDS:
        raise WorkerProtocolError(field="boundary_kind")
    digest = sha256(payload).hexdigest()
    raw_chunks = [payload[index:index + JOURNAL_CHUNK_BYTES]
                  for index in range(0, len(payload), JOURNAL_CHUNK_BYTES)] or [b""]
    count = len(raw_chunks)
    return [{
        "boundary_kind": boundary_kind,
        "source_event_id": source_event_id,
        "chunk": {
            "type": "model_io_chunk",
            "transfer_id": journal_id,
            "index": index,
            "count": count,
            "payload_bytes": len(payload),
            "payload_sha256": digest,
            "data_b64": b64encode(chunk).decode("ascii"),
        },
    } for index, chunk in enumerate(raw_chunks)]
def validate_journal_chunk(value: Any) -> dict[str, Any]:
    """Validate one exact 192 KiB-or-smaller journal chunk body without retaining its decoded bytes."""

    if not isinstance(value, Mapping):
        raise WorkerProtocolError(field="journal.chunk")
    required = {"boundary_kind", "source_event_id", "chunk"}
    if set(value) != required:
        raise WorkerProtocolError(field="journal.chunk")
    body = dict(value)
    _identifier(body["source_event_id"], "source_event_id")
    if body["boundary_kind"] not in _BOUNDARY_KINDS:
        raise WorkerProtocolError(field="boundary_kind")
    chunk_body = body["chunk"]
    chunk_required = {"type", "transfer_id", "index", "count", "payload_bytes", "payload_sha256", "data_b64"}
    if not isinstance(chunk_body, Mapping) or set(chunk_body) != chunk_required or chunk_body.get("type") != "model_io_chunk":
        raise WorkerProtocolError(field="journal.chunk")
    chunk_body = dict(chunk_body)
    _identifier(chunk_body["transfer_id"], "transfer_id")
    if not isinstance(chunk_body["payload_sha256"], str) or _SHA256_RE.fullmatch(chunk_body["payload_sha256"]) is None:
        raise WorkerProtocolError(field="payload_sha256")
    payload_bytes, index, count = chunk_body["payload_bytes"], chunk_body["index"], chunk_body["count"]
    max_chunks = (MAX_JOURNAL_PAYLOAD_BYTES + JOURNAL_CHUNK_BYTES - 1) // JOURNAL_CHUNK_BYTES
    if any(isinstance(item, bool) or not isinstance(item, int) for item in (payload_bytes, index, count)):
        raise WorkerProtocolError(field="journal.chunk")
    if not 0 <= payload_bytes <= MAX_JOURNAL_PAYLOAD_BYTES or not 1 <= count <= max_chunks or not 0 <= index < count:
        raise WorkerProtocolError("DENIED_WORKER_OVERSIZE", "journal.chunk")
    if count != max(1, (payload_bytes + JOURNAL_CHUNK_BYTES - 1) // JOURNAL_CHUNK_BYTES):
        raise WorkerProtocolError("DENIED_MODEL_IO_HASH_MISMATCH", "count")
    encoded = chunk_body["data_b64"]
    if not isinstance(encoded, str):
        raise WorkerProtocolError(field="data_b64")
    try:
        chunk = b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as error:
        raise WorkerProtocolError(field="data_b64") from error
    expected_chunk_bytes = JOURNAL_CHUNK_BYTES if index < count - 1 else payload_bytes - JOURNAL_CHUNK_BYTES * (count - 1)
    if len(chunk) != expected_chunk_bytes or len(chunk) > JOURNAL_CHUNK_BYTES:
        raise WorkerProtocolError("DENIED_MODEL_IO_HASH_MISMATCH", "data_b64")
    body["chunk"] = chunk_body
    return body
def validate_journal_ack(value: Any, *, journal_id: str, payload: bytes) -> dict[str, Any]:
    """Validate the exact DB ACK that releases a worker-held SDK boundary."""

    if not isinstance(value, Mapping):
        raise WorkerProtocolError(field="journal.ack")
    if set(value) != {"transfer_id", "ack"} or value.get("transfer_id") != journal_id:
        raise WorkerProtocolError(field="journal.ack")
    ack = value.get("ack")
    required = {"type", "model_io_id", "payload_sha256", "payload_bytes", "delivery_state"}
    if not isinstance(ack, Mapping) or set(ack) != required or ack.get("type") != "model_io_ack":
        raise WorkerProtocolError(field="journal.ack")
    _identifier(ack.get("model_io_id"), "model_io_id")
    expected = sha256(payload).hexdigest()
    if ack.get("payload_sha256") != expected or ack.get("payload_bytes") != len(payload):
        raise WorkerProtocolError("DENIED_MODEL_IO_HASH_MISMATCH", "journal.ack")
    if ack.get("delivery_state") != "committed":
        raise WorkerProtocolError(field="journal.ack.delivery_state")
    return {"transfer_id": journal_id, "ack": dict(ack)}
def _identifier(value: Any, field: str) -> str:
    if not isinstance(value, str) or _ID_RE.fullmatch(value) is None:
        raise WorkerProtocolError(field=field)
    return value
def _frame_bytes(value: Mapping[str, Any]) -> bytes:
    try:
        return (json.dumps(dict(value), ensure_ascii=True, separators=(",", ":")) + "\n").encode("utf-8")
    except (TypeError, ValueError) as error:
        raise WorkerProtocolError(field="frame") from error
def encode_frame(value: Mapping[str, Any]) -> bytes:
    """Validate and encode one newline-terminated frame within the loopback ceiling."""

    clean = validate_frame(value)
    payload = _frame_bytes(clean)
    if len(payload) > MAX_FRAME_BYTES:
        raise WorkerProtocolError("DENIED_WORKER_OVERSIZE", "frame")
    return payload
def decode_frame(value: bytes | str) -> dict[str, Any]:
    """Decode exactly one JSON object; trailing data and over-limit input are refused."""

    raw = value.encode("utf-8") if isinstance(value, str) else value
    if not isinstance(raw, bytes):
        raise WorkerProtocolError(field="frame")
    if len(raw) > MAX_FRAME_BYTES:
        raise WorkerProtocolError("DENIED_WORKER_OVERSIZE", "frame")
    if b"\n" in raw.rstrip(b"\r\n"):
        raise WorkerProtocolError(field="frame")
    try:
        decoded = raw.decode("utf-8")
        payload = json.loads(decoded)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise WorkerProtocolError(field="frame") from error
    return validate_frame(payload)
def validate_frame(value: Any) -> dict[str, Any]:
    """Public (in `__all__`) and undocumented: state it returns a shallow-copied dict, enforces `v == PROTOCOL_VERSION`, and applies the per-type (request/response/event) required/allowed-key plus `turn_id`/`seq` rules, raising `WorkerProtocolError`. Highest-value gap."""
    if not isinstance(value, Mapping) or value.get("v") != PROTOCOL_VERSION:
        raise WorkerProtocolError(field="v")
    frame = dict(value)
    frame_type = frame.get("type")
    if frame_type == "request":
        required, allowed = {"v", "type", "id", "op", "body"}, {
            "v", "type", "id", "op", "session_id", "turn_id", "body",
        }
        if not required.issubset(frame) or set(frame) - allowed:
            raise WorkerProtocolError(field="request")
        _identifier(frame.get("id"), "id")
        operation = frame.get("op")
        if operation not in HOST_OPERATIONS:
            raise WorkerProtocolError(field="op")
        if "session_id" not in frame:
            raise WorkerProtocolError(field="session_id")
        if operation in {"turn.start", "turn.release", "turn.steer", "turn.interrupt", "tool.result", "compaction.result"}:
            if "turn_id" not in frame:
                raise WorkerProtocolError(field="turn_id")
        elif operation not in OPTIONAL_TURN_OPERATIONS and "turn_id" in frame:
            raise WorkerProtocolError(field="turn_id")
    elif frame_type == "response":
        required, allowed = {"v", "type", "id", "ok"}, {"v", "type", "id", "ok", "body", "error"}
        if not required.issubset(frame) or set(frame) - allowed or not isinstance(frame.get("ok"), bool):
            raise WorkerProtocolError(field="response")
        _identifier(frame.get("id"), "id")
        if frame["ok"] and "error" in frame or not frame["ok"] and "body" in frame:
            raise WorkerProtocolError(field="response")
    elif frame_type == "event":
        required, allowed = {"v", "type", "event", "session_id", "seq", "body"}, {
            "v", "type", "event", "session_id", "turn_id", "seq", "body",
        }
        if not required.issubset(frame) or set(frame) - allowed:
            raise WorkerProtocolError(field="event")
        if frame.get("event") not in WORKER_EVENTS:
            raise WorkerProtocolError(field="event")
        event = frame.get("event")
        if event in TURN_EVENTS and "turn_id" not in frame:
            raise WorkerProtocolError(field="turn_id")
        if event == "initialized" and "turn_id" in frame:
            raise WorkerProtocolError(field="turn_id")
        seq = frame.get("seq")
        if isinstance(seq, bool) or not isinstance(seq, int) or seq < 1:
            raise WorkerProtocolError(field="seq")
    else:
        raise WorkerProtocolError(field="type")
    for field in ("session_id", "turn_id"):
        if field in frame:
            _identifier(frame[field], field)
    if "body" in frame and not isinstance(frame["body"], Mapping):
        raise WorkerProtocolError(field="body")
    if "error" in frame and not isinstance(frame["error"], Mapping):
        raise WorkerProtocolError(field="error")
    return frame
def capability_probe_digest(feature: str, challenge: str) -> str:
    """Bind one probe response to its requested feature and one-use host challenge."""

    import hashlib

    if feature not in CAPABILITY_PROBE_EVIDENCE:
        raise WorkerProtocolError(field="capability.feature")
    _identifier(challenge, "capability.challenge")
    material = (
        f"kaizen-capability-probe-v{CAPABILITY_PROBE_VERSION}\0{feature}\0{challenge}\0"
        f"{CAPABILITY_PROBE_EVIDENCE[feature]}"
    ).encode("utf-8")
    return hashlib.sha256(material).hexdigest()
def validate_capability_probe_result(value: Any, *, feature: str, challenge: str) -> dict[str, Any]:
    """Validate exact per-feature evidence; malformed or cross-feature claims fail closed."""

    if feature not in CAPABILITY_PROBE_FEATURES:
        raise WorkerProtocolError(field="capability.feature")
    _identifier(challenge, "capability.challenge")
    if not isinstance(value, Mapping):
        raise WorkerProtocolError(field="capability.result")
    required = {"probe_version", "feature", "challenge", "status", "evidence_sha256"}
    if feature == "diff_snapshots":
        required.add("artifact_ref")
    if set(value) != required:
        raise WorkerProtocolError(field="capability.result")
    if value.get("probe_version") != CAPABILITY_PROBE_VERSION \
            or value.get("feature") != feature or value.get("challenge") != challenge \
            or value.get("status") != "proven":
        raise WorkerProtocolError(field="capability.result")
    expected = capability_probe_digest(feature, challenge)
    if value.get("evidence_sha256") != expected:
        raise WorkerProtocolError(field="capability.evidence_sha256")
    clean = dict(value)
    if feature == "diff_snapshots":
        clean["artifact_ref"] = validate_reference(value.get("artifact_ref"))
    return clean
def validate_reference(value: Any) -> dict[str, Any]:
    """Validate the metadata-only reference shape; filesystem containment is checked by each reader."""

    if not isinstance(value, Mapping):
        raise WorkerProtocolError(field="reference")
    allowed = {"root", "path", "sha256", "bytes", "encoding", "media_type"}
    required = {"root", "path", "sha256", "bytes"}
    if not required.issubset(value) or set(value) - allowed:
        raise WorkerProtocolError(field="reference")
    root, path = value.get("root"), value.get("path")
    if root not in ("runtime", "cache"):
        raise WorkerProtocolError(field="reference.root")
    if not isinstance(path, str) or not path or len(path) > 4096 or "\\" in path or ":" in path or path.startswith("/"):
        raise WorkerProtocolError(field="reference.path")
    if any(ord(character) < 32 or ord(character) == 127 for character in path):
        raise WorkerProtocolError(field="reference.path")
    if any(part in ("", ".", "..") for part in path.split("/")):
        raise WorkerProtocolError(field="reference.path")
    digest = value.get("sha256")
    if not isinstance(digest, str) or _SHA256_RE.fullmatch(digest) is None:
        raise WorkerProtocolError(field="reference.sha256")
    byte_count = value.get("bytes")
    if isinstance(byte_count, bool) or not isinstance(byte_count, int) or byte_count < 0:
        raise WorkerProtocolError(field="reference.bytes")
    encoding = value.get("encoding")
    if encoding is not None and encoding != "utf-8":
        raise WorkerProtocolError(field="reference.encoding")
    media_type = value.get("media_type")
    if media_type is not None and media_type not in _MEDIA_TYPES:
        raise WorkerProtocolError(field="reference.media_type")
    return dict(value)
def sanitize_model_catalog(value: Any) -> list[dict[str, Any]]:
    """Return the account-specific public catalog or fail closed on malformed/duplicate entries."""

    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise WorkerProtocolError("DENIED_MODEL_UNAVAILABLE", "models")
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, raw in enumerate(value):
        if not isinstance(raw, Mapping):
            raise WorkerProtocolError("DENIED_MODEL_UNAVAILABLE", f"models[{index}]")
        model_id = raw["value"] if "value" in raw else raw.get("id")
        display = raw["displayName"] if "displayName" in raw else raw.get("label")
        description = raw.get("description", "")
        efforts = raw["supportedEffortLevels"] if "supportedEffortLevels" in raw else raw.get("reasoning_efforts", [])
        if not isinstance(model_id, str) or not model_id or len(model_id) > 256 or model_id in seen:
            raise WorkerProtocolError("DENIED_MODEL_UNAVAILABLE", f"models[{index}].id")
        if not isinstance(display, str) or not display or len(display) > 256 or not isinstance(description, str):
            raise WorkerProtocolError("DENIED_MODEL_UNAVAILABLE", f"models[{index}]")
        if not isinstance(efforts, list) or len(efforts) > _MAX_EFFORTS_PER_MODEL \
                or any(not isinstance(item, str) or not item or len(item) > _MAX_EFFORT_LENGTH
                       or item != item.strip() for item in efforts) \
                or len(set(efforts)) != len(efforts):
            raise WorkerProtocolError("DENIED_MODEL_UNAVAILABLE", f"models[{index}].reasoning_efforts")
        seen.add(model_id)
        result.append({
            "id": model_id,
            "label": display,
            "description": description[:1024],
            "reasoning_efforts": list(efforts),
            "supports_adaptive_thinking": raw.get("supportsAdaptiveThinking") is True,
            "supports_fast_mode": raw.get("supportsFastMode") is True,
        })
    if not result:
        raise WorkerProtocolError("DENIED_MODEL_UNAVAILABLE", "models")
    return result
def validate_profile(models: Sequence[Mapping[str, Any]], model: Any, effort: Any, max_turns: Any,
                     auth_mode: Any) -> dict[str, Any]:
    """Validate the immutable Claude conversation profile before records or provider calls."""

    if auth_mode != "subscription":
        raise WorkerProtocolError("DENIED_AUTH_MODE_MISMATCH", "auth_mode")
    if isinstance(max_turns, bool) or not isinstance(max_turns, int) or not (MAX_TURNS_MIN <= max_turns <= MAX_TURNS_MAX):
        raise WorkerProtocolError("MODEL_CALL_BUDGET_EXHAUSTED", "max_turns")
    selected = next((entry for entry in models if entry.get("id") == model), None)
    if selected is None:
        raise WorkerProtocolError("DENIED_MODEL_UNAVAILABLE", "model")
    allowed_efforts = selected.get("reasoning_efforts")
    if not isinstance(allowed_efforts, list):
        raise WorkerProtocolError("DENIED_EFFORT_UNSUPPORTED", "reasoning_effort")
    if effort is not None and (not isinstance(effort, str) or not effort or len(effort) > _MAX_EFFORT_LENGTH
                               or effort != effort.strip() or effort not in allowed_efforts):
        raise WorkerProtocolError("DENIED_EFFORT_UNSUPPORTED", "reasoning_effort")
    return {
        "model": model,
        **({"reasoning_effort": effort} if effort is not None else {}),
        "max_turns": max_turns,
        "auth_mode": auth_mode,
    }
