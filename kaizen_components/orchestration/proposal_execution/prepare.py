"""Bounded WorkspaceProposalExecutor class fragment."""

from __future__ import annotations

from typing import Any, Callable, Mapping, Sequence, TYPE_CHECKING

from kaizen_components.language_text import word
from .. import proposal_executor_support as _limits
from ..proposal_executor_support import (
    DENIED_APPROVAL_BODY_INVALID,
    DENIED_APPROVAL_SNAPSHOT_INVALID,
    DENIED_APPROVAL_STALE_RERUN_REQUIRED,
    DENIED_TOOL_UNSUPPORTED,
    DENIED_WORKSPACE_RECOVERY_PERSIST_FAILED,
    DENIED_WORKSPACE_RECOVERY_REQUIRED,
    MAX_MISMATCHES,
    Path,
    PreparedWorkspaceProposal,
    ProposalExecutionError,
    WorkspacePathAuthority,
    _Baseline,
    _FileState,
    _RECOVERY_CALLBACK_UNSET,
    _StagedFile,
    hashlib,
    os,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.proposal_executor_shared import WorkspaceProposalExecutorShared
else:
    WorkspaceProposalExecutorShared = object


class ProposalExecutorPrepare(WorkspaceProposalExecutorShared):

    def __init__(
        self,
        workspace_root: str | Path,
        recovery_callback: Callable[[Mapping[str, Any] | None], bool] | None = None,
        *,
        path_authority: WorkspacePathAuthority | None = None,
    ) -> None:
        """Normalize the root and authority; apply requires a callable recovery callback here or per call so pre-mutation state can be persisted."""
        root = Path(os.path.abspath(workspace_root))
        if path_authority is not None and os.path.normcase(str(path_authority.workspace_root)) \
                != os.path.normcase(str(root)):
            raise ValueError("workspace path authority has a different root")
        self.workspace_root = root
        self._authority = path_authority or WorkspacePathAuthority(root)
        self._owns_authority = path_authority is None
        self._recovery_callback = recovery_callback

    def close(self) -> None:
        """Closes the authority only when self-created; idempotent (flips _owns_authority)."""
        if self._owns_authority:
            self._authority.close()
            self._owns_authority = False

    def prepare(self, proposal: Mapping[str, Any]) -> PreparedWorkspaceProposal:
        """Capture one immutable validated base per change while enforcing platform and request-wide byte budgets."""
        normalized = self._validated_proposal(proposal)
        if os.name != "nt" and any(
            change["kind"] in ("modify", "delete", "rename")
            for change in normalized["changes"]
        ):
            raise ProposalExecutionError(
                DENIED_TOOL_UNSUPPORTED,
                mismatches=({"path": "", "reason": "exact_removal_unsupported"},),
                required_action=word('runtime.orchestration.required_action.apply_existing_file_proposals'),
            )
        baselines: list[_Baseline] = []
        read_total = 0
        staged_total = sum(
            len(str(change["content"]).encode("utf-8"))
            for change in normalized["changes"] if "content" in change
        )
        for change in normalized["changes"]:
            kind = str(change["kind"])
            path = str(change["path"])
            target = self._path(path, allow_missing=True)
            target_state, read_total, staged_total = self._bounded_prepare_state(
                target,
                read_total=read_total,
                staged_total=staged_total,
                staged_multiplier=1 if kind in ("modify", "delete") else 0,
            )
            old_path: str | None = None
            source_state: _FileState | None = None
            if kind == "create":
                if target_state.exists:
                    raise ProposalExecutionError(
                        DENIED_APPROVAL_STALE_RERUN_REQUIRED,
                        mismatches=(self._state_mismatch(
                            path, _FileState(False, None, None, False), target_state,
                        ),),
                    )
                final_sha256 = self._text_sha256(str(change["content"]))
            elif kind in ("modify", "delete"):
                if not target_state.regular:
                    raise ProposalExecutionError(
                        DENIED_APPROVAL_STALE_RERUN_REQUIRED,
                        mismatches=(self._state_mismatch(path, _FileState(True, None, None, True), target_state),),
                    )
                final_sha256 = self._text_sha256(str(change["content"])) if kind == "modify" else None
            else:
                old_path = str(change["old_path"])
                source = self._path(old_path, allow_missing=True)
                source_state, read_total, staged_total = self._bounded_prepare_state(
                    source,
                    read_total=read_total,
                    staged_total=staged_total,
                    staged_multiplier=1 if "content" in change else 2,
                )
                if not source_state.regular:
                    raise ProposalExecutionError(
                        DENIED_APPROVAL_STALE_RERUN_REQUIRED,
                        mismatches=(self._state_mismatch(
                            old_path, _FileState(True, None, None, True), source_state,
                        ),),
                    )
                if target_state.exists:
                    raise ProposalExecutionError(
                        DENIED_APPROVAL_STALE_RERUN_REQUIRED,
                        mismatches=(self._state_mismatch(
                            path, _FileState(False, None, None, False), target_state,
                        ),),
                    )
                final_sha256 = self._text_sha256(str(change["content"])) \
                    if "content" in change else source_state.sha256
            baselines.append(_Baseline(
                kind=kind,
                path=path,
                old_path=old_path,
                target=target_state,
                source=source_state,
                final_sha256=final_sha256,
            ))
        return PreparedWorkspaceProposal(
            self,
            self._proposal_sha256(normalized),
            tuple(baselines),
        )

    def _apply(
        self,
        approved: Mapping[str, Any],
        proposal_sha256: str,
        baselines: Sequence[_Baseline],
        *,
        recovery_callback: Callable[[Mapping[str, Any] | None], bool] | None | object = _RECOVERY_CALLBACK_UNSET,
    ) -> Mapping[str, Any]:
        """Apply with staging and mutating recovery markers, returning mismatches without rollback."""
        callback = self._recovery_callback \
            if recovery_callback is _RECOVERY_CALLBACK_UNSET else recovery_callback
        try:
            proposal = self._validated_proposal(approved)
        except ProposalExecutionError as error:
            return self._denied(error.code, False, error.mismatches)
        if self._proposal_sha256(proposal) != proposal_sha256 or len(proposal["changes"]) != len(baselines):
            return self._denied(
                DENIED_APPROVAL_BODY_INVALID,
                False,
                ({"path": "", "reason": "approval_input_changed"},),
            )

        staged: list[_StagedFile] = []
        staged_payloads: dict[Path, bytes] = {}
        mutation_started = False
        recovery_phase: str | None = None
        outcome: dict[str, Any] | None = None
        try:
            staged_total = 0
            for change, baseline in zip(proposal["changes"], baselines):
                staged_total += self._planned_stage_bytes(change, baseline)
                if staged_total > _limits._MAX_STAGED_TOTAL_BYTES:
                    raise ProposalExecutionError(
                        DENIED_APPROVAL_SNAPSHOT_INVALID,
                        mismatches=({"path": "", "reason": "proposal_staging_limit_exceeded"},),
                    )
            mismatches = self._base_mismatches(proposal["changes"], baselines)
            if mismatches:
                outcome = self._denied(DENIED_APPROVAL_STALE_RERUN_REQUIRED, False, mismatches)
            else:
                stage_index = 0
                for change, baseline in zip(proposal["changes"], baselines):
                    kind = str(change["kind"])
                    target = self._path(change["path"], allow_missing=True)
                    source_payload: bytes | None = None
                    if kind == "rename":
                        source_payload = self._read_regular(
                            self._path(change["old_path"], allow_missing=False),
                        )
                    if kind != "delete":
                        payload = source_payload if source_payload is not None \
                            and "content" not in change else str(change["content"]).encode("utf-8")
                        payload_hash = hashlib.sha256(payload).hexdigest()
                        if baseline.final_sha256 is None or payload_hash != baseline.final_sha256:
                            raise OSError("proposal staged payload differs from approved bytes")
                        item = _StagedFile(
                            self._staged_path(target, stage_index), target,
                            payload_hash, len(payload), True,
                        )
                        stage_index += 1
                        staged.append(item)
                        staged_payloads[item.temporary] = payload

                    backup_target: Path | None = None
                    backup_state: _FileState | None = None
                    backup_payload: bytes | None = None
                    if kind in ("modify", "delete"):
                        backup_target = target
                        backup_state = baseline.target
                        backup_payload = self._read_regular(target)
                    elif kind == "rename":
                        backup_target = self._path(change["old_path"], allow_missing=False)
                        backup_state = baseline.source
                        backup_payload = source_payload
                    if backup_target is not None and backup_state is not None \
                            and backup_payload is not None:
                        backup_hash = hashlib.sha256(backup_payload).hexdigest()
                        if not backup_state.regular or backup_state.sha256 != backup_hash \
                                or backup_state.size != len(backup_payload):
                            raise OSError("proposal backup differs from approved base")
                        backup = _StagedFile(
                            self._staged_path(backup_target, stage_index), backup_target,
                            backup_hash, len(backup_payload), False,
                        )
                        stage_index += 1
                        staged.append(backup)
                        staged_payloads[backup.temporary] = backup_payload

                if not self._persist_recovery(
                    self._recovery_state("staging", staged, baselines), callback,
                ):
                    outcome = self._denied(
                        DENIED_WORKSPACE_RECOVERY_PERSIST_FAILED,
                        False,
                        ({"path": "", "reason": "recovery_state_persist_failed"},),
                    )
                else:
                    recovery_phase = "staging"
                    for item in staged:
                        self._write_staged(item, staged_payloads[item.temporary])

                    # Last non-mutating checkpoint: rehash every approved base and staged payload.
                    mismatches = self._base_mismatches(proposal["changes"], baselines)
                    if mismatches:
                        outcome = self._denied(DENIED_APPROVAL_STALE_RERUN_REQUIRED, False, mismatches)
                    else:
                        invalid_stage = next((
                            item for item in staged
                            if (state := self._state(item.temporary)).regular is False
                            or state.sha256 != item.sha256 or state.size != item.size
                        ), None)
                        if invalid_stage is not None:
                            outcome = self._denied(
                                DENIED_APPROVAL_SNAPSHOT_INVALID,
                                False,
                                ({"path": self._relative(invalid_stage.target),
                                  "reason": "staged_payload_changed"},),
                            )
                        elif not self._persist_recovery(
                            self._recovery_state("mutating", staged, baselines), callback,
                        ):
                            outcome = self._recovery_denied(False, ())
                        else:
                            recovery_phase = "mutating"
                            by_target = {item.target: item for item in staged if item.promote}
                            for change, baseline in zip(proposal["changes"], baselines):
                                kind = str(change["kind"])
                                target = self._path(change["path"], allow_missing=True)
                                mutation_started = True
                                if kind == "delete":
                                    self._unlink_baseline(target, baseline.target)
                                    continue
                                if kind == "modify":
                                    self._unlink_baseline(target, baseline.target)
                                self._promote_staged(by_target[target])
                                if kind == "rename":
                                    if baseline.source is None:
                                        raise OSError("proposal rename source proof is unavailable")
                                    self._unlink_baseline(
                                        self._path(change["old_path"], allow_missing=False),
                                        baseline.source,
                                    )
                            mismatches = self._safe_final_mismatches(proposal["changes"], baselines)
                            outcome = self._recovery_denied(True, mismatches) if mismatches else {
                                "status": "OK", "partial_apply": False, "mismatches": [],
                            }
        except ProposalExecutionError as error:
            outcome = self._denied(error.code, False, error.mismatches)
        except Exception as error:  # noqa: BLE001 (only safe structured state reaches provider surfaces)
            try:
                partial_apply = mutation_started and bool(
                    self._base_mismatches(proposal["changes"], baselines)
                )
            except Exception:  # noqa: BLE001 (exact application extent is unavailable)
                partial_apply = mutation_started
            exact_rows = [
                item for item in self._safe_final_mismatches(proposal["changes"], baselines)
                if item.get("reason") != "apply_outcome_uncertain"
            ]
            rows = exact_rows
            outcome = self._recovery_denied(
                partial_apply, rows,
                outcome_uncertain=not rows,
            ) if recovery_phase == "mutating" else self._denied(
                DENIED_APPROVAL_STALE_RERUN_REQUIRED,
                partial_apply,
                ({"path": "", "reason": "apply_outcome_uncertain"}, *rows[:MAX_MISMATCHES - 1]),
            )

        cleanup_allowed = recovery_phase != "mutating" \
            or outcome is not None and outcome.get("status") == "OK"
        cleanup_failures = [{
            "path": self._relative(item.temporary), "reason": "staged_cleanup_unproven",
        } for item in staged if cleanup_allowed and not self._cleanup_staged(item)]
        if cleanup_failures:
            known_rows = [
                item for item in self._safe_final_mismatches(proposal["changes"], baselines)
                if item.get("reason") not in ("apply_outcome_uncertain", "staged_cleanup_unproven")
            ]
            outcome = self._recovery_denied(
                bool(outcome and outcome.get("partial_apply")),
                (*cleanup_failures, *known_rows),
            )
        elif recovery_phase is not None:
            targets_still_base = not mutation_started \
                and not self._base_mismatches(proposal["changes"], baselines)
            may_clear = outcome is not None and (
                outcome.get("status") == "OK" or recovery_phase == "staging" and targets_still_base
            )
            if may_clear and self._persist_recovery(None, callback):
                recovery_phase = None
                if outcome.get("code") == DENIED_WORKSPACE_RECOVERY_REQUIRED and not mutation_started:
                    outcome["code"] = DENIED_APPROVAL_STALE_RERUN_REQUIRED
            else:
                prior_rows = list(outcome.get("mismatches") or []) if outcome is not None else []
                outcome = self._recovery_denied(
                    bool(outcome and outcome.get("partial_apply")), prior_rows,
                )
        return outcome or self._recovery_denied(mutation_started, ())

    @staticmethod
    def _denied(
        code: str,
        partial_apply: bool,
        mismatches: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        return {
            "status": "DENIED",
            "code": code,
            "partial_apply": partial_apply,
            "mismatches": [dict(item) for item in mismatches],
        }
