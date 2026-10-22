"""Bounded ArtifactCache class fragment."""

from __future__ import annotations

from typing import Any, Callable, Iterable, TYPE_CHECKING

from kaizen_components.json_text import json_text
from ..artifact_cache_support import (
    ARTIFACT_KINDS,
    ARTIFACT_ORIGINS,
    ArtifactCacheError,
    CachedArtifact,
    Mapping,
    Path,
    _CACHE_RELATIVE,
    _SHA256_RE,
    _utc_text,
    _validate_expected_bytes,
    datetime,
    hashlib,
    json,
    os,
    secrets,
    stat,
    threading,
    timezone,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.artifact_cache_shared import ArtifactCacheShared
else:
    ArtifactCacheShared = object


class ArtifactCacheStoreAndRead(ArtifactCacheShared):

    _IO_LOCK = threading.RLock()
    _CLEANUP_LOCK = threading.Lock()

    def __init__(
        self,
        data_root: str | Path,
        *,
        logger: Callable[[str], None] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        """`data_root` is the project data root whose runtime folder holds the cache, never the source workspace;
        injected `logger`/`clock`; asserts (does not create) the cache root."""
        self.data_root = Path(data_root).resolve()
        self.cache_root = self.data_root / _CACHE_RELATIVE
        self._logger = logger or (lambda _message: None)
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._assert_cache_root(create=False)

    @staticmethod
    def _is_reparse(path: Path) -> bool:
        try:
            if path.is_symlink():
                return True
            is_junction = getattr(path, "is_junction", None)
            if callable(is_junction) and is_junction():
                return True
            attrs = getattr(os.lstat(path), "st_file_attributes", 0)
            return bool(attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
        except OSError:
            return False

    def _assert_cache_root(self, *, create: bool) -> None:
        current = self.data_root
        if self._is_reparse(current):
            raise ArtifactCacheError("DENIED_ARTIFACT_PATH", "data root is a reparse point")
        for component in _CACHE_RELATIVE.parts:
            current = current / component
            if current.exists():
                if not current.is_dir() or self._is_reparse(current):
                    raise ArtifactCacheError("DENIED_ARTIFACT_PATH", "cache component is unsafe")
            elif create:
                try:
                    current.mkdir()
                except OSError:
                    raise ArtifactCacheError("DENIED_ARTIFACT_WRITE", "cache creation failed") from None
                if self._is_reparse(current):
                    raise ArtifactCacheError("DENIED_ARTIFACT_PATH", "cache creation was redirected")
            else:
                break
        if self.cache_root.exists():
            try:
                self.cache_root.resolve(strict=True).relative_to(self.data_root)
            except (OSError, ValueError):
                raise ArtifactCacheError("DENIED_ARTIFACT_PATH", "cache escapes the data root") from None

    def kind_root(self, kind: str, *, create: bool = False) -> Path:
        """Validated `{kind}/sha256` root; `create` semantics; raises DENIED_ARTIFACT_KIND/PATH/WRITE."""
        if kind not in ARTIFACT_KINDS:
            raise ArtifactCacheError("DENIED_ARTIFACT_KIND", "unknown cache kind")
        self._assert_cache_root(create=create)
        current = self.cache_root
        for component in (kind, "sha256"):
            current = current / component
            if current.exists():
                if not current.is_dir() or self._is_reparse(current):
                    raise ArtifactCacheError("DENIED_ARTIFACT_PATH", "kind root is unsafe")
            elif create:
                try:
                    current.mkdir()
                except OSError:
                    raise ArtifactCacheError("DENIED_ARTIFACT_WRITE", "kind root creation failed") from None
                if self._is_reparse(current):
                    raise ArtifactCacheError("DENIED_ARTIFACT_PATH", "kind root creation was redirected")
            else:
                break
        return current

    @staticmethod
    def _digest(value: Any) -> str:
        digest = value[7:] if isinstance(value, str) and value.startswith("sha256:") else value
        if not isinstance(digest, str) or _SHA256_RE.fullmatch(digest) is None:
            raise ArtifactCacheError("DENIED_ARTIFACT_INVALID", "invalid artifact digest")
        return digest

    @staticmethod
    def _scope_tag(scope_id: Any) -> str:
        return hashlib.sha256(str(scope_id or "unscoped").encode("utf-8")).hexdigest()[:16]

    def _paths(self, kind: str, digest: str) -> tuple[Path, Path]:
        root = self.kind_root(kind, create=False)
        artifact = root / digest
        sidecar = root / f"{digest}.meta.json"
        if artifact.parent != root or sidecar.parent != root:
            raise ArtifactCacheError("DENIED_ARTIFACT_PATH", "artifact escapes kind root")
        return artifact, sidecar

    def _assert_leaf(self, path: Path, root: Path) -> None:
        if path.parent != root or (path.exists() and self._is_reparse(path)):
            raise ArtifactCacheError("DENIED_ARTIFACT_PATH", "artifact leaf is unsafe")
        if root == self.cache_root:
            self._assert_cache_root(create=False)
        else:
            self.kind_root(root.parent.name, create=False)

    @staticmethod
    def _read_bytes(path: Path, code: str) -> bytes:
        try:
            return path.read_bytes()
        except OSError:
            raise ArtifactCacheError(code, "artifact read failed") from None

    def _read_sidecar(self, path: Path, root: Path) -> dict[str, Any] | None:
        self._assert_leaf(path, root)
        if not path.exists():
            return None
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise ArtifactCacheError("DENIED_ARTIFACT_METADATA", "artifact sidecar is invalid") from None
        if not isinstance(value, dict):
            raise ArtifactCacheError("DENIED_ARTIFACT_METADATA", "artifact sidecar is not an object")
        return value

    def _atomic_bytes(self, target: Path, content: bytes, scope_id: Any, root: Path) -> None:
        tag = self._scope_tag(scope_id)
        partial = root / f"{target.name}.{tag}.{secrets.token_hex(8)}.part"
        self._assert_leaf(target, root)
        self._assert_leaf(partial, root)
        try:
            with partial.open("xb") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            self._assert_leaf(target, root)
            os.replace(partial, target)
        except ArtifactCacheError:
            raise
        except OSError:
            raise ArtifactCacheError("DENIED_ARTIFACT_WRITE", "atomic artifact write failed") from None
        finally:
            try:
                if partial.exists() and not self._is_reparse(partial):
                    partial.unlink()
            except OSError:
                pass

    def _write_sidecar(self, path: Path, value: Mapping[str, Any], scope_id: Any, root: Path) -> None:
        encoded = json_text(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
        self._atomic_bytes(path, encoded, scope_id, root)

    def store(
        self,
        kind: str,
        content: bytes,
        *,
        scope_id: Any,
        expected_sha256: str | None = None,
        expected_bytes: int | None = None,
        media_type: str | None = None,
        origin: str | None = None,
    ) -> CachedArtifact:
        """Dedup-on-digest, corruption re-check of landed bytes, origin-merge into `origin`/`origins`, return contract (`sha256:`-prefixed ref)."""
        if not isinstance(content, bytes):
            raise ArtifactCacheError("DENIED_ARTIFACT_INVALID", "artifact content must be bytes")
        _validate_expected_bytes(expected_bytes)
        if origin is not None and origin not in ARTIFACT_ORIGINS:
            raise ArtifactCacheError("DENIED_ARTIFACT_INVALID", "artifact origin is not in the allowed origin set")
        digest = hashlib.sha256(content).hexdigest()
        if expected_sha256 is not None and self._digest(expected_sha256) != digest:
            raise ArtifactCacheError("DENIED_ARTIFACT_HASH", "artifact hash declaration mismatch")
        if expected_bytes is not None and expected_bytes != len(content):
            raise ArtifactCacheError("DENIED_ARTIFACT_SIZE", "artifact size declaration mismatch")
        now = _utc_text(self._clock())
        with self._IO_LOCK:
            root = self.kind_root(kind, create=True)
            artifact, sidecar = self._paths(kind, digest)
            self._assert_leaf(artifact, root)
            if artifact.exists():
                landed = self._read_bytes(artifact, "DENIED_ARTIFACT_MISSING")
                if len(landed) != len(content) or hashlib.sha256(landed).hexdigest() != digest:
                    raise ArtifactCacheError("DENIED_ARTIFACT_CORRUPT", "cached artifact is corrupt")
            else:
                self._atomic_bytes(artifact, content, scope_id, root)
            existing = self._read_sidecar(sidecar, root)
            metadata = dict(existing or {})
            metadata.update({
                "version": 1, "kind": kind, "sha256": digest, "bytes": len(content),
                "created_at": metadata.get("created_at") or now,
            })
            if media_type is not None:
                metadata["media_type"] = media_type
            if origin is not None:
                canonical_origin = metadata.get("origin")
                if canonical_origin is not None and canonical_origin not in ARTIFACT_ORIGINS:
                    raise ArtifactCacheError("DENIED_ARTIFACT_METADATA", "artifact origin is invalid")
                prior_origins = metadata.get("origins", [])
                if not isinstance(prior_origins, list) or any(
                    not isinstance(value, str) or value not in ARTIFACT_ORIGINS for value in prior_origins
                ) or len(set(prior_origins)) != len(prior_origins):
                    raise ArtifactCacheError("DENIED_ARTIFACT_METADATA", "artifact origins are invalid")
                origins = set(prior_origins)
                if isinstance(canonical_origin, str) and canonical_origin:
                    origins.add(canonical_origin)
                origins.add(origin)
                metadata["origin"] = canonical_origin or origin
                metadata["origins"] = sorted(origins)
            self._write_sidecar(sidecar, metadata, scope_id, root)
        persisted_media_type = metadata.get("media_type")
        return CachedArtifact(f"sha256:{digest}", digest, len(content), str(metadata["created_at"]), persisted_media_type)

    def store_many(
        self,
        kind: str,
        entries: Iterable[Mapping[str, Any]],
        *,
        scope_id: Any,
    ) -> list[CachedArtifact]:
        """Validate a request batch before publication and restore exact leaves on write failure."""

        if kind not in ARTIFACT_KINDS:
            raise ArtifactCacheError("DENIED_ARTIFACT_KIND", "unknown cache kind")
        prepared: list[dict[str, Any]] = []
        for entry in entries:
            content = entry.get("content") if isinstance(entry, Mapping) else None
            if not isinstance(content, bytes):
                raise ArtifactCacheError("DENIED_ARTIFACT_INVALID", "artifact content must be bytes")
            digest = hashlib.sha256(content).hexdigest()
            expected_sha256 = entry.get("expected_sha256")
            expected_bytes = entry.get("expected_bytes")
            _validate_expected_bytes(expected_bytes)
            origin = entry.get("origin")
            if origin is not None and origin not in ARTIFACT_ORIGINS:
                raise ArtifactCacheError("DENIED_ARTIFACT_INVALID", "artifact origin must be a non-empty string")
            if expected_sha256 is not None and self._digest(expected_sha256) != digest:
                raise ArtifactCacheError("DENIED_ARTIFACT_HASH", "artifact hash declaration mismatch")
            if expected_bytes is not None and expected_bytes != len(content):
                raise ArtifactCacheError("DENIED_ARTIFACT_SIZE", "artifact size declaration mismatch")
            prepared.append({
                "content": content,
                "digest": digest,
                "expected_sha256": expected_sha256,
                "expected_bytes": expected_bytes,
                "media_type": entry.get("media_type"),
                "origin": origin,
            })
        if not prepared:
            return []

        with self._IO_LOCK:
            root = self.kind_root(kind, create=True)
            snapshots: dict[Path, bytes | None] = {}
            for entry in prepared:
                artifact, sidecar = self._paths(kind, str(entry["digest"]))
                for path in (artifact, sidecar):
                    if path in snapshots:
                        continue
                    self._assert_leaf(path, root)
                    snapshots[path] = self._read_bytes(path, "DENIED_ARTIFACT_WRITE") if path.exists() else None
            try:
                return [
                    self.store(
                        kind, entry["content"], scope_id=scope_id,
                        expected_sha256=entry["expected_sha256"],
                        expected_bytes=entry["expected_bytes"],
                        media_type=entry["media_type"], origin=entry["origin"],
                    )
                    for entry in prepared
                ]
            except Exception:
                rollback_failed = False
                for path, original in reversed(tuple(snapshots.items())):
                    try:
                        self._assert_leaf(path, root)
                        if original is None:
                            if path.exists():
                                path.unlink()
                        else:
                            self._atomic_bytes(path, original, scope_id, root)
                    except Exception:  # noqa: BLE001 (surface rollback uncertainty, not the write error)
                        rollback_failed = True
                if rollback_failed:
                    raise ArtifactCacheError(
                        "DENIED_ARTIFACT_WRITE", "artifact batch rollback could not be proven",
                        rollback_unproven=True,
                    ) from None
                raise

    def read(
        self,
        kind: str,
        artifact_ref: str,
        *,
        expected_sha256: str | None = None,
        expected_bytes: int | None = None,
    ) -> bytes:
        """Hash + optional size re-verification on read; DENIED_ARTIFACT_MISSING/SIZE/CORRUPT."""
        _validate_expected_bytes(expected_bytes)
        digest = self._digest(artifact_ref)
        if expected_sha256 is not None and self._digest(expected_sha256) != digest:
            raise ArtifactCacheError("DENIED_ARTIFACT_HASH", "artifact reference/hash mismatch")
        with self._IO_LOCK:
            root = self.kind_root(kind, create=False)
            artifact, _sidecar = self._paths(kind, digest)
            self._assert_leaf(artifact, root)
            content = self._read_bytes(artifact, "DENIED_ARTIFACT_MISSING")
            if expected_bytes is not None and len(content) != expected_bytes:
                raise ArtifactCacheError("DENIED_ARTIFACT_SIZE", "artifact size mismatch")
            if hashlib.sha256(content).hexdigest() != digest:
                raise ArtifactCacheError("DENIED_ARTIFACT_CORRUPT", "artifact hash mismatch")
            return content

    def metadata(self, kind: str, artifact_ref: str) -> dict[str, Any] | None:
        """Returns a copy of the validated sidecar dict or None."""
        digest = self._digest(artifact_ref)
        with self._IO_LOCK:
            root = self.kind_root(kind, create=False)
            _artifact, sidecar = self._paths(kind, digest)
            value = self._read_sidecar(sidecar, root)
            return dict(value) if value is not None else None
