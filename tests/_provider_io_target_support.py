"""Provider-visible capture protocol, atomic store, replay, and invariant coverage."""

from __future__ import annotations

import base64
import hashlib
import json
import sqlite3
import threading
import unittest
from unittest import mock

from kaizen_components import agent_runs, db
from kaizen_components.db_schema import DDL, INDEXES
from kaizen_components.denials import KaizenDenied
from kaizen_components.orchestration.provider_io_protocol import (
    PROVIDER_CHUNK_BYTES,
    ProviderChunkAssembler,
    ProviderPairAssembler,
    provider_capture_pair_frames,
    validate_inline_payload,
    validate_provider_event,
    validate_provider_pair,
)
from kaizen_components.orchestration.provider_io_store import ProviderIOStore, scan_provider_io_invariants
from kaizen_components.orchestration.supervisor import Supervisor

def _event(ingress: str, source: str | None, *, kind: str = "assistant_message") -> dict:
    event = {
        "type": "provider-event-v1",
        "ingress_event_id": ingress,
        "provider": "codex",
        "transport_id": "codex-cli",
        "vendor_session_root_id": "vendor-session",
        "vendor_turn_id": "turn-1",
        "capture_kind": kind,
        "visibility": "displayed_to_user",
        "display_text": "same visible text",
    }
    if source is not None:
        event["source_event_id"] = source
    return validate_provider_event(event)

def _hook_pair(
    prefix: str,
    occurrence_payload: bytes = b"hook occurrence",
    gap_payload: bytes = b'{"type":"capture_gap"}',
) -> tuple[dict, bytes, bytes]:
    occurrence = validate_provider_event({
        "type": "provider-event-v1",
        "ingress_event_id": f"{prefix}:occurrence",
        "provider": "codex",
        "transport_id": "codex-hook",
        "vendor_session_root_id": "hook-session",
        "vendor_turn_id": "hook-turn",
        "capture_kind": "status",
        "visibility": "displayed_to_user",
        "display_text": "Codex hook status",
    })
    gap = validate_provider_event({
        "type": "provider-event-v1",
        "ingress_event_id": f"{prefix}:occurrence:gap-after",
        "provider": "codex",
        "transport_id": "codex-hook",
        "vendor_session_root_id": "hook-session",
        "vendor_turn_id": "hook-turn",
        "capture_kind": "gap",
        "visibility": "capture_gap",
        "display_text": "Codex hook visibility gap",
    })
    pair = validate_provider_pair({
        "type": "provider_io_pair_v1",
        "pair_id": prefix,
        "occurrence_event": occurrence,
        "gap_event": gap,
        "occurrence_payload_bytes": len(occurrence_payload),
        "occurrence_payload_sha256": hashlib.sha256(occurrence_payload).hexdigest(),
        "gap_payload_bytes": len(gap_payload),
        "gap_payload_sha256": hashlib.sha256(gap_payload).hexdigest(),
    })
    return pair, occurrence_payload, gap_payload

__all__ = tuple(name for name in globals() if not name.startswith('__'))
