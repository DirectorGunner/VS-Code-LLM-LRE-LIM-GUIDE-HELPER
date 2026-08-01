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

import json
from typing import Any

from .db import fetch_all, fetch_one, new_id, now, write_tx
from .denials import KaizenDenied
from .hashing import utc_text_hash
from .orchestration.modes import dist_mode, parse_controller, parse_session_mode
from .paths import DB_ROOT, REPO_ROOT, path_in_repo, read_text_file
from .redaction import assert_redacted
from .schemas import validate_record
from .session_protocol import canonical_title

# auth_mode billing lane. 'subscription'/'api-key' are RESERVED (no live producer before M-CLAUDE);
# validated here rather than in modes.py because it is a session-record field, not a config seam.
AUTH_MODES: tuple[str, ...] = ("none", "subscription", "api-key")

# v8 H2.1 UI permission ceiling (plan|ask|agent|full). DISTINCT from the session mode (orchestration
# semantics, orchestration.modes.SESSION_MODES): the permission_mode is the owner-selected permission
# profile carried on the C1 session + its T5 runs. Validated here rather than in modes.py because it is a
# session-record field. Mode SEMANTICS live in code; mode_profiles stores only designated roots.
PERMISSION_MODES: tuple[str, ...] = ("plan", "ask", "agent", "full")

# C4 approval state machine. An OPEN request may move to any decided/cleared/deferred state; a request
# already in a DECIDED terminal state may not be re-decided (the exit-criterion invariant). 'deferred'
# is re-openable (the engine may re-surface it), so it is not terminal.
_APPROVAL_DECIDED = {"approved", "denied", "canceled", "cleared_by_engine"}
_APPROVAL_STATES = ("open", "approved", "denied", "canceled", "cleared_by_engine", "deferred")
_APPROVAL_TYPES = ("tool_approval", "clarifying_question", "plan_exit", "requestUserInput")

# --- v8 M10b node-aware fence (off-mode INERT; §B.3) --------------------------------------------
#
# When distribution is active (dist_mode() != "off") the session envelope is node-owned: C1 stamps
# owning_node = this node + node_epoch = 0 (epoch-at-creation default; the coordinator epoch wiring
# refines this at M14), and the C2/C3/C4 mutations pass a write_tx session_fence so a FOREIGN node's
# mutation of a node-owned session is refused DENIED_STALE_FENCE. dist_mode()=="off" (the default) skips
# ALL of this: no stamping, no fence, byte-identical to pre-M10b. fleet.identity is imported LAZILY so an
# off-mode process never even loads the fleet package.

_FENCE_CREATION_EPOCH = 0

# --- C1 session create/resume -------------------------------------------------------------------

# --- C2 instruction add -------------------------------------------------------------------------

# --- C3 goal create/update ----------------------------------------------------------------------

# --- C4 approval create/update ------------------------------------------------------------------

# --- v8 M14 cross-machine attach + programmatic approval-decide (concrete-epoch fence) ----------

# --- C5 session timeline read -------------------------------------------------------------------

# --- C6 mode-profiles (list/show/set) -----------------------------------------------------------
#
# v8 H2.1. mode_profiles stores ONLY owner-specific designated write roots + snapshot metadata; mode
# SEMANTICS live in code (the policy lane). The v1 payload is {permission_mode, designated_write_roots}.
# Default Plan roots (AI/work, AI/generation) seed on first read when absent (idempotent). A designated
# root must already EXIST under the repo root, resolve without a traversal escape, and survive a
# junction/symlink check (its RESOLVED path must stay under the repo root); AI/db can NEVER be designated.
# `set` is an idempotent name-keyed upsert. An empty designated_write_roots list = read-only Plan.

_DEFAULT_PLAN_ROOTS = ("AI/work", "AI/generation")
