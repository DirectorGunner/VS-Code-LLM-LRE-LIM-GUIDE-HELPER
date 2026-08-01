"""Strict provider-visible capture envelopes and bounded in-memory chunk assembly."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import threading
from dataclasses import dataclass, field
from typing import Any, Mapping, NoReturn

from ..denials import KaizenDenied

MAX_PROVIDER_PAYLOAD_BYTES = 32 * 1024 * 1024
PROVIDER_CHUNK_BYTES = 192 * 1024
MAX_ACTIVE_TRANSFERS = 16
MAX_DISPLAY_TEXT_BYTES = 1024 * 1024

TRANSPORT_PROVIDERS = {
    "codex-vscode": "codex",
    "claude-vscode": "claude",
    "codex-cli": "codex",
    "claude-cli": "claude",
    "codex-hook": "codex",
    "claude-hook": "claude",
    "ollama": "ollama",
    "llama-cpp": "llama.cpp",
}
CODEX_OBSERVE_HOOK_EVENTS = (
    "SessionStart", "UserPromptSubmit", "PreToolUse", "PermissionRequest", "PostToolUse",
    "PreCompact", "PostCompact", "SubagentStart", "SubagentStop", "Stop",
)
CAPTURE_KINDS = frozenset({
    "user_prompt", "assistant_delta", "assistant_message", "assistant_final",
    "visible_reasoning_summary", "action_start", "action_progress", "action_result",
    "approval_request", "approval_result", "error", "status", "session_start",
    "session_end", "gap",
})
VISIBILITIES = frozenset({"displayed_to_user", "capture_gap"})
_EVENT_REQUIRED = frozenset({
    "type", "ingress_event_id", "provider", "transport_id", "vendor_session_root_id",
    "capture_kind", "visibility",
})
_EVENT_OPTIONAL = frozenset({
    "vendor_thread_id", "vendor_turn_id", "source_event_id", "source_sequence",
    "source_timestamp", "display_text", "supersedes_provider_io_id",
})
_PAYLOAD_KEYS = frozenset({
    "payload_format", "payload_b64", "payload_bytes", "payload_sha256",
})
_CHUNK_KEYS = frozenset({
    "type", "transfer_id", "index", "count", "payload_bytes", "payload_sha256", "data_b64",
})
_PAIR_KEYS = frozenset({
    "type", "pair_id", "occurrence_event", "gap_event",
    "occurrence_payload_bytes", "occurrence_payload_sha256",
    "gap_payload_bytes", "gap_payload_sha256",
})
_PAIR_FRAME_KEYS = frozenset({"pair", "member", "chunk"})
_PAIR_MEMBERS = ("occurrence", "gap")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _deny(code: str, field: str, action: str) -> NoReturn:
    raise KaizenDenied(code, {"field": field, "required_action": action}, exit_code=2)


def _bounded_identifier(value: Any, field: str, *, optional: bool = False) -> str | None:
    if value is None and optional:
        return None
    if not isinstance(value, str) or not value or "\x00" in value or len(value.encode("utf-8")) > 512:
        _deny("DENIED_PROVIDER_EVENT_INVALID", field, f"{field} must be bounded nonempty text")
    return value


def validate_provider_event(value: Any) -> dict[str, Any]:
    """Validate and normalize one provider-event-v1 metadata envelope without reading payload bytes."""

    if not isinstance(value, Mapping) or not _EVENT_REQUIRED.issubset(value) \
            or not set(value).issubset(_EVENT_REQUIRED | _EVENT_OPTIONAL):
        _deny(
            "DENIED_PROVIDER_EVENT_INVALID", "event",
            "event must contain only the provider-event-v1 fields",
        )
    event = dict(value)
    if event.get("type") != "provider-event-v1":
        _deny("DENIED_PROVIDER_EVENT_INVALID", "type", "type must be provider-event-v1")
    for field in ("ingress_event_id", "vendor_session_root_id"):
        event[field] = _bounded_identifier(event.get(field), field)
    for field in (
        "vendor_thread_id", "vendor_turn_id", "source_event_id", "source_timestamp",
        "supersedes_provider_io_id",
    ):
        event[field] = _bounded_identifier(event.get(field), field, optional=True)
        if event[field] is None:
            event.pop(field, None)
    transport_id = event.get("transport_id")
    provider = event.get("provider")
    if transport_id not in TRANSPORT_PROVIDERS or TRANSPORT_PROVIDERS[transport_id] != provider:
        _deny(
            "DENIED_PROVIDER_EVENT_TRANSPORT", "transport_id",
            "transport_id and provider must match one supported provider surface",
        )
    if event.get("capture_kind") not in CAPTURE_KINDS:
        _deny("DENIED_PROVIDER_EVENT_KIND", "capture_kind", "use one supported capture_kind")
    if event.get("visibility") not in VISIBILITIES \
            or (event["capture_kind"] == "gap") != (event["visibility"] == "capture_gap"):
        _deny(
            "DENIED_PROVIDER_EVENT_VISIBILITY", "visibility",
            "gap events use capture_gap; every other event uses displayed_to_user",
        )
    sequence = event.get("source_sequence")
    if sequence is not None and (
        isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < 0
    ):
        _deny(
            "DENIED_PROVIDER_EVENT_INVALID", "source_sequence",
            "source_sequence must be a nonnegative integer when present",
        )
    display_text = event.get("display_text")
    if display_text is not None and (
        not isinstance(display_text, str)
        or len(display_text.encode("utf-8")) > MAX_DISPLAY_TEXT_BYTES
    ):
        _deny(
            "DENIED_PROVIDER_EVENT_OVERSIZE", "display_text",
            "display_text must be UTF-8 text no larger than 1 MiB",
        )
    return event


def _validate_payload_identity(payload_bytes: Any, payload_sha256: Any) -> tuple[int, str]:
    if isinstance(payload_bytes, bool) or not isinstance(payload_bytes, int) \
            or not 0 <= payload_bytes <= MAX_PROVIDER_PAYLOAD_BYTES:
        _deny(
            "DENIED_PROVIDER_EVENT_OVERSIZE", "payload_bytes",
            "payload_bytes must be an integer from 0 through 33554432",
        )
    if not isinstance(payload_sha256, str) or _SHA256_RE.fullmatch(payload_sha256) is None:
        _deny(
            "DENIED_PROVIDER_EVENT_INVALID", "payload_sha256",
            "payload_sha256 must be lowercase hexadecimal SHA-256",
        )
    return payload_bytes, payload_sha256


def validate_inline_payload(value: Any) -> bytes:
    """Decode one exact bounded inline payload and verify its declared byte identity."""

    if not isinstance(value, Mapping) or set(value) != _PAYLOAD_KEYS \
            or value.get("payload_format") != "provider-event-bytes-v1":
        _deny(
            "DENIED_PROVIDER_EVENT_INVALID", "payload",
            "payload must contain the exact provider-event-bytes-v1 fields",
        )
    payload_bytes, payload_sha256 = _validate_payload_identity(
        value.get("payload_bytes"), value.get("payload_sha256"),
    )
    encoded = value.get("payload_b64")
    if not isinstance(encoded, str) or len(encoded) > ((MAX_PROVIDER_PAYLOAD_BYTES + 2) // 3) * 4:
        _deny("DENIED_PROVIDER_EVENT_OVERSIZE", "payload_b64", "payload_b64 exceeds the payload limit")
    try:
        payload = base64.b64decode(encoded, validate=True)
    except (ValueError, TypeError) as error:
        raise KaizenDenied(
            "DENIED_PROVIDER_EVENT_INVALID",
            {"field": "payload_b64", "required_action": "payload_b64 must be canonical base64"},
            exit_code=2,
        ) from error
    if len(payload) != payload_bytes or hashlib.sha256(payload).hexdigest() != payload_sha256:
        _deny(
            "DENIED_PROVIDER_EVENT_HASH_MISMATCH", "payload",
            "payload bytes must match payload_bytes and payload_sha256",
        )
    return payload


def provider_payload_envelope(payload: bytes) -> dict[str, Any]:
    """Return the canonical exact-byte identity envelope for one bounded provider payload."""

    raw = bytes(payload)
    if len(raw) > MAX_PROVIDER_PAYLOAD_BYTES:
        _deny(
            "DENIED_PROVIDER_EVENT_OVERSIZE", "payload",
            "provider payload must be no larger than 33554432 bytes",
        )
    return {
        "payload_format": "provider-event-bytes-v1",
        "payload_b64": base64.b64encode(raw).decode("ascii"),
        "payload_bytes": len(raw),
        "payload_sha256": hashlib.sha256(raw).hexdigest(),
    }


def provider_payload_chunks(payload: bytes, transfer_id: str) -> tuple[dict[str, Any], ...]:
    """Partition exact bytes into canonical loopback-safe provider_io_chunk values."""

    raw = bytes(payload)
    if len(raw) > MAX_PROVIDER_PAYLOAD_BYTES:
        _deny(
            "DENIED_PROVIDER_EVENT_OVERSIZE", "payload",
            "provider payload must be no larger than 33554432 bytes",
        )
    clean_transfer_id = _bounded_identifier(transfer_id, "transfer_id")
    payload_sha256 = hashlib.sha256(raw).hexdigest()
    count = max(1, (len(raw) + PROVIDER_CHUNK_BYTES - 1) // PROVIDER_CHUNK_BYTES)
    return tuple(
        {
            "type": "provider_io_chunk",
            "transfer_id": clean_transfer_id,
            "index": index,
            "count": count,
            "payload_bytes": len(raw),
            "payload_sha256": payload_sha256,
            "data_b64": base64.b64encode(
                raw[index * PROVIDER_CHUNK_BYTES:(index + 1) * PROVIDER_CHUNK_BYTES]
            ).decode("ascii"),
        }
        for index in range(count)
    )


def provider_capture_frames(
    event: Mapping[str, Any],
    payload: bytes,
    transfer_id: str,
) -> tuple[dict[str, Any], ...]:
    """Return canonical capture/record args sharing one validated event and stable transfer identity."""

    normalized = validate_provider_event(event)
    return tuple(
        {"event": dict(normalized), "chunk": chunk}
        for chunk in provider_payload_chunks(payload, transfer_id)
    )


def validate_provider_pair(value: Any) -> dict[str, Any]:
    """Validate one hook occurrence-plus-gap identity without reading either payload."""

    if not isinstance(value, Mapping) or set(value) != _PAIR_KEYS \
            or value.get("type") != "provider_io_pair_v1":
        _deny(
            "DENIED_PROVIDER_IO_PAIR_FORMAT", "pair",
            "pair must contain the exact provider_io_pair_v1 fields",
        )
    pair = dict(value)
    pair["pair_id"] = _bounded_identifier(pair.get("pair_id"), "pair_id")
    occurrence = validate_provider_event(pair.get("occurrence_event"))
    gap = validate_provider_event(pair.get("gap_event"))
    if not occurrence["transport_id"].endswith("-hook") \
            or occurrence["capture_kind"] == "gap" or occurrence["visibility"] != "displayed_to_user" \
            or gap["capture_kind"] != "gap" or gap["visibility"] != "capture_gap" \
            or gap["ingress_event_id"] != f"{occurrence['ingress_event_id']}:gap-after" \
            or any(
                occurrence.get(field) != gap.get(field)
                for field in ("provider", "transport_id", "vendor_session_root_id", "vendor_turn_id")
            ):
        _deny(
            "DENIED_PROVIDER_IO_PAIR_IDENTITY", "pair",
            "pair must bind one provider occurrence to its exact following visibility gap",
        )
    occurrence_bytes, occurrence_sha256 = _validate_payload_identity(
        pair.get("occurrence_payload_bytes"), pair.get("occurrence_payload_sha256"),
    )
    gap_bytes, gap_sha256 = _validate_payload_identity(
        pair.get("gap_payload_bytes"), pair.get("gap_payload_sha256"),
    )
    pair.update({
        "occurrence_event": occurrence,
        "gap_event": gap,
        "occurrence_payload_bytes": occurrence_bytes,
        "occurrence_payload_sha256": occurrence_sha256,
        "gap_payload_bytes": gap_bytes,
        "gap_payload_sha256": gap_sha256,
    })
    return pair


def _pair_transfer_id(pair_id: str, member: str) -> str:
    digest = hashlib.sha256(pair_id.encode("utf-8")).hexdigest()
    return f"provider-pair-{digest}:{member}"


def provider_capture_pair_frames(
    occurrence_event: Mapping[str, Any],
    occurrence_payload: bytes,
    gap_event: Mapping[str, Any],
    gap_payload: bytes,
    pair_id: str,
) -> tuple[dict[str, Any], ...]:
    """Return bounded canonical frames for one atomic hook occurrence-plus-gap commit."""

    occurrence_raw = bytes(occurrence_payload)
    gap_raw = bytes(gap_payload)
    pair = validate_provider_pair({
        "type": "provider_io_pair_v1",
        "pair_id": pair_id,
        "occurrence_event": dict(occurrence_event),
        "gap_event": dict(gap_event),
        "occurrence_payload_bytes": len(occurrence_raw),
        "occurrence_payload_sha256": hashlib.sha256(occurrence_raw).hexdigest(),
        "gap_payload_bytes": len(gap_raw),
        "gap_payload_sha256": hashlib.sha256(gap_raw).hexdigest(),
    })
    frames: list[dict[str, Any]] = []
    for member, payload in (("occurrence", occurrence_raw), ("gap", gap_raw)):
        frames.extend(
            {"pair": dict(pair), "member": member, "chunk": chunk}
            for chunk in provider_payload_chunks(
                payload,
                _pair_transfer_id(str(pair["pair_id"]), member),
            )
        )
    return tuple(frames)


def validate_provider_chunk(value: Any) -> tuple[dict[str, Any], bytes]:
    """Validate one canonical 192 KiB-or-smaller provider_io_chunk."""

    if not isinstance(value, Mapping) or set(value) != _CHUNK_KEYS \
            or value.get("type") != "provider_io_chunk":
        _deny(
            "DENIED_PROVIDER_IO_CHUNK_FORMAT", "chunk",
            "chunk must contain the exact provider_io_chunk fields",
        )
    chunk = dict(value)
    chunk["transfer_id"] = _bounded_identifier(chunk.get("transfer_id"), "transfer_id")
    payload_bytes, payload_sha256 = _validate_payload_identity(
        chunk.get("payload_bytes"), chunk.get("payload_sha256"),
    )
    index, count = chunk.get("index"), chunk.get("count")
    max_count = max(1, (MAX_PROVIDER_PAYLOAD_BYTES + PROVIDER_CHUNK_BYTES - 1) // PROVIDER_CHUNK_BYTES)
    if any(isinstance(item, bool) or not isinstance(item, int) for item in (index, count)) \
            or not 1 <= count <= max_count or not 0 <= index < count:
        _deny(
            "DENIED_PROVIDER_IO_CHUNK_ORDER", "chunk",
            "chunk index/count must describe one bounded ordered transfer",
        )
    if count != max(1, (payload_bytes + PROVIDER_CHUNK_BYTES - 1) // PROVIDER_CHUNK_BYTES):
        _deny(
            "DENIED_PROVIDER_IO_CHUNK_COUNT", "count",
            "chunk count must be canonical for payload_bytes",
        )
    encoded = chunk.get("data_b64")
    if not isinstance(encoded, str) or len(encoded) > ((PROVIDER_CHUNK_BYTES + 2) // 3) * 4:
        _deny("DENIED_PROVIDER_IO_CHUNK_SIZE", "data_b64", "chunk exceeds 192 KiB")
    try:
        decoded = base64.b64decode(encoded, validate=True)
    except (TypeError, ValueError) as error:
        raise KaizenDenied(
            "DENIED_PROVIDER_IO_CHUNK_FORMAT",
            {"field": "data_b64", "required_action": "chunk data must be canonical base64"},
            exit_code=2,
        ) from error
    expected = (
        PROVIDER_CHUNK_BYTES
        if index < count - 1
        else payload_bytes - PROVIDER_CHUNK_BYTES * (count - 1)
    )
    if len(decoded) != expected:
        _deny(
            "DENIED_PROVIDER_IO_CHUNK_SIZE", "data_b64",
            "decoded chunk length must match the canonical transfer partition",
        )
    chunk["payload_bytes"], chunk["payload_sha256"] = payload_bytes, payload_sha256
    return chunk, decoded


@dataclass
class _Transfer:
    event_identity: tuple[Any, ...]
    payload_sha256: str
    payload_bytes: int
    count: int
    chunks: list[bytes] = field(default_factory=list)


class ProviderChunkAssembler:
    """Hold only bounded incomplete transfers in memory; completed bytes go directly to Turso."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._active: dict[str, _Transfer] = {}

    @staticmethod
    def _event_identity(event: Mapping[str, Any]) -> tuple[Any, ...]:
        return tuple((key, event.get(key)) for key in sorted(event))

    def accept(self, event: Mapping[str, Any], value: Any) -> tuple[bytes | None, int]:
        chunk, decoded = validate_provider_chunk(value)
        transfer_id = str(chunk["transfer_id"])
        identity = self._event_identity(event)
        signature = (
            identity, str(chunk["payload_sha256"]), int(chunk["payload_bytes"]), int(chunk["count"]),
        )
        with self._lock:
            state = self._active.get(transfer_id)
            if state is None:
                if chunk["index"] != 0:
                    _deny(
                        "DENIED_PROVIDER_IO_CHUNK_ORDER", "index",
                        "a new transfer must begin with chunk index 0",
                    )
                if len(self._active) >= MAX_ACTIVE_TRANSFERS:
                    _deny(
                        "DENIED_PROVIDER_IO_CHUNK_LIMIT", "transfer_id",
                        "finish an active provider transfer before starting another",
                    )
                state = _Transfer(identity, signature[1], signature[2], signature[3])
                self._active[transfer_id] = state
            elif (
                state.event_identity, state.payload_sha256, state.payload_bytes, state.count
            ) != signature:
                _deny(
                    "DENIED_PROVIDER_IO_REPLAY_MISMATCH", "transfer_id",
                    "a transfer_id may only replay its exact original envelope",
                )
            if chunk["index"] != len(state.chunks):
                _deny(
                    "DENIED_PROVIDER_IO_CHUNK_ORDER", "index",
                    "chunks must arrive once in contiguous index order",
                )
            state.chunks.append(decoded)
            next_index = len(state.chunks)
            if next_index < state.count:
                return None, next_index
            payload = b"".join(state.chunks)
            del self._active[transfer_id]
        if len(payload) != state.payload_bytes or hashlib.sha256(payload).hexdigest() != state.payload_sha256:
            _deny(
                "DENIED_PROVIDER_EVENT_HASH_MISMATCH", "chunk",
                "assembled bytes must match payload_bytes and payload_sha256",
            )
        return payload, next_index


