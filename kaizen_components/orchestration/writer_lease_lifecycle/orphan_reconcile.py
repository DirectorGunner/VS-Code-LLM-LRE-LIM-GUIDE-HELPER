"""Bounded WorkspaceWriterLease class fragment."""

from __future__ import annotations

from typing import Callable, TYPE_CHECKING

from ..writer_lease_support import OwnershipStateError, Path, os, re, secrets

if TYPE_CHECKING:
    from kaizen_components.orchestration.writer_lease_shared import WorkspaceWriterLeaseShared
else:
    WorkspaceWriterLeaseShared = object


class WriterLeaseOrphanReconcile(WorkspaceWriterLeaseShared):

    def reconcile_after_orphan_sweep(
        self,
        pid_alive: Callable[[int], bool],
        *,
        allow_clear: bool = True,
        blocked_reason: str = "",
    ) -> bool:
        """Reconcile a dead owner only from exact process and phase-aware filesystem evidence."""

        with self._authority_locked():
            try:
                marker = self._registry.writer_marker()
            except (OwnershipStateError, OSError):
                self._set_recovery("repair the malformed owned-run registry before enabling writers")
                return False
            if marker is None:
                self._holder = None
                self._recovery_required = False
                self._recovery_reason = ""
                self._cleanup_paths = ()
                self._apply_recovery = None
                return True
            raw_workspace_root = marker.get("workspace_root")
            registry_root = Path(os.path.abspath(self._registry.workspace_root)).resolve()
            roots_equal = os.path.normcase(str(registry_root)) == os.path.normcase(str(self._workspace_root))
            if raw_workspace_root is None:
                if not roots_equal:
                    self._set_recovery("legacy workspace-writer marker lacks the bound workspace identity")
                    return False
            elif not isinstance(raw_workspace_root, str) or not raw_workspace_root \
                    or "\x00" in raw_workspace_root or not Path(raw_workspace_root).is_absolute() \
                    or os.path.normcase(os.path.normpath(raw_workspace_root)) \
                    != os.path.normcase(os.path.normpath(str(self._workspace_root))):
                self._set_recovery("workspace-writer recovery marker targets a different workspace")
                return False
            try:
                owner_pid = marker.get("pid")
                owner_nonce = marker.get("nonce")
                claim_id = marker["claim_id"]
                spawn_pending = marker["spawn_pending"]
                raw_child_pids = marker["child_pids"]
                recovery_required = marker.get("recovery_required", False)
                raw_cleanup_paths = marker.get("cleanup_paths", [])
                raw_apply_recovery = marker.get("apply_recovery")
            except (KeyError, TypeError, ValueError):
                self._set_recovery("repair the invalid workspace-writer recovery marker")
                return False
            cleanup_paths = tuple(
                path for raw in raw_cleanup_paths
                if (path := self._valid_cleanup_path(raw)) is not None
            ) if isinstance(raw_cleanup_paths, list) else ()
            if isinstance(owner_pid, bool) or not isinstance(owner_pid, int) or owner_pid <= 0 \
                    or not isinstance(owner_nonce, str) \
                    or re.fullmatch(r"[A-Za-z0-9_-]{1,128}", owner_nonce) is None \
                    or not isinstance(claim_id, str) or re.fullmatch(r"[0-9a-f]{32}", claim_id) is None \
                    or not isinstance(spawn_pending, bool) or not isinstance(raw_child_pids, list) \
                    or any(isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0
                           for pid in raw_child_pids) or not isinstance(recovery_required, bool) \
                    or not isinstance(raw_cleanup_paths, list) \
                    or len(cleanup_paths) != len(raw_cleanup_paths) or not claim_id:
                self._set_recovery("repair the invalid workspace-writer spawn marker")
                return False
            try:
                apply_recovery = self._validated_apply_recovery(
                    raw_apply_recovery, owner_pid=owner_pid,
                ) \
                    if raw_apply_recovery is not None else None
            except OwnershipStateError:
                self._set_recovery("repair the invalid workspace apply recovery marker")
                return False
            if owner_pid == self._pid and owner_nonce == self._nonce:
                if self._holder is not None and secrets.compare_digest(
                    self._holder.claim_id, claim_id,
                ):
                    return True
                self._set_recovery("the current process lost its in-memory workspace writer holder")
                return False
            if owner_pid > 0 and pid_alive(owner_pid):
                self._set_recovery("a prior workspace writer is still alive; stop it before retrying")
                return False
            if spawn_pending:
                self._set_recovery("a prior vendor spawn outcome is unknown; reconcile it before retrying")
                return False
            if any(pid_alive(pid) for pid in raw_child_pids):
                self._set_recovery("a prior workspace-writer child is still alive; stop it before retrying")
                return False
            self._cleanup_paths = cleanup_paths
            self._apply_recovery = apply_recovery
            if not allow_clear:
                self._set_recovery(
                    blocked_reason or "another durable recovery boundary prevents writer reconciliation"
                )
                return False
            if apply_recovery is None:
                if recovery_required or cleanup_paths:
                    reason = str(marker.get("recovery_reason") or "") if recovery_required else ""
                    self._set_recovery(
                        reason or "a prior workspace writer requires explicit recovery reconciliation"
                    )
                    return False
                try:
                    removed = self._registry.clear_writer_marker(claim_id)
                except (OwnershipStateError, OSError):
                    removed = False
                if not removed:
                    self._set_recovery("the dead workspace writer marker could not be cleared")
                    return False
            else:
                recovery_reason = str(marker.get("recovery_reason") or "") \
                    if recovery_required else ""
                staged_identities = {
                    self._path_identity(str(item["path"])) for item in apply_recovery["staged"]
                }
                cleanup_identities = {self._path_identity(path) for path in cleanup_paths}
                cleanup_is_journal_subset = cleanup_identities <= staged_identities
                allowed_recovery_reasons = {
                    "workspace apply recovery state was not cleared before release",
                    "staged workspace mutation cleanup could not be proven",
                }
                if not cleanup_is_journal_subset or recovery_required \
                        and recovery_reason not in allowed_recovery_reasons:
                    self._set_recovery(
                        recovery_reason or "workspace marker carries unrelated recovery requirements"
                    )
                    return False
                try:
                    self._reconcile_apply_recovery(claim_id, apply_recovery)
                except (OwnershipStateError, OSError):
                    self._set_recovery(
                        "workspace apply recovery could not prove one exact base or final state"
                    )
                    return False
            self._holder = None
            self._recovery_required = False
            self._recovery_reason = ""
            self._cleanup_paths = ()
            self._apply_recovery = None
            return True
