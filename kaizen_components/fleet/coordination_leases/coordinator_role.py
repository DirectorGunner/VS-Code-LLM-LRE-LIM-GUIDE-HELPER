"""Bounded top-level function fragments for kaizen_components.fleet.coordination."""

from __future__ import annotations

from ..coordination_support import (
    DEFAULT_TTL_S,
    KaizenDenied,
    datetime,
    reducers,
    timedelta,
    timezone,
)
def _now_iso() -> str:
    """Return the shared UTC ISO clock used for grant timestamps and expiry math."""
    from ... import db

    return db.now()
def _expires_at(now_iso: str, ttl_s: int) -> str:
    """now + ttl as a UTC ISO string that string-compares correctly against other db.now() values."""
    try:
        base = datetime.fromisoformat(now_iso)
    except (ValueError, TypeError):
        base = datetime.now(timezone.utc)
    return (base + timedelta(seconds=max(0, int(ttl_s)))).isoformat()
def current_coordinator(store: Any) -> dict[str, Any]:
    """The fresh coordinator projection ``{holder, epoch, mode, id}`` (always re-reduced)."""
    return reducers.reduce_coordinator(store.coord_events())
def current_leases(store: Any, now: str | None = None) -> dict[str, dict[str, Any]]:
    """The fresh per-scope lease projection (expiry-aware when ``now`` is given; defaults to the
    store clock so a plain call reflects real-time expiry)."""
    if now is None:
        now = _now_iso()
    return reducers.reduce_lease(store.coord_events(), now=now)
def _max_epoch(store: Any) -> int:
    """Return the highest coordinator or lease epoch across coordination events."""
    return reducers.max_epoch(store.coord_events())
def _fence_check(store: Any, assumed_epoch: int | None, reduced_epoch: int, *, scope_key: str | None = None) -> None:
    """The epoch fence, REQUIRED and ENFORCING. Every grantor action must DECLARE the coordinator epoch
    it believes it is acting under; only a declaration equal to the reduced current epoch proceeds.

    Two refusals, both exit 2, and both FIRST append the ``conflict/detected`` {would_block} event (the
    audit trail M10a already wrote) so the denied attempt survives the raise and stays ledger-visible:

    - ``assumed_epoch`` DISAGREES with the reduced epoch => ``DENIED_STALE_FENCE``. A stale controller
      epoch is split-brain control -- always wrong -- so this fires for EVERY grantor action
      (transfer/grant/renew/revoke) in BOTH lease modes.
    - ``assumed_epoch`` is MISSING (None) => ``DENIED_FENCE_EPOCH_REQUIRED``. There is no unfenced
      grantor path: a default that disables the check is indistinguishable in effect from having no
      check, so nothing may mutate leadership state without declaring what it believes leadership is.

    The parameter is REQUIRED at every call site; ``None`` reaches here only as a caller that supplied
    no fence data, which is exactly what this refuses. The gate order is deliberate -- callers run
    :func:`_require_coordinator` BEFORE this, so a non-coordinator is told it lacks authority rather
    than being asked for an epoch it has no standing to declare."""
    if assumed_epoch is not None and int(assumed_epoch) == int(reduced_epoch):
        return
    missing = assumed_epoch is None
    code = "DENIED_FENCE_EPOCH_REQUIRED" if missing else "DENIED_STALE_FENCE"
    payload: dict[str, Any] = {"would_block": code, "current_epoch": int(reduced_epoch)}
    if not missing:
        payload["assumed_epoch"] = int(assumed_epoch)
    if scope_key:
        payload["scope_key"] = scope_key
    summary = (
        "Epoch-fence denied (no assumed epoch declared); an unfenced grantor mutation is refused."
        if missing
        else "Epoch-fence denied (stale assumed epoch); split-brain control refused."
    )
    # Record the conflict for the audit trail BEFORE refusing (append-only commits immediately, so the
    # event survives the raise) -- a denied split-brain attempt is still ledger-visible.
    store.append_coord_event(
        "conflict",
        "detected",
        summary=summary,
        scope_key=scope_key,
        payload=payload,
    )
    fields: dict[str, Any] = {"current_epoch": int(reduced_epoch)}
    if missing:
        fields["required_action"] = "declare assumed_epoch on every grantor mutation: read the current coordinator epoch (fleet digest) and pass it"
    else:
        fields["assumed_epoch"] = int(assumed_epoch)
        fields["required_action"] = "re-read the current coordinator epoch (fleet digest) and retry; a stale controller epoch is split-brain"
    if scope_key:
        fields["scope_key"] = scope_key
    raise KaizenDenied(code, fields, exit_code=2)
