"""Bounded WorkspaceWriterLease class fragment."""

from __future__ import annotations

from typing import Any, Callable, TYPE_CHECKING

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from ..writer_lease_support import (
    MAX_APPLY_RECOVERY_BYTES,
    MAX_APPLY_STAGED_DESCRIPTORS,
    MAX_APPLY_STAGED_TOTAL_BYTES,
    MAX_STAGED_FILE_BYTES,
    Mapping,
    OwnershipRegistry,
    OwnershipStateError,
    Path,
    WorkspacePathAuthority,
    WorkspacePathError,
    WriterClaim,
    _SHA256,
    contextmanager,
    copy,
    os,
    re,
    secrets,
    threading,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.writer_lease_shared import WorkspaceWriterLeaseShared
else:
    WorkspaceWriterLeaseShared = object


class WriterLeaseAuthorityAndRecovery(WorkspaceWriterLeaseShared):

    def __init__(self, registry: OwnershipRegistry, *, pid: int, nonce: str,
                 clock: Callable[[], str], workspace_root: str | Path) -> None:
        """Bind recovery storage to the registry and path authority to the governed workspace."""
        self._registry = registry
        self._registry_authority = registry.authority
        self._pid = pid
        self._nonce = nonce
        self._clock = clock
        self._lock = threading.RLock()
        self._holder: WriterClaim | None = None
        self._recovery_required = False
        self._recovery_reason = ""
        self._cleanup_paths: tuple[str, ...] = ()
        self._apply_recovery: dict[str, Any] | None = None
        self._workspace_root = Path(os.path.abspath(workspace_root)).resolve()
        registry_root = Path(os.path.abspath(registry.workspace_root)).resolve()
        if os.path.normcase(str(self._workspace_root)) == os.path.normcase(str(registry_root)):
            self._workspace_authority = registry.authority
            self._owns_workspace_authority = False
        else:
            try:
                self._workspace_authority = WorkspacePathAuthority(self._workspace_root)
            except WorkspacePathError as error:
                raise OwnershipStateError("writer lease workspace authority could not be bound") from error
            self._owns_workspace_authority = True

    @property
    def workspace_authority(self) -> WorkspacePathAuthority:
        """Return the daemon-lifetime authority for governed workspace paths."""

        return self._workspace_authority

    def close(self) -> None:
        """Release the separately-owned workspace authority, if any."""

        if self._owns_workspace_authority:
            self._workspace_authority.close()

    @contextmanager
    def _authority_locked(self):
        """Use one lock order everywhere: workspace authority, recovery registry authority, lease state."""

        with self._workspace_authority.exclusive():
            with self._registry_authority.exclusive():
                with self._lock:
                    yield

    @property
    def recovery_required(self) -> bool:
        """Return whether durable recovery refusal blocks new writers."""
        with self._lock:
            return self._recovery_required

    @property
    def active(self) -> bool:
        """Return whether a live writer claim is currently held."""
        with self._lock:
            return self._holder is not None

    @property
    def apply_recovery_active(self) -> bool:
        """Return whether an apply-recovery journal is currently in flight."""
        with self._lock:
            return self._apply_recovery is not None

    def _set_recovery(self, reason: str) -> None:
        self._recovery_required = True
        self._recovery_reason = reason

    def _durable_recovery_refusal(self, holder: WriterClaim, reason: str) -> bool:
        """Keep the last valid apply journal and durably refuse release/new writers."""

        self._set_recovery(reason)
        try:
            self._registry.put_writer_marker(self._marker(holder))
        except (OwnershipStateError, OSError):
            # The previous marker remains the crash authority.  In-memory state still closes this daemon.
            self._set_recovery("workspace recovery refusal could not be persisted")
        return False

    def _marker(self, holder: WriterClaim) -> dict[str, Any]:
        marker = holder.marker(pid=self._pid, nonce=self._nonce)
        marker.update({
            "workspace_root": str(self._workspace_root),
            "recovery_required": self._recovery_required,
            "cleanup_paths": list(self._cleanup_paths),
            "apply_recovery": copy.deepcopy(self._apply_recovery),
        })
        if self._recovery_required:
            marker["recovery_reason"] = self._recovery_reason
        return marker

    @staticmethod
    def _valid_cleanup_path(value: Any) -> str | None:
        if not isinstance(value, str) or not value or len(value) > 1_024 or "\x00" in value:
            return None
        relative = Path(value)
        if relative.is_absolute() \
                or any(part in ("", ".", "..") or ":" in part for part in relative.parts):
            return None
        return relative.as_posix()

    @staticmethod
    def _path_identity(value: str) -> str:
        """Filesystem identity for duplicate/overlap checks (case-folded by normcase on Windows)."""

        return os.path.normcase(str(Path(value)))

    def _claimless_recovery_marker(self) -> dict[str, Any]:
        """Project the recovery requirement durably when no writer claim is held.

        A claim is released per turn, so an uncertainty detected after its turn gave the claim back has
        no holder to ride.  Left in memory only, that requirement would die with the daemon and the next
        one would start unblocked, so the mark is written anyway, in the exact shape the boot
        reconciler validates.

        An EXISTING marker stays the crash authority and is only added to: its owner, claim, children
        and apply journal are kept verbatim, because destroying a prior writer's evidence would trade
        one silent gap for a worse one.  Adding ``recovery_required`` to it is monotone, reconciliation
        can only refuse more than it already did."""

        existing = self._registry.writer_marker()
        if existing is None:
            marker = WriterClaim(
                claim_id=secrets.token_hex(16),
                permission_mode="none",
                acquired_at=self._clock(),
            ).marker(pid=self._pid, nonce=self._nonce)
            marker["workspace_root"] = str(self._workspace_root)
            retained: tuple[str, ...] = ()
        else:
            marker = dict(existing)
            raw_paths = marker.get("cleanup_paths")
            retained = tuple(
                path for raw in raw_paths
                if (path := self._valid_cleanup_path(raw)) is not None
            ) if isinstance(raw_paths, list) else ()
        marker.update({
            "recovery_required": True,
            "recovery_reason": self._recovery_reason,
            "cleanup_paths": list(dict.fromkeys((*retained, *self._cleanup_paths))),
        })
        return marker

    def require_recovery(self, reason: str, *, cleanup_paths: tuple[str, ...] = ()) -> bool:
        """Retain the durable holder and deny new writers after an uncertain cleanup boundary.

        Returns whether the requirement reached the marker.  A False is the one case that could not be
        made durable, and it is the caller's to report: the in-memory refusal still closes this daemon,
        but only the marker survives it."""

        with self._authority_locked():
            self._set_recovery(reason)
            normalized = tuple(
                path for raw in cleanup_paths
                if (path := self._valid_cleanup_path(raw)) is not None
            )
            self._cleanup_paths = tuple(dict.fromkeys((*self._cleanup_paths, *normalized)))
            holder = self._holder
            try:
                marker = self._marker(holder) if holder is not None \
                    else self._claimless_recovery_marker()
                self._registry.put_writer_marker(marker)
            except (OwnershipStateError, OSError):
                self._set_recovery("workspace recovery marker could not be persisted")
                return False
            return True

    @classmethod
    def _validated_apply_recovery(
        cls,
        value: Any,
        *,
        owner_pid: int | None = None,
    ) -> dict[str, Any]:
        if not isinstance(value, Mapping) or set(value) != {"phase", "staged", "targets"}:
            raise OwnershipStateError("workspace apply recovery state is malformed")
        phase = value.get("phase")
        staged = value.get("staged")
        targets = value.get("targets")
        if phase not in ("staging", "mutating") or not isinstance(staged, list) \
                or not isinstance(targets, list) or len(staged) > MAX_APPLY_STAGED_DESCRIPTORS \
                or not 1 <= len(targets) <= MAX_APPLY_STAGED_DESCRIPTORS:
            raise OwnershipStateError("workspace apply recovery state is malformed")
        clean_staged: list[dict[str, Any]] = []
        staged_paths: set[str] = set()
        staged_identities: set[str] = set()
        staged_total_bytes = 0
        for raw in staged:
            if not isinstance(raw, Mapping) or set(raw) != {"path", "sha256", "bytes"}:
                raise OwnershipStateError("workspace staged recovery descriptor is malformed")
            path = cls._valid_cleanup_path(raw.get("path"))
            digest = raw.get("sha256")
            byte_count = raw.get("bytes")
            identity = cls._path_identity(path) if path is not None else ""
            if path is None or identity in staged_identities or not isinstance(digest, str) \
                    or _SHA256.fullmatch(digest) is None or isinstance(byte_count, bool) \
                    or not isinstance(byte_count, int) or not 0 <= byte_count <= MAX_STAGED_FILE_BYTES:
                raise OwnershipStateError("workspace staged recovery descriptor is malformed")
            staged_paths.add(path)
            staged_identities.add(identity)
            staged_total_bytes += byte_count
            if staged_total_bytes > MAX_APPLY_STAGED_TOTAL_BYTES:
                raise OwnershipStateError("workspace staged recovery payload exceeds its aggregate bound")
            clean_staged.append({"path": path, "sha256": digest, "bytes": byte_count})
        clean_targets: list[dict[str, Any]] = []
        target_paths: set[str] = set()
        target_identities: set[str] = set()
        for raw in targets:
            keys = {"path", "base_exists", "base_sha256", "final_exists", "final_sha256"}
            if not isinstance(raw, Mapping) or set(raw) != keys:
                raise OwnershipStateError("workspace target recovery descriptor is malformed")
            path = cls._valid_cleanup_path(raw.get("path"))
            base_exists, final_exists = raw.get("base_exists"), raw.get("final_exists")
            base_hash, final_hash = raw.get("base_sha256"), raw.get("final_sha256")
            hashes_valid = (
                (not base_exists and base_hash is None)
                or base_exists and isinstance(base_hash, str) and _SHA256.fullmatch(base_hash) is not None
            ) and (
                (not final_exists and final_hash is None)
                or final_exists and isinstance(final_hash, str) and _SHA256.fullmatch(final_hash) is not None
            )
            identity = cls._path_identity(path) if path is not None else ""
            if path is None or identity in target_identities or not isinstance(base_exists, bool) \
                    or not isinstance(final_exists, bool) or not (base_exists or final_exists) \
                    or not hashes_valid:
                raise OwnershipStateError("workspace target recovery descriptor is malformed")
            target_paths.add(path)
            target_identities.add(identity)
            clean_targets.append({
                "path": path,
                "base_exists": base_exists,
                "base_sha256": base_hash,
                "final_exists": final_exists,
                "final_sha256": final_hash,
            })
        if staged_identities & target_identities:
            raise OwnershipStateError("workspace staged and target recovery paths overlap")
        for staged_path in staged_paths:
            candidate = Path(staged_path)
            matched = False
            for target_path in target_paths:
                target = Path(target_path)
                if cls._path_identity(candidate.parent.as_posix()) \
                        != cls._path_identity(target.parent.as_posix()):
                    continue
                prefix = f".{target.name}.kaizen-"
                candidate_name = os.path.normcase(candidate.name)
                normalized_prefix = os.path.normcase(prefix)
                temp_match = re.fullmatch(
                            r"[1-9][0-9]*-(?:0|[1-9][0-9]*)-[0-9a-f]{24}",
                            candidate_name[len(normalized_prefix):-4],
                        ) if candidate_name.startswith(normalized_prefix) \
                    and candidate_name.endswith(".tmp") else None
                if temp_match is not None and (
                    owner_pid is None or int(temp_match.group(0).split("-", 1)[0]) == owner_pid
                ):
                    matched = True
                    break
            if not matched:
                raise OwnershipStateError("workspace staged recovery path is not an exact Kaizen temp")
        clean = {"phase": phase, "staged": clean_staged, "targets": clean_targets}
        if len(json_text(clean, separators=(",", ":")).encode("utf-8")) \
                > MAX_APPLY_RECOVERY_BYTES:
            raise OwnershipStateError("workspace apply recovery state exceeds its private bound")
        return clean

    @staticmethod
    def _apply_transition_allowed(
        previous: Mapping[str, Any] | None,
        current: Mapping[str, Any] | None,
    ) -> bool:
        """Accept only the monotonic per-apply phase graph with immutable descriptors."""

        if previous is None:
            return current is None or current.get("phase") == "staging"
        if current is None:
            return True
        previous_phase = previous.get("phase")
        current_phase = current.get("phase")
        same_descriptors = previous.get("staged") == current.get("staged") \
            and previous.get("targets") == current.get("targets")
        return same_descriptors and (
            previous_phase == current_phase
            or previous_phase == "staging" and current_phase == "mutating"
        )

    def _apply_clear_is_proven(self, previous: Mapping[str, Any]) -> bool:
        """Re-prove the only phase-specific state that may erase a durable apply journal."""

        try:
            all_base, all_final = self._target_recovery_mode(previous)
            required_targets = all_base if previous.get("phase") == "staging" else all_final
            staged_absent = all(
                not self._recovery_file_state(str(item["path"]))["exists"]
                for item in previous["staged"]
            )
            return required_targets and staged_absent
        except (OwnershipStateError, OSError, KeyError, TypeError):
            return False

    def set_apply_recovery(self, claim_id: str | None, state: Mapping[str, Any] | None) -> bool:
        """Persist one exact staging/mutation phase before its corresponding filesystem action."""

        with self._authority_locked():
            holder = self._holder
            if claim_id is None or holder is None \
                    or not secrets.compare_digest(holder.claim_id, claim_id):
                # A delayed callback from a released claim must fail closed for that call without
                # poisoning whichever later claim currently owns the workspace.
                return False
            if self._recovery_required:
                return False
            try:
                normalized = self._validated_apply_recovery(
                    state, owner_pid=self._pid,
                ) if state is not None else None
            except OwnershipStateError:
                return self._durable_recovery_refusal(
                    holder, "workspace apply recovery state was invalid",
                )
            previous = self._apply_recovery
            if not self._apply_transition_allowed(previous, normalized):
                return self._durable_recovery_refusal(
                    holder, "workspace apply recovery phase transition was invalid",
                )
            if previous is not None and normalized is None \
                    and not self._apply_clear_is_proven(previous):
                return self._durable_recovery_refusal(
                    holder, "workspace apply recovery clear could not be re-proven",
                )
            self._apply_recovery = normalized
            try:
                self._registry.put_writer_marker(self._marker(holder))
            except (OwnershipStateError, OSError):
                self._apply_recovery = previous
                return self._durable_recovery_refusal(
                    holder, "workspace apply recovery marker could not be persisted",
                )
            return True

    def recovery_denial(self) -> dict[str, Any]:
        """Return the non-retryable recovery-required denial payload."""
        with self._lock:
            return {
                "status": "DENIED",
                "code": "DENIED_WORKSPACE_RECOVERY_REQUIRED",
                "retryable": False,
                "required_action": self._recovery_reason or "restart the daemon after prior writer reconciliation",
            }

    @staticmethod
    def _busy_denial(holder: WriterClaim) -> dict[str, Any]:
        """Return the retryable busy denial with a redacted holder view."""
        return {
            "status": "DENIED",
            "code": "DENIED_WORKSPACE_WRITER_BUSY",
            "retryable": True,
            "holder": holder.safe_holder(),
            "required_action": word('runtime.orchestration.required_action.retry_current_workspace_writer'),
        }
