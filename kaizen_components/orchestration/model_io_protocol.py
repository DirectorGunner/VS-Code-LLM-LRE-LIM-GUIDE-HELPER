"""Bounded in-memory chunk and ACK primitives for plaintext model-I/O boundaries."""

from __future__ import annotations

import base64
import binascii
import hashlib
from collections.abc import Iterable
from typing import Any, NoReturn

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from ..denials import KaizenDenied
from ..paths import shown_error


MAX_PAYLOAD_BYTES = 32 * 1024 * 1024
CHUNK_BYTES = 192 * 1024
MAX_CHUNKS = (MAX_PAYLOAD_BYTES + CHUNK_BYTES - 1) // CHUNK_BYTES
OUTBOUND_BOUNDARIES = frozenset({
    "query_configuration", "user_message", "callback_output", "control_request",
})
INBOUND_BOUNDARIES = frozenset({"sdk_message", "callback_input", "control_result"})
REVISION_SOURCE_BOUNDARIES = frozenset({"user_message", "callback_output", "control_request"})
OUTBOUND_TRANSITIONS = frozenset({
    ("prepared", "accepted"),
    ("prepared", "uncertain"),
    ("accepted", "committed"),
    ("accepted", "uncertain"),
})
CHUNK_KEYS = frozenset({
    "type", "transfer_id", "index", "count", "payload_bytes", "payload_sha256", "data_b64",
})
ACK_KEYS = frozenset({"type", "model_io_id", "payload_sha256", "payload_bytes", "delivery_state"})
MODEL_IO_ENTRY_COLUMNS = (
    "id", "created_at", "session_id", "agent_run_id", "created_event_id", "turn_id",
    "source_event_id", "direction", "boundary_kind", "payload_format", "payload",
    "payload_sha256", "payload_bytes", "delivery_state",
)
MODEL_IO_ENTRY_SELECT = ", ".join(MODEL_IO_ENTRY_COLUMNS)
MODEL_IO_ENTRY_METADATA_COLUMNS = tuple(column for column in MODEL_IO_ENTRY_COLUMNS if column != "payload")
MODEL_IO_ENTRY_METADATA_SELECT = ", ".join(MODEL_IO_ENTRY_METADATA_COLUMNS)
_INVARIANT_BASE_KEYS = frozenset({
    "model_io_id", "direction", "boundary_kind", "payload_bytes", "payload_sha256",
    "previous_delivery_state", "delivery_state",
})


def _deny(code: str, field: str, reason: str) -> NoReturn:
    """Raise a stable protocol denial without including model payload content."""

    raise KaizenDenied(
        code,
        {"field": field, "reason": reason, "required_action": word('runtime.orchestration.required_action.reject_boundary_without_provider')},
        exit_code=2,
    )


def entry_from_row(row: tuple[Any, ...] | None) -> dict[str, Any] | None:
    """Map a database row onto the stable model-I/O entry field names."""

    return dict(zip(MODEL_IO_ENTRY_COLUMNS, row, strict=True)) if row is not None else None


def event_source(phase: str, agent_run_id: str, source_event_id: str) -> str:
    """Derive a bounded deterministic agent-event dedup key without exposing caller identifiers."""

    digest = hashlib.sha256(canonical_json_bytes([agent_run_id, source_event_id])).hexdigest()
    return f"model_io:{phase}:{digest}"


def is_sha256(value: Any) -> bool:
    """Return whether ``value`` is a lowercase 64-character SHA-256 hexadecimal digest."""

    return isinstance(value, str) and len(value) == 64 and all(char in "0123456789abcdef" for char in value)


def require_identifier(value: Any, field: str) -> str:
    """Return one non-empty protocol identifier or deny the boundary."""

    if not isinstance(value, str) or not value:
        _deny("DENIED_MODEL_IO_REFERENCE", field, "must be a non-empty string")
    return value


