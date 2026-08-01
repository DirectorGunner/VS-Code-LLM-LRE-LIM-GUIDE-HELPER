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

import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from ..denials import KaizenDenied
from . import reducers

DEFAULT_TTL_S = 900

GitRunner = Callable[..., "subprocess.CompletedProcess[str]"]

# --- time helpers (ISO, aligned with db.now()) ---------------------------------------------------

# --- fresh reducer wrappers (never cached) -------------------------------------------------------

# --- epoch-fence ENFORCEMENT (M10b flips M10a's record-and-proceed to record-then-refuse) ---------

# --- coordinator role ----------------------------------------------------------------------------

# --- leases --------------------------------------------------------------------------------------

# --- shadow handoff (§B.4 sequence, F2 shadow mode) ----------------------------------------------

def current_leases(store: Any, now: str | None = None) -> dict[str, dict[str, Any]]:
    from .coordination_leases.coordinator_role import current_leases as implementation

    return implementation(store, now)


def release_lease(
    store: Any,
    scope_key: str,
    *,
    summary: str | None = None,
    origin_node: str | None = None,
) -> dict[str, Any]:
    from .coordination_leases.lease_lifecycle import release_lease as implementation

    return implementation(store, scope_key, summary=summary, origin_node=origin_node)


def _default_git_runner(repo_root: str) -> GitRunner:
    from .coordination_leases.lease_lifecycle import _default_git_runner as implementation

    return implementation(repo_root)


