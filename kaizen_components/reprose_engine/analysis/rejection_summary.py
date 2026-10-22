"""Aggregate rejection replay rows without changing their occurrence semantics."""

from __future__ import annotations

from collections import Counter
from typing import Any, Iterable, Mapping, Sequence

from kaizen_components.paths import shown_error
from ..campaign.configuration import PipelineError
from ..serialization import canonical_bytes


_FINDING_FIELDS = {
    "still": "still_findings",
    "detail_changed": "detail_changed_findings",
    "cleared": "cleared_findings",
    "new": "new_findings",
    "unclassified_current": "unclassified_current_findings",
    "unclassified_downstream": "unclassified_downstream_findings",
}
_AUTHENTICATED_EVIDENCE = frozenset({"authenticated-v2", "authenticated-v3"})
_MAX_FINDING_CODE = 128


class AcceptedVerifierError(PipelineError):
    """Current accepted replay failed after prelint produced valid findings."""

    def __init__(
        self, message: str, prelint_findings: Sequence[Mapping[str, Any]]
    ) -> None:
        super().__init__(message)
        self.prelint_findings = tuple(dict(item) for item in prelint_findings)


def is_printable_machine_code(value: Any) -> bool:
    """Accept bounded single-line ASCII codes, including namespace colons."""

    return (
        type(value) is str
        and 0 < len(value) <= _MAX_FINDING_CODE
        and value.isascii()
        and value.isprintable()
        and not any(character.isspace() for character in value)
    )


def finding_rows(findings: Iterable[Any]) -> list[dict[str, Any]]:
    """Copy every mapping row in source order for raw audit output."""

    return [dict(item) for item in findings if isinstance(item, Mapping)]


def current_finding_rows(
    findings: Iterable[Any], *, source: str
) -> list[dict[str, Any]]:
    """Reject malformed current-tool findings before replay can accept them."""

    try:
        raw = list(findings)
    except (AttributeError, KeyError, TypeError, UnicodeError, ValueError) as exc:
        raise PipelineError(f"current {source} findings are malformed: {shown_error(exc)}") from exc
    rows = finding_rows(raw)
    if len(rows) != len(raw):
        raise PipelineError(f"current {source} findings contain a non-object row")
    for index, row in enumerate(rows):
        code = row.get("code")
        if not is_printable_machine_code(code):
            raise PipelineError(f"current {source} finding {index} has an invalid code")
        try:
            canonical_bytes(row)
        except (TypeError, UnicodeError, ValueError) as exc:
            raise PipelineError(
                f"current {source} finding {index} is not canonical structured data"
            ) from exc
    return rows


def finding_key(item: Mapping[str, Any]) -> str:
    return f"{item.get('span_id') or 'deterministic'}:{item.get('code')}"


def finding_keys(findings: Iterable[Mapping[str, Any]]) -> list[str]:
    """Return compatibility keys without changing the structured audit rows."""

    return [
        finding_key(item)
        for item in finding_rows(findings)
        if is_printable_machine_code(item.get("code"))
    ]


def recorded_tool_hashes(record: Mapping[str, Any]) -> dict[str, str]:
    """Retain the exact recorded parser/verifier pair when present."""

    tools = record.get("tool_hashes")
    if not isinstance(tools, Mapping):
        return {}
    parser, verifier = tools.get("parser"), tools.get("verifier")
    return {"parser": parser, "verifier": verifier} if type(parser) is str and type(verifier) is str else {}


def tool_evidence_status(record: Mapping[str, Any], campaign: Any) -> str:
    """Classify a pair against configured and explicitly declared former pins."""

    pair = recorded_tool_hashes(record)
    if not pair:
        return "unavailable"
    raw = getattr(campaign, "raw", {})
    configured = (
        {
            "parser": raw.get("parser_sha256"),
            "verifier": raw.get("verifier_sha256"),
        }
        if isinstance(raw, Mapping)
        else {}
    )
    if pair == configured:
        return "configured"
    declared = raw.get("superseded_tool_hashes", ()) if isinstance(raw, Mapping) else ()
    if any(
        pair == dict(former)
        for former in declared
        if isinstance(former, Mapping)
    ):
        return "superseded"
    return "unknown"


