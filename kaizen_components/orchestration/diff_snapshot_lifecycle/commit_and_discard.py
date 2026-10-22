"""Bounded DiffSnapshotManager class fragment."""

from __future__ import annotations

from typing import Any, Sequence, TYPE_CHECKING

from ..diff_snapshot_support import (
    DENIED_SNAPSHOT_INVALID,
    DENIED_STALE,
    MAX_SNAPSHOT_SET_BYTES,
    ArtifactCacheError,
    DiffSnapshotError,
    Mapping,
    WorkspacePathError,
    _PendingDiff,
    _sha256,
    copy,
    difflib,
    PreparedDiff,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.workspace_path_authority import WorkspacePathAuthority
    from kaizen_components.orchestration.diff_snapshots_shared import DiffSnapshotManagerShared
else:
    DiffSnapshotManagerShared = object


class DiffSnapshotCommitAndDiscard(DiffSnapshotManagerShared):

    def discard(self, approval_id: str) -> None:
        with self._lock:
            pending = self._pending.pop(approval_id, None)
        if pending is not None:
            try:
                self._artifact_cache.mark_diff_terminal(
                    pending.artifact_refs, approval_id,
                )
            except ArtifactCacheError:
                pass

    def discard_run(self, agent_run_id: str) -> None:
        """Forget transient approval state when its driven run ends or a turn exits abnormally."""

        with self._lock:
            approval_ids = [
                approval_id for approval_id, pending in self._pending.items()
                if pending.agent_run_id == agent_run_id
            ]
            self._staged = {
                key: prepared for key, prepared in self._staged.items() if key[0] != agent_run_id
            }
        for approval_id in approval_ids:
            self.discard(approval_id)

    def commit_refresh(self, approval_id: str, prepared: PreparedDiff) -> None:
        """Marks new refs open, replaces `pending.current` with the rebased prepared, unions artifact_refs; raises `DENIED_SNAPSHOT_INVALID` if the live approval is gone."""
        refs = self._body_artifact_refs(prepared.body)
        try:
            self._artifact_cache.mark_diff_open(refs, approval_id)
        except ArtifactCacheError:
            raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "snapshot retention metadata invalid") from None
        with self._lock:
            pending = self._pending.get(approval_id)
            if pending is None:
                raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "live approval missing")
            pending.current = prepared
            pending.artifact_refs.update(refs)

    @staticmethod
    def _body_artifact_refs(body: Mapping[str, Any]) -> list[str]:
        return list(dict.fromkeys(
            str(side["artifact_ref"])
            for change in body.get("file_changes", [])
            for side in (change.get("before"), change.get("proposed"))
            if isinstance(side, Mapping) and isinstance(side.get("artifact_ref"), str)
        ))

    def _ordered_file_changes(self, prepared: PreparedDiff) -> list[Mapping[str, Any]]:
        """Return snapshot changes in the exact approved tool-input order."""

        file_changes = prepared.body.get("file_changes")
        if not isinstance(file_changes, list) or not file_changes:
            raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "approved file changes missing")
        by_path = {
            str(change.get("path")): change
            for change in file_changes
            if isinstance(change, Mapping) and isinstance(change.get("path"), str)
        }
        if len(by_path) != len(file_changes):
            raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "approved file changes malformed")
        updated = prepared.updated_input
        nested = updated.get("changes") if isinstance(updated, Mapping) else None
        if not isinstance(nested, list):
            return list(file_changes)
        if len(nested) != len(file_changes):
            raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "approved input count changed")
        ordered: list[Mapping[str, Any]] = []
        seen: set[str] = set()
        for raw in nested:
            if not isinstance(raw, Mapping):
                raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "approved input change malformed")
            path, _target = self._workspace_path(raw.get("path"))
            change = by_path.get(path)
            if change is None or path in seen or raw.get("kind") != change.get("kind"):
                raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "approved input structure changed")
            if change.get("kind") == "rename":
                old_path, _source = self._workspace_path(raw.get("old_path"))
                if old_path != change.get("old_path"):
                    raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "approved rename changed")
            seen.add(path)
            ordered.append(change)
        if seen != set(by_path):
            raise DiffSnapshotError(DENIED_SNAPSHOT_INVALID, "approved input paths changed")
        return ordered

    @staticmethod
    def _approved_base(change: Mapping[str, Any]) -> dict[str, Any]:
        """Build the content-free executor contract bound to one approved snapshot revision."""

        kind = str(change.get("kind") or "")
        before = change.get("before")
        proposed = change.get("proposed")
        before_side = before if isinstance(before, Mapping) else None
        proposed_side = proposed if isinstance(proposed, Mapping) else None
        value: dict[str, Any] = {
            "kind": kind,
            "path": str(change.get("path") or ""),
            "target_exists": kind not in ("create", "rename"),
            "target_sha256": before_side.get("sha256") if kind not in ("create", "rename")
            and before_side is not None else None,
            "target_bytes": before_side.get("bytes") if kind not in ("create", "rename")
            and before_side is not None else None,
            "final_sha256": proposed_side.get("sha256") if proposed_side is not None else None,
        }
        if kind == "rename":
            value.update({
                "old_path": str(change.get("old_path") or ""),
                "source_exists": True,
                "source_sha256": before_side.get("sha256") if before_side is not None else None,
                "source_bytes": before_side.get("bytes") if before_side is not None else None,
            })
        return value

    def _approved_bases(self, prepared: PreparedDiff) -> tuple[Mapping[str, Any], ...]:
        return tuple(self._approved_base(change) for change in self._ordered_file_changes(prepared))

    def validate_release(self, context: Mapping[str, Any]) -> dict[str, Any]:
        """Validate a release, adopting staged retention outside the in-memory state lock."""
        approval_id = str(context.get("approval_id") or "")
        approval = context.get("approval")
        staged_key: tuple[str, str, str] | None = None
        staged: PreparedDiff | None = None
        with self._lock:
            pending = self._pending.get(approval_id)
            prepared = pending.current if pending is not None else None
            if prepared is None and isinstance(approval, Mapping):
                staged_key = (
                    str(context.get("agent_run_id") or ""),
                    str(context.get("correlation_id") or ""),
                    str(approval.get("snapshot_set_sha256") or ""),
                )
                staged = self._staged.get(staged_key)
        if prepared is None and staged is not None and staged_key is not None:
            refs = set(self._body_artifact_refs(staged.body))
            try:
                self._artifact_cache.mark_diff_open(refs, approval_id)
            except ArtifactCacheError:
                staged = None
            if staged is not None:
                with self._lock:
                    pending = self._pending.get(approval_id)
                    if pending is not None:
                        prepared = pending.current
                    elif self._staged.get(staged_key) is staged:
                        self._pending[approval_id] = _PendingDiff(
                            staged, str(context.get("agent_run_id") or ""), refs,
                        )
                        prepared = staged
                if prepared is None:
                    try:
                        self._artifact_cache.mark_diff_terminal(refs, approval_id)
                    except ArtifactCacheError:
                        pass
        if prepared is None or not isinstance(approval, Mapping):
            return {"status": "DENIED", "code": DENIED_SNAPSHOT_INVALID}
        if approval.get("approval_revision") != prepared.body.get("approval_revision") \
                or approval.get("snapshot_set_sha256") != prepared.body.get("snapshot_set_sha256"):
            return {"status": "DENIED", "code": DENIED_SNAPSHOT_INVALID}
        try:
            stale = self._stale_changes(prepared.body)
        except DiffSnapshotError as error:
            return {"status": "DENIED", "code": error.code}
        if not stale:
            try:
                approved_bases = self._approved_bases(prepared)
            except DiffSnapshotError as error:
                return {"status": "DENIED", "code": error.code}
            return {
                "status": "OK", "updated_input": copy.deepcopy(prepared.updated_input),
                "approval_revision": prepared.body["approval_revision"],
                "snapshot_set_sha256": prepared.body["snapshot_set_sha256"],
                "approved_bases": approved_bases,
                "post_apply": lambda aid=approval_id: self.audit(aid),
            }
        if prepared.engine not in ("local_llm", "claude"):
            return {"status": "DENIED", "code": DENIED_STALE}
        if any(
            change["preview_mode"] != "text" or change["kind"] != "modify"
            for change in prepared.body["file_changes"]
        ):
            return {"status": "DENIED", "code": DENIED_STALE}
        try:
            refreshed = self._rebase(prepared, stale)
        except DiffSnapshotError:
            return {"status": "DENIED", "code": DENIED_STALE}
        return {
            "status": "REFRESH", "body": refreshed.body, "prepared": refreshed,
            "commit": lambda aid=approval_id, value=refreshed: self.commit_refresh(aid, value),
        }

    def _stale_changes(self, body: Mapping[str, Any]) -> list[dict[str, Any]]:
        """Verify cached sides and return changes whose bounded authoritative base read drifted."""
        stale: list[dict[str, Any]] = []
        for raw in body.get("file_changes", []):
            change = dict(raw)
            before = change.get("before")
            proposed = change.get("proposed")
            if isinstance(before, Mapping):
                self.read_artifact(before)
            if isinstance(proposed, Mapping):
                self.read_artifact(proposed)
            _relative, target = self._workspace_path(change["path"])
            if change["kind"] == "create":
                if target.exists():
                    stale.append(change)
                continue
            base_path = change["old_path"] if change["kind"] == "rename" else change["path"]
            _base_relative, base = self._workspace_path(base_path)
            if not base.is_file():
                stale.append(change)
                continue
            actual_hash = _sha256(self._read_file(base, error_code=DENIED_STALE))
            if not isinstance(before, Mapping) or actual_hash != before.get("sha256"):
                stale.append(change)
            if change["kind"] == "rename" and target.exists():
                stale.append(change)
        return stale

    def _rebase(self, prepared: PreparedDiff, stale: Sequence[Mapping[str, Any]]) -> PreparedDiff:
        """3-way reapply of stale text-modify edits onto current content via unique-context anchoring; re-emits a revision+1 PreparedDiff. Fail-closed `DENIED_STALE` on non-unique/overlapping spans, non-text, or vendor-input shape drift."""
        stale_ids = {str(change["change_id"]) for change in stale}
        change_specs: list[dict[str, Any]] = []
        rebased_by_path: dict[str, str] = {}
        for change in prepared.body["file_changes"]:
            before = self.read_artifact(change["before"])
            proposed = self.read_artifact(change["proposed"])
            _relative, target = self._workspace_path(change["path"])
            if str(change["change_id"]) in stale_ids:
                try:
                    current = self._read_file(target, error_code=DENIED_STALE)
                    base_text = before.decode("utf-8")
                    proposed_text = proposed.decode("utf-8")
                    current_text = current.decode("utf-8")
                except (DiffSnapshotError, UnicodeDecodeError):
                    raise DiffSnapshotError(DENIED_STALE, "text rebase unavailable") from None
                replacement = self._reapply_unique(base_text, proposed_text, current_text)
                proposed_content: bytes | str = replacement
                rebased_by_path[change["path"]] = replacement
            else:
                proposed_content = proposed
            change_specs.append({
                "path": change["path"], "kind": "modify", "proposed_content": proposed_content,
            })
        updated_input = copy.deepcopy(prepared.updated_input) if prepared.updated_input is not None else None
        if updated_input is not None and isinstance(updated_input.get("changes"), list):
            body_paths = {str(change["path"]) for change in prepared.body["file_changes"]}
            nested: list[dict[str, Any]] = []
            seen: set[str] = set()
            for raw in updated_input["changes"]:
                if not isinstance(raw, Mapping) or set(raw) != {"kind", "path", "content"} \
                        or raw.get("kind") != "modify" or not isinstance(raw.get("content"), str):
                    raise DiffSnapshotError(DENIED_STALE, "rebased proposal structure changed")
                path, _target = self._workspace_path(raw.get("path"))
                if path in seen or path not in body_paths:
                    raise DiffSnapshotError(DENIED_STALE, "rebased proposal paths changed")
                seen.add(path)
                item = dict(raw)
                if path in rebased_by_path:
                    item["content"] = rebased_by_path[path]
                nested.append(item)
            if seen != body_paths:
                raise DiffSnapshotError(DENIED_STALE, "rebased proposal paths changed")
            updated_input["changes"] = nested
        elif updated_input is not None and len(rebased_by_path) == 1 and "content" in updated_input:
            updated_input["content"] = next(iter(rebased_by_path.values()))
        elif updated_input is not None:
            raise DiffSnapshotError(DENIED_STALE, "vendor input cannot carry rebased content")
        return self.prepare_changes(
            prepared.engine,
            change_specs,
            revision=int(prepared.body["approval_revision"]) + 1,
            updated_input=updated_input,
            scope_id=prepared.scope_id,
        )

    @staticmethod
    def _reapply_unique(base: str, proposed: str, current: str) -> str:
        base_lines = base.splitlines(keepends=True)
        proposed_lines = proposed.splitlines(keepends=True)
        current_lines = current.splitlines(keepends=True)
        matcher = difflib.SequenceMatcher(None, base_lines, proposed_lines, autojunk=False)
        replacements: list[tuple[int, int, list[str]]] = []
        occupied: list[tuple[int, int]] = []
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == "equal":
                continue
            left = max(0, i1 - 1)
            right = min(len(base_lines), i2 + 1)
            pattern = base_lines[left:right]
            if not pattern:
                raise DiffSnapshotError(DENIED_STALE, "edit has no unique context")
            replacement = [*base_lines[left:i1], *proposed_lines[j1:j2], *base_lines[i2:right]]
            matches = [
                index for index in range(0, len(current_lines) - len(pattern) + 1)
                if current_lines[index:index + len(pattern)] == pattern
            ]
            if len(matches) != 1:
                raise DiffSnapshotError(DENIED_STALE, "base edit is not unique")
            start = matches[0]
            end = start + len(pattern)
            if any(not (end <= prior_start or start >= prior_end) for prior_start, prior_end in occupied):
                raise DiffSnapshotError(DENIED_STALE, "rebased edits overlap")
            occupied.append((start, end))
            replacements.append((start, end, replacement))
        if not replacements:
            raise DiffSnapshotError(DENIED_STALE, "no changed span to reapply")
        for start, end, replacement in sorted(replacements, reverse=True):
            current_lines[start:end] = replacement
        return "".join(current_lines)

    # ---- post-apply evidence ---------------------------------------------------------------

    @staticmethod
    def _audit_state(
        authority: WorkspacePathAuthority,
        value: Any,
    ) -> tuple[str, str | None, int | None]:
        """Return one bounded handle-authoritative state for a canonical approval path."""

        if not isinstance(value, str) or not value or "\x00" in value:
            return "unreadable", None, None
        try:
            identity = authority.identity(value)
            if identity is None:
                return "missing", None, None
            stable = authority.read(value, MAX_SNAPSHOT_SET_BYTES)
            return "regular", stable.sha256, stable.size
        except WorkspacePathError:
            return "unreadable", None, None
