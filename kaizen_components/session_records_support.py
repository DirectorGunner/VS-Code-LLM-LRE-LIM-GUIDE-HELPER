"""Shared constants and imports for the session record store.

The store holds durable session, instruction, goal, approval, and mode profile records for the
orchestration control plane. These are record handlers only: they never spawn processes, open sockets,
or drive vendor children, which the supervisor does.

controller and mode are validated through :mod:`kaizen_components.orchestration.modes`, the single parse
source. ``auth_mode`` is validated against AUTH_MODES: none, subscription, api-key.

Node fence: when ``dist_mode() != "off"`` a session is node-owned. Session creation stamps
owning_node/node_epoch, and instruction, goal, and approval mutations pass a ``write_tx``
``session_fence``, so a foreign node's mutation of a node-owned session is refused ``DENIED_STALE_FENCE``.
With ``dist_mode() == "off"``, the default, nothing is stamped or fenced, and fleet.identity is imported
lazily, so an off-mode process never loads the fleet package.
"""

from __future__ import annotations

import json
from typing import Any

from .db import fetch_all, fetch_one, new_id, now, write_tx
from .denials import KaizenDenied
from .hashing import utc_text_hash
from .orchestration.modes import dist_mode, parse_controller, parse_session_mode
from .paths import DATA_ROOT, DB_PATH, GENERATED_ROOT, WORK_ROOT, path_in_root, read_text_file
from .redaction import assert_redacted
from .schemas import validate_record
from .session_protocol import canonical_title

# auth_mode billing lane. Claude lanes require 'subscription' and Codex accepts 'subscription' or 'api-key';
# validated here rather than in modes.py because it is a session-record field, not a config seam.
AUTH_MODES: tuple[str, ...] = ("none", "subscription", "api-key")

# UI permission ceiling (plan|ask|agent|full). DISTINCT from the session mode (orchestration
# semantics, orchestration.modes.SESSION_MODES): the permission_mode is the owner-selected permission
# profile carried on the session and its runs. Validated here rather than in modes.py because it is a
# session-record field. Mode SEMANTICS live in code; mode_profiles stores only designated roots.
PERMISSION_MODES: tuple[str, ...] = ("plan", "ask", "agent", "full")

# Approval request states and types. A request is decided only while it is open, and only once.
_APPROVAL_STATES = ("open", "approved", "denied", "canceled", "cleared_by_engine", "deferred")
_APPROVAL_TYPES = ("tool_approval", "clarifying_question", "plan_exit", "requestUserInput")

# --- node-aware fence (off-mode INERT) ----------------------------------------------------------
#
# When distribution is active (dist_mode() != "off") the session envelope is node-owned: session create stamps
# owning_node = this node + node_epoch = 0 (epoch-at-creation default; the coordinator epoch wiring
# of cross-machine attach refines this), and the instruction, goal, and approval mutations pass a write_tx session_fence so a FOREIGN node's
# mutation of a node-owned session is refused DENIED_STALE_FENCE. dist_mode()=="off" (the default) skips
# ALL of this: no stamping, no fence, byte-identical to the unfenced path. fleet.identity is imported LAZILY so an
# off-mode process never even loads the fleet package.

_FENCE_CREATION_EPOCH = 0

# --- session create/resume ----------------------------------------------------------------------

# --- instruction add ----------------------------------------------------------------------------

# --- goal create/update -------------------------------------------------------------------------

# --- approval create/update ---------------------------------------------------------------------

# --- cross-machine attach + programmatic approval-decide (concrete-epoch fence) -----------------

# --- session timeline read ----------------------------------------------------------------------

# --- mode profiles (list/show/set) --------------------------------------------------------------
#
# mode_profiles stores ONLY owner-specific designated write roots + snapshot metadata; mode
# SEMANTICS live in code (the policy lane). The payload is {permission_mode, designated_write_roots}.
# Default Plan roots (work, generation) seed on first read when absent (idempotent). A designated root is
# relative to the data root, whose control database holds the profiles. It must already EXIST under the
# data root, resolve without a traversal escape, and survive a junction/symlink check (its RESOLVED path
# must stay under the data root); the db folder can NEVER be designated.
# `set` is an idempotent name-keyed upsert. An empty designated_write_roots list = read-only Plan.

# Derived rather than spelled, so the defaults name the data root's own work and generation folders.
_DEFAULT_PLAN_ROOTS = (
    WORK_ROOT.relative_to(DATA_ROOT).as_posix(),
    GENERATED_ROOT.relative_to(DATA_ROOT).as_posix(),
)
