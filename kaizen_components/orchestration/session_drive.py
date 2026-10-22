"""Driven-conversation lifecycle and approval rendezvous.

The LocalLLMAdapter owns the model loop but is otherwise passive, it emits recorder events and
parks on an on_approval callback. This module is the daemon-side glue that makes a *driven* session:
a session plus agent-run envelope, an adapter whose recorder bridges to the supervisor's event funnel,
a background thread per turn, and a per-correlation approval waiter the daemon releases when a client
approves over the loopback. One session and run pair remains open across ``running -> idle`` turn
cycles. Only explicit close (success) or a fatal/kill/shutdown path finalizes the run.

The waiter is the crux of the fail-closed approval contract. The adapter emits ``approval open`` (with
the policy decision's ``correlation_hash``) before ``record_ask`` persists the approval row,
so an ``approval_id``-keyed client races the DB write. The client therefore approves by the RACE-FREE
``correlation_id`` from the stream event; :class:`_ApprovalWaiter` parks the adapter's approval thread
per ``correlation_hash`` with NO waiter-side timeout, the adapter's ``approval_timeout`` is the sole
clock, so the fail-closed guarantee (a stuck approval denies) is preserved end to end.

STDOUT stays pristine: this module never prints; the supervisor's logger is injected. It writes NO DB
rows itself, the adapter emits recorder events that the supervisor funnels to the run, event, and
finalize writes, and the lifecycle finalize goes through the supervisor's run handlers. Stdlib only.
"""

from __future__ import annotations

from .session_drive_support import (
    Any,
    Callable,
    DELTA_BATCH_MAX_BYTES,
    DELTA_FRAGMENT_MAX_BYTES,
    DELTA_RING_MAX_BYTES,
    DELTA_RING_MAX_CHUNKS,
    DRIVEN_APPROVAL_TIMEOUT_DEFAULT,
    DeltaRing,
    DrivenSession,
    Mapping,
    SESSION_LONG_POLL_MAX_S,
    TURN_IDLE,
    TURN_OPEN,
    TURN_RUNNING,
    TURN_STATES,
    TURN_TERMINAL,
    TYPE_CHECKING,
    TurnReservation,
    WriterClaimBinding,
    _ApprovalWaiter,
    _split_utf8,
    annotations,
    copy,
    dataclass,
    deque,
    field,
    json,
    threading,
    uuid,
)
from .session_turn_execution.driven_turn import (
    _finish_generation,
    _safe_adapter_error_code,
    run_driven_turn,
)

__all__ = [
    "Any",
    "Callable",
    "DELTA_BATCH_MAX_BYTES",
    "DELTA_FRAGMENT_MAX_BYTES",
    "DELTA_RING_MAX_BYTES",
    "DELTA_RING_MAX_CHUNKS",
    "DRIVEN_APPROVAL_TIMEOUT_DEFAULT",
    "DeltaRing",
    "DrivenSession",
    "Mapping",
    "SESSION_LONG_POLL_MAX_S",
    "TURN_IDLE",
    "TURN_OPEN",
    "TURN_RUNNING",
    "TURN_STATES",
    "TURN_TERMINAL",
    "TYPE_CHECKING",
    "TurnReservation",
    "WriterClaimBinding",
    "annotations",
    "copy",
    "dataclass",
    "deque",
    "field",
    "json",
    "run_driven_turn",
    "threading",
    "uuid",
]