def _require_coordinator(store: Any) -> dict[str, Any]:
    """Grantor-only gate: refuse DENIED_NOT_COORDINATOR (exit 2) unless this node is the reduced
    coordinator holder. Returns the coordinator projection when allowed."""
    coord = current_coordinator(store)
    if coord.get("holder") != store.node_id:
        raise KaizenDenied(
            "DENIED_NOT_COORDINATOR",
            {
                "node_id": store.node_id,
                "current_holder": coord.get("holder"),
                "current_epoch": coord.get("epoch"),
                "required_action": "only the coordinator (sole grantor) may grant/renew/revoke/transfer; claim the role first",
            },
            exit_code=2,
        )
    return coord
def _iso_sentinel(store: Any) -> str:
    """The §B.3 ``iso:`` epoch sentinel for an isolated claim/transfer -- a RECORD-level marker that
    this authority was minted without hub reconciliation (reconcile is M15). Node-tagged so two
    isolated nodes' sentinels differ."""
    return f"iso:{(store.node_id or '')[-6:]}"
def _assert_isolated(store: Any) -> None:
    """Verify a caller-asserted isolation on a SYNCED store by the probe ``reconcile.offline_status``
    uses (a pull): a SUCCESSFUL pull means the hub is reachable ⇒ ``DENIED_NOT_ISOLATED`` -- an iso
    claim asserts a partition and must not mint iso authority on a reachable fleet. Transport failures
    confirm the partition; structured denials from a reachable hub propagate. Local stores skip."""
    if not bool(getattr(store, "hub_attached", False)):
        return
    try:
        store.pull_and_reduce()
    except KaizenDenied:
        # A reachable hub may return a structured refusal (for example an epoch regression); that is not
        # evidence of a network partition and must remain visible to the caller.
        raise
    except Exception:  # noqa: BLE001 -- transport/sync failure confirms isolation
        return
    raise KaizenDenied(
        "DENIED_NOT_ISOLATED",
        {
            "node_id": store.node_id,
            "required_action": "the hub is reachable; claim without isolated=True (contested rules apply) or transfer the role",
        },
        exit_code=2,
    )
def _coordinator_payload(store: Any, mode: str, *, isolated: bool = False, to_node: str | None = None) -> dict[str, Any]:
    """Build a coordinator claimed/granted payload: {mode[, to_node][, iso, iso_sentinel]}. ``isolated``
    stamps the §B.3 iso: sentinel (RECORD-level)."""
    payload: dict[str, Any] = {"mode": mode}
    if to_node:
        payload["to_node"] = to_node
    if isolated:
        payload["iso"] = True
        payload["iso_sentinel"] = _iso_sentinel(store)
    return payload
