"""Authoritative agent-orchestration ledger (Layer C, T5-T8).

An `agent_runs` row is one tracked agent execution ENVELOPE (runtime host/sandbox/approval
reproducibility fields, soft-linked to a task). `agent_events` is the append-only, AUTHORITATIVE
lifecycle stream for a run. :func:`reduce` PROJECTS run state from those events; it is pure,
importable, and time-free (a missing close holds a span open forever -- the sanctioned exit is an
explicit close event or a T8 failure-finalize, never a clock-driven transition).

Events are the source of truth. `agent_runs.state`/`failure_category` are a denormalized cache for
R0/T7 display ONLY -- the completion gates (Q2/W2) and the K1 child-leak invariant always recompute
from events on the write connection, never from the cached column.
"""

from __future__ import annotations

import json
from typing import Any, NoReturn

from .db import allocate_agent_event_sequence, fetch_all, fetch_one, new_id, now, write_tx
from .denials import KaizenDenied
from .hashing import utc_text_hash
from .paths import read_text_file
from .redaction import assert_redacted, scan_for_secrets
from .schemas import validate_record
from .schemas.registry import AGENT_EVENT_KIND_MARKERS
from .session_protocol import (
    SessionProtocolError,
    validate_durable_context_refs,
    validate_image_refs,
    validate_resume_metadata,
)

# v8 H2.1 chat_message body contract (per-kind, validated in the T6 add path). A chat_message event
# carries one COMPLETE user or assistant message as a JSON body; token deltas are ephemeral/deferred.
_CHAT_MESSAGE_ROLES = ("user", "assistant")
_CHAT_MESSAGE_SOURCES = ("driven", "observed")
# 1 MiB text cap. Oversize (or redaction failure) REJECTS with a structured code so the CALLER writes the
# plan's explicit placeholder event -- never a silent truncation.
_CHAT_MESSAGE_TEXT_MAX = 1 << 20
_CHAT_MESSAGE_BODY_KEYS = frozenset({"role", "text", "source", "turn_id", "attachments", "context_refs"})
_POLICY_SNAPSHOT_MAX_BYTES = 1 << 20

# Reducer semantics. A span = (event_kind, correlation_id). Set-of-markers fold (order-independent):
# OPEN iff an open marker was seen and no close marker was seen; a close-before-open is still closed.
_SPAN_KINDS = ("subagent", "approval", "turn", "tool_call")
_SPAN_CLOSE = {"close_ok", "close_fail", "close_canceled"}
_APPROVAL_CLOSE = {"resolved", "declined", "timed_out"}
_FAILURE_POINT_KINDS = {"transport", "auth", "rate_limit", "context"}
# T8 --conclusion -> finalization marker. Only `success` is gated; the failure conclusions
# force-terminate a run regardless of open work (the sole escape hatch for a leaked/hung child).
_FINALIZE_MARKERS = {
    "success": "close_ok",
    "failed": "close_fail",
    "canceled": "close_canceled",
    "timed_out": "close_fail",
}

# --- CLI-arg plumbing (local; agent_runs must not import task_records/trace_records to stay cycle-free)

# --- T5-T8 handlers
