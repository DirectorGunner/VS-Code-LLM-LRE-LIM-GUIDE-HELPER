"""Pure v1 contract for the private Claude Agent SDK worker channel."""

from __future__ import annotations

import copy
import json
import re
import binascii
from base64 import b64decode, b64encode
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from hashlib import sha256
from typing import Any

PROTOCOL_VERSION = 1
MAX_FRAME_BYTES = 1 << 20
MAX_DELTA_BYTES = 32 * 1024
JOURNAL_CHUNK_BYTES = 192 * 1024
MAX_JOURNAL_PAYLOAD_BYTES = 32 * 1024 * 1024
MAX_TURNS_MIN = 1
MAX_TURNS_DEFAULT = 8
MAX_TURNS_MAX = 32
MODEL_CATALOG_TTL_SECONDS = 300
_MAX_EFFORT_LENGTH = 64
_MAX_EFFORTS_PER_MODEL = 32

HOST_OPERATIONS = frozenset({
    "initialize", "capability.probe", "turn.start", "turn.release", "turn.steer", "turn.interrupt", "session.close",
    "tool.result", "journal.put", "journal.ack", "workflow.stop", "workflow.capabilities",
    "compaction.result",
})
WORKER_EVENTS = frozenset({
    "initialized", "turn.open", "delta", "status", "rate_limit", "tool.invoke", "tool.open",
    "tool.close", "turn.result", "fatal", "journal.chunk", "sdk.message", "workflow.event",
    "compaction.event",
})
TURN_EVENTS = frozenset({
    "turn.open", "delta", "status", "rate_limit", "tool.invoke", "tool.open", "tool.close",
    "turn.result",
})
OPTIONAL_TURN_OPERATIONS = frozenset({"journal.put", "journal.ack"})
TOOL_NAMES = (
    "kaizen_read_file",
    "kaizen_list_files",
    "kaizen_search_text",
    "kaizen_run_process",
    "kaizen_propose_changes",
)
TOOL_SCHEMA_CONTRACT = (
    {
        "name": "kaizen_read_file",
        "description": "Read a bounded UTF-8 workspace file range.",
        "input_schema": {"type": "object", "additionalProperties": False, "required": ["path"], "properties": {
            "path": {"type": "string", "minLength": 1, "maxLength": 1024},
            "start_line": {"type": "integer", "minimum": 1}, "end_line": {"type": "integer", "minimum": 1},
            "max_bytes": {"type": "integer", "minimum": 1, "maximum": 262144},
        }},
    },
    {
        "name": "kaizen_list_files",
        "description": "List sorted workspace-relative entries without following reparse points.",
        "input_schema": {"type": "object", "additionalProperties": False, "properties": {
            "path": {"type": "string", "minLength": 1, "maxLength": 1024, "default": "."},
            "glob": {"type": "string", "minLength": 1, "maxLength": 1024},
            "max_depth": {"type": "integer", "minimum": 0, "maximum": 8, "default": 8},
            "max_entries": {"type": "integer", "minimum": 1, "maximum": 500, "default": 500},
        }},
    },
    {
        "name": "kaizen_search_text",
        "description": "Search workspace text with bounded sorted results.",
        "input_schema": {"type": "object", "additionalProperties": False, "required": ["query"], "properties": {
            "query": {"type": "string", "minUtf8Bytes": 1, "maxUtf8Bytes": 4096},
            "path": {"type": "string", "minLength": 1, "maxLength": 1024, "default": "."},
            "mode": {"type": "string", "enum": ["literal", "regex"], "default": "literal"},
            "glob": {"type": "string", "minLength": 1, "maxLength": 1024},
            "case_sensitive": {"type": "boolean", "default": False},
            "max_results": {"type": "integer", "minimum": 1, "maximum": 200, "default": 200},
        }},
    },
    {
        "name": "kaizen_run_process",
        "description": "Request a permission-mediated direct-argv process; effects are not exhaustively knowable.",
        "input_schema": {"type": "object", "additionalProperties": False, "required": ["executable"], "properties": {
            "executable": {"type": "string", "minUtf8Bytes": 1, "maxUtf8Bytes": 4096},
            "argv": {"type": "array", "maxItems": 64, "default": [], "items": {"type": "string", "maxUtf8Bytes": 4096}},
            "cwd": {"type": "string", "minLength": 1, "maxLength": 1024},
            "timeout_ms": {"type": "integer", "minimum": 1000, "maximum": 1800000, "default": 120000},
        }},
    },
    {
        "name": "kaizen_propose_changes",
        "description": "Propose one whole create/modify/delete/rename request for user review; this tool never applies files.",
        "input_schema": {"type": "object", "additionalProperties": False, "required": ["changes"], "properties": {
            "summary": {"type": "string", "minLength": 1, "maxLength": 256, "nonWhitespace": True},
            "changes": {"type": "array", "minItems": 1, "maxItems": 64, "items": {
                "type": "object", "additionalProperties": False, "required": ["kind", "path"],
                "properties": {"kind": {"type": "string", "enum": ["create", "modify", "delete", "rename"]},
                               "path": {"type": "string", "minLength": 1, "maxLength": 1024},
                               "old_path": {"type": "string", "minLength": 1, "maxLength": 1024},
                               "content": {"type": "string", "maxUtf8Bytes": 8388608}},
                "crossFieldRules": ["create_modify_require_content", "rename_requires_old_path",
                                    "old_path_is_rename_only", "delete_forbids_content"],
            }},
        }},
    },
)
CAPABILITY_PROBE_VERSION = 1
CAPABILITY_PROBE_EVIDENCE = {
    "streaming": "sdk-delta-parser-and-32k-fragmentation",
    "image_attachments": "verified-reference-to-sdk-image-block",
    "governed_context": "verified-reference-to-governed-prompt",
    "diff_snapshots": "proposal-outbox-reference-roundtrip",
    "controlled_tools": "exact-kaizen-tool-schema-set",
    "process_execution": "direct-argv-process-schema",
}
CAPABILITY_PROBE_FEATURES = tuple(CAPABILITY_PROBE_EVIDENCE)
DENIAL_CODES = frozenset({
    "DENIED_SDK_UNAVAILABLE",
    "DENIED_AUTH_UNAVAILABLE",
    "DENIED_AUTH_MODE_MISMATCH",
    "DENIED_MODEL_UNAVAILABLE",
    "DENIED_EFFORT_UNSUPPORTED",
    "DENIED_WORKER_PROTOCOL",
    "DENIED_WORKER_OVERSIZE",
    "DENIED_TOOL_UNSUPPORTED",
    "DENIED_TOOL_CONCURRENCY",
    "DENIED_PROVIDER_CAPACITY",
    "MODEL_CALL_BUDGET_EXHAUSTED",
    "WORKER_DIED",
    "DENIED_MODEL_IO_PERSISTENCE",
    "DENIED_MODEL_IO_ACK_TIMEOUT",
    "DENIED_MODEL_IO_REPLAY_MISMATCH",
    "DENIED_MODEL_IO_CHUNK_ORDER",
    "DENIED_MODEL_IO_HASH_MISMATCH",
    "DENIED_WORKFLOW_UNAVAILABLE",
    "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED",
    "DENIED_WORKFLOW_ROUTE_UNSUPPORTED",
    "DENIED_WORKFLOW_CONTROL_LOST",
    "DENIED_WORKFLOW_EVENT_INVALID",
    "DENIED_WORKFLOW_ROUTE_UNPROVEN",
    "DENIED_SESSION_NOT_IDLE",
})