def conditional_event_metadata(
    *,
    direction: str,
    boundary_kind: str,
    context_sha256: str | None = None,
    source_revision_id: str | None = None,
    revises_model_io_id: str | None = None,
) -> dict[str, Any]:
    """Return the exact model-I/O conditional event keys or fail closed on an invalid combination."""

    if boundary_kind == "query_configuration":
        if not is_sha256(context_sha256) or source_revision_id is not None or revises_model_io_id is not None:
            _deny("DENIED_MODEL_IO_EVENT_BODY", "context_sha256", "query_configuration requires only context_sha256")
        return {"context_sha256": context_sha256}
    if direction == "internal":
        if context_sha256 is not None or source_revision_id is not None:
            _deny("DENIED_MODEL_IO_EVENT_BODY", "revision", "revision metadata combination is invalid")
        return {"revises_model_io_id": require_identifier(revises_model_io_id, "revises_model_io_id"), "author": "user"}
    if context_sha256 is not None or revises_model_io_id is not None:
        _deny("DENIED_MODEL_IO_EVENT_BODY", "conditional", "conditional metadata is not allowed")
    if source_revision_id is not None:
        if direction != "outbound" or boundary_kind not in REVISION_SOURCE_BOUNDARIES:
            _deny("DENIED_MODEL_IO_EVENT_BODY", "source_revision_id", "not allowed for this boundary")
        return {"source_revision_id": require_identifier(source_revision_id, "source_revision_id")}
    return {}


def canonical_json_bytes(value: Any) -> bytes:
    """Serialize one outbound SDK envelope as deterministic UTF-8 JSON or fail before persistence."""

    try:
        return json_text(value, allow_nan=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError, UnicodeError) as error:
        raise KaizenDenied(
            "DENIED_MODEL_IO_SERIALIZATION",
            {"reason": shown_error(error), "required_action": word('runtime.orchestration.required_action.supply_finite_json_compatible')},
            exit_code=2,
        ) from error


def canonical_context_manifest(manifest: dict[str, Any]) -> bytes:
    """Serialize a context manifest with sorted object keys while preserving every caller-supplied list order."""

    if not isinstance(manifest, dict):
        _deny("DENIED_MODEL_IO_CONTEXT_MANIFEST", "manifest", "context manifest must be an object")
    return canonical_json_bytes(manifest)


def context_sha256(manifest: dict[str, Any]) -> str:
    """Hash the exact canonical ordered context manifest used for ``query_configuration`` evidence."""

    return hashlib.sha256(canonical_context_manifest(manifest)).hexdigest()


def validate_payload(
    payload: bytes | bytearray | memoryview,
    *,
    expected_payload_sha256: str | None = None,
    expected_payload_bytes: int | None = None,
) -> tuple[bytes, str, int]:
    """Return immutable bytes, SHA-256, and size after enforcing the model-I/O 32 MiB ceiling and expectations."""

    if not isinstance(payload, (bytes, bytearray, memoryview)):
        _deny("DENIED_MODEL_IO_PAYLOAD_TYPE", "payload", "payload must be bytes-like")
    exact = bytes(payload)
    size = len(exact)
    if size > MAX_PAYLOAD_BYTES:
        _deny("DENIED_MODEL_IO_PAYLOAD_SIZE", "payload_bytes", "payload exceeds 33554432 bytes")
    digest = hashlib.sha256(exact).hexdigest()
    if expected_payload_bytes is not None and (
        isinstance(expected_payload_bytes, bool)
        or not isinstance(expected_payload_bytes, int)
        or expected_payload_bytes != size
    ):
        _deny("DENIED_MODEL_IO_PAYLOAD_SIZE", "payload_bytes", "declared byte count does not match payload")
    if expected_payload_sha256 is not None and (
        not is_sha256(expected_payload_sha256) or expected_payload_sha256 != digest
    ):
        _deny("DENIED_MODEL_IO_PAYLOAD_HASH", "payload_sha256", "declared SHA-256 does not match payload")
    return exact, digest, size


