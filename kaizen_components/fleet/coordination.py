"""Coordination engine over a FleetStore (v8 M10b, plan §B.2 / §B.3 / §B.4, gate F3).

Enforcement ON (F3; M10a was shadow/F2). The epoch fence and the authoritative lease mutex now REFUSE
instead of merely RECORDING. Every action still APPENDS append-only coord_events through the store's
single write path (:meth:`FleetStore.append_coord_event` -- kind x marker + redaction + immediate
commit) or READS fresh reducer projections; nothing mutates a mutable row. What changed at M10b:

- **epoch fence (:func:`_fence_check`).** A stale ``assumed_epoch`` on a grantor action STILL appends
  the ``conflict/detected`` {would_block: DENIED_STALE_FENCE} audit event, THEN raises
  ``DENIED_STALE_FENCE`` (exit 2) -- a stale controller epoch is split-brain control, always wrong, in
  BOTH lease modes. ``assumed_epoch`` is REQUIRED on all four grantor actions and a MISSING one
  (``None``) refuses ``DENIED_FENCE_EPOCH_REQUIRED`` after the same audit append: there is no unfenced
  grantor path, because a default that disables the check is indistinguishable from having no check.
- **authoritative lease mutex (:func:`grant_lease` / :func:`renew_lease`, ``mode=authoritative``).**
  Granting a scope whose reduced state is "held" refuses ``DENIED_LEASE_HELD`` (contention blocks;
  renewing the CURRENT holder's own grant is the renewal path, allowed). On a sync-configured store an
  authoritative grant/renew FIRST ``pull_and_reduce()``s; any pull exception ⇒ ``DENIED_LEASE_HUB_UNREACHABLE``
  (freshness under partition). Advisory keeps M10a behavior byte-for-byte (AP; never pulls, never
  contends).
- **contested claim under a pinned coordinator (:func:`claim_coordinator`).** A contested claim while
  the current coordinator's mode is "pinned" refuses ``DENIED_COORD_DIVERGED`` instead of recording;
  roaming keeps M10a record-and-return contested semantics.
- **isolated sentinel (§B.3).** ``claim_coordinator`` / ``transfer_coordinator`` with ``isolated=True``
  stamp {iso: true, iso_sentinel} on the payload (RECORD-level; reconcile is M15).

Grantor model (§B.2): the coordinator is the SOLE grantor. Lease REQUESTS are unordered append-only
(``lease/requested``, no epoch); GRANTS carry ``(scope_key, lease_epoch, grant_seq)`` where lease_epoch
= the coordinator's current epoch and grant_seq is grantor-local monotonic (single grantor => no gapless
cross-node sequence exists or is needed). Grantor-only actions refuse (KaizenDenied
``DENIED_NOT_COORDINATOR``, exit 2) unless ``store.node_id`` == the reduced coordinator holder;
holder-only ``release_lease`` refuses ``DENIED_NOT_HOLDER`` for a stranger.
"""

from __future__ import annotations

from .coordination_support import (
    Any,
    Callable,
    DEFAULT_TTL_S,
    GitRunner,
    HandoffEngine,
    KaizenDenied,
    Path,
    annotations,
    datetime,
    reducers,
    shutil,
    subprocess,
    timedelta,
    timezone,
)
from .coordination_leases.coordinator_role import (
    _assert_isolated,
    _authoritative_freshness,
    _coordinator_payload,
    _expires_at,
    _fence_check,
    _iso_sentinel,
    _max_epoch,
    _next_grant_seq,
    _normalize_lease_mode,
    _now_iso,
    _require_coordinator,
    claim_coordinator,
    current_coordinator,
    current_leases,
    release_coordinator,
    request_lease,
    transfer_coordinator,
)
from .coordination_leases.lease_lifecycle import (
    _assert_authoritative_free,
    _default_git_runner,
    grant_lease,
    release_lease,
    renew_lease,
    revoke_lease,
    sweep_expired,
)

__all__ = [
    "Any",
    "Callable",
    "DEFAULT_TTL_S",
    "GitRunner",
    "HandoffEngine",
    "KaizenDenied",
    "Path",
    "annotations",
    "claim_coordinator",
    "current_coordinator",
    "current_leases",
    "datetime",
    "grant_lease",
    "reducers",
    "release_coordinator",
    "release_lease",
    "renew_lease",
    "request_lease",
    "revoke_lease",
    "shutil",
    "subprocess",
    "sweep_expired",
    "timedelta",
    "timezone",
    "transfer_coordinator",
]
