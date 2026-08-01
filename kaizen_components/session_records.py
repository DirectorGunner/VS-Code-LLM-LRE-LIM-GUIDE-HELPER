"""Orchestration session records (v8 M2 / C1-C5) -- record-only, process/network-free.

Durable session/goal/approval records for the true-orchestration control plane. These are RECORD
handlers only: they never spawn processes, open sockets, or drive vendor children (the supervisor
does that at M1+). The import-guard test enforces the purity boundary (no subprocess/socket/asyncio/
http.server here).

- C1 :func:`session_start`   -- create or resume an ``agent_sessions`` envelope.
- C2 :func:`instruction_add` -- append a session-scoped ``user_instructions`` row.
- C3 :func:`goal_upsert`     -- create/update a ``goals`` row (Kaizen goal is canonical cross-vendor).
- C4 :func:`approval_upsert` -- create/update an ``approval_requests`` row; the C4 state machine
                                refuses re-deciding an already-decided request.
- C5 :func:`session_timeline`-- read a session with its instructions/goals/approvals joined.

The ``mode_profiles`` table (extensible per-engine ``profile_json`` mapping) ships schema-only at M2:
its shape is the exit criterion (Claude drops in additively at M-CLAUDE with zero migration), it is
Q8-validatable via the ``mode_profile`` kind, and K7-purgeable; a dedicated CLI op arrives with its
first live producer (the supervisor adapters, M4+).

controller/mode are validated through :mod:`kaizen_components.orchestration.modes` (the single parse
source); ``auth_mode`` is validated here against {none, subscription, api-key} -- 'subscription' and
'api-key' are a RESERVED value space for the deferred M-CLAUDE Claude lanes (accepted now with no live
producer, proving the record layer accepts the deferred value space).

v8 M10b node fence (§B.3): when ``dist_mode() != "off"`` a session is node-owned -- C1 stamps
owning_node/node_epoch and the C2/C3/C4 mutations pass a ``write_tx`` ``session_fence`` so a FOREIGN
node's mutation of a node-owned session is refused ``DENIED_STALE_FENCE``. dist_mode()=="off" (the
default) is INERT: no stamping, no fence, byte-identical to pre-M10b -- and fleet.identity is imported
LAZILY, so an off-mode process never loads the fleet package.
"""

from __future__ import annotations

from .session_records_support import (
    AUTH_MODES,
    Any,
    DB_ROOT,
    KaizenDenied,
    PERMISSION_MODES,
    REPO_ROOT,
    _APPROVAL_DECIDED,
    _APPROVAL_STATES,
    _APPROVAL_TYPES,
    _DEFAULT_PLAN_ROOTS,
    _FENCE_CREATION_EPOCH,
    annotations,
    assert_redacted,
    canonical_title,
    dist_mode,
    fetch_all,
    fetch_one,
    json,
    new_id,
    now,
    parse_controller,
    parse_session_mode,
    path_in_repo,
    read_text_file,
    utc_text_hash,
    validate_record,
    write_tx,
)
from .session_record_store.session_lifecycle import (
    _dist_active,
    _fetch_session,
    _my_node_id,
    _payload,
    _require,
    _session_fence,
    _text,
    _validated_title,
    insert_approval_conn,
    session_reopen,
    session_start,
    session_start_conn,
    set_policy_snapshot,
    transition_approval_conn,
)
from .session_record_store.records_and_timeline import (
    approval_upsert,
    attach_session,
    decide_approval,
    goal_upsert,
    instruction_add,
    session_timeline,
    set_vendor_session_root,
)
from .session_record_store.mode_profiles import (
    _fetch_mode_profile_row,
    _profile_row_to_dict,
    _seed_default_plan,
    _upsert_mode_profile,
    _validate_designated_roots,
    get_mode_profile,
    mode_profile,
)

__all__ = [
    "AUTH_MODES",
    "Any",
    "DB_ROOT",
    "KaizenDenied",
    "PERMISSION_MODES",
    "REPO_ROOT",
    "annotations",
    "approval_upsert",
    "assert_redacted",
    "attach_session",
    "canonical_title",
    "decide_approval",
    "dist_mode",
    "fetch_all",
    "fetch_one",
    "get_mode_profile",
    "goal_upsert",
    "insert_approval_conn",
    "instruction_add",
    "json",
    "mode_profile",
    "new_id",
    "now",
    "parse_controller",
    "parse_session_mode",
    "path_in_repo",
    "read_text_file",
    "session_reopen",
    "session_start",
    "session_start_conn",
    "session_timeline",
    "set_policy_snapshot",
    "set_vendor_session_root",
    "transition_approval_conn",
    "utc_text_hash",
    "validate_record",
    "write_tx",
]
