"""Bounded WorkspaceWriterLease class fragment."""

from __future__ import annotations

from typing import Any, Mapping, TYPE_CHECKING

from ..writer_lease_support import (
    MAX_APPLY_STAGED_TOTAL_BYTES,
    MAX_STAGED_FILE_BYTES,
    OwnershipStateError,
    WorkspacePathError,
    WriterClaim,
    replace,
    secrets,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.writer_lease_shared import WorkspaceWriterLeaseShared
else:
    WorkspaceWriterLeaseShared = object


class WriterLeaseAcquireAndRelease(WorkspaceWriterLeaseShared):

    def acquire(self, permission_mode: str, *, session_id: str | None = None,
                agent_run_id: str | None = None) -> tuple[WriterClaim | None, dict[str, Any] | None]:
        """Returns (claim,None) on grant or (None,denial); denial codes; resets apply/cleanup state."""
        with self._authority_locked():
            if self._recovery_required:
                return None, self.recovery_denial()
            if self._holder is not None:
                return None, self._busy_denial(self._holder)
            claim = WriterClaim(
                claim_id=secrets.token_hex(16),
                permission_mode=permission_mode,
                acquired_at=self._clock(),
                session_id=session_id,
                agent_run_id=agent_run_id,
            )
            self._apply_recovery = None
            self._cleanup_paths = ()
            try:
                self._registry.put_writer_marker(self._marker(claim))
            except OwnershipStateError:
                self._set_recovery("repair the malformed owned-run registry before retrying")
                return None, self.recovery_denial()
            except OSError:
                self._set_recovery("repair the owned-run registry write path before retrying")
                return None, self.recovery_denial()
            self._holder = claim
            return claim, None

    def promote(self, claim_id: str, *, session_id: str, agent_run_id: str) -> WriterClaim:
        """Binds session/run to live claim durably; fail-closed on identity loss; raises OwnershipStateError."""
        with self._authority_locked():
            holder = self._holder
            if holder is None or not secrets.compare_digest(holder.claim_id, claim_id):
                self._set_recovery("writer claim identity was lost during record promotion")
                raise OwnershipStateError("writer claim identity mismatch")
            promoted = replace(holder, session_id=session_id, agent_run_id=agent_run_id)
            try:
                self._registry.put_writer_marker(self._marker(promoted))
            except (OwnershipStateError, OSError) as error:
                self._set_recovery("writer claim could not be promoted durably")
                raise OwnershipStateError("writer claim promotion failed") from error
            self._holder = promoted
            return promoted

    def begin_spawn(self, claim_id: str) -> WriterClaim:
        """Commit the pre-spawn uncertainty marker before any vendor process can exist."""

        with self._authority_locked():
            holder = self._holder
            if holder is None or not secrets.compare_digest(holder.claim_id, claim_id):
                self._set_recovery("writer claim identity was lost before vendor spawn")
                raise OwnershipStateError("writer claim identity mismatch")
            pending = replace(holder, spawn_pending=True)
            try:
                self._registry.put_writer_marker(self._marker(pending))
            except (OwnershipStateError, OSError) as error:
                self._set_recovery("vendor spawn could not be marked durably")
                raise OwnershipStateError("writer spawn marker failed") from error
            self._holder = pending
            return pending

    def track_spawned_child(self, claim_id: str, child_pid: object) -> WriterClaim:
        """Append the spawned child PID and clear ``spawn_pending`` in one durable replacement."""

        if isinstance(child_pid, bool) or not isinstance(child_pid, int) or child_pid <= 0:
            self.require_recovery("vendor spawn returned an invalid child pid")
            raise OwnershipStateError("invalid child pid")
        with self._authority_locked():
            holder = self._holder
            if holder is None or not secrets.compare_digest(holder.claim_id, claim_id) \
                    or not holder.spawn_pending:
                self._set_recovery("vendor spawn result could not be matched to its pending claim")
                raise OwnershipStateError("writer spawn identity mismatch")
            tracked = replace(
                holder,
                spawn_pending=False,
                child_pids=tuple(dict.fromkeys((*holder.child_pids, child_pid))),
            )
            try:
                self._registry.put_writer_marker(self._marker(tracked))
            except (OwnershipStateError, OSError) as error:
                self._set_recovery("spawned vendor child could not be tracked durably")
                raise OwnershipStateError("writer child tracking failed") from error
            self._holder = tracked
            return tracked

    def verify(self, claim_id: str | None, *, agent_run_id: str) -> dict[str, Any] | None:
        """Confirms claim still owns workspace for agent_run_id; None on ok else denial, poisons into recovery."""
        with self._authority_locked():
            if self._recovery_required:
                return self.recovery_denial()
            holder = self._holder
            if claim_id is None or holder is None or not secrets.compare_digest(holder.claim_id, claim_id) \
                    or holder.agent_run_id != agent_run_id:
                self._set_recovery("the active turn no longer owns its required writer claim")
                return self.recovery_denial()
            return None

    def release(self, claim_id: str | None, *, termination_proven: bool = True) -> bool:
        """Idempotent for None/absent holder; refuses on unproven termination or uncleared apply-recovery; return meaning."""
        if claim_id is None:
            return True
        with self._authority_locked():
            holder = self._holder
            if holder is None:
                return True
            if not secrets.compare_digest(holder.claim_id, claim_id):
                return False  # stale cleanup must never release a later holder
            if self._apply_recovery is not None:
                reason = self._recovery_reason if self._recovery_required \
                    else "workspace apply recovery state was not cleared before release"
                return self._durable_recovery_refusal(
                    holder, reason,
                )
            if self._recovery_required:
                return False
            if not termination_proven:
                return self._durable_recovery_refusal(
                    holder, "prior writer termination could not be proven",
                )
            try:
                removed = self._registry.clear_writer_marker(claim_id)
            except (OwnershipStateError, OSError):
                self._set_recovery("writer recovery marker could not be cleared durably")
                return False
            if not removed:
                self._set_recovery("writer recovery marker no longer matches the in-memory claim")
                return False
            self._holder = None
            return True

    def _recovery_file_state(
        self,
        raw_path: str,
        *,
        max_bytes: int = MAX_STAGED_FILE_BYTES,
    ) -> dict[str, Any]:
        """Read one bounded regular file through the daemon-lifetime workspace authority."""

        if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes < 1:
            raise OwnershipStateError("workspace recovery read bound must be a positive integer")
        normalized = self._valid_cleanup_path(raw_path)
        if normalized is None:
            raise OwnershipStateError("workspace recovery path is not safely contained")
        try:
            identity = self._workspace_authority.identity(normalized)
            if identity is None:
                return {"exists": False, "sha256": None, "bytes": None}
            if identity.size > max_bytes:
                raise OwnershipStateError("workspace recovery state exceeds its cumulative read bound")
            stable = self._workspace_authority.read(
                normalized, min(MAX_STAGED_FILE_BYTES, max(1, max_bytes)),
            )
            return {"exists": True, "sha256": stable.sha256, "bytes": stable.size}
        except WorkspacePathError as error:
            raise OwnershipStateError("workspace recovery state is unreadable") from error

    @staticmethod
    def _recovery_state_matches(
        actual: Mapping[str, Any],
        descriptor: Mapping[str, Any],
        prefix: str,
    ) -> bool:
        exists = descriptor.get(f"{prefix}_exists")
        digest = descriptor.get(f"{prefix}_sha256")
        return actual.get("exists") is exists and (
            not exists or actual.get("sha256") == digest
        )

    def _target_recovery_mode(self, state: Mapping[str, Any]) -> tuple[bool, bool]:
        all_base = True
        all_final = True
        total_bytes = 0
        for descriptor in state["targets"]:
            path = str(descriptor["path"])
            found = self._recovery_file_state(
                path, max_bytes=MAX_APPLY_STAGED_TOTAL_BYTES - total_bytes,
            )
            if found["exists"]:
                total_bytes += int(found["bytes"])
                if total_bytes > MAX_APPLY_STAGED_TOTAL_BYTES:
                    raise OwnershipStateError(
                        "workspace target recovery payload exceeds its aggregate bound"
                    )
            all_base = all_base and self._recovery_state_matches(found, descriptor, "base")
            all_final = all_final and self._recovery_state_matches(found, descriptor, "final")
        return all_base, all_final

    def _reconcile_apply_recovery(self, claim_id: str, state: Mapping[str, Any]) -> bool:
        before_mode = self._target_recovery_mode(state)
        if not any(before_mode):
            raise OwnershipStateError("workspace targets are neither wholly base nor wholly final")

        staged_states: list[dict[str, Any]] = []
        for descriptor in state["staged"]:
            found = self._recovery_file_state(str(descriptor["path"]))
            if found["exists"] and (
                found["sha256"] != descriptor["sha256"] or found["bytes"] != descriptor["bytes"]
            ):
                raise OwnershipStateError("workspace staged recovery payload does not match its journal")
            staged_states.append(found)

        # No filesystem mutation occurs until every target and staged payload has passed exact validation.
        for descriptor, initial in zip(state["staged"], staged_states):
            if not initial["exists"]:
                continue
            immediate = self._recovery_file_state(str(descriptor["path"]))
            if immediate != initial:
                raise OwnershipStateError("workspace staged recovery payload changed before cleanup")
            try:
                removed = self._workspace_authority.unlink_exact(
                    str(descriptor["path"]),
                    sha256=str(descriptor["sha256"]),
                    size=int(descriptor["bytes"]),
                    max_bytes=MAX_STAGED_FILE_BYTES,
                )
            except WorkspacePathError as error:
                raise OwnershipStateError("workspace staged recovery payload could not be removed") from error
            if not removed or self._recovery_file_state(str(descriptor["path"]))["exists"]:
                raise OwnershipStateError("workspace staged recovery cleanup could not be proven")

        after_mode = self._target_recovery_mode(state)
        if after_mode != before_mode or not any(after_mode):
            raise OwnershipStateError("workspace targets changed during staged recovery cleanup")
        if any(
            self._recovery_file_state(str(item["path"]))["exists"]
            for item in state["staged"]
        ):
            raise OwnershipStateError("workspace staged recovery paths are not all absent")
        if not self._registry.clear_writer_marker(claim_id):
            raise OwnershipStateError("workspace recovery marker could not be cleared")
        return True