def claim_coordinator(store: Any, *, mode: str = "roaming", isolated: bool = False, summary: str | None = None) -> dict[str, Any]:
    """Claim the coordinator role. On a VACANCY (no holder) => self-grant: append claimed + granted at
    epoch = max_epoch+1 (min 1) carrying ``payload.mode`` (the §B.3 serialized flow degenerates to a
    self-grant with no live holder). Re-claiming when THIS node already holds is a no-op re-affirm.

    CONTESTED (held by ANOTHER node) is mode-sensitive at M10b:
    - the current coordinator is ROAMING => M10a semantics: append claimed {epoch} + ``conflict/detected``
      {would_block: CONTESTED_CLAIM} and return ``{status: "RECORDED", contested: True}`` -- never
      displaces (granted stays authoritative), never raises;
    - the current coordinator is PINNED => split-brain control: refuse ``DENIED_COORD_DIVERGED`` (exit 2)
      -- a pinned holder is the single source of truth and must not be contested by a bare claim,
      ISOLATED OR NOT (a pin survives partitions; iso work under a pinned fleet = held scopes only).

    ``isolated=True`` stamps the §B.3 iso: sentinel {iso, iso_sentinel} on the claimed/granted payload
    (RECORD-level; reconcile is M15) and asserts a PARTITION: on a synced store the assertion is
    VERIFIED by a pull probe (hub reachable ⇒ ``DENIED_NOT_ISOLATED``; unsynced stores skip -- the
    pure-local plane). §B.3 ISOLATED FALLBACK (M15): a VERIFIED-isolated claim against a ROAMING holder
    ASSUMES the role -- claimed + granted under the iso sentinel at epoch max+1, PLUS the
    ``conflict/detected`` {would_block: CONTESTED_CLAIM, iso_assumed} audit record -- so a partitioned
    node can mint fresh iso scope grants (D9 reconcile surfaces the contest on reconnect; the winning
    coordinator projection carries {iso, iso_sentinel} for everyone to see)."""
    if isolated:
        _assert_isolated(store)
    coord = current_coordinator(store)
    holder = coord.get("holder")
    epoch = max(1, _max_epoch(store) + 1)
    payload_mode = mode if mode in ("roaming", "pinned") else "roaming"

    if holder is not None and holder != store.node_id:
        current_mode = coord.get("mode") or "roaming"
        if current_mode == "pinned":
            # A pinned coordinator is the single source of truth; a contested claim is divergent control.
            raise KaizenDenied(
                "DENIED_COORD_DIVERGED",
                {
                    "node_id": store.node_id,
                    "current_holder": holder,
                    "current_epoch": coord.get("epoch"),
                    "current_mode": "pinned",
                    "required_action": "transfer the role from the pinned holder, or have it unpin (claim roaming) first",
                },
                exit_code=2,
            )
        if isolated:
            # §B.3 isolated fallback: verified-isolated ⇒ ASSUME the role under the iso sentinel.
            claim_payload = _coordinator_payload(store, payload_mode, isolated=True)
            claimed = store.append_coord_event(
                "coordinator",
                "claimed",
                summary=summary or f"Isolated coordinator claim at epoch {epoch}.",
                epoch=epoch,
                payload=claim_payload,
            )
            granted = store.append_coord_event(
                "coordinator",
                "granted",
                summary=summary or f"Coordinator role assumed isolated at epoch {epoch}.",
                epoch=epoch,
                payload=claim_payload,
            )
            store.append_coord_event(
                "conflict",
                "detected",
                summary="Isolated claim assumed the coordinator role over an unreachable roaming holder.",
                payload={
                    "would_block": "CONTESTED_CLAIM",
                    "iso_assumed": True,
                    "current_holder": holder,
                    "current_epoch": coord.get("epoch"),
                    "claim_epoch": epoch,
                },
            )
            return {
                "status": "OK",
                "contested": True,
                "iso": True,
                "iso_sentinel": claim_payload["iso_sentinel"],
                "node_id": store.node_id,
                "holder": store.node_id,
                "epoch": epoch,
                "mode": payload_mode,
                "claimed_id": claimed["id"],
                "granted_id": granted["id"],
            }
        # Roaming: contested claim records the claim + the conflict, does not displace (M10a).
        claimed = store.append_coord_event(
            "coordinator",
            "claimed",
            summary=summary or f"Coordinator claim (contested) at epoch {epoch}.",
            epoch=epoch,
            payload=_coordinator_payload(store, payload_mode, isolated=isolated),
        )
        store.append_coord_event(
            "conflict",
            "detected",
            summary="Contested coordinator claim recorded; current holder unchanged (roaming).",
            payload={
                "would_block": "CONTESTED_CLAIM",
                "current_holder": holder,
                "current_epoch": coord.get("epoch"),
                "claim_epoch": epoch,
            },
        )
        return {
            "status": "RECORDED",
            "contested": True,
            "node_id": store.node_id,
            "current_holder": holder,
            "current_epoch": coord.get("epoch"),
            "claim_epoch": epoch,
            "claimed_id": claimed["id"],
        }

    # Vacancy (or self): serialized claim -> grant degenerates to a self-grant.
    claim_payload = _coordinator_payload(store, payload_mode, isolated=isolated)
    claimed = store.append_coord_event(
        "coordinator",
        "claimed",
        summary=summary or f"Coordinator claim at epoch {epoch}.",
        epoch=epoch,
        payload=claim_payload,
    )
    granted = store.append_coord_event(
        "coordinator",
        "granted",
        summary=summary or f"Coordinator self-granted at epoch {epoch}.",
        epoch=epoch,
        payload=claim_payload,
    )
    result = {
        "status": "OK",
        "contested": False,
        "node_id": store.node_id,
        "holder": store.node_id,
        "epoch": epoch,
        "mode": payload_mode,
        "claimed_id": claimed["id"],
        "granted_id": granted["id"],
    }
    if isolated:
        result["iso"] = True
        result["iso_sentinel"] = claim_payload["iso_sentinel"]
    return result
