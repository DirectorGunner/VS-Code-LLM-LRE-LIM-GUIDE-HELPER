"""Authoritative model-I/O history and immutable user-revision wire services."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import threading
import time
import uuid
from collections.abc import Callable, Mapping
from typing import Any

from .. import agent_runs
from ..denials import KaizenDenied
from ..session_protocol import canonical_snippet, read_resume_metadata
from .model_io_protocol import CHUNK_BYTES, MAX_CHUNKS, MAX_PAYLOAD_BYTES, canonical_json_bytes, is_sha256
from .model_io_store import ModelIOStore
from .session_drive import TURN_IDLE, TURN_TERMINAL


def _deny(code: str, field: str, required_action: str) -> None:
    """Raise one payload-free history denial suitable for the loopback wire."""

    raise KaizenDenied(code, {"field": field, "required_action": required_action}, exit_code=2)


def _identifier(value: Any, field: str) -> str:
    """Return one bounded nonempty wire identifier."""

    if not isinstance(value, str) or not value or len(value) > 512 or "\x00" in value:
        _deny("DENIED_MODEL_IO_REFERENCE", field, f"{field} must be a bounded nonempty string")
    return value


class HistoryService:
    """Project exact model-I/O bytes as base64 and record immutable edited copies."""

    def __init__(self, store: ModelIOStore) -> None:
        """Bind the authoritative store and initialize bounded in-memory upload assembly state."""

        self._store = store
        self._revision_uploads: dict[str, dict[str, Any]] = {}
        self._revision_upload_lock = threading.RLock()

    def list_model_io(self, args: Mapping[str, Any]) -> dict[str, Any]:
        """Return metadata or one exact run-bounded chunk without exceeding the loopback frame ceiling."""

        agent_run_id = _identifier(args.get("agent_run_id"), "agent_run_id")
        if "model_io_id" in args or "index" in args:
            if set(args) != {"agent_run_id", "model_io_id", "index"}:
                _deny("DENIED_MODEL_IO_HISTORY_ARGS", "args", "provide exactly agent_run_id, model_io_id, and index")
            model_io_id = _identifier(args.get("model_io_id"), "model_io_id")
            chunk = self._store.read_payload_chunk(agent_run_id, model_io_id, args.get("index"))
            entry = chunk["entry"]
            frame = {
                "type": "model_io_chunk",
                "transfer_id": model_io_id,
                "index": chunk["index"],
                "count": chunk["count"],
                "payload_bytes": entry["payload_bytes"],
                "payload_sha256": entry["payload_sha256"],
                "data_b64": base64.b64encode(chunk["payload"]).decode("ascii"),
            }
            return {"status": "OK", "agent_run_id": agent_run_id, "entry": entry, "chunk": frame}
        if not set(args) <= {"agent_run_id", "after_id", "limit"}:
            _deny("DENIED_MODEL_IO_HISTORY_ARGS", "args", "use only agent_run_id, after_id, and limit")
        after_id = args.get("after_id")
        if after_id is not None:
            after_id = _identifier(after_id, "after_id")
        limit = args.get("limit", 100)
        projected = self._store.list_entry_metadata(agent_run_id, after_id=after_id, limit=limit)
        return {
            "status": "OK",
            "agent_run_id": agent_run_id,
            "entries": projected,
            "after_id": after_id,
            "next_after_id": projected[-1]["id"] if projected else after_id,
        }

    def revise(self, args: Mapping[str, Any]) -> dict[str, Any]:
        """Record one canonical revision BLOB while leaving its provider/user original immutable."""

        chunk_fields = {"transfer_id", "index", "count", "payload_bytes", "payload_sha256", "data_b64"}
        if set(args) & chunk_fields:
            return self._revise_chunk(args)
        agent_run_id = _identifier(args.get("agent_run_id"), "agent_run_id")
        revises_model_io_id = _identifier(args.get("revises_model_io_id"), "revises_model_io_id")
        original = self._store.get(revises_model_io_id)
        if original is None:
            _deny("DENIED_MODEL_IO_NOT_FOUND", "revises_model_io_id", "refresh authoritative history")
        reason = args.get("reason")
        if not isinstance(reason, str) or not reason.strip() or len(reason.encode("utf-8")) > 4096 or "\x00" in reason:
            _deny("DENIED_REVISION_REASON", "reason", "provide a nonempty reason no larger than 4096 UTF-8 bytes")
        if "edited_payload" not in args:
            _deny("DENIED_REVISION_PAYLOAD", "edited_payload", "provide the complete edited JSON-compatible copy")
        correlation_id = args.get("correlation_id")
        source_event_id = _identifier(correlation_id, "correlation_id") if correlation_id is not None else f"revision:{uuid.uuid4()}"
        turn_id = args.get("turn_id")
        if turn_id is not None:
            turn_id = _identifier(turn_id, "turn_id")
        payload = canonical_json_bytes({
            "edited_payload": args["edited_payload"],
            "reason": reason,
            "revises_model_io_id": revises_model_io_id,
        })
        if len(payload) > MAX_PAYLOAD_BYTES:
            _deny("DENIED_MODEL_IO_PAYLOAD_SIZE", "edited_payload", "the canonical revision envelope exceeds 33554432 bytes")
        ack = self._store.record_revision(
            session_id=str(original["session_id"]),
            agent_run_id=agent_run_id,
            source_event_id=source_event_id,
            payload=payload,
            revises_model_io_id=revises_model_io_id,
            turn_id=turn_id,
        )
        return {
            "status": "OK",
            "revision_id": ack["model_io_id"],
            "payload_sha256": ack["payload_sha256"],
            "payload_bytes": ack["payload_bytes"],
            "delivery_state": ack["delivery_state"],
        }

    def _revise_chunk(self, args: Mapping[str, Any]) -> dict[str, Any]:
        """Assemble one bounded sequential edited-payload upload in memory, then record it atomically."""

        required = {
            "agent_run_id", "revises_model_io_id", "reason", "transfer_id", "index", "count",
            "payload_bytes", "payload_sha256", "data_b64",
        }
        allowed = required | {"turn_id", "correlation_id"}
        if not required <= set(args) or not set(args) <= allowed:
            _deny("DENIED_MODEL_IO_REVISION_CHUNK", "args", "provide the exact revision chunk fields")
        agent_run_id = _identifier(args.get("agent_run_id"), "agent_run_id")
        revises_model_io_id = _identifier(args.get("revises_model_io_id"), "revises_model_io_id")
        transfer_id = _identifier(args.get("transfer_id"), "transfer_id")
        reason = args.get("reason")
        if not isinstance(reason, str) or not reason.strip() or len(reason.encode("utf-8")) > 4096 or "\x00" in reason:
            _deny("DENIED_REVISION_REASON", "reason", "provide a nonempty reason no larger than 4096 UTF-8 bytes")
        turn_id = args.get("turn_id")
        if turn_id is not None:
            turn_id = _identifier(turn_id, "turn_id")
        correlation_id = args.get("correlation_id")
        if correlation_id is not None:
            correlation_id = _identifier(correlation_id, "correlation_id")
        index = args.get("index")
        count = args.get("count")
        payload_bytes = args.get("payload_bytes")
        payload_sha256 = args.get("payload_sha256")
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < MAX_CHUNKS:
            _deny("DENIED_MODEL_IO_CHUNK_ORDER", "index", "chunk index is outside the canonical range")
        if isinstance(payload_bytes, bool) or not isinstance(payload_bytes, int) or not 0 <= payload_bytes <= MAX_PAYLOAD_BYTES:
            _deny("DENIED_MODEL_IO_CHUNK_SIZE", "payload_bytes", "declared edited payload size is invalid")
        canonical_count = max(1, (payload_bytes + CHUNK_BYTES - 1) // CHUNK_BYTES)
        if isinstance(count, bool) or not isinstance(count, int) or count != canonical_count:
            _deny("DENIED_MODEL_IO_CHUNK_COUNT", "count", "declared chunk count is not canonical")
        if index >= count:
            _deny("DENIED_MODEL_IO_CHUNK_ORDER", "index", "chunk index exceeds the canonical count")
        if not is_sha256(payload_sha256):
            _deny("DENIED_MODEL_IO_CHUNK_FORMAT", "payload_sha256", "declared SHA-256 is invalid")
        encoded = args.get("data_b64")
        if not isinstance(encoded, str) or len(encoded) > ((CHUNK_BYTES + 2) // 3) * 4:
            _deny("DENIED_MODEL_IO_CHUNK_FORMAT", "data_b64", "chunk data is not bounded base64 text")
        try:
            part = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError):
            _deny("DENIED_MODEL_IO_CHUNK_FORMAT", "data_b64", "chunk data is invalid base64")
        expected_length = CHUNK_BYTES if index < count - 1 else payload_bytes - index * CHUNK_BYTES
        if len(part) != expected_length:
            _deny("DENIED_MODEL_IO_CHUNK_SIZE", "data_b64", "decoded chunk length is not canonical")

        identity = (
            agent_run_id, revises_model_io_id, reason, count, payload_bytes, payload_sha256,
            turn_id, correlation_id,
        )
        now = time.monotonic()
        complete: bytes | None = None
        with self._revision_upload_lock:
            expired = [key for key, value in self._revision_uploads.items() if now - value["updated_at"] > 120.0]
            for key in expired:
                self._revision_uploads.pop(key, None)
            state = self._revision_uploads.get(transfer_id)
            if state is None:
                if index != 0:
                    _deny("DENIED_MODEL_IO_CHUNK_ORDER", "index", "a revision upload must start at index zero")
                if sum("result" not in upload for upload in self._revision_uploads.values()) >= 2:
                    _deny("DENIED_MODEL_IO_REVISION_CHUNK", "transfer_id", "finish an active revision upload first")
                completed = sorted(
                    (
                        (value["updated_at"], key)
                        for key, value in self._revision_uploads.items()
                        if "result" in value
                    ),
                )
                while len(self._revision_uploads) >= 8 and completed:
                    _, completed_id = completed.pop(0)
                    self._revision_uploads.pop(completed_id, None)
                if len(self._revision_uploads) >= 8:
                    _deny("DENIED_MODEL_IO_REVISION_CHUNK", "transfer_id", "finish an active revision upload first")
                state = {"identity": identity, "parts": [], "updated_at": now}
                self._revision_uploads[transfer_id] = state
            if state["identity"] != identity:
                _deny("DENIED_MODEL_IO_CHUNK_FORMAT", "metadata", "revision transfer metadata changed")
            if "result" in state:
                if index != count - 1 or state.get("last_part") != part:
                    _deny("DENIED_MODEL_IO_CHUNK_ORDER", "index", "a completed transfer accepts only an exact final ACK retry")
                return dict(state["result"])
            if state.get("finalizing"):
                _deny("DENIED_MODEL_IO_REVISION_CHUNK", "transfer_id", "the revision transfer is finalizing")
            parts = state["parts"]
            next_index = len(parts)
            if index == next_index:
                parts.append(part)
                state["updated_at"] = now
                next_index += 1
            elif index != next_index - 1 or not parts or parts[-1] != part:
                _deny("DENIED_MODEL_IO_CHUNK_ORDER", "index", "revision chunks must be contiguous and retry only the last ACK")
            if next_index == count:
                complete = b"".join(parts)
                state["finalizing"] = True
        if complete is None:
            return {"status": "OK", "transfer_id": transfer_id, "next_index": next_index, "complete": False}
        if len(complete) != payload_bytes or hashlib.sha256(complete).hexdigest() != payload_sha256:
            with self._revision_upload_lock:
                self._revision_uploads.pop(transfer_id, None)
            _deny("DENIED_MODEL_IO_PAYLOAD_HASH", "payload_sha256", "assembled edited payload does not match its declaration")
        try:
            edited_payload = json.loads(complete.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            with self._revision_upload_lock:
                self._revision_uploads.pop(transfer_id, None)
            _deny("DENIED_REVISION_PAYLOAD", "edited_payload", "assembled edited payload must be UTF-8 JSON")
        try:
            result = self.revise({
                "agent_run_id": agent_run_id,
                "revises_model_io_id": revises_model_io_id,
                "edited_payload": edited_payload,
                "reason": reason,
                "correlation_id": correlation_id or f"revision-upload:{transfer_id}",
                **({"turn_id": turn_id} if turn_id is not None else {}),
            })
        except Exception:
            with self._revision_upload_lock:
                self._revision_uploads.pop(transfer_id, None)
            raise
        completed_result = {**result, "transfer_id": transfer_id, "next_index": count, "complete": True}
        with self._revision_upload_lock:
            self._revision_uploads[transfer_id] = {
                "identity": identity,
                "last_part": part,
                "result": completed_result,
                "updated_at": time.monotonic(),
            }
        return completed_result

    def audit_original(
        self,
        *,
        agent_run_id: str,
        original_model_io_id: str,
        tool: str,
        call_id: str,
    ) -> dict[str, Any]:
        """Load one committed execute callback and prove its approval-card identity."""

        run_id = _identifier(agent_run_id, "agent_run_id")
        model_io_id = _identifier(original_model_io_id, "original_model_io_id")
        expected_tool = _identifier(tool, "tool")
        expected_call = _identifier(call_id, "call_id")
        original = self._store.get(model_io_id)
        if original is None:
            _deny("DENIED_MODEL_IO_NOT_FOUND", "original_model_io_id", "refresh the pending audit approval")
        if (
            original.get("agent_run_id") != run_id
            or original.get("direction") != "inbound"
            or original.get("boundary_kind") != "callback_input"
            or original.get("payload_format") != "sdk-json-v1"
            or original.get("delivery_state") != "committed"
        ):
            _deny("DENIED_AUDIT_OUTPUT_ORIGINAL", "original_model_io_id", "use the committed callback input from this run")
        payload = self._json_object(original.get("payload"), "original_model_io_id")
        if (
            set(payload) != {"callback", "name", "input", "call_id"}
            or payload.get("callback") != "tool"
            or payload.get("name") != expected_tool
            or payload.get("call_id") != expected_call
            or not isinstance(payload.get("input"), Mapping)
        ):
            _deny("DENIED_AUDIT_OUTPUT_ORIGINAL", "original_model_io_id", "approval metadata does not match the committed callback")
        return {"entry": original, "payload": payload, "input": dict(payload["input"])}

    def select_audit_revision(
        self,
        *,
        agent_run_id: str,
        original_model_io_id: str,
        source_revision_id: str,
        tool: str,
        call_id: str,
    ) -> dict[str, Any]:
        """Validate one same-run recorded edit and return only its selected tool input."""

        original = self.audit_original(
            agent_run_id=agent_run_id,
            original_model_io_id=original_model_io_id,
            tool=tool,
            call_id=call_id,
        )
        revision_id = _identifier(source_revision_id, "source_revision_id")
        revision = self._store.get(revision_id)
        if revision is None:
            _deny("DENIED_MODEL_IO_NOT_FOUND", "source_revision_id", "refresh the recorded audit revision")
        if (
            revision.get("agent_run_id") != agent_run_id
            or revision.get("session_id") != original["entry"].get("session_id")
            or revision.get("direction") != "internal"
            or revision.get("boundary_kind") != "revision"
            or revision.get("payload_format") != "revision-json-v1"
            or revision.get("delivery_state") != "recorded"
        ):
            _deny("DENIED_AUDIT_OUTPUT_REVISION", "source_revision_id", "use a recorded revision from this approval run")
        envelope = self._json_object(revision.get("payload"), "source_revision_id")
        if set(envelope) != {"edited_payload", "reason", "revises_model_io_id"} \
                or envelope.get("revises_model_io_id") != original_model_io_id:
            _deny("DENIED_AUDIT_OUTPUT_REVISION", "source_revision_id", "revision lineage does not match the pending original")
        edited = envelope.get("edited_payload")
        original_payload = original["payload"]
        if not isinstance(edited, Mapping) or set(edited) != set(original_payload):
            _deny("DENIED_AUDIT_OUTPUT_REVISION", "edited_payload", "provide a complete edited callback copy")
        if any(edited.get(key) != original_payload.get(key) for key in ("callback", "name", "call_id")) \
                or not isinstance(edited.get("input"), Mapping):
            _deny("DENIED_AUDIT_OUTPUT_REVISION", "edited_payload", "only the callback input may change")
        if dict(edited["input"]) == original["input"]:
            _deny("DENIED_AUDIT_OUTPUT_REVISION", "edited_payload", "the selected revision must change the callback input")
        return {
            "source_revision_id": revision_id,
            "input": dict(edited["input"]),
            "original_model_io_id": original_model_io_id,
        }

    @staticmethod
    def _json_object(payload: Any, field: str) -> dict[str, Any]:
        """Decode one exact stored JSON object without reflecting its bytes into a denial."""

        if not isinstance(payload, (bytes, bytearray, memoryview)):
            _deny("DENIED_MODEL_IO_PAYLOAD_TYPE", field, "repair model-I/O integrity before audit")
        try:
            decoded = json.loads(bytes(payload).decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            _deny("DENIED_MODEL_IO_PAYLOAD_FORMAT", field, "repair model-I/O integrity before audit")
        if not isinstance(decoded, dict):
            _deny("DENIED_MODEL_IO_PAYLOAD_FORMAT", field, "the committed payload must be a JSON object")
        return decoded

_SESSION_LIST_RUN_LIMIT = 200
_CLAUDE_CAPABILITY_PROBE_SUMMARY = "Claude capability probe."
_LOCAL_PLATFORM_IDS = ("ollama", "openai_compatible")

__all__ = ["HistoryService", "build_session_list"]
