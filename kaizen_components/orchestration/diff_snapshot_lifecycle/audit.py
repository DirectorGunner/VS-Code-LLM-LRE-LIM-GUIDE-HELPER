"""Bounded DiffSnapshotManager class fragment."""

from __future__ import annotations

from typing import Any, Sequence, TYPE_CHECKING

from ..diff_snapshot_support import (
    DENIED_PARTIAL_APPLY,
    MAX_FILE_CHANGES,
    Mapping,
    WorkspacePathAuthority,
    _APPLY_EXTENTS,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.diff_snapshots_shared import DiffSnapshotManagerShared
else:
    DiffSnapshotManagerShared = object


class DiffSnapshotAudit(DiffSnapshotManagerShared):

    @staticmethod
    def _matches_side(
        state: tuple[str, str | None, int | None],
        side: Mapping[str, Any] | None,
    ) -> bool:
        kind, digest, size = state
        if side is None:
            return kind == "missing"
        return kind == "regular" and digest == side.get("sha256") and size == side.get("bytes")

    @staticmethod
    def _extent(path_states: Sequence[tuple[bool, bool, bool]]) -> str:
        """Classify exact final state against both immutable approval sides."""

        if not path_states or any(unreadable or (not before and not proposed)
                                  for before, proposed, unreadable in path_states):
            return "uncertain"
        if all(proposed for _before, proposed, _unreadable in path_states):
            return "complete"
        if all(before for before, _proposed, _unreadable in path_states):
            return "none"
        return "partial"

    def audit(self, approval_id: str) -> dict[str, Any]:
        """Post-apply evidence: re-reads each approved path via bounded handle authority, classifies `apply_extent`, records mismatches, ALWAYS discards pending in `finally`; returns OK only when extent=="complete". Side effect: `discard(approval_id)`."""
        with self._lock:
            pending = self._pending.get(approval_id)
            prepared = pending.current if pending is not None else None
        if prepared is None:
            return {"status": "DENIED", "code": DENIED_PARTIAL_APPLY,
                    "apply_extent": "uncertain", "partial_apply": True,
                    "mismatches": [{"path": "", "reason": "post_apply_audit_unavailable"}]}
        mismatches: list[dict[str, Any]] = []
        path_states: list[tuple[bool, bool, bool]] = []
        authority = self._workspace_path_authority
        owns_authority = authority is None
        try:
            if authority is None:
                authority = WorkspacePathAuthority(self.workspace_root)
            for change in prepared.body["file_changes"]:
                path = str(change["path"])
                before = None if change["kind"] in ("create", "rename") else change.get("before")
                expected = change.get("proposed")
                expected_exists = expected is not None
                state = self._audit_state(authority, path)
                actual_kind, actual_hash, _actual_bytes = state
                before_match = self._matches_side(state, before if isinstance(before, Mapping) else None)
                proposed_match = self._matches_side(
                    state, expected if isinstance(expected, Mapping) else None,
                )
                unreadable = actual_kind == "unreadable"
                path_states.append((before_match, proposed_match, unreadable))
                if unreadable:
                    mismatches.append({"path": path, "reason": "target_state_unreadable"})
                elif not proposed_match:
                    actual_exists = actual_kind == "regular"
                    expected_hash = expected.get("sha256") if isinstance(expected, Mapping) else None
                    mismatches.append({
                        "path": path, "reason": "final_state_mismatch",
                        "expected_exists": expected_exists,
                        "actual_exists": actual_exists, "expected_sha256": expected_hash,
                        "actual_sha256": actual_hash,
                    })
                if change["kind"] != "rename":
                    continue
                old_path = str(change["old_path"])
                old_before = change.get("before")
                old_state = self._audit_state(authority, old_path)
                old_kind, old_hash, _old_bytes = old_state
                old_before_match = self._matches_side(
                    old_state, old_before if isinstance(old_before, Mapping) else None,
                )
                old_proposed_match = self._matches_side(old_state, None)
                old_unreadable = old_kind == "unreadable"
                path_states.append((old_before_match, old_proposed_match, old_unreadable))
                if old_unreadable:
                    mismatches.append({"path": old_path, "reason": "target_state_unreadable"})
                elif not old_proposed_match:
                    mismatches.append({
                        "path": old_path, "reason": "final_state_mismatch",
                        "expected_exists": False,
                        "actual_exists": True, "expected_sha256": None,
                        "actual_sha256": old_hash,
                    })
        except Exception:  # noqa: BLE001 (audit failure remains explicit bounded uncertainty)
            # Earlier mismatch rows are only a partial scan prefix; this sentinel marks them incomplete.
            path_states.append((False, False, True))
            if len(mismatches) < MAX_FILE_CHANGES * 2:
                mismatches.append({"path": "", "reason": "post_apply_audit_unavailable"})
        finally:
            if owns_authority and authority is not None:
                authority.close()
            self.discard(approval_id)
        extent = self._extent(path_states)
        if extent not in _APPLY_EXTENTS:  # pragma: no cover - closed classifier invariant
            extent = "uncertain"
        uncertainty_reasons = {
            "apply_outcome_uncertain", "post_apply_audit_unavailable", "target_state_unreadable",
        }
        if extent == "uncertain" and not any(
            not item.get("path") or item.get("reason") in uncertainty_reasons for item in mismatches
        ):
            mismatches = [
                {"path": "", "reason": "apply_outcome_uncertain"},
                *mismatches[:MAX_FILE_CHANGES * 2 - 1],
            ]
        partial_apply = extent in ("partial", "uncertain")
        if extent != "complete":
            return {"status": "DENIED", "code": DENIED_PARTIAL_APPLY,
                    "apply_extent": extent, "partial_apply": partial_apply,
                    "mismatches": mismatches[:MAX_FILE_CHANGES * 2]}
        return {"status": "OK", "apply_extent": extent, "partial_apply": False, "mismatches": []}