def validate_occurrence_shape(
    direction: str,
    boundary_kind: str,
    payload_format: str,
    delivery_state: str,
    *,
    previous_delivery_state: str | None = None,
) -> None:
    """Enforce the exact model-I/O direction, boundary, format, state, and transition matrix."""

    if direction == "outbound" and boundary_kind in OUTBOUND_BOUNDARIES and payload_format == "sdk-json-v1":
        if previous_delivery_state is None and delivery_state == "prepared":
            return
        if previous_delivery_state is not None and (previous_delivery_state, delivery_state) in OUTBOUND_TRANSITIONS:
            return
    elif (
        direction == "inbound"
        and boundary_kind in INBOUND_BOUNDARIES
        and payload_format == "sdk-json-v1"
        and previous_delivery_state is None
        and delivery_state == "committed"
    ):
        return
    elif (
        direction == "internal"
        and boundary_kind == "revision"
        and payload_format == "revision-json-v1"
        and previous_delivery_state is None
        and delivery_state == "recorded"
    ):
        return
    _deny("DENIED_MODEL_IO_TRANSITION", "delivery_state", "invalid occurrence shape or state transition")



def chunk_payload(payload: bytes | bytearray | memoryview, transfer_id: str) -> list[dict[str, Any]]:
    """Split exact payload bytes into ordered 192 KiB base64 frames held only in memory."""

    if not isinstance(transfer_id, str) or not transfer_id:
        _deny("DENIED_MODEL_IO_CHUNK_FORMAT", "transfer_id", "transfer_id must be a non-empty string")
    exact, digest, size = validate_payload(payload)
    count = max(1, (size + CHUNK_BYTES - 1) // CHUNK_BYTES)
    return [
        {
            "type": "model_io_chunk",
            "transfer_id": transfer_id,
            "index": index,
            "count": count,
            "payload_bytes": size,
            "payload_sha256": digest,
            "data_b64": base64.b64encode(exact[index * CHUNK_BYTES:(index + 1) * CHUNK_BYTES]).decode("ascii"),
        }
        for index in range(count)
    ]


def assemble_chunks(chunks: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Validate and reassemble one complete ordered transfer, returning bytes plus verified metadata."""

    frames = list(chunks)
    if not frames or len(frames) > MAX_CHUNKS:
        _deny("DENIED_MODEL_IO_CHUNK_COUNT", "count", "transfer has no frames or exceeds the bounded count")
    first = frames[0]
    if not isinstance(first, dict) or set(first) != CHUNK_KEYS:
        _deny("DENIED_MODEL_IO_CHUNK_FORMAT", "keys", "frame keys do not match the model_io_chunk contract")
    transfer_id = first.get("transfer_id")
    count = first.get("count")
    declared_bytes = first.get("payload_bytes")
    declared_hash = first.get("payload_sha256")
    if not isinstance(transfer_id, str) or not transfer_id:
        _deny("DENIED_MODEL_IO_CHUNK_FORMAT", "transfer_id", "transfer_id must be a non-empty string")
    if isinstance(count, bool) or not isinstance(count, int) or count != len(frames):
        _deny("DENIED_MODEL_IO_CHUNK_COUNT", "count", "declared frame count does not match transfer")
    if (
        isinstance(declared_bytes, bool)
        or not isinstance(declared_bytes, int)
        or not 0 <= declared_bytes <= MAX_PAYLOAD_BYTES
    ):
        _deny("DENIED_MODEL_IO_CHUNK_SIZE", "payload_bytes", "declared payload size is invalid")
    if count != max(1, (declared_bytes + CHUNK_BYTES - 1) // CHUNK_BYTES):
        _deny("DENIED_MODEL_IO_CHUNK_COUNT", "count", "frame count is not canonical for payload size")
    if not is_sha256(declared_hash):
        _deny("DENIED_MODEL_IO_CHUNK_FORMAT", "payload_sha256", "declared SHA-256 is invalid")
    parts: list[bytes] = []
    for index, frame in enumerate(frames):
        if not isinstance(frame, dict) or set(frame) != CHUNK_KEYS or frame.get("type") != "model_io_chunk":
            _deny("DENIED_MODEL_IO_CHUNK_FORMAT", "keys", "frame keys or type do not match")
        if any(frame.get(key) != first.get(key) for key in ("transfer_id", "count", "payload_bytes", "payload_sha256")):
            _deny("DENIED_MODEL_IO_CHUNK_FORMAT", "metadata", "frame metadata changed within transfer")
        if frame.get("index") != index:
            _deny("DENIED_MODEL_IO_CHUNK_ORDER", "index", "frames must be contiguous and zero-based")
        encoded = frame.get("data_b64")
        if not isinstance(encoded, str):
            _deny("DENIED_MODEL_IO_CHUNK_FORMAT", "data_b64", "chunk data must be base64 text")
        try:
            part = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as error:
            raise KaizenDenied(
                "DENIED_MODEL_IO_CHUNK_FORMAT",
                {"field": "data_b64", "reason": word('runtime.orchestration.answer.invalid_base64'), "required_action": word('runtime.orchestration.required_action.reject_transfer')},
                exit_code=2,
            ) from error
        expected_length = CHUNK_BYTES if index < len(frames) - 1 else declared_bytes - index * CHUNK_BYTES
        if len(part) != expected_length:
            _deny("DENIED_MODEL_IO_CHUNK_SIZE", "data_b64", "decoded chunk length is not canonical")
        parts.append(part)
    exact, digest, size = validate_payload(
        b"".join(parts),
        expected_payload_sha256=declared_hash,
        expected_payload_bytes=declared_bytes,
    )
    return {"transfer_id": transfer_id, "payload": exact, "payload_sha256": digest, "payload_bytes": size}


def make_ack(model_io_id: str, payload_sha256: str, payload_bytes: int, delivery_state: str) -> dict[str, Any]:
    """Build the exact store/worker ACK object after durable commit."""

    ack = {
        "type": "model_io_ack",
        "model_io_id": model_io_id,
        "payload_sha256": payload_sha256,
        "payload_bytes": payload_bytes,
        "delivery_state": delivery_state,
    }
    validate_ack(ack, expected_payload_sha256=payload_sha256, expected_payload_bytes=payload_bytes)
    return ack


def validate_ack(
    ack: dict[str, Any],
    *,
    expected_payload_sha256: str,
    expected_payload_bytes: int,
    expected_model_io_id: str | None = None,
    expected_delivery_state: str | None = None,
) -> dict[str, Any]:
    """Return an exact matching ACK or deny release of the next Kaizen-controlled boundary."""

    if not isinstance(ack, dict) or set(ack) != ACK_KEYS or ack.get("type") != "model_io_ack":
        _deny("DENIED_MODEL_IO_ACK_MISMATCH", "ack", "ACK keys or type do not match")
    if not isinstance(ack.get("model_io_id"), str) or not ack["model_io_id"]:
        _deny("DENIED_MODEL_IO_ACK_MISMATCH", "model_io_id", "ACK row id is missing")
    if not is_sha256(expected_payload_sha256) or ack.get("payload_sha256") != expected_payload_sha256:
        _deny("DENIED_MODEL_IO_ACK_MISMATCH", "payload_sha256", "ACK hash does not match")
    if (
        isinstance(expected_payload_bytes, bool)
        or not isinstance(expected_payload_bytes, int)
        or ack.get("payload_bytes") != expected_payload_bytes
    ):
        _deny("DENIED_MODEL_IO_ACK_MISMATCH", "payload_bytes", "ACK byte count does not match")
    if expected_model_io_id is not None and ack.get("model_io_id") != expected_model_io_id:
        _deny("DENIED_MODEL_IO_ACK_MISMATCH", "model_io_id", "ACK row id does not match")
    if expected_delivery_state is not None and ack.get("delivery_state") != expected_delivery_state:
        _deny("DENIED_MODEL_IO_ACK_MISMATCH", "delivery_state", "ACK state does not match")
    if ack.get("delivery_state") not in {"prepared", "accepted", "committed", "uncertain", "recorded"}:
        _deny("DENIED_MODEL_IO_ACK_MISMATCH", "delivery_state", "ACK state is invalid")
    return ack