_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
_WORKFLOW_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,256}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_MEDIA_TYPES = frozenset({"image/png", "image/jpeg", "image/webp", "image/gif"})
_BOUNDARY_KINDS = frozenset({
    "query_configuration", "user_message", "sdk_message", "callback_input", "callback_output",
    "control_request", "control_result",
})

class WorkerProtocolError(ValueError):
    """Stable fail-closed worker protocol denial exposing code (default DENIED_WORKER_PROTOCOL) and field attributes."""

    def __init__(self, code: str = "DENIED_WORKER_PROTOCOL", field: str = "frame") -> None:
        super().__init__(f"{code}: {field}")
        self.code = code
        self.field = field

@dataclass
class _JournalState:
    """Hold one bounded transfer until all exact chunks arrive in order."""

    boundary_kind: str
    source_event_id: str
    payload_sha256: str
    payload_bytes: int
    chunk_count: int
    chunks: list[bytes] = field(default_factory=list)

class JournalAssembler:
    """Assemble ordered journal chunks in memory; exact completed replays are idempotent and mismatches fail closed."""

    def __init__(self) -> None:
        self._active: dict[str, _JournalState] = {}
        self._complete: dict[str, tuple[tuple[Any, ...], tuple[bytes, ...], bytes]] = {}

    def accept(self, value: Any) -> bytes | None:
        """Accept one strict chunk, returning the verified payload only when the transfer is complete."""

        from kaizen_components.orchestration.claude_worker_journal.journal_validation import (
            validate_journal_chunk,
        )

        body = validate_journal_chunk(value)
        chunk_body = body["chunk"]
        journal_id = chunk_body["transfer_id"]
        signature = (
            body["boundary_kind"], body["source_event_id"], chunk_body["payload_sha256"],
            chunk_body["payload_bytes"], chunk_body["count"],
        )
        chunk = b64decode(chunk_body["data_b64"], validate=True)
        completed = self._complete.get(journal_id)
        if completed is not None:
            old_signature, old_chunks, payload = completed
            index = chunk_body["index"]
            if signature != old_signature or index >= len(old_chunks) or chunk != old_chunks[index]:
                raise WorkerProtocolError("DENIED_MODEL_IO_REPLAY_MISMATCH", "journal.replay")
            return payload if index == len(old_chunks) - 1 else None
        state = self._active.get(journal_id)
        if state is None:
            if chunk_body["index"] != 0:
                raise WorkerProtocolError("DENIED_MODEL_IO_CHUNK_ORDER", "chunk_index")
            state = _JournalState(*signature)
            self._active[journal_id] = state
        elif signature != (
            state.boundary_kind, state.source_event_id, state.payload_sha256,
            state.payload_bytes, state.chunk_count,
        ):
            raise WorkerProtocolError("DENIED_MODEL_IO_REPLAY_MISMATCH", "journal.metadata")
        if chunk_body["index"] != len(state.chunks):
            raise WorkerProtocolError("DENIED_MODEL_IO_CHUNK_ORDER", "chunk_index")
        state.chunks.append(chunk)
        if len(state.chunks) < state.chunk_count:
            return None
        payload = b"".join(state.chunks)
        if len(payload) != state.payload_bytes or sha256(payload).hexdigest() != state.payload_sha256:
            self._active.pop(journal_id, None)
            raise WorkerProtocolError("DENIED_MODEL_IO_HASH_MISMATCH", "journal.payload")
        chunks = tuple(state.chunks)
        self._complete[journal_id] = (signature, chunks, payload)
        self._active.pop(journal_id, None)
        return payload

    def consume(self, journal_id: str) -> bytes:
        """Remove and return one completed transfer so payload bytes cannot be replayed under a later operation."""

        from kaizen_components.orchestration.claude_worker_journal.journal_validation import _identifier

        _identifier(journal_id, "journal_id")
        completed = self._complete.pop(journal_id, None)
        if completed is None:
            raise WorkerProtocolError(field="journal_id")
        return completed[2]

__all__ = [
    "CAPABILITY_PROBE_EVIDENCE", "CAPABILITY_PROBE_FEATURES", "CAPABILITY_PROBE_VERSION", "DENIAL_CODES",
    "HOST_OPERATIONS", "JOURNAL_CHUNK_BYTES", "JournalAssembler", "MAX_DELTA_BYTES", "MAX_FRAME_BYTES",
    "MAX_JOURNAL_PAYLOAD_BYTES", "MAX_TURNS_DEFAULT", "MAX_TURNS_MAX", "MAX_TURNS_MIN",
    "MODEL_CATALOG_TTL_SECONDS", "OPTIONAL_TURN_OPERATIONS", "PROTOCOL_VERSION", "TOOL_NAMES",
    "TOOL_SCHEMA_CONTRACT", "TURN_EVENTS",
    "WORKER_EVENTS", "WorkerProtocolError", "canonical_sdk_json", "capability_probe_digest", "decode_frame",
    "encode_frame", "journal_chunks", "sanitize_model_catalog", "validate_capability_probe_result",
    "validate_frame", "validate_journal_ack", "validate_journal_chunk", "validate_profile", "validate_reference",
    "validate_workflow_relaunch_intent",
]