@dataclass
class _PairTransfer:
    identity: tuple[Any, ...]
    pair: dict[str, Any]
    occurrence_chunks: list[bytes] = field(default_factory=list)
    gap_chunks: list[bytes] = field(default_factory=list)
    occurrence_payload: bytes | None = None


class ProviderPairAssembler:
    """Stage at most one bounded hook pair until both exact payloads can commit atomically."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._active: _PairTransfer | None = None

    @staticmethod
    def _identity(pair: Mapping[str, Any]) -> tuple[Any, ...]:
        return (json.dumps(pair, ensure_ascii=True, sort_keys=True, separators=(",", ":")),)

    def clear(self) -> None:
        with self._lock:
            self._active = None

    def accept(
        self,
        value: Any,
    ) -> tuple[tuple[bytes, bytes] | None, str, int]:
        """Accept one canonical member chunk; clear all staged bytes on completion or rejection."""

        try:
            if not isinstance(value, Mapping) or set(value) != _PAIR_FRAME_KEYS:
                _deny(
                    "DENIED_PROVIDER_IO_PAIR_FORMAT", "args",
                    "pair capture requires exactly pair, member, and chunk",
                )
            pair = validate_provider_pair(value.get("pair"))
            member = value.get("member")
            if member not in _PAIR_MEMBERS:
                _deny(
                    "DENIED_PROVIDER_IO_PAIR_FORMAT", "member",
                    "pair member must be occurrence or gap",
                )
            chunk, decoded = validate_provider_chunk(value.get("chunk"))
            expected_transfer_id = _pair_transfer_id(str(pair["pair_id"]), str(member))
            expected_bytes = int(pair[f"{member}_payload_bytes"])
            expected_sha256 = str(pair[f"{member}_payload_sha256"])
            if chunk["transfer_id"] != expected_transfer_id \
                    or chunk["payload_bytes"] != expected_bytes \
                    or chunk["payload_sha256"] != expected_sha256:
                _deny(
                    "DENIED_PROVIDER_IO_PAIR_IDENTITY", "chunk",
                    "pair chunk identity must match its declared member payload",
                )
            identity = self._identity(pair)
            with self._lock:
                state = self._active
                if state is None:
                    if member != "occurrence" or chunk["index"] != 0:
                        _deny(
                            "DENIED_PROVIDER_IO_CHUNK_ORDER", "index",
                            "a new pair must begin with occurrence chunk index 0",
                        )
                    state = _PairTransfer(identity, pair)
                    self._active = state
                elif state.identity != identity:
                    _deny(
                        "DENIED_PROVIDER_IO_REPLAY_MISMATCH", "pair_id",
                        "finish or reject the active exact pair before starting another",
                    )
                chunks = (
                    state.occurrence_chunks if member == "occurrence" else state.gap_chunks
                )
                expected_member = "occurrence" if state.occurrence_payload is None else "gap"
                if member != expected_member or chunk["index"] != len(chunks):
                    _deny(
                        "DENIED_PROVIDER_IO_CHUNK_ORDER", "index",
                        "pair chunks must arrive once in occurrence-then-gap contiguous order",
                    )
                chunks.append(decoded)
                if len(chunks) < chunk["count"]:
                    return None, str(member), len(chunks)
                payload = b"".join(chunks)
                if len(payload) != expected_bytes or hashlib.sha256(payload).hexdigest() != expected_sha256:
                    _deny(
                        "DENIED_PROVIDER_EVENT_HASH_MISMATCH", "chunk",
                        "assembled pair member must match its declared byte identity",
                    )
                chunks.clear()
                if member == "occurrence":
                    state.occurrence_payload = payload
                    return None, "gap", 0
                occurrence_payload = state.occurrence_payload
                if occurrence_payload is None:
                    _deny(
                        "DENIED_PROVIDER_IO_CHUNK_ORDER", "member",
                        "the occurrence payload must complete before the gap payload",
                    )
                self._active = None
                return (occurrence_payload, payload), "complete", 0
        except Exception:
            self.clear()
            raise


__all__ = [
    "CAPTURE_KINDS", "CODEX_OBSERVE_HOOK_EVENTS", "MAX_PROVIDER_PAYLOAD_BYTES",
    "PROVIDER_CHUNK_BYTES", "TRANSPORT_PROVIDERS", "ProviderChunkAssembler",
    "ProviderPairAssembler", "provider_capture_frames", "provider_capture_pair_frames",
    "provider_payload_chunks", "provider_payload_envelope", "validate_inline_payload",
    "validate_provider_chunk", "validate_provider_event", "validate_provider_pair",
]
