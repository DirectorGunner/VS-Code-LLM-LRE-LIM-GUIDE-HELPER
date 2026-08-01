"""Bounded top-level function fragments for kaizen_components.fleet.coordination."""

from __future__ import annotations

from ..coordination_support import (
    DEFAULT_TTL_S,
    KaizenDenied,
    reducers,
    shutil,
    subprocess,
)
from .coordinator_role import (
    _authoritative_freshness,
    _expires_at,
    _fence_check,
    _next_grant_seq,
    _normalize_lease_mode,
    _now_iso,
    _require_coordinator,
    current_leases,
)
def _assert_authoritative_free(store: Any, scope_key: str, *, allow_holder: str | None = None) -> None:
    """Authoritative contention gate (M10b, plan §B.2 CP mutex). When the scope's reduced state is
    "held", refuse DENIED_LEASE_HELD -- granting a held scope to ANY holder (including a re-grant) is
    contention. ``allow_holder`` (set on renew) exempts the current holder's OWN grant: renewing your
    own held lease is the renewal path, not contention."""
    active = current_leases(store).get(scope_key)
    if not active or active.get("state") != "held":
        return
    holder = active.get("holder")
    if allow_holder is not None and holder == allow_holder:
        return
    raise KaizenDenied(
        "DENIED_LEASE_HELD",
        {
            "scope_key": scope_key,
            "current_holder": holder,
            "epoch": active.get("epoch"),
            "grant_seq": active.get("grant_seq"),
            "required_action": "release or revoke the held authoritative lease before granting it to another holder",
        },
        exit_code=2,
    )
def grant_lease(store: Any, scope_key: str, holder_node_id: str, *, mode: str = "advisory", ttl_s: int = DEFAULT_TTL_S, summary: str | None = None, assumed_epoch: int | None) -> dict[str, Any]:
    """GRANTOR-ONLY. lease_epoch = the coordinator's current epoch; grant_seq = 1 + max grant_seq already
    granted for that scope at that epoch. Append ``lease/granted`` {scope_key, epoch, payload{grant_seq,
    holder, mode, ttl_s, expires_at}} (holder in payload -- the appender is the grantor). Fence ENFORCED
    via the REQUIRED ``assumed_epoch``: stale => DENIED_STALE_FENCE, missing => DENIED_FENCE_EPOCH_REQUIRED.

    ``mode`` (advisory|authoritative) is M10b's CP/AP split. ADVISORY keeps M10a behavior byte-for-byte
    (best-effort; never pulls, never contends). AUTHORITATIVE first runs the freshness gate (pull on a
    synced store; DENIED_LEASE_HUB_UNREACHABLE on a partition) and then the contention gate (a scope
    reduced "held" ⇒ DENIED_LEASE_HELD -- a single-grantor hard mutex).

    §B.6 iso propagation (M15): a SELF-grant minted while THIS node's coordinator role is iso
    (claimed/transferred ``isolated=True``) inherits {iso, iso_sentinel} on the lease payload -- the
    scope-keyed marker ``reconcile._my_iso_scopes`` discovers on reconnect. Grants to OTHER nodes are
    never stamped (iso scope work belongs to the isolated holder, and an isolated node has no reachable
    peers to grant to)."""
    coord = _require_coordinator(store)
    lease_epoch = int(coord.get("epoch") or 0)
    _fence_check(store, assumed_epoch, lease_epoch, scope_key=scope_key)
    lease_mode = _normalize_lease_mode(mode)
    if lease_mode == "authoritative":
        _authoritative_freshness(store, scope_key)
        _assert_authoritative_free(store, scope_key)
    grant_seq = _next_grant_seq(store, scope_key, lease_epoch)
    now_iso = _now_iso()
    expires_at = _expires_at(now_iso, ttl_s)
    payload: dict[str, Any] = {"grant_seq": grant_seq, "holder": holder_node_id, "mode": lease_mode, "ttl_s": int(ttl_s), "expires_at": expires_at}
    if coord.get("iso") and coord.get("iso_sentinel") and holder_node_id == store.node_id:
        payload["iso"] = True
        payload["iso_sentinel"] = coord["iso_sentinel"]
    event = store.append_coord_event(
        "lease",
        "granted",
        summary=summary or f"Lease granted to {holder_node_id} for {scope_key} at epoch {lease_epoch}.",
        scope_key=scope_key,
        epoch=lease_epoch,
        payload=payload,
    )
    return {
        "status": "OK",
        "scope_key": scope_key,
        "holder": holder_node_id,
        "epoch": lease_epoch,
        "grant_seq": grant_seq,
        "mode": lease_mode,
        "ttl_s": int(ttl_s),
        "expires_at": expires_at,
        "id": event["id"],
    }
