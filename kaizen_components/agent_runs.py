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

from .agent_runs_support import (
    AGENT_EVENT_KIND_MARKERS,
    Any,
    KaizenDenied,
    NoReturn,
    SessionProtocolError,
    _APPROVAL_CLOSE,
    _CHAT_MESSAGE_BODY_KEYS,
    _CHAT_MESSAGE_ROLES,
    _CHAT_MESSAGE_SOURCES,
    _CHAT_MESSAGE_TEXT_MAX,
    _FAILURE_POINT_KINDS,
    _FINALIZE_MARKERS,
    _POLICY_SNAPSHOT_MAX_BYTES,
    _SPAN_CLOSE,
    _SPAN_KINDS,
    allocate_agent_event_sequence,
    annotations,
    assert_redacted,
    fetch_all,
    fetch_one,
    json,
    new_id,
    now,
    read_text_file,
    scan_for_secrets,
    utc_text_hash,
    validate_durable_context_refs,
    validate_image_refs,
    validate_record,
    validate_resume_metadata,
    write_tx,
)
from .agent_run_state.reduction import (
    _cache_label,
    _deny_chat_message_body,
    _events_for_run,
    _payload,
    _refresh_cache,
    _span_open,
    _validate_chat_message_body,
    _validate_policy_snapshot,
    _validate_profile_body,
    reduce,
    reduce_run,
    reduce_run_conn,
    run_blocks_completion,
    task_live_orchestration,
)
from .agent_run_state.lifecycle import (
    _require,
    _text,
    agent_event_add,
    agent_event_add_conn,
    agent_run_finalize,
    agent_run_inspect,
    agent_run_start,
    agent_run_start_conn,
    fetch_run,
    find_child_leaks,
)
from .agent_run_state.digest_sections import (
    session_digest_sections,
)

__all__ = [
    "AGENT_EVENT_KIND_MARKERS",
    "Any",
    "KaizenDenied",
    "NoReturn",
    "SessionProtocolError",
    "agent_event_add",
    "agent_event_add_conn",
    "agent_run_finalize",
    "agent_run_inspect",
    "agent_run_start",
    "agent_run_start_conn",
    "allocate_agent_event_sequence",
    "annotations",
    "assert_redacted",
    "fetch_all",
    "fetch_one",
    "fetch_run",
    "find_child_leaks",
    "json",
    "new_id",
    "now",
    "read_text_file",
    "reduce",
    "reduce_run",
    "reduce_run_conn",
    "run_blocks_completion",
    "scan_for_secrets",
    "session_digest_sections",
    "task_live_orchestration",
    "utc_text_hash",
    "validate_durable_context_refs",
    "validate_image_refs",
    "validate_record",
    "validate_resume_metadata",
    "write_tx",
]
