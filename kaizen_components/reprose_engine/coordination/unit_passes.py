"""Two passes over a file's authoring units.

Pass one judges every unit of a file from one whole-file verification: a unit no finding names is accepted with its
patches, a unit a finding names is flagged with the finding, and nothing is retried. Pass two claims the file again
behind every fresh file, answers the flagged units alone, and judges the whole file again: a unit refused with the
codes of its previous refusal is a dead end and is set aside, the rest repair again within the claim up to the
attempt limit, and the file finishes when every unit is accepted. A finding no unit holds is file-level and is judged
as the whole file, as before the passes.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping, Sequence

from ..analysis.rejection_retention import rejection_envelope
from ..campaign import configuration
from ..database import units

PASS_TWO = units.PASS_TWO
# The verification stage a pass-two packet names when the file's pass-one record does not.
DEFAULT_STAGE = "verifier"


def pass_of(record: Any) -> int:
    """The pass a task's claim runs: 2 when its detail names pass two, else 1."""

    detail = getattr(record, "detail", None)
    return PASS_TWO if isinstance(detail, Mapping) and detail.get("pass") == PASS_TWO else 1


def pass_one_stage(record: Any) -> str:
    """The stage of the refusal that flagged a file in pass one, as its detail recorded it."""

    detail = getattr(record, "detail", None)
    pass_one = detail.get("pass_one") if isinstance(detail, Mapping) else None
    stage = pass_one.get("stage") if isinstance(pass_one, Mapping) else None
    return stage if isinstance(stage, str) and stage else DEFAULT_STAGE


def unit_index(packet: Mapping[str, Any]) -> tuple[list[Mapping[str, Any]], dict[str, str]]:
    """The packet's units in file order, and the unit id of each editable span."""

    listed = [unit for unit in packet.get("authoring_units") or () if isinstance(unit, Mapping)]
    by_span: dict[str, str] = {}
    for unit in listed:
        for part in unit.get("parts") or ():
            if isinstance(part, Mapping) and part.get("kind") == "editable" and isinstance(part.get("span_id"), str):
                by_span[part["span_id"]] = str(unit.get("unit_id"))
    return listed, by_span


def _editable_spans(unit: Mapping[str, Any]) -> list[str]:
    return [part["span_id"] for part in unit.get("parts") or ()
            if isinstance(part, Mapping) and part.get("kind") == "editable" and isinstance(part.get("span_id"), str)]


def unit_verdicts(
    packet: Mapping[str, Any], patches: Sequence[Mapping[str, Any]], findings: Iterable[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], list[Mapping[str, Any]]]:
    """Judge each unit of the packet from the structured findings of one whole-file verification: a unit no finding
    names is accepted with its patches, a unit a finding names is flagged with its codes, findings and refused
    patches. The second value is the findings no unit holds, which are file-level. A packet without units gives no
    rows and every finding as file-level."""

    listed, by_span = unit_index(packet)
    if not listed:
        return [], [finding for finding in findings if isinstance(finding, Mapping)]
    by_patch_span = {patch.get("span_id"): dict(patch) for patch in patches if isinstance(patch, Mapping)}
    named: dict[str, list[dict[str, Any]]] = {}
    remainder: list[Mapping[str, Any]] = []
    for finding in findings:
        if not isinstance(finding, Mapping):
            continue
        span_id = finding.get("span_id")
        unit_id = by_span.get(span_id) if isinstance(span_id, str) else None
        if unit_id is None:
            remainder.append(finding)
        else:
            named.setdefault(unit_id, []).append(dict(finding))
    rows: list[dict[str, Any]] = []
    for position, unit in enumerate(listed):
        unit_id = str(unit.get("unit_id"))
        found = named.get(unit_id, [])
        codes: list[str] = []
        for finding in found:
            code = str(finding.get("code") or "REJECT")
            if code not in codes:
                codes.append(code)
        rows.append({
            "unit_id": unit_id, "position": position, "state": "flagged" if found else "accepted", "pass_number": 1,
            "attempts": 0, "codes": codes, "findings": found,
            "patches": [by_patch_span[span_id] for span_id in _editable_spans(unit) if span_id in by_patch_span],
        })
    return rows, remainder


def settle(
    rows: Iterable[Mapping[str, Any]], previous: Mapping[str, Mapping[str, Any]], *, pass_number: int,
    answered: set[str] | None, final: bool,
) -> list[dict[str, Any]]:
    """The rows after one answer, against the stored rows of the file: attempts count the answered units (all of
    them when ``answered`` is None); a unit answered and refused with the codes of its previous refusal is a dead end
    and is set aside, as is every flagged unit when the claim's attempts are spent (``final``); a unit set aside
    before and not answered now keeps that state."""

    settled: list[dict[str, Any]] = []
    for row in rows:
        before = previous.get(row["unit_id"])
        was_answered = answered is None or row["unit_id"] in answered
        attempts = (int(before["attempts"]) if before is not None else 0) + (1 if was_answered else 0)
        state = row["state"]
        if before is not None and before["state"] == "set_aside" and not was_answered:
            state = "set_aside"
        elif state == "flagged":
            repeated = (was_answered and before is not None and before["state"] != "accepted"
                        and bool(before["codes"]) and sorted(before["codes"]) == sorted(row["codes"]))
            if repeated or final:
                state = "set_aside"
        settled.append({**row, "state": state, "pass_number": pass_number, "attempts": attempts})
    return settled


def summary(rows: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    """How many units each state holds."""

    counted = {state: 0 for state in units.STATES}
    for row in rows:
        counted[row["state"]] += 1
    return counted


def merged_patches(packet: Mapping[str, Any], rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Every span's patch in the packet's span order, from the rows: the accepted ones and the latest refused ones."""

    by_span: dict[Any, dict[str, Any]] = {}
    for row in rows:
        for patch in row.get("patches") or ():
            if isinstance(patch, Mapping):
                by_span[patch.get("span_id")] = dict(patch)
    return [by_span[span["span_id"]] for span in packet.get("spans") or ()
            if isinstance(span, Mapping) and span.get("span_id") in by_span]


def findings_of(rows: Iterable[Mapping[str, Any]], states: Iterable[str] = ("flagged",)) -> list[dict[str, Any]]:
    """The structured findings of the rows in the given states, in file order."""

    chosen = set(states)
    return [dict(finding) for row in rows if row["state"] in chosen for finding in row.get("findings") or ()]


def pass_two_packet(packet: Mapping[str, Any], rows: Sequence[Mapping[str, Any]], *, stage: str) -> dict[str, Any]:
    """The repair packet of a pass-two claim: the file's packet with the repair action, the flagged units' findings,
    and the envelope the runner's repair path reads, whose previous patches are every unit's latest ones so that the
    runner answers the flagged units alone and returns the merged list."""

    flagged = [row for row in rows if row["state"] == "flagged"]
    if not flagged:
        raise configuration.PipelineError("pass two has no flagged unit to answer")
    findings = findings_of(flagged)
    envelope = rejection_envelope(stage=stage, patches=merged_patches(packet, rows), findings=findings)
    return {
        **{key: value for key, value in packet.items() if key not in {"rejection", "_pending_rejection"}},
        "action": "repair",
        "findings": configuration.render_findings(findings),
        "rejection": envelope,
    }


__all__ = (
    "DEFAULT_STAGE",
    "PASS_TWO",
    "findings_of",
    "merged_patches",
    "pass_of",
    "pass_one_stage",
    "pass_two_packet",
    "settle",
    "summary",
    "unit_index",
    "unit_verdicts",
)