class HandoffEngine:
    """The §B.4 handoff sequence in SHADOW mode (F2). Executes quiesce->snapshot->WIP->push->release
    over an injected FleetStore + a git repo, but every divergence/conflict outcome is only RECORDED (a
    ``divergence/detected`` coord_event) and NOTHING blocks. Each step appends a ``handoff/<marker>``
    coord_event; an exception past any step becomes ``handoff/aborted`` + a truthful return (never
    raises past a step).

    Policy gates (ledger #24): WIP commits require ``allow_wip_commit=True`` (labs / an owner-granted
    ``kz/*`` profile); absent that, the DEFAULT is a patch artifact (``git diff HEAD`` written to
    ``artifact_dir``) -- silent commits NEVER happen. Push requires ``allow_push=True`` AND a
    ``hub_remote``; "pushed" means pushed (a ``handoff/pushed`` event is emitted ONLY after a real push
    is CONFIRMED by an ls-remote sha match), else the intent is recorded as ``would_push`` on the
    released payload with NO pushed event.
    """

    def __init__(
        self,
        store: Any,
        repo_root: str,
        *,
        git_runner: GitRunner | None = None,
        hub_remote: str | None = None,
        allow_wip_commit: bool = False,
        allow_push: bool = False,
        artifact_dir: str | None = None,
    ) -> None:
        self.store = store
        self.repo_root = str(repo_root)
        self.git = git_runner or _default_git_runner(self.repo_root)
        self.hub_remote = hub_remote
        self.allow_wip_commit = bool(allow_wip_commit)
        self.allow_push = bool(allow_push)
        self.artifact_dir = artifact_dir

    def _git_out(self, *args: str) -> tuple[int, str]:
        """Run Git arguments via the injected runner and return code plus stripped stdout."""
        proc = self.git(*args)
        return proc.returncode, (proc.stdout or "").strip()

    def _record_divergence(self, reason: str, scope_key: str, detail: dict[str, Any] | None = None) -> None:
        payload: dict[str, Any] = {"would_block": reason, "scope_key": scope_key}
        if detail:
            payload.update(detail)
        self.store.append_coord_event(
            "divergence",
            "detected",
            summary=f"Handoff divergence recorded ({reason}); not blocking (shadow).",
            scope_key=scope_key,
            payload=payload,
        )

    def shadow_handoff(self, scope_key: str, *, quiesce: Callable[[], None] | None = None) -> dict[str, Any]:
        """Run the full §B.4 sequence for ``scope_key`` in shadow mode. Returns the step record
        ``{status, scope_key, steps[...], dirty, head_sha, artifact, pushed_sha, divergences[...],
        released_id, completed_id}``. Never raises: any step exception => ``handoff/aborted`` + a
        truthful record with ``status: "ABORTED"`` and the failing step."""
        steps: list[str] = []
        divergences: list[str] = []
        record: dict[str, Any] = {
            "status": "OK",
            "scope_key": scope_key,
            "shadow": True,
            "steps": steps,
            "dirty": None,
            "head_sha": None,
            "artifact": None,
            "wip_commit": None,
            "pushed_sha": None,
            "would_push": None,
            "divergences": divergences,
        }
        current_step = "started"
        try:
            # (1) started
            started = self.store.append_coord_event(
                "handoff", "started", summary=f"Shadow handoff started for {scope_key}.", scope_key=scope_key
            )
            record["started_id"] = started["id"]
            steps.append("started")

            # (2) quiesce callback (default no-op)
            current_step = "quiesce"
            if quiesce is not None:
                quiesce()
            steps.append("quiesce")

            # (3) snapshot: dirty? + HEAD sha
            current_step = "snapshot"
            status_rc, status_out = self._git_out("status", "--porcelain")
            dirty = bool(status_out) if status_rc == 0 else None
            head_rc, head_sha = self._git_out("rev-parse", "HEAD")
            head_sha = head_sha if head_rc == 0 else None
            record["dirty"] = dirty
            record["head_sha"] = head_sha
            steps.append("snapshot")

            # (4) WIP: commit (labs) or patch artifact (default, ledger #24)
            current_step = "wip"
            if self.allow_wip_commit:
                self._git_out("add", "-A")
                # Hooks RUN (never --no-verify): a hook failure surfaces as wip_commit=None and is
                # recorded truthfully; silently bypassing the owner's hooks is not a default this
                # engine gets to make (the F2 standing-profile decision may revisit explicitly).
                self._git_out("commit", "-m", f"kz-wip: shadow handoff {scope_key}")
                commit_rc, commit_sha = self._git_out("rev-parse", "HEAD")
                record["wip_commit"] = commit_sha if commit_rc == 0 else None
                steps.append("wip-commit")
            else:
                artifact = self._write_patch_artifact(scope_key)
                record["artifact"] = artifact
                steps.append("wip-artifact")

            # (5) push: real push + CONFIRM (labs), else record would_push
            current_step = "push"
            if self.allow_push and self.hub_remote:
                pushed_sha = self._push_and_confirm()
                if pushed_sha is not None:
                    # sha only in the synced event -- hub_remote can be a machine-local path/URL (would
                    # trip the redaction pass-path); it stays in the returned record.
                    pushed = self.store.append_coord_event(
                        "handoff", "pushed", summary=f"Shadow handoff pushed {scope_key} to hub.",
                        scope_key=scope_key, payload={"sha": pushed_sha},
                    )
                    record["pushed_sha"] = pushed_sha
                    record["pushed_id"] = pushed["id"]
                    steps.append("pushed")
                else:
                    # Push attempted but not confirmed => a divergence, not a pushed event.
                    self._record_divergence("PUSH_NOT_CONFIRMED", scope_key)
                    divergences.append("PUSH_NOT_CONFIRMED")
                    steps.append("push-unconfirmed")
            else:
                # Machine-local hub_remote stays OUT of the synced payload; record the intent as a flag.
                record["would_push"] = {"enabled": bool(self.hub_remote), "reason": "push not enabled (shadow default)"}
                steps.append("would-push")

            # (6) divergence checks (recorded, never blocking) -- computed before release payload
            current_step = "divergence"
            self._divergence_checks(scope_key, dirty, head_sha, divergences)
            steps.append("divergence-check")

            # (7) release the lease (holder-side) + handoff/released
            current_step = "release"
            release_payload: dict[str, Any] = {}
            if record["would_push"] is not None:
                release_payload["would_push"] = record["would_push"]
            self._release_lease_best_effort(scope_key)
            released = self.store.append_coord_event(
                "handoff", "released", summary=f"Shadow handoff released lease for {scope_key}.",
                scope_key=scope_key, payload=release_payload or None,
            )
            record["released_id"] = released["id"]
            steps.append("released")

            # (8) completed
            current_step = "completed"
            completed_payload: dict[str, Any] = {"shadow": True}
            if record["artifact"]:
                # Only the BASENAME goes in the synced coord_event -- the absolute path is machine-local
                # (may be a home path) and would trip the redaction pass-path; the full path stays in the
                # returned record (never synced).
                completed_payload["artifact"] = Path(record["artifact"]).name
            if record["pushed_sha"]:
                completed_payload["sha"] = record["pushed_sha"]
            completed = self.store.append_coord_event(
                "handoff", "completed", summary=f"Shadow handoff completed for {scope_key}.",
                scope_key=scope_key, payload=completed_payload,
            )
            record["completed_id"] = completed["id"]
            steps.append("completed")
            return record
        except Exception as error:  # noqa: BLE001 -- a step exception => aborted + truthful return
            record["status"] = "ABORTED"
            record["failed_step"] = current_step
            record["error"] = str(error)
            try:
                aborted = self.store.append_coord_event(
                    "handoff", "aborted", summary=f"Shadow handoff aborted at {current_step} for {scope_key}.",
                    scope_key=scope_key, payload={"failed_step": current_step, "reason": str(error)[:180]},
                )
                record["aborted_id"] = aborted["id"]
            except Exception:  # noqa: BLE001 -- even the abort record is best-effort
                pass
            return record

    def _write_patch_artifact(self, scope_key: str) -> str | None:
        """Write ``git diff HEAD`` to ``artifact_dir/handoff-<ts>.patch`` (the policy-gated-commit
        fallback, ledger #24). Returns the path, or None when no artifact_dir is configured."""
        if not self.artifact_dir:
            return None
        proc = self.git("diff", "HEAD")
        diff_text = proc.stdout or ""
        directory = Path(self.artifact_dir)
        directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
        path = directory / f"handoff-{stamp}.patch"
        path.write_text(diff_text, encoding="utf-8")
        return str(path)

    def _push_and_confirm(self) -> str | None:
        """``git push <hub> HEAD`` then CONFIRM by matching the local HEAD sha against
        ``git ls-remote <hub>``. Returns the confirmed sha, or None if push/confirm failed (=> a
        divergence, never a pushed event -- "pushed" means pushed)."""
        head_rc, head_sha = self._git_out("rev-parse", "HEAD")
        if head_rc != 0 or not head_sha:
            return None
        push_rc, _ = self._git_out("push", self.hub_remote, "HEAD")
        if push_rc != 0:
            return None
        ls_rc, ls_out = self._git_out("ls-remote", self.hub_remote)
        if ls_rc != 0:
            return None
        # Confirm the head sha appears in the remote's advertised refs.
        for line in ls_out.splitlines():
            sha_field = line.split("\t", 1)[0].strip()
            sha = sha_field.split()[0] if sha_field else ""
            if sha == head_sha:
                return head_sha
        return None

    def _divergence_checks(self, scope_key: str, dirty: bool | None, head_sha: str | None, divergences: list[str]) -> None:
        """Record (never block) the §B.4 divergence conditions: dirty-non-holder, and HEAD != a prior
        grant's ``watermark_sha`` when one was carried."""
        # dirty-non-holder: the workspace is dirty but this node is not the lease holder.
        if dirty:
            leases = current_leases(self.store)
            active = leases.get(scope_key)
            holder = active.get("holder") if active else None
            if holder is not None and holder != self.store.node_id:
                self._record_divergence("DIRTY_NON_HOLDER", scope_key, {"holder": holder})
                divergences.append("DIRTY_NON_HOLDER")

        # HEAD != recorded watermark_sha (out-of-band edit) when a prior grant carried one.
        watermark = self._prior_watermark_sha(scope_key)
        if watermark is not None and head_sha is not None and watermark != head_sha:
            self._record_divergence(
                "HEAD_NOT_WATERMARK", scope_key, {"head_sha": head_sha, "watermark_sha": watermark}
            )
            divergences.append("HEAD_NOT_WATERMARK")

    def _prior_watermark_sha(self, scope_key: str) -> str | None:
        """The most recent ``watermark_sha`` carried by a prior lease/granted for this scope, if any."""
        latest: str | None = None
        for event in self.store.coord_events():
            if event.get("event_kind") != "lease" or event.get("marker") != "granted":
                continue
            if event.get("scope_key") != scope_key:
                continue
            payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
            if payload.get("watermark_sha"):
                latest = payload["watermark_sha"]
        return latest

    def _release_lease_best_effort(self, scope_key: str) -> None:
        """Release the lease if this node holds it; a non-holder/no-lease is silently fine (the handoff
        still records its release step -- shadow mode never blocks)."""
        try:
            release_lease(self.store, scope_key, summary=f"Handoff release for {scope_key}.")
        except KaizenDenied:
            pass
