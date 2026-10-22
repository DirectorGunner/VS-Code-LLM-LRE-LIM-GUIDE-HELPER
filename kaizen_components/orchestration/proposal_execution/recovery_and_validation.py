"""Bounded WorkspaceProposalExecutor class fragment."""

from __future__ import annotations

from typing import Any, Callable, Sequence, TYPE_CHECKING

from .. import proposal_executor_support as _limits
from ..proposal_executor_support import (
    DENIED_APPROVAL_BODY_INVALID,
    DENIED_APPROVAL_SNAPSHOT_INVALID,
    DENIED_WORKSPACE_RECOVERY_REQUIRED,
    MAX_MISMATCHES,
    MAX_PATH_CHARS,
    Mapping,
    Path,
    ProposalExecutionError,
    WorkspacePathError,
    _Baseline,
    _FileState,
    _MAX_CHANGES,
    _MAX_FILE_BYTES,
    _StagedFile,
    json,
    os,
    secrets,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.proposal_executor_shared import WorkspaceProposalExecutorShared
else:
    WorkspaceProposalExecutorShared = object


class ProposalExecutorRecoveryAndValidation(WorkspaceProposalExecutorShared):

    def _recovery_denied(
        self,
        partial_apply: bool,
        rows: Sequence[Mapping[str, Any]],
        *,
        outcome_uncertain: bool = False,
    ) -> dict[str, Any]:
        """Deduplicate rows by canonical JSON, retain uncertainty first, and mark truncation."""
        retained: list[dict[str, Any]] = []
        if outcome_uncertain:
            retained.append({"path": "", "reason": "apply_outcome_uncertain"})
        seen = {
            json.dumps(item, ensure_ascii=True, sort_keys=True, separators=(",", ":")) for item in retained
        }
        overflow = False
        for raw in rows:
            row = dict(raw)
            identity = json.dumps(row, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
            if identity in seen:
                continue
            if len(retained) == MAX_MISMATCHES:
                overflow = True
                break
            seen.add(identity)
            retained.append(row)
        if overflow:
            marker = {"path": "", "reason": "mismatch_evidence_overflow"}
            if retained:
                retained[-1] = marker
            else:
                retained.append(marker)
        return self._denied(DENIED_WORKSPACE_RECOVERY_REQUIRED, partial_apply, retained)

    def _persist_recovery(
        self,
        state: Mapping[str, Any] | None,
        callback: Callable[[Mapping[str, Any] | None], bool] | None | object,
    ) -> bool:
        if not callable(callback):
            return False
        try:
            return callback(dict(state) if state is not None else None) is True
        except Exception:  # noqa: BLE001 (a recovery-marker fault fails closed before mutation)
            return False

    def _recovery_state(
        self,
        phase: str,
        staged: Sequence[_StagedFile],
        baselines: Sequence[_Baseline],
    ) -> dict[str, Any]:
        targets: list[dict[str, Any]] = []
        for baseline in baselines:
            final_exists = baseline.kind != "delete"
            targets.append({
                "path": baseline.path,
                "base_exists": baseline.target.regular,
                "base_sha256": baseline.target.sha256 if baseline.target.regular else None,
                "final_exists": final_exists,
                "final_sha256": baseline.final_sha256 if final_exists else None,
            })
            if baseline.old_path is not None and baseline.source is not None:
                targets.append({
                    "path": baseline.old_path,
                    "base_exists": baseline.source.regular,
                    "base_sha256": baseline.source.sha256 if baseline.source.regular else None,
                    "final_exists": False,
                    "final_sha256": None,
                })
        return {
            "phase": phase,
            "staged": [{
                "path": self._relative(item.temporary),
                "sha256": item.sha256,
                "bytes": item.size,
            } for item in staged],
            "targets": targets,
        }

    def _validated_proposal(self, proposal: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(proposal, Mapping):
            raise ProposalExecutionError(DENIED_APPROVAL_BODY_INVALID)
        value = dict(proposal)
        if set(value) - {"summary", "changes"}:
            raise ProposalExecutionError(DENIED_APPROVAL_BODY_INVALID)
        summary = value.get("summary")
        if summary is not None and (not isinstance(summary, str) or not summary.strip()):
            raise ProposalExecutionError(DENIED_APPROVAL_BODY_INVALID)
        changes = value.get("changes")
        if not isinstance(changes, list) or not changes or len(changes) > _MAX_CHANGES:
            raise ProposalExecutionError(DENIED_APPROVAL_BODY_INVALID)
        normalized: list[dict[str, Any]] = []
        seen: set[str] = set()
        explicit_content_bytes = 0
        for raw in changes:
            if not isinstance(raw, Mapping):
                raise ProposalExecutionError(DENIED_APPROVAL_BODY_INVALID)
            change = dict(raw)
            kind = change.get("kind")
            allowed = {"kind", "path", "content"} if kind in ("create", "modify") else \
                {"kind", "path"} if kind == "delete" else \
                {"kind", "old_path", "path", "content"} if kind == "rename" else set()
            required = {"kind", "path", "content"} if kind in ("create", "modify") else \
                {"kind", "path"} if kind == "delete" else \
                {"kind", "old_path", "path"} if kind == "rename" else set()
            if not allowed or set(change) - allowed or not required.issubset(change):
                raise ProposalExecutionError(DENIED_APPROVAL_BODY_INVALID)
            path = self._relative(self._path(change.get("path"), allow_missing=True))
            path_identity = os.path.normcase(path)
            if path_identity in seen:
                raise ProposalExecutionError(DENIED_APPROVAL_BODY_INVALID)
            seen.add(path_identity)
            clean: dict[str, Any] = {"kind": kind, "path": path}
            if kind == "rename":
                old_path = self._relative(self._path(change.get("old_path"), allow_missing=True))
                old_identity = os.path.normcase(old_path)
                if old_identity == path_identity or old_identity in seen:
                    raise ProposalExecutionError(DENIED_APPROVAL_BODY_INVALID)
                seen.add(old_identity)
                clean["old_path"] = old_path
            if "content" in change:
                if not isinstance(change["content"], str):
                    raise ProposalExecutionError(DENIED_APPROVAL_BODY_INVALID)
                content_bytes = len(change["content"].encode("utf-8"))
                if content_bytes > _MAX_FILE_BYTES:
                    raise ProposalExecutionError(DENIED_APPROVAL_BODY_INVALID)
                explicit_content_bytes += content_bytes
                if explicit_content_bytes > _limits._MAX_STAGED_TOTAL_BYTES:
                    raise ProposalExecutionError(
                        DENIED_APPROVAL_SNAPSHOT_INVALID,
                        mismatches=({"path": "", "reason": "proposal_staging_limit_exceeded"},),
                    )
                clean["content"] = change["content"]
            normalized.append(clean)
        result: dict[str, Any] = {"changes": normalized}
        if summary is not None:
            result["summary"] = summary.strip()
        return result

    def _base_mismatches(
        self,
        changes: Sequence[Mapping[str, Any]],
        baselines: Sequence[_Baseline],
    ) -> list[dict[str, Any]]:
        """Recomputes exact current state per change; rows where kind/path/old_path or on-disk identity diverged from baseline."""
        mismatches: list[dict[str, Any]] = []
        if len(changes) != len(baselines):
            return [{"path": "", "reason": "approval_input_changed"}]
        for change, baseline in zip(changes, baselines):
            if change.get("kind") != baseline.kind or change.get("path") != baseline.path \
                    or change.get("old_path") != baseline.old_path:
                mismatches.append({"path": str(change.get("path") or ""), "reason": "approval_input_changed"})
                continue
            try:
                target = self._path(baseline.path, allow_missing=True)
                target_state = self._state(target)
                if target_state != baseline.target:
                    mismatches.append(self._state_mismatch(baseline.path, baseline.target, target_state))
                if baseline.old_path is not None and baseline.source is not None:
                    source = self._path(baseline.old_path, allow_missing=True)
                    source_state = self._state(source)
                    if source_state != baseline.source:
                        mismatches.append(self._state_mismatch(
                            baseline.old_path, baseline.source, source_state,
                        ))
            except (OSError, ValueError, ProposalExecutionError):
                mismatches.append(self._unreadable_mismatch(baseline.path))
        return mismatches

    def _final_mismatches(
        self,
        changes: Sequence[Mapping[str, Any]],
        baselines: Sequence[_Baseline],
    ) -> list[dict[str, Any]]:
        mismatches: list[dict[str, Any]] = []
        for change, baseline in zip(changes, baselines):
            try:
                target = self._path(baseline.path, allow_missing=True)
                actual = self._state(target)
            except Exception:  # noqa: BLE001 (unreadable state is not fabricated as missing)
                mismatches.append(self._unreadable_mismatch(baseline.path))
                actual = None
            expected_exists = baseline.kind != "delete"
            expected_hash = baseline.final_sha256 if expected_exists else None
            expected = _FileState(expected_exists, expected_hash, None, expected_exists)
            if actual is not None and (
                actual.exists != expected.exists or actual.regular != expected.regular
                or (expected.regular and actual.sha256 != expected.sha256)
            ):
                mismatches.append(self._state_mismatch(
                    baseline.path, expected, actual, reason="final_state_mismatch",
                ))
            if baseline.old_path is not None:
                try:
                    old_actual = self._state(self._path(baseline.old_path, allow_missing=True))
                except Exception:  # noqa: BLE001 (unreadable state is not fabricated as missing)
                    mismatches.append(self._unreadable_mismatch(baseline.old_path))
                    old_actual = None
                if old_actual is not None and old_actual.exists:
                    mismatches.append(self._state_mismatch(
                        baseline.old_path,
                        _FileState(False, None, None, False),
                        old_actual,
                        reason="final_state_mismatch",
                    ))
        return mismatches

    def _safe_final_mismatches(
        self,
        changes: Sequence[Mapping[str, Any]],
        baselines: Sequence[_Baseline],
    ) -> list[dict[str, Any]]:
        try:
            return self._final_mismatches(changes, baselines)
        except Exception:  # noqa: BLE001 (executor errors remain bounded structured outcomes)
            return [{"path": "", "reason": "apply_outcome_uncertain"}]

    @staticmethod
    def _unreadable_mismatch(path: str) -> dict[str, Any]:
        return {"path": path, "reason": "target_state_unreadable"}

    def _path(self, raw: Any, *, allow_missing: bool) -> Path:
        if not isinstance(raw, str) or not raw or len(raw) > 1_024 or "\x00" in raw:
            raise ProposalExecutionError(DENIED_APPROVAL_BODY_INVALID)
        relative = Path(raw)
        if relative.is_absolute() or any(part in ("", ".", "..") or ":" in part for part in relative.parts):
            raise ProposalExecutionError(DENIED_APPROVAL_BODY_INVALID)
        try:
            candidate = self.workspace_root.joinpath(*relative.parts)
            candidate.relative_to(self.workspace_root)
        except ValueError:
            raise ProposalExecutionError(DENIED_APPROVAL_BODY_INVALID) from None
        return candidate

    def _relative(self, path: Path) -> str:
        return path.relative_to(self.workspace_root).as_posix()

    def _state(self, path: Path) -> _FileState:
        relative = self._relative(path)
        try:
            if self._authority.identity(relative) is None:
                return _FileState(False, None, None, False)
            stable = self._authority.read(relative, _MAX_FILE_BYTES)
        except WorkspacePathError:
            return _FileState(True, None, None, False)
        return _FileState(
            True, stable.sha256, stable.size, True,
            (stable.identity.device, stable.identity.inode),
        )

    def _bounded_prepare_state(
        self,
        path: Path,
        *,
        read_total: int,
        staged_total: int,
        staged_multiplier: int,
    ) -> tuple[_FileState, int, int]:
        """Read one base only when both request-wide I/O and staging budgets still admit it."""

        relative = self._relative(path)
        try:
            identity = self._authority.identity(relative)
            if identity is None:
                return _FileState(False, None, None, False), read_total, staged_total
            if identity.size > _MAX_FILE_BYTES \
                    or read_total + identity.size > _limits._MAX_STAGED_TOTAL_BYTES \
                    or staged_total + identity.size * staged_multiplier > _limits._MAX_STAGED_TOTAL_BYTES:
                raise ProposalExecutionError(
                    DENIED_APPROVAL_SNAPSHOT_INVALID,
                    mismatches=({"path": relative, "reason": "proposal_staging_limit_exceeded"},),
                )
            stable = self._authority.read(relative, _MAX_FILE_BYTES)
            if stable.identity != identity:
                return _FileState(True, None, None, False), read_total + identity.size, staged_total
        except ProposalExecutionError:
            raise
        except WorkspacePathError:
            return _FileState(True, None, None, False), read_total, staged_total
        return (
            _FileState(
                True, stable.sha256, stable.size, True,
                (stable.identity.device, stable.identity.inode),
            ),
            read_total + stable.size,
            staged_total + stable.size * staged_multiplier,
        )

    @staticmethod
    def _planned_stage_bytes(change: Mapping[str, Any], baseline: _Baseline) -> int:
        """Pre-mutation staging estimate per kind; raises SNAPSHOT_INVALID when a required base size is absent."""
        kind = str(change["kind"])
        proposed = len(str(change["content"]).encode("utf-8")) if "content" in change else 0
        if kind == "create":
            return proposed
        if kind in ("modify", "delete"):
            if baseline.target.size is None:
                raise ProposalExecutionError(DENIED_APPROVAL_SNAPSHOT_INVALID)
            return baseline.target.size + proposed
        if baseline.source is None or baseline.source.size is None:
            raise ProposalExecutionError(DENIED_APPROVAL_SNAPSHOT_INVALID)
        return baseline.source.size + (proposed if "content" in change else baseline.source.size)

    def _read_regular(self, path: Path) -> bytes:
        try:
            return self._authority.read(self._relative(path), _MAX_FILE_BYTES).data
        except WorkspacePathError as error:
            raise OSError("proposal source is not a bounded regular file") from error

    def _write_staged(self, item: _StagedFile, content: bytes) -> None:
        try:
            stable = self._authority.create_exact_exclusive(
                self._relative(item.temporary), content, max_bytes=_MAX_FILE_BYTES,
            )
        except WorkspacePathError as error:
            raise OSError("proposal staged payload could not be created safely") from error
        if stable.sha256 != item.sha256 or stable.size != item.size:
            raise OSError("proposal staged payload proof differs from journal")

    def _staged_path(self, target: Path, index: int) -> Path:
        temporary = target.parent / (
            f".{target.name}.kaizen-{os.getpid()}-{index}-{secrets.token_hex(12)}.tmp"
        )
        if len(self._relative(temporary)) > MAX_PATH_CHARS:
            raise OSError("staged recovery path exceeds the durable evidence bound")
        return temporary

    def _cleanup_staged(self, item: _StagedFile) -> bool:
        relative = self._relative(item.temporary)
        try:
            if self._authority.identity(relative) is None:
                return True
            return self._authority.unlink_exact(
                relative, sha256=item.sha256, size=item.size, max_bytes=_MAX_FILE_BYTES,
            )
        except WorkspacePathError:
            return False
