"""Pure consumption decisions; storage-marker wiring remains dark until it is ratified."""

from __future__ import annotations

from dataclasses import dataclass


PLAN_TERMINAL_STATUSES = frozenset({"completed", "abandoned"})

PLAN_STORAGE_GAP = (
    "the durable plan execution-started marker is not yet ratified; `scope plan revise` may not call this predicate"
)

FAMILY_PREDICATE_GAPS = {
    "tasks": "task implementation-started semantics are not yet ratified",
    "gotcha": "GOTCHA consumption semantics are not yet ratified",
    "learning": "LEARNING consumption semantics are not yet ratified",
    "learned": "LEARNED consumption semantics are not yet ratified",
    "approvals": "approval decision-consumption semantics are not yet ratified",
    "policies": "policy consumption semantics are not yet ratified",
    "eval_cases": "eval-case freeze marker semantics are not yet ratified",
    "session_note_drafts": "session-note draft consumption semantics are not yet ratified",
    "events": "events are immutable and have no edit predicate",
    "traces": "traces are immutable and have no edit predicate",
    "model_provider_conversations": "model and provider conversation rows are immutable",
    "vectors": "vectors are immutable derived records",
    "ledger": "ledger rows are immutable append-only records",
    "accepted_verifications": "accepted verification rows are immutable",
}


@dataclass(frozen=True, slots=True)
class ConsumptionDecision:
    """One deterministic decision plus any absent-policy gap."""

    family: str
    consumed: bool
    signals: tuple[str, ...]
    gap: str | None


def consumed_state(
    family: str,
    *,
    execution_started: bool | None = None,
    status: str | None = None,
) -> ConsumptionDecision:
    """Return the v1 plan decision or a documented not-consumed stub for another known family."""
    if not isinstance(family, str):
        raise TypeError("family must be a string")
    canonical = family.strip()
    if canonical == "plans":
        if not isinstance(execution_started, bool):
            raise TypeError("plans require an explicit boolean execution_started marker")
        if status is not None and not isinstance(status, str):
            raise TypeError("status must be a string or None")
        signals: list[str] = []
        if execution_started:
            signals.append("execution-started")
        if status in PLAN_TERMINAL_STATUSES:
            signals.append("terminal-status")
        return ConsumptionDecision(
            family=canonical,
            consumed=bool(signals),
            signals=tuple(signals),
            gap=PLAN_STORAGE_GAP,
        )
    if canonical in FAMILY_PREDICATE_GAPS:
        return ConsumptionDecision(
            family=canonical,
            consumed=False,
            signals=(),
            gap=FAMILY_PREDICATE_GAPS[canonical],
        )
    raise ValueError(f"unknown record family: {family!r}")


__all__ = [
    "ConsumptionDecision",
    "FAMILY_PREDICATE_GAPS",
    "PLAN_STORAGE_GAP",
    "PLAN_TERMINAL_STATUSES",
    "consumed_state",
]