def transfer_coordinator(store: Any, to_node_id: str, *, isolated: bool = False, summary: str | None = None, assumed_epoch: int | None) -> dict[str, Any]:
    """GRANTOR-ONLY role transfer (the serialized detach->grant->epoch-bump of §B.3). Refuse
    DENIED_NOT_COORDINATOR unless this node is the holder. Appends ``coordinator/released`` {epoch=cur}
    then ``coordinator/granted`` at one above the ledger-wide max epoch, carrying
    ``payload{mode, to_node[, iso, iso_sentinel]}`` -- the
    granted's node_id is the APPENDING (old) node, so the reducer reads the new holder from
    ``payload.to_node``. Fence ENFORCED via the REQUIRED ``assumed_epoch``: a stale epoch records the
    conflict then refuses DENIED_STALE_FENCE, a missing one DENIED_FENCE_EPOCH_REQUIRED.
    ``isolated=True`` stamps the §B.3 iso: sentinel on the granted payload."""
    coord = _require_coordinator(store)
    cur = int(coord.get("epoch") or 0)
    _fence_check(store, assumed_epoch, cur)
    next_epoch = max(cur, _max_epoch(store)) + 1
    mode = coord.get("mode") or "roaming"
    released = store.append_coord_event(
        "coordinator",
        "released",
        summary=summary or f"Coordinator role released at epoch {cur} for transfer.",
        epoch=cur,
        payload={"to_node": to_node_id},
    )
    grant_payload = _coordinator_payload(store, mode, isolated=isolated, to_node=to_node_id)
    granted = store.append_coord_event(
        "coordinator",
        "granted",
        summary=summary or f"Coordinator role transferred to {to_node_id} at epoch {next_epoch}.",
        epoch=next_epoch,
        payload=grant_payload,
    )
    result = {
        "status": "OK",
        "from_node": store.node_id,
        "to_node": to_node_id,
        "epoch": next_epoch,
        "mode": mode,
        "released_id": released["id"],
        "granted_id": granted["id"],
    }
    if isolated:
        result["iso"] = True
        result["iso_sentinel"] = grant_payload["iso_sentinel"]
    return result