def renew_lease(store: Any, scope_key: str, *, mode: str = "advisory", ttl_s: int = DEFAULT_TTL_S, summary: str | None = None, assumed_epoch: int | None) -> dict[str, Any]:
    """GRANTOR-ONLY renewal at the coordinator's current epoch with the next grant sequence.

    The current epoch normally equals the held grant's epoch; after a coordinator epoch advance the
    renewal moves to that higher epoch. The holder is preserved and ``DENIED_LEASE_NOT_HELD`` is raised
    when no active grant exists. The fence is enforced through the REQUIRED ``assumed_epoch``: stale =>
    DENIED_STALE_FENCE, missing => DENIED_FENCE_EPOCH_REQUIRED.

    ``mode`` (advisory|authoritative): advisory keeps M10a behavior. AUTHORITATIVE runs the freshness
    gate FIRST (DENIED_LEASE_HUB_UNREACHABLE on a synced-store partition) -- renewing the holder's OWN
    grant is the renewal path (never DENIED_LEASE_HELD), so contention against self is exempt.

    §B.6 iso propagation (M15): same rule as :func:`grant_lease` -- a renewal whose holder is THIS node
    under THIS node's iso coordinator role keeps {iso, iso_sentinel} on the re-grant, so an iso scope
    stays discoverable across renewals."""
    coord = _require_coordinator(store)
    lease_epoch = int(coord.get("epoch") or 0)
    _fence_check(store, assumed_epoch, lease_epoch, scope_key=scope_key)
    lease_mode = _normalize_lease_mode(mode)
    if lease_mode == "authoritative":
        _authoritative_freshness(store, scope_key)
    leases = current_leases(store)
    active = leases.get(scope_key)
    if not active or active.get("state") == "free":
        raise KaizenDenied(
            "DENIED_LEASE_NOT_HELD",
            {
                "scope_key": scope_key,
                "required_action": "grant the lease before renewing it",
            },
            exit_code=2,
        )
    holder = active.get("holder") or store.node_id
    if lease_mode == "authoritative":
        # Renew is the current holder's own re-grant path; only a DIFFERENT holder would be contention.
        _assert_authoritative_free(store, scope_key, allow_holder=holder)
    grant_seq = _next_grant_seq(store, scope_key, lease_epoch)
    now_iso = _now_iso()
    expires_at = _expires_at(now_iso, ttl_s)
    payload: dict[str, Any] = {"grant_seq": grant_seq, "holder": holder, "mode": lease_mode, "ttl_s": int(ttl_s), "expires_at": expires_at}
    if coord.get("iso") and coord.get("iso_sentinel") and holder == store.node_id:
        payload["iso"] = True
        payload["iso_sentinel"] = coord["iso_sentinel"]
    event = store.append_coord_event(
        "lease",
        "granted",
        summary=summary or f"Lease renewed for {scope_key} at epoch {lease_epoch} seq {grant_seq}.",
        scope_key=scope_key,
        epoch=lease_epoch,
        payload=payload,
    )
    return {
        "status": "OK",
        "scope_key": scope_key,
        "holder": holder,
        "epoch": lease_epoch,
        "grant_seq": grant_seq,
        "mode": lease_mode,
        "ttl_s": int(ttl_s),
        "expires_at": expires_at,
        "id": event["id"],
    }
