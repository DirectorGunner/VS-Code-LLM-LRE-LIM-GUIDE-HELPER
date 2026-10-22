"""Bounded ArtifactCache class fragment."""

from __future__ import annotations

from typing import Any, Callable, Iterable, TYPE_CHECKING
from pathlib import Path

from kaizen_components.json_text import json_text
from ..artifact_cache_support import (
    ARTIFACT_KINDS,
    CLEANUP_INTERVAL,
    LONG_RETENTION,
    ORPHAN_RETENTION,
    PARTIAL_RETENTION,
    ArtifactCacheError,
    _MUTABLE_METADATA_KEYS,
    _SHA256_RE,
    _parse_utc,
    _utc,
    _utc_text,
    _validate_expected_bytes,
    datetime,
    json,
    timezone,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.artifact_cache_shared import ArtifactCacheShared
else:
    ArtifactCacheShared = object


class ArtifactCacheLifecycleAndCleanup(ArtifactCacheShared):

    def availability(
        self,
        kind: str,
        artifact_ref: str,
        *,
        expected_sha256: str | None = None,
        expected_bytes: int | None = None,
    ) -> str:
        """Return available|expired|unavailable without reading immutable artifact bytes.

        A durable reference whose object no longer exists is expired. An object that still exists but
        whose path, stat, or sidecar cannot be proven is unavailable (fail closed). Only validated
        sidecar metadata plus file size are inspected; continuation never replays historical bytes.
        """

        try:
            _validate_expected_bytes(expected_bytes)
        except ArtifactCacheError:
            return "unavailable"
        try:
            digest = self._digest(artifact_ref)
            if expected_sha256 is not None and self._digest(expected_sha256) != digest:
                return "unavailable"
            with self._IO_LOCK:
                root = self.kind_root(kind, create=False)
                artifact, sidecar = self._paths(kind, digest)
                self._assert_leaf(artifact, root)
                self._assert_leaf(sidecar, root)
                if not artifact.is_file():
                    return "expired"
                metadata = self._read_sidecar(sidecar, root)
                if metadata is None:
                    return "unavailable"
                size = artifact.stat().st_size
                if (
                    metadata.get("kind") != kind
                    or metadata.get("sha256") != digest
                    or isinstance(metadata.get("bytes"), bool)
                    or not isinstance(metadata.get("bytes"), int)
                    or metadata.get("bytes") != size
                    or (expected_bytes is not None and expected_bytes != size)
                ):
                    return "unavailable"
                return "available"
        except (ArtifactCacheError, OSError):
            return "unavailable"

    def update_metadata(self, kind: str, refs: Iterable[str], *, scope_id: Any, **updates: Any) -> None:
        """Rewrite only mutable lifecycle metadata; integrity fields remain store-owned and immutable."""
        unknown = set(updates) - _MUTABLE_METADATA_KEYS
        if unknown:
            raise ArtifactCacheError("DENIED_ARTIFACT_METADATA", "artifact metadata update key is immutable or unknown")
        with self._IO_LOCK:
            root = self.kind_root(kind, create=False)
            for reference in dict.fromkeys(refs):
                digest = self._digest(reference)
                artifact, sidecar = self._paths(kind, digest)
                self._assert_leaf(artifact, root)
                if not artifact.is_file():
                    raise ArtifactCacheError("DENIED_ARTIFACT_MISSING", "artifact missing during metadata update")
                metadata = self._read_sidecar(sidecar, root)
                if metadata is None:
                    raise ArtifactCacheError("DENIED_ARTIFACT_METADATA", "artifact sidecar missing")
                for key, value in updates.items():
                    if value is not None:
                        metadata[key] = value
                self._write_sidecar(sidecar, metadata, scope_id, root)

    def add_image_reference(self, refs: Iterable[str], session_id: str) -> None:
        """Session-id union into `session_ids`; snapshot rollback + `rollback_unproven` mode."""
        with self._IO_LOCK:
            root = self.kind_root("images", create=False)
            pending: list[tuple[Path, dict[str, Any]]] = []
            snapshots: dict[Path, bytes] = {}
            for reference in dict.fromkeys(refs):
                digest = self._digest(reference)
                artifact, sidecar = self._paths("images", digest)
                self._assert_leaf(artifact, root)
                if not artifact.is_file():
                    raise ArtifactCacheError("DENIED_ARTIFACT_MISSING", "image artifact missing")
                metadata = self._read_sidecar(sidecar, root)
                if metadata is None:
                    raise ArtifactCacheError("DENIED_ARTIFACT_METADATA", "image sidecar missing")
                snapshots[sidecar] = self._read_bytes(sidecar, "DENIED_ARTIFACT_METADATA")
                prior_sessions = metadata.get("session_ids", [])
                if not isinstance(prior_sessions, list) or any(not isinstance(value, str) for value in prior_sessions):
                    raise ArtifactCacheError("DENIED_ARTIFACT_METADATA", "artifact session_ids are invalid")
                sessions = sorted(set(value for value in prior_sessions if value) | {session_id})
                pending.append((sidecar, {**metadata, "session_ids": sessions}))
            try:
                for sidecar, metadata in pending:
                    self._write_sidecar(sidecar, metadata, session_id, root)
            except Exception:
                rollback_failed = False
                for sidecar, original in reversed(tuple(snapshots.items())):
                    try:
                        self._atomic_bytes(sidecar, original, session_id, root)
                    except Exception:  # noqa: BLE001 (retain the exact uncertainty signal)
                        rollback_failed = True
                if rollback_failed:
                    raise ArtifactCacheError(
                        "DENIED_ARTIFACT_WRITE", "image reference rollback could not be proven",
                        rollback_unproven=True,
                    ) from None
                raise

    def mark_diff_open(self, refs: Iterable[str], approval_id: str) -> None:
        """Mark diff sidecars open so approval-pending artifacts retain indefinitely."""
        self.update_metadata("diffs", refs, scope_id=approval_id, approval_id=approval_id, state="open")

    def mark_diff_terminal(self, refs: Iterable[str], approval_id: str) -> None:
        """Mark diff sidecars terminal so their long retention window begins."""
        self.update_metadata(
            "diffs", refs, scope_id=approval_id, approval_id=approval_id,
            state="terminal", resolved_at=_utc_text(self._clock()),
        )

    def cleanup(
        self,
        *,
        is_session_resumable: Callable[[str], bool] | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        """Best-effort cleanup, normally no more often than ``CLEANUP_INTERVAL`` unless forced."""

        if not self._CLEANUP_LOCK.acquire(blocking=False):
            return {"status": "SKIPPED", "reason": "cleanup_locked"}
        removed = 0
        skipped = 0
        try:
            now = _utc(self._clock())
            with self._IO_LOCK:
                self._assert_cache_root(create=True)
                state_path = self.cache_root / "cleanup-state.json"
                if state_path.exists() and self._is_reparse(state_path):
                    return {"status": "SKIPPED", "reason": "cleanup_state_unsafe"}
                state: dict[str, Any] = {}
                if state_path.exists():
                    try:
                        parsed = json.loads(state_path.read_text(encoding="utf-8"))
                        state = parsed if isinstance(parsed, dict) else {}
                    except (OSError, ValueError):
                        self._logger("artifact cleanup: invalid cleanup state; skipping")
                        return {"status": "SKIPPED", "reason": "cleanup_state_invalid"}
                last_run = _parse_utc(state.get("last_run_at"))
                if not force and last_run is not None and now - last_run < CLEANUP_INTERVAL:
                    return {"status": "SKIPPED", "reason": "cleanup_interval"}
                for partial in self.cache_root.glob("*.part"):
                    try:
                        if not self._is_reparse(partial) and now - datetime.fromtimestamp(
                            partial.stat().st_mtime, timezone.utc
                        ) >= PARTIAL_RETENTION:
                            partial.unlink()
                            removed += 1
                    except OSError as error:
                        skipped += 1
                        self._logger(f"artifact cleanup skipped root partial: {type(error).__name__}")
                for kind in ARTIFACT_KINDS:
                    try:
                        root = self.kind_root(kind, create=True)
                        for partial in root.glob("*.part"):
                            try:
                                if self._is_reparse(partial):
                                    skipped += 1
                                    continue
                                modified = datetime.fromtimestamp(partial.stat().st_mtime, timezone.utc)
                                if now - modified >= PARTIAL_RETENTION:
                                    partial.unlink()
                                    removed += 1
                            except OSError as error:
                                skipped += 1
                                self._logger(f"artifact cleanup skipped partial: {type(error).__name__}")
                        for artifact in list(root.iterdir()):
                            if _SHA256_RE.fullmatch(artifact.name) is None:
                                continue
                            try:
                                if not artifact.is_file() or self._is_reparse(artifact):
                                    skipped += 1
                                    continue
                                sidecar = root / f"{artifact.name}.meta.json"
                                metadata = self._read_sidecar(sidecar, root)
                                created = _parse_utc(metadata.get("created_at")) if metadata else None
                                created = created or datetime.fromtimestamp(artifact.stat().st_mtime, timezone.utc)
                                deadline: datetime | None = None
                                if kind == "context":
                                    deadline = created + LONG_RETENTION
                                elif kind == "diffs":
                                    resolved = _parse_utc(metadata.get("resolved_at")) if metadata else None
                                    if resolved is not None:
                                        deadline = resolved + LONG_RETENTION
                                    elif not metadata or metadata.get("state") != "open":
                                        deadline = created + ORPHAN_RETENTION
                                else:
                                    raw_sessions = (metadata or {}).get("session_ids", [])
                                    if not isinstance(raw_sessions, list) or any(
                                        not isinstance(value, str) for value in raw_sessions
                                    ):
                                        raise ArtifactCacheError("DENIED_ARTIFACT_METADATA", "artifact session_ids are invalid")
                                    sessions = [value for value in raw_sessions if value]
                                    resumable = bool(sessions) and is_session_resumable is not None and any(
                                        is_session_resumable(session_id) for session_id in sessions
                                    )
                                    if not resumable and sessions:
                                        unreferenced = _parse_utc((metadata or {}).get("unreferenced_at"))
                                        if unreferenced is None:
                                            metadata = dict(metadata or {})
                                            metadata["unreferenced_at"] = _utc_text(now)
                                            self._write_sidecar(sidecar, metadata, "cleanup", root)
                                        else:
                                            deadline = unreferenced + LONG_RETENTION
                                    elif not sessions:
                                        deadline = created + ORPHAN_RETENTION
                                if deadline is not None and now >= deadline:
                                    artifact.unlink()
                                    if sidecar.exists() and not self._is_reparse(sidecar):
                                        sidecar.unlink()
                                    removed += 1
                            except Exception as error:  # noqa: BLE001 (cleanup logs/skips per object)
                                skipped += 1
                                self._logger(f"artifact cleanup skipped object: {type(error).__name__}")
                    except ArtifactCacheError as error:
                        skipped += 1
                        self._logger(f"artifact cleanup skipped kind {kind}: {error.code}")
                self._atomic_bytes(
                    state_path,
                    json_text({"last_run_at": _utc_text(now)}, separators=(",", ":")).encode("utf-8"),
                    "cleanup", self.cache_root,
                )
            return {"status": "OK", "removed": removed, "skipped": skipped}
        finally:
            self._CLEANUP_LOCK.release()