def release_coordinator(store: Any, *, summary: str | None = None) -> dict[str, Any]:
    """HOLDER-ONLY: append ``coordinator/released`` {epoch=cur}. Refuse DENIED_NOT_COORDINATOR for a
    non-holder (only the holder can vacate its own role)."""
    coord = _require_coordinator(store)
    cur = int(coord.get("epoch") or 0)
    released = store.append_coord_event(
        "coordinator",
        "released",
        summary=summary or f"Coordinator role released at epoch {cur}.",
        epoch=cur,
    )
    return {"status": "OK", "node_id": store.node_id, "epoch": cur, "released_id": released["id"]}
def request_lease(store: Any, scope_key: str, *, mode: str = "advisory", ttl_s: int = DEFAULT_TTL_S, summary: str | None = None, origin_node: str | None = None) -> dict[str, Any]:
    """Append ``lease/requested`` {scope_key, payload{mode, ttl_s}} -- UNORDERED, no epoch (any node may
    request; the coordinator grants). A request never confers a hold.

    ``origin_node`` (M11, default None = byte-identical pre-M11 behavior): when set, the requesting node
    is stamped into the payload as ``origin_node``. It may ONLY be passed by a caller that
    CRYPTOGRAPHICALLY verified the origin (the control_http Ed25519 envelope), so a remote peer's request
    is attributed to the peer even though the appender column is truthfully the receiving (daemon) node."""
    lease_mode = _normalize_lease_mode(mode)
    payload: dict[str, Any] = {"mode": lease_mode, "ttl_s": int(ttl_s)}
    if origin_node:
        payload["origin_node"] = origin_node
    event = store.append_coord_event(
        "lease",
        "requested",
        summary=summary or f"Lease requested for {scope_key} ({lease_mode}).",
        scope_key=scope_key,
        payload=payload,
    )
    return {"status": "OK", "scope_key": scope_key, "mode": lease_mode, "ttl_s": int(ttl_s), "id": event["id"]}
def _next_grant_seq(store: Any, scope_key: str, epoch: int) -> int:
    """1 + max grant_seq already granted for ``scope_key`` at ``epoch`` (grantor-local monotonic; the
    grantor is single by construction). Zero grants so far => 1."""
    highest = 0
    for event in store.coord_events():
        if event.get("event_kind") != "lease" or event.get("marker") != "granted":
            continue
        if event.get("scope_key") != scope_key:
            continue
        if reducers._epoch(event) != int(epoch):
            continue
        highest = max(highest, reducers._grant_seq(event))
    return highest + 1
def _normalize_lease_mode(mode: str) -> str:
    """Coerce mode to advisory or authoritative, defaulting to advisory."""
    return mode if mode in ("advisory", "authoritative") else "advisory"
def _authoritative_freshness(store: Any, scope_key: str) -> None:
    """Authoritative freshness gate (M10b, plan §B.6). On a HUB-ATTACHED store, an authoritative
    grant/renew must reflect the hub's latest state, so pull_and_reduce() FIRST; ANY pull exception ⇒
    DENIED_LEASE_HUB_UNREACHABLE (a partition means no authoritative mutation -- CP). No hub
    (local/lab, no partition possible) ⇒ no pull needed. Advisory never calls this (AP: partition-tolerant)."""
    if not bool(getattr(store, "hub_attached", False)):
        return
    try:
        store.pull_and_reduce()
    except KaizenDenied:
        # A structured denial from the pull path (e.g. DENIED_SYNC_IN_TX, DENIED_EPOCH_REGRESSION) is a
        # real refusal in its own right -- surface it unchanged, do not mask it as UNREACHABLE.
        raise
    except Exception as error:  # noqa: BLE001 -- any transport/sync failure = the hub is unreachable
        raise KaizenDenied(
            "DENIED_LEASE_HUB_UNREACHABLE",
            {
                "scope_key": scope_key,
                "reason": str(error)[:180],
                "required_action": "reconnect to the hub and retry, or use advisory mode (AP) for local-only coordination",
            },
            exit_code=2,
        ) from error
