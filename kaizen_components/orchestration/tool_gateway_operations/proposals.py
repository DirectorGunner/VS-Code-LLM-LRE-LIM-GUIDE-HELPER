"""Bounded ToolGateway implementation fragment."""

from __future__ import annotations

from typing import Any, Callable, Sequence, TYPE_CHECKING

from kaizen_components.language_text import word
from ..tool_gateway_support import (
    MAX_MISMATCHES,
    PROPOSAL_MAX_CHANGES,
    PROPOSAL_MAX_SIDE_BYTES,
    PROPOSAL_MAX_TOTAL_BYTES,
    PROPOSE_CHANGES,
    Mapping,
    ProposalExecutionError,
    ToolGatewayError,
    _APPLY_EXTENTS,
    json,
    re,
    ToolContext,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.adapters import BrokerApprovalResult
    from kaizen_components.orchestration.tool_gateway_shared import ToolGatewayShared
else:
    ToolGatewayShared = object


class ToolGatewayProposalsPart(ToolGatewayShared):

    def _normalize_proposal(self, raw_args: Any) -> tuple[dict[str, Any], list[dict[str, Any]], tuple[str, ...]]:
        args = self._mapping(raw_args)
        self._exact_keys(args, {"summary", "changes"}, {"changes"})
        summary = args.get("summary", "Review model-proposed workspace changes")
        if not isinstance(summary, str) or not summary.strip() or len(summary) > 256:
            raise ToolGatewayError("DENIED_TOOL_INPUT_INVALID")
        changes = args["changes"]
        if not isinstance(changes, list) or not 1 <= len(changes) <= PROPOSAL_MAX_CHANGES:
            raise ToolGatewayError("DENIED_TOOL_INPUT_INVALID")
        normalized: list[dict[str, Any]] = []
        diff_changes: list[dict[str, Any]] = []
        targets: list[str] = []
        seen: set[str] = set()
        total = 0
        for raw in changes:
            change = self._mapping(raw)
            kind = change.get("kind")
            if kind in ("create", "modify"):
                self._exact_keys(change, {"kind", "path", "content"}, {"kind", "path", "content"})
            elif kind == "delete":
                self._exact_keys(change, {"kind", "path"}, {"kind", "path"})
            elif kind == "rename":
                self._exact_keys(change, {"kind", "old_path", "path", "content"},
                                 {"kind", "old_path", "path"})
            else:
                raise ToolGatewayError("DENIED_TOOL_INPUT_INVALID")
            path, _target = self._path(change.get("path"), allow_missing=True)
            if path in seen:
                raise ToolGatewayError("DENIED_TOOL_INPUT_INVALID")
            seen.add(path)
            targets.append(path)
            clean: dict[str, Any] = {"kind": kind, "path": path}
            diff: dict[str, Any] = {"kind": kind, "path": path}
            if kind == "rename":
                old_path, _source = self._path(change.get("old_path"), allow_missing=True)
                if old_path == path or old_path in seen:
                    raise ToolGatewayError("DENIED_TOOL_INPUT_INVALID")
                seen.add(old_path)
                targets.append(old_path)
                clean["old_path"] = old_path
                diff["old_path"] = old_path
            content = change.get("content")
            if kind in ("create", "modify") or content is not None:
                if not isinstance(content, str):
                    raise ToolGatewayError("DENIED_TOOL_INPUT_INVALID")
                size = len(content.encode("utf-8"))
                if size > PROPOSAL_MAX_SIDE_BYTES:
                    raise ToolGatewayError("DENIED_TOOL_TOO_LARGE")
                total += size
                if total > PROPOSAL_MAX_TOTAL_BYTES:
                    raise ToolGatewayError("DENIED_TOOL_TOO_LARGE")
                clean["content"] = content
                diff["proposed_content"] = content
            normalized.append(clean)
            diff_changes.append(diff)
        return {"summary": summary.strip(), "changes": normalized}, diff_changes, tuple(targets)

    @staticmethod
    def _validate_rebased_proposal(
        original: Mapping[str, Any],
        approved: Mapping[str, Any],
        revision: int | None,
    ) -> bool:
        """Allow only revision-2+ content replacements on the same ordered modify request."""

        if approved == original:
            return False
        if isinstance(revision, bool) or not isinstance(revision, int) or revision <= 1 \
                or approved.get("summary") != original.get("summary"):
            raise ToolGatewayError("DENIED_APPROVAL_BODY_INVALID", fatal=True)
        before = original.get("changes")
        after = approved.get("changes")
        if not isinstance(before, list) or not isinstance(after, list) or len(before) != len(after):
            raise ToolGatewayError("DENIED_APPROVAL_BODY_INVALID", fatal=True)
        changed = False
        for expected, actual in zip(before, after):
            if not isinstance(expected, Mapping) or not isinstance(actual, Mapping) \
                    or set(expected) != set(actual) or expected.get("kind") != "modify":
                raise ToolGatewayError("DENIED_APPROVAL_BODY_INVALID", fatal=True)
            if any(actual.get(key) != value for key, value in expected.items() if key != "content"):
                raise ToolGatewayError("DENIED_APPROVAL_BODY_INVALID", fatal=True)
            changed = changed or actual.get("content") != expected.get("content")
        if not changed:
            raise ToolGatewayError("DENIED_APPROVAL_BODY_INVALID", fatal=True)
        return True

    @staticmethod
    def _approved_contract(result: BrokerApprovalResult, change_count: int) -> tuple[dict[str, Any], ...] | None:
        fields = (result.approval_revision, result.snapshot_set_sha256, result.approved_bases)
        if all(value is None for value in fields):
            return None
        revision, snapshot_hash, raw_bases = fields
        if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1 \
                or not isinstance(snapshot_hash, str) or re.fullmatch(r"[0-9a-f]{64}", snapshot_hash) is None \
                or not isinstance(raw_bases, tuple) or len(raw_bases) != change_count:
            raise ToolGatewayError("DENIED_APPROVAL_BODY_INVALID", fatal=True)
        bases: list[dict[str, Any]] = []
        for raw in raw_bases:
            if not isinstance(raw, Mapping):
                raise ToolGatewayError("DENIED_APPROVAL_BODY_INVALID", fatal=True)
            value = dict(raw)
            kind = value.get("kind")
            keys = {
                "kind", "path", "target_exists", "target_sha256", "target_bytes", "final_sha256",
            }
            if kind == "rename":
                keys.update({"old_path", "source_exists", "source_sha256", "source_bytes"})
            if kind not in ("create", "modify", "delete", "rename") or set(value) != keys \
                    or not isinstance(value.get("path"), str) or not value["path"] \
                    or not isinstance(value.get("target_exists"), bool):
                raise ToolGatewayError("DENIED_APPROVAL_BODY_INVALID", fatal=True)
            if kind == "rename" and (not isinstance(value.get("old_path"), str)
                                     or not isinstance(value.get("source_exists"), bool)):
                raise ToolGatewayError("DENIED_APPROVAL_BODY_INVALID", fatal=True)
            for name in ("target_sha256", "final_sha256", "source_sha256"):
                if name in value and value[name] is not None \
                        and (not isinstance(value[name], str)
                             or re.fullmatch(r"[0-9a-f]{64}", value[name]) is None):
                    raise ToolGatewayError("DENIED_APPROVAL_BODY_INVALID", fatal=True)
            for name in ("target_bytes", "source_bytes"):
                if name in value and value[name] is not None \
                        and (isinstance(value[name], bool) or not isinstance(value[name], int) or value[name] < 0):
                    raise ToolGatewayError("DENIED_APPROVAL_BODY_INVALID", fatal=True)
            bases.append(value)
        return tuple(bases)

    @staticmethod
    def _contract_mismatches(
        expected: Sequence[Mapping[str, Any]],
        actual: Sequence[Mapping[str, Any]],
    ) -> list[dict[str, Any]]:
        mismatches: list[dict[str, Any]] = []
        maximum = max(len(expected), len(actual))
        for index in range(maximum):
            wanted = expected[index] if index < len(expected) else {}
            found = actual[index] if index < len(actual) else {}
            if dict(wanted) != dict(found):
                mismatches.append({
                    "path": str(wanted.get("path") or found.get("path") or ""),
                    "reason": "approved_base_changed",
                })
        return mismatches

    def _propose_changes(self, raw_args: Any, context: ToolContext) -> dict[str, Any]:
        proposal, diff_changes, targets = self._normalize_proposal(raw_args)
        action = self._action(context, "file_write", targets=targets, tool=PROPOSE_CHANGES)
        decision = self._decision(action, context)
        if self._proposal_executor is None:
            raise ToolGatewayError(
                "DENIED_TOOL_UNSUPPORTED",
                fatal=True,
                required_action=word('runtime.orchestration.required_action.bind_authoritative_daemon_diff'),
            )
        prepared_executor: Any = None
        prepare = getattr(self._proposal_executor, "prepare", None)
        if callable(prepare):
            try:
                prepared_executor = prepare(proposal)
            except ProposalExecutionError as error:
                raise ToolGatewayError(
                    error.code,
                    fatal=True,
                    required_action=error.required_action,
                    details={"partial_apply": False, "mismatches": list(error.mismatches)},
                ) from None
        outcome = self._broker({
            "correlation_id": decision.correlation_hash,
            "request_type": "tool_approval",
            "summary": proposal["summary"],
            "negotiated": True,
            "diff_request": {"tool_name": PROPOSE_CHANGES, "tool_input": proposal,
                             "changes": diff_changes, "updated_input": proposal},
        })
        self._broker_denial(outcome)
        approved = outcome.result
        if approved.post_apply is None:
            raise ToolGatewayError(
                "DENIED_APPROVAL_BODY_INVALID",
                fatal=True,
                required_action=word('runtime.orchestration.required_action.stop_turn_repair_negotiated'),
            )
        preapply_failure: ToolGatewayError | None = None
        normalized_approved = proposal
        try:
            approved_input = approved.updated_input if approved.updated_input is not None else proposal
            try:
                normalized_approved, _diff_approved, _targets_approved = self._normalize_proposal(approved_input)
            except ToolGatewayError:
                raise ToolGatewayError(
                    "DENIED_APPROVAL_BODY_INVALID",
                    fatal=True,
                    required_action=word('runtime.orchestration.required_action.stop_turn_rebuild_approval'),
                ) from None
            rebased = self._validate_rebased_proposal(
                proposal, normalized_approved, approved.approval_revision,
            )
            contract = self._approved_contract(approved, len(normalized_approved["changes"]))
            if rebased and contract is None:
                raise ToolGatewayError("DENIED_APPROVAL_BODY_INVALID", fatal=True)
            if contract is not None:
                if not callable(prepare):
                    raise ToolGatewayError("DENIED_APPROVAL_BODY_INVALID", fatal=True)
                try:
                    rebound = prepare(normalized_approved)
                except ProposalExecutionError as error:
                    raise ToolGatewayError(
                        error.code,
                        fatal=True,
                        required_action=error.required_action,
                        details={"partial_apply": False, "mismatches": list(error.mismatches)},
                    ) from None
                actual_bases = getattr(rebound, "baselines", None)
                if not isinstance(actual_bases, tuple) \
                        or not all(isinstance(item, Mapping) for item in actual_bases):
                    raise ToolGatewayError("DENIED_APPROVAL_BODY_INVALID", fatal=True)
                mismatches = self._contract_mismatches(contract, actual_bases)
                if mismatches:
                    raise ToolGatewayError(
                        "DENIED_APPROVAL_STALE_RERUN_REQUIRED",
                        fatal=True,
                        required_action=word('runtime.orchestration.required_action.stop_turn_because_approved'),
                        details={"partial_apply": False, "mismatches": mismatches},
                    )
                prepared_executor = rebound
        except ToolGatewayError as error:
            preapply_failure = ToolGatewayError(
                error.code,
                fatal=True,
                status=error.status,
                retryable=error.retryable,
                required_action=error.required_action,
                details={"partial_apply": False, **error.details},
            )
        if preapply_failure is None:
            try:
                self._mutation_denial(action)
            except ToolGatewayError as error:
                preapply_failure = ToolGatewayError(
                    error.code,
                    fatal=True,
                    status=error.status,
                    retryable=error.retryable,
                    required_action=error.required_action,
                    details={"partial_apply": False, **error.details},
                )
        recovery_callback: Callable[[Mapping[str, Any] | None], bool] | None = None
        if preapply_failure is None and self._recovery_callback_factory is not None:
            try:
                recovery_callback = self._recovery_callback_factory()
            except Exception:
                recovery_callback = None
            if not callable(recovery_callback) or prepared_executor is None:
                preapply_failure = ToolGatewayError(
                    "DENIED_WORKSPACE_RECOVERY_REQUIRED",
                    fatal=True,
                    required_action=word('runtime.orchestration.required_action.bind_exact_current_writer'),
                    details={"partial_apply": False},
                )
        apply_result: Mapping[str, Any] | None = None
        apply_failed = False
        apply_raised = False
        if preapply_failure is not None:
            apply_result = {
                "status": "DENIED", "code": preapply_failure.code, "partial_apply": False,
                "mismatches": list(preapply_failure.details.get("mismatches") or []),
            }
            apply_failed = True
        else:
            try:
                if prepared_executor is not None:
                    if recovery_callback is not None:
                        apply_result = prepared_executor.apply(
                            normalized_approved, recovery_callback=recovery_callback,
                        )
                    else:
                        apply_result = prepared_executor.apply(normalized_approved)
                else:
                    # An executor without prepare() is the plain apply callable.
                    apply = self._proposal_executor
                    assert callable(apply)
                    apply_result = apply(normalized_approved)
                if not isinstance(apply_result, Mapping) or apply_result.get("status") != "OK":
                    apply_failed = True
            except Exception:
                apply_failed = True
                apply_raised = True
        try:
            audit = approved.post_apply()
        except Exception:
            audit = {
                "status": "DENIED",
                "apply_extent": "uncertain",
                "partial_apply": True,
                "mismatches": [{"path": "", "reason": "post_apply_audit_unavailable"}],
            }
        if isinstance(audit, Mapping) and "apply_extent" in audit:
            audit_extent = str(audit.get("apply_extent")) \
                if audit.get("apply_extent") in _APPLY_EXTENTS else "uncertain"
        elif isinstance(audit, Mapping) and isinstance(audit.get("partial_apply"), bool):
            audit_extent = "partial" if audit["partial_apply"] else (
                "complete" if audit.get("status") == "OK" else "none"
            )
        else:
            audit_extent = "uncertain"
        audit_failed = not isinstance(audit, Mapping) or audit.get("status") != "OK" \
            or audit_extent != "complete"
        if apply_failed or audit_failed:
            apply_mismatches = list(apply_result.get("mismatches") or []) \
                if isinstance(apply_result, Mapping) else []
            audit_mismatches = list(audit.get("mismatches") or []) if isinstance(audit, Mapping) else []
            uncertain_reasons = {
                "apply_outcome_uncertain", "mismatch_evidence_invalid", "mismatch_evidence_missing",
                "mismatch_evidence_overflow", "post_apply_audit_unavailable",
                "staged_cleanup_unproven", "target_state_unreadable",
            }
            priority: list[Any] = []
            remaining: list[Any] = []
            for item in apply_mismatches:
                target = priority if isinstance(item, Mapping) and (
                    not item.get("path") or item.get("reason") in uncertain_reasons
                ) else remaining
                target.append(item)
            merged: list[dict[str, Any]] = []
            seen_rows: set[str] = set()
            # Preserve uncertainty sentinels first, post-state audit truth second, and remaining
            # apply details last; MAX_MISMATCHES truncates only the lower-priority tail.
            for item in (*priority, *audit_mismatches, *remaining):
                if not isinstance(item, Mapping):
                    continue
                row = dict(item)
                try:
                    identity = json.dumps(row, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
                except (TypeError, ValueError):
                    row = {"path": "", "reason": "mismatch_evidence_invalid"}
                    identity = json.dumps(row, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
                if identity in seen_rows:
                    continue
                seen_rows.add(identity)
                merged.append(row)
                if len(merged) == MAX_MISMATCHES:
                    break
            mismatches = merged
            if audit_extent == "uncertain" and not any(
                not item.get("path") or item.get("reason") in uncertain_reasons
                for item in mismatches if isinstance(item, Mapping)
            ):
                mismatches = [
                    {"path": "", "reason": "apply_outcome_uncertain"},
                    *mismatches[:MAX_MISMATCHES - 1],
                ]
            if apply_raised or not isinstance(apply_result, Mapping):
                # An exception can escape before, during, or after a mutation. Even a clean post-state
                # audit cannot prove the executor made no unmodeled side effect, so retain bounded audit
                # rows but mark the overall application extent explicitly uncertain.
                exact_rows = [
                    item for item in mismatches
                    if isinstance(item, Mapping) and item.get("reason") != "apply_outcome_uncertain"
                ]
                mismatches = [
                    {"path": "", "reason": "apply_outcome_uncertain"},
                    *exact_rows[:MAX_MISMATCHES - 1],
                ]
            apply_extent = audit_extent
            executor_uncertain = apply_raised or not isinstance(apply_result, Mapping)
            unstructured_partial = prepared_executor is None \
                and isinstance(apply_result, Mapping) \
                and apply_result.get("partial_apply") is True
            proven_no_mutation = preapply_failure is not None or (
                prepared_executor is not None
                and isinstance(apply_result, Mapping)
                and apply_result.get("code") == "DENIED_APPROVAL_STALE_RERUN_REQUIRED"
                and apply_result.get("partial_apply") is False
            )
            if executor_uncertain:
                apply_extent = "uncertain"
            elif proven_no_mutation:
                apply_extent = "none"
            elif unstructured_partial and audit_extent in ("none", "complete"):
                apply_extent = "partial"
            partial_apply = apply_extent in ("partial", "uncertain")
            code = str(apply_result.get("code")) \
                if isinstance(apply_result, Mapping) and isinstance(apply_result.get("code"), str) \
                else "DENIED_APPROVAL_STALE_RERUN_REQUIRED"
            raise ToolGatewayError(
                code,
                fatal=True,
                status=preapply_failure.status if preapply_failure is not None else "DENIED",
                retryable=preapply_failure.retryable if preapply_failure is not None else False,
                required_action=preapply_failure.required_action if preapply_failure is not None
                else word('runtime.orchestration.required_action.stop_turn_inspect_exact'),
                details={
                    "apply_extent": apply_extent,
                    "partial_apply": partial_apply,
                    "mismatches": mismatches,
                },
            ) from None
        # Sole success path: application and complete post-state audit both passed without mismatches.
        return {
            "applied": True,
            "partial_apply": False,
            "mismatches": [],
            "change_count": len(normalized_approved["changes"]),
            "executor_status": "OK",
        }


__all__ = [
    "ToolGatewayProposalsPart",
]
