"""Bounded DiffSnapshotManager class fragment."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

from ..diff_snapshot_support import (
    DENIED_SNAPSHOT_INVALID,
    DENIED_STALE,
    MAX_FILE_CHANGES,
    MAX_SNAPSHOT_SET_BYTES,
    MAX_TEXT_SIDE_BYTES,
    ArtifactCache,
    ArtifactCacheError,
    DiffSnapshotError,
    Mapping,
    Path,
    PreparedDiff,
    Sequence,
    WorkspacePathAuthority,
    WorkspacePathError,
    _CACHE_RELATIVE,
    _FILE_ATTRIBUTE_REPARSE_POINT,
    _PendingDiff,
    _expires,
    _sha256,
    canonical_snapshot_set_sha256,
    copy,
    hashlib,
    json,
    os,
    threading,
    validate_approval_open_body,
)
from ...paths import DATA_ROOT

if TYPE_CHECKING:
    from kaizen_components.orchestration.diff_snapshots_shared import DiffSnapshotManagerShared
else:
    DiffSnapshotManagerShared = object


class DiffSnapshotPreparation(DiffSnapshotManagerShared):

    def __init__(
        self,
        workspace_root: str | Path,
        artifact_cache: ArtifactCache | None = None,
        workspace_path_authority: WorkspacePathAuthority | None = None,
    ) -> None:
        self.workspace_root = Path(os.path.abspath(os.fspath(workspace_root)))
        if workspace_path_authority is not None \
                and os.path.normcase(str(workspace_path_authority.workspace_root)) \
                != os.path.normcase(str(self.workspace_root)):
            raise ValueError("workspace path authority root differs from snapshot workspace")
        self._workspace_path_authority = workspace_path_authority
        self._artifact_cache = artifact_cache or ArtifactCache(DATA_ROOT)
        self.cache_root = self._artifact_cache.kind_root("diffs", create=False)
        self._pending: dict[str, _PendingDiff] = {}
        self._staged: dict[tuple[str, str, str], PreparedDiff] = {}
        self._lock = threading.RLock()

    # ---- materialization ------------------------------------------------------------------

    def prepare_request(
        self,
        engine: str,
        request: Mapping[str, Any],
        *,
        revision: int = 1,
        scope_id: str = "unscoped",
    ) -> PreparedDiff:
        """Normalize a private adapter request; raw input never becomes an event body."""

        tool_name = str(request.get("tool_name") or "")
        tool_input = request.get("tool_input")
        if not isinstance(tool_input, Mapping):
            raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "missing tool input")
        original = dict(tool_input)
        if tool_name.casefold() in ("write_file", "write"):
            raw_path = tool_input.get("path", tool_input.get("file_path"))
            if not isinstance(raw_path, str):
                raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "write path missing")
            content = tool_input.get("content")
            if not isinstance(content, (str, bytes)):
                raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "write content missing")
            path, target = self._workspace_path(raw_path)
            kind = "modify" if target.is_file() else "create"
            if target.exists() and not target.is_file():
                raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "write target is not a file")
            return self.prepare_changes(
                engine,
                [{"path": path, "kind": kind, "proposed_content": content}],
                revision=revision,
                updated_input=original,
                scope_id=scope_id,
            )
        changes = request.get("changes")
        if isinstance(changes, Sequence) and not isinstance(changes, (str, bytes, bytearray)):
            updated = request.get("updated_input")
            return self.prepare_changes(
                engine,
                list(changes),
                revision=revision,
                updated_input=dict(updated) if isinstance(updated, Mapping) else original,
                scope_id=scope_id,
            )
        raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "unsupported file-change request")

    def prepare_changes(
        self,
        engine: str,
        changes: Sequence[Mapping[str, Any]],
        *,
        revision: int = 1,
        updated_input: Mapping[str, Any] | None = None,
        scope_id: str = "unscoped",
    ) -> PreparedDiff:
        """Validate, bounded-read, and materialize a metadata-only prepared diff."""
        if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
            raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "invalid revision")
        if not (1 <= len(changes) <= MAX_FILE_CHANGES):
            raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "invalid file count")

        material: list[dict[str, Any]] = []
        total_bytes = 0
        seen_paths: set[str] = set()
        for index, raw in enumerate(changes):
            if not isinstance(raw, Mapping):
                raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "change is not an object")
            path, target = self._workspace_path(raw.get("path"))
            kind = raw.get("kind")
            if kind not in ("create", "modify", "delete", "rename") or path in seen_paths:
                raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "invalid or duplicate change")
            seen_paths.add(path)
            old_path: str | None = None
            source = target
            if kind == "rename":
                old_path, source = self._workspace_path(raw.get("old_path"))
                if old_path == path or old_path in seen_paths:
                    raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "invalid rename")
                seen_paths.add(old_path)

            exists = source.exists()
            if kind == "create":
                if target.exists():
                    raise DiffSnapshotError(DENIED_STALE, "create collision")
                before = None
            else:
                if not exists or not source.is_file():
                    raise DiffSnapshotError(DENIED_STALE, "base file missing")
                before = self._read_file(source)
            if kind == "rename" and target.exists():
                raise DiffSnapshotError(DENIED_STALE, "rename collision")

            if kind == "delete":
                proposed = None
            elif "proposed_content" in raw:
                proposed = self._content_bytes(raw.get("proposed_content"))
            elif kind == "rename" and before is not None:
                proposed = before
            else:
                raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "proposed content missing")
            total_bytes += sum(len(value) for value in (before, proposed) if value is not None)
            if total_bytes > MAX_SNAPSHOT_SET_BYTES:
                raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "snapshot aggregate exceeds 64 MiB")
            material.append({
                "index": index, "path": path, "kind": kind, "old_path": old_path,
                "before_bytes": before, "proposed_bytes": proposed,
            })

        file_changes: list[dict[str, Any]] = []
        for entry in material:
            before_side, before_reason = self._side(entry["before_bytes"], scope_id)
            proposed_side, proposed_reason = self._side(entry["proposed_bytes"], scope_id)
            reason = self._preview_reason(before_reason, proposed_reason)
            signature = json.dumps(
                [entry["path"], entry["old_path"], entry["kind"], entry["index"]],
                ensure_ascii=True, separators=(",", ":"),
            ).encode("utf-8")
            file_changes.append({
                "change_id": "chg-" + hashlib.sha256(signature).hexdigest()[:20],
                "path": entry["path"], "kind": entry["kind"], "old_path": entry["old_path"],
                "preview_mode": "metadata" if reason else "text", "preview_reason": reason,
                "before": before_side, "proposed": proposed_side,
            })
        file_changes.sort(key=lambda item: (item["path"], item["old_path"] or "", item["change_id"]))
        body = {
            "approval_revision": revision,
            # Expiry is advisory and intentionally excluded from the canonical snapshot-set hash.
            "expires_at": _expires(),
            "snapshot_set_sha256": "0" * 64,
            "file_changes": file_changes,
        }
        body["snapshot_set_sha256"] = canonical_snapshot_set_sha256(body)
        normalized = validate_approval_open_body(body)
        return PreparedDiff(
            body=normalized,
            engine=str(engine),
            updated_input=copy.deepcopy(dict(updated_input)) if updated_input is not None else None,
            scope_id=str(scope_id or "unscoped"),
        )

    def _workspace_path(self, value: Any) -> tuple[str, Path]:
        """Return a contained POSIX-relative path and resolved absolute path."""
        if not isinstance(value, str) or not value or "\x00" in value:
            raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "invalid path")
        raw = Path(value)
        candidate = raw if raw.is_absolute() else self.workspace_root / raw
        try:
            resolved = candidate.resolve(strict=False)
            relative = resolved.relative_to(self.workspace_root).as_posix()
        except (OSError, ValueError):
            raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "path escapes workspace") from None
        if not relative or relative == "." or any(part in ("", ".", "..") for part in relative.split("/")):
            raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "invalid workspace path")
        return relative, resolved

    @staticmethod
    def _content_bytes(value: Any) -> bytes:
        if isinstance(value, str):
            return value.encode("utf-8")
        if isinstance(value, bytes):
            return value
        raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "content must be text or bytes")

    def _read_file(self, path: Path, *, error_code: str = DENIED_SNAPSHOT_INVALID) -> bytes:
        """Read one bounded regular workspace file through handle-based path authority."""

        authority: WorkspacePathAuthority | None = None
        try:
            authority = WorkspacePathAuthority(self.workspace_root)
            relative = path.relative_to(self.workspace_root).as_posix()
            return authority.read(relative, MAX_SNAPSHOT_SET_BYTES).data
        except (OSError, ValueError, WorkspacePathError):
            raise DiffSnapshotError(error_code, "bounded workspace read failed") from None
        finally:
            if authority is not None:
                authority.close()

    @staticmethod
    def _classify(content: bytes) -> tuple[str | None, str | None, str | None]:
        if len(content) > MAX_TEXT_SIDE_BYTES:
            try:
                content.decode("utf-8")
            except UnicodeDecodeError:
                return None, "application/octet-stream", "oversize"
            return "utf-8", None, "oversize"
        try:
            content.decode("utf-8")
        except UnicodeDecodeError:
            return None, "application/octet-stream", "unsupported_encoding"
        if b"\x00" in content:
            return None, "application/octet-stream", "binary"
        return "utf-8", None, None

    @staticmethod
    def _preview_reason(*reasons: str | None) -> str | None:
        for candidate in ("oversize", "binary", "unsupported_encoding"):
            if candidate in reasons:
                return candidate
        return None

    def _side(self, content: bytes | None, scope_id: str) -> tuple[dict[str, Any] | None, str | None]:
        if content is None:
            return None, None
        digest = _sha256(content)
        encoding, media_type, reason = self._classify(content)
        self._store_artifact(digest, content, scope_id)
        return {
            "artifact_ref": f"sha256:{digest}", "sha256": digest, "bytes": len(content),
            "encoding": encoding, "media_type": media_type,
        }, reason

    def _store_artifact(self, digest: str, content: bytes, scope_id: str) -> None:
        try:
            self._artifact_cache.store(
                "diffs", content, scope_id=scope_id,
                expected_sha256=digest, expected_bytes=len(content), origin="approval_diff",
            )
            self.cache_root = self._artifact_cache.kind_root("diffs", create=False)
        except ArtifactCacheError:
            raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "snapshot materialization failed") from None

    @staticmethod
    def _is_reparse(path: Path) -> bool:
        try:
            if path.is_symlink():
                return True
            is_junction = getattr(path, "is_junction", None)
            if callable(is_junction) and is_junction():
                return True
            attrs = getattr(os.lstat(path), "st_file_attributes", 0)
            return bool(attrs & _FILE_ATTRIBUTE_REPARSE_POINT)
        except OSError:
            return False

    def _assert_cache_components(self, *, create: bool) -> None:
        data_root = self._artifact_cache.data_root
        current = data_root
        if self._is_reparse(current):
            raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "data root of the diff cache is a reparse point")
        for part in _CACHE_RELATIVE.parts:
            current = current / part
            if current.exists():
                if not current.is_dir() or self._is_reparse(current):
                    raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "diff cache contains a reparse point")
            elif create:
                try:
                    current.mkdir()
                except OSError:
                    raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "diff cache creation failed") from None
                if self._is_reparse(current):
                    raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "diff cache creation was redirected")
            else:
                break
        if self.cache_root.exists():
            try:
                resolved = self.cache_root.resolve(strict=True)
                resolved.relative_to(data_root)
            except (OSError, ValueError):
                raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "diff cache escapes the data root") from None

    def _assert_artifact_path(self, path: Path, digest: str, *, partial: bool = False) -> None:
        if path.parent != self.cache_root:
            raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "artifact path escapes cache")
        valid_name = path.name.startswith(digest + ".") and path.name.endswith(".part") if partial \
            else path.name == digest and len(digest) == 64 and all(char in "0123456789abcdef" for char in digest)
        if not valid_name or (path.exists() and self._is_reparse(path)):
            raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "artifact path is unsafe")
        self._assert_cache_components(create=False)

    def _verify_artifact_path(self, path: Path, digest: str, expected_bytes: int) -> bytes:
        self._assert_artifact_path(path, digest)
        try:
            content = path.read_bytes()
        except OSError:
            raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "snapshot artifact missing") from None
        if len(content) != expected_bytes or _sha256(content) != digest:
            raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "snapshot artifact corrupt")
        return content

    def read_artifact(self, side: Mapping[str, Any]) -> bytes:
        digest = side.get("sha256")
        size = side.get("bytes")
        reference = side.get("artifact_ref")
        if not isinstance(digest, str) or reference != f"sha256:{digest}" \
                or isinstance(size, bool) or not isinstance(size, int):
            raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "invalid artifact metadata")
        try:
            return self._artifact_cache.read(
                "diffs", str(reference), expected_sha256=digest, expected_bytes=size,
            )
        except ArtifactCacheError:
            raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "snapshot artifact invalid") from None

    # ---- live approval state ---------------------------------------------------------------

    def register(self, approval_id: str, prepared: PreparedDiff, *, agent_run_id: str = "") -> None:
        """Marks diff artifacts open (retention) then records live pending under `approval_id`; `setdefault` so a re-register is a no-op."""
        refs = self._body_artifact_refs(prepared.body)
        try:
            self._artifact_cache.mark_diff_open(refs, approval_id)
        except ArtifactCacheError:
            raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "snapshot retention metadata invalid") from None
        with self._lock:
            self._pending.setdefault(approval_id, _PendingDiff(prepared, agent_run_id, set(refs)))

    def stage(self, agent_run_id: str, correlation_id: str, prepared: PreparedDiff) -> None:
        """Stage a prepared snapshot set under its run, correlation, and digest key."""
        with self._lock:
            self._staged[(agent_run_id, correlation_id, prepared.body["snapshot_set_sha256"])] = prepared

    def unstage(self, agent_run_id: str, correlation_id: str, snapshot_set_sha256: str) -> None:
        """Remove a staged-adoption key after release or cancellation."""
        with self._lock:
            self._staged.pop((agent_run_id, correlation_id, snapshot_set_sha256), None)