def has_authenticated_evidence(record: Mapping[str, Any], campaign: Any) -> bool:
    """Require authenticated schema evidence made by an accepted tool pair."""

    return (
        record.get("authenticated") is True
        and record.get("evidence_status") in _AUTHENTICATED_EVIDENCE
        and tool_evidence_status(record, campaign) in {"configured", "superseded"}
    )


def failed_record_replay(
    row: dict[str, Any],
    exc: BaseException,
    *,
    error_stage: str,
    prelint_findings: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Keep validated findings while making an incomplete replay fail closed."""

    prelint_rows = [dict(item) for item in prelint_findings]
    row.update({
        "error": str(exc),
        "error_stage": error_stage,
        "comparison_available": False,
        "comparison_reason": f"current {error_stage} findings unavailable",
        "prelint_findings": prelint_rows,
        "verifier_findings": [],
        "still_findings": [],
        "detail_changed_findings": [],
        "cleared_findings": [],
        "new_findings": [],
        "unclassified_current_findings": prelint_rows,
        "unclassified_downstream_findings": [],
        "prelint": finding_keys(prelint_rows),
        "verifier": [],
        "still": [],
        "detail_changed": [],
        "cleared": [],
        "new": [],
        "unclassified_current": finding_keys(prelint_rows),
        "unclassified_downstream": [],
    })
    return row


def _code(item: Any, *, detail_changed: bool) -> str | None:
    if detail_changed and isinstance(item, Mapping):
        item = item.get("recorded")
    if not isinstance(item, Mapping):
        return None
    code = item.get("code")
    return code if is_printable_machine_code(code) else None


def summarise_rejection_rows(
    rows: Sequence[Mapping[str, Any]], *, record_issue_count: int
) -> dict[str, Any]:
    """Count valid eligible records, stage-complete replays, coverage gaps, and errors.

    Record-read issues are errors outside the eligible population; retained raw error text
    on a typed unreplayable row remains compatible without making it an execution failure.
    """

    counters = {field: Counter() for field in _FINDING_FIELDS}
    evidence: Counter[str] = Counter()
    tool_evidence: Counter[str] = Counter()
    for row in rows:
        for field, counter in counters.items():
            codes = (
                _code(item, detail_changed=field == "detail_changed")
                for item in row.get(_FINDING_FIELDS[field], ())
            )
            counter.update(code for code in codes if code is not None)
        evidence.update((str(row["evidence_status"]),))
        tool_evidence.update((str(row["tool_evidence_status"]),))
    finding_counts = {
        f"{field}_by_code": dict(sorted(counter.items()))
        for field, counter in counters.items()
    }
    return {
        "records": len(rows),
        "eligible": len(rows),
        "replayed": sum(1 for row in rows if "error" not in row
                        and row.get("replay_status") != "unreplayable"),
        "unreplayable": sum(1 for row in rows if row.get("replay_status") == "unreplayable"),
        "errors": sum(1 for row in rows if "error" in row
                      and row.get("replay_status") != "unreplayable") + record_issue_count,
        "recovered": sum(1 for row in rows if row.get("replay_status") == "recovered"
                         and "error" not in row),
        "current_passed": sum(1 for row in rows if row.get("current_verification_status") == "passed"
                              and "error" not in row),
        "current_blocked": sum(1 for row in rows if row.get("current_verification_status") == "blocked"
                               and "error" not in row),
        "would_accept": sum(1 for row in rows if row.get("would_accept") and "error" not in row
                            and row.get("replay_status") != "unreplayable"),
        "comparison_unavailable": sum(
            1 for row in rows if row.get("comparison_available") is False
        ),
        "unauthenticated_evidence": sum(
            1 for row in rows if row.get("authenticated_evidence") is False
        ),
        "evidence_by_status": dict(sorted(evidence.items())),
        "tool_evidence_by_status": dict(sorted(tool_evidence.items())),
        **finding_counts,
    }


__all__ = (
    "AcceptedVerifierError",
    "current_finding_rows",
    "failed_record_replay",
    "finding_key",
    "finding_keys",
    "finding_rows",
    "has_authenticated_evidence",
    "is_printable_machine_code",
    "recorded_tool_hashes",
    "summarise_rejection_rows",
    "tool_evidence_status",
)