def release_lease(store: Any, scope_key: str, *, summary: str | None = None, origin_node: str | None = None) -> dict[str, Any]:
    """HOLDER-SIDE: append ``lease/released`` {scope_key, epoch of the held grant}. Refuse
    DENIED_NOT_HOLDER when the releasing node is not the reduced holder of an active grant (a stranger
    cannot release someone else's lease). No active grant => DENIED_LEASE_NOT_HELD.

    ``origin_node`` (M11, default None = byte-identical pre-M11 behavior): the holder check compares the
    active holder against ``(origin_node or store.node_id)``. origin_node may ONLY be passed by a caller
    that CRYPTOGRAPHICALLY verified the origin (the control_http Ed25519 envelope) -- the signature check
    on the envelope substitutes for the self-node check, so a remote holder can release its OWN lease
    through the daemon (which is not itself the holder). The payload gains origin_node when set."""
    releasing_node = origin_node or store.node_id
    leases = current_leases(store)
    active = leases.get(scope_key)
    if not active or active.get("state") == "free":
        raise KaizenDenied(
            "DENIED_LEASE_NOT_HELD",
            {"scope_key": scope_key, "required_action": "there is no active lease on this scope to release"},
            exit_code=2,
        )
    if active.get("holder") != releasing_node:
        raise KaizenDenied(
            "DENIED_NOT_HOLDER",
            {
                "scope_key": scope_key,
                "node_id": releasing_node,
                "current_holder": active.get("holder"),
                "required_action": "only the lease holder may release it",
            },
            exit_code=2,
        )
    epoch = int(active.get("epoch") or 0)
    # Carry the released grant_seq so a NEW grant at the same epoch (higher seq) is not freed by this
    # release (grant_seq-aware release; expiry-releases semantics).
    payload: dict[str, Any] = {"grant_seq": int(active.get("grant_seq") or 0)}
    if origin_node:
        payload["origin_node"] = origin_node
    event = store.append_coord_event(
        "lease",
        "released",
        summary=summary or f"Lease released for {scope_key} at epoch {epoch}.",
        scope_key=scope_key,
        epoch=epoch,
        payload=payload,
    )
    return {"status": "OK", "scope_key": scope_key, "epoch": epoch, "id": event["id"]}
def revoke_lease(store: Any, scope_key: str, *, summary: str | None = None, assumed_epoch: int | None) -> dict[str, Any]:
    """GRANTOR-ONLY: append ``lease/revoked`` {scope_key, epoch of the active grant}. Fence ENFORCED via
    the REQUIRED ``assumed_epoch``: stale => DENIED_STALE_FENCE, missing => DENIED_FENCE_EPOCH_REQUIRED.
    No active grant => DENIED_LEASE_NOT_HELD."""
    coord = _require_coordinator(store)
    _fence_check(store, assumed_epoch, int(coord.get("epoch") or 0), scope_key=scope_key)
    leases = current_leases(store)
    active = leases.get(scope_key)
    if not active or active.get("state") == "free":
        raise KaizenDenied(
            "DENIED_LEASE_NOT_HELD",
            {"scope_key": scope_key, "required_action": "there is no active lease on this scope to revoke"},
            exit_code=2,
        )
    epoch = int(active.get("epoch") or 0)
    event = store.append_coord_event(
        "lease",
        "revoked",
        summary=summary or f"Lease revoked for {scope_key} at epoch {epoch}.",
        scope_key=scope_key,
        epoch=epoch,
        payload={"grant_seq": int(active.get("grant_seq") or 0)},
    )
    return {"status": "OK", "scope_key": scope_key, "epoch": epoch, "id": event["id"]}
def sweep_expired(store: Any, *, now: str | None = None) -> dict[str, Any]:
    """For every reduced lease whose state == "expired", append an explicit ``lease/expired`` {scope_key,
    epoch}. IDEMPOTENT: a scope already reduced free (an explicit expired/released event exists at its
    winning epoch) is skipped, so a second sweep appends nothing. Returns ``{swept: [...]}``.

    Expiry is a pure clock function in the reducer; the explicit event materializes it so downstream
    (a next grant, an audit) sees the release without needing the same ``now``."""
    if now is None:
        now = _now_iso()
    leases = reducers.reduce_lease(store.coord_events(), now=now)
    swept: list[dict[str, Any]] = []
    for scope_key, projection in sorted(leases.items()):
        if projection.get("state") != "expired":
            continue
        epoch = int(projection.get("epoch") or 0)
        # Carry the expired grant_seq so the release is grant_seq-scoped; a second sweep sees the scope
        # reduced 'free' (not 'expired') and skips it -- idempotent.
        event = store.append_coord_event(
            "lease",
            "expired",
            summary=f"Lease expired for {scope_key} at epoch {epoch} (ttl elapsed).",
            scope_key=scope_key,
            epoch=epoch,
            payload={"grant_seq": int(projection.get("grant_seq") or 0)},
        )
        swept.append({"scope_key": scope_key, "epoch": epoch, "id": event["id"]})
    return {"status": "OK", "swept": swept}
def _default_git_runner(repo_root: str) -> GitRunner:
    """Subprocess git runner (shutil.which, cwd=repo_root, utf-8, never raises on non-zero). Tests
    inject their own (a scripted stub or a runner against a SCRATCH repo)."""
    exe = shutil.which("git")

    def run(*args: str, check: bool = False) -> "subprocess.CompletedProcess[str]":
        if not exe:
            return subprocess.CompletedProcess(list(args), 127, "", "git not found")
        return subprocess.run(
            [exe, *args],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=check,
        )

    return run
