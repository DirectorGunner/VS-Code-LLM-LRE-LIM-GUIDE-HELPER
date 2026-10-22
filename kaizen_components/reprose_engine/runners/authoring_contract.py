#!/usr/bin/env python3
"""The authoring contract, the reply schema, and the local checks both authoring modes share.

File mode sends every span of a document in one request. Span mode sends one span per request and
banks each acceptance. Both ask for the same shape of answer and reject the same defects, so the
prompts, the schema, and the deterministic pre-check live here rather than in either mode.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from kaizen_components.reprose_engine import authoring  # noqa: E402
from kaizen_components.reprose_engine.verification import prelint  # noqa: E402
from kaizen_components.reprose_engine.coordination.patch_validation import unusable_characters  # noqa: E402


def page_run_words() -> int:
    """The run of consecutive shared words at which the page verifier refuses a file, from the author contract.

    The local check measures the same run the same way over a unit's authored spans, so a patch that passes
    locally passes the page check for its run.
    """

    thresholds = authoring.author_contract().get("thresholds")
    value = thresholds.get("verbatim_run_words") if isinstance(thresholds, Mapping) else None
    if type(value) is not int or value < 1:
        raise authoring.ParameterError("author contract thresholds must hold a positive integer verbatim_run_words")
    return value


def _unit_overlap_findings(
    spans: Sequence[Mapping[str, Any]],
    patches: Sequence[Mapping[str, Any]],
    units: Sequence[Mapping[str, Any]] | None,
) -> dict[str, dict[str, Any]]:
    """The VERBATIM_RUN finding of each patched span whose unit retains a prohibited run.

    The run is measured as the page verifier measures it: the unit's authored spans joined in order, a boundary
    where preserved words lie between two of them, adjacency across punctuation alone, at the page limit. A
    packet without units, or a span outside every unit, is measured alone the same way.
    """

    from types import SimpleNamespace
    from kaizen_components.reprose_engine.verification.verbatim_overlap import _model_owned_overlap

    limit = page_run_words()
    patch_map = {str(patch.get("span_id")): patch["replacement_text"] for patch in patches
                 if isinstance(patch.get("replacement_text"), str)}
    groups: list[list[Mapping[str, Any]]] = []
    placed: set[str] = set()
    for unit in units or ():
        parts = [part for part in unit.get("parts") or () if isinstance(part, Mapping)]
        editable = {str(part.get("span_id")) for part in parts if part.get("kind") == "editable"}
        if editable & set(patch_map):
            groups.append(parts)
            placed.update(editable)
    for span in spans:
        span_id = str(span.get("span_id"))
        if span_id in patch_map and span_id not in placed:
            groups.append([{"kind": "editable", "span_id": span_id, "text": str(span.get("text", ""))}])
    found: dict[str, dict[str, Any]] = {}
    for parts in groups:
        text, owned = "", []
        for part in parts:
            piece = str(part.get("text", ""))
            if part.get("kind") == "editable" and str(part.get("span_id")) in patch_map:
                owned.append(SimpleNamespace(kind="prose", editable=True, span_id=str(part.get("span_id")),
                                             start=len(text), end=len(text) + len(piece), text=piece))
            text += piece
        authenticated, overlap = _model_owned_overlap(
            text, {"spans": owned}, patch_map, limit, tuple(span.span_id for span in owned)
        )
        if not authenticated or overlap is None:
            continue
        source_index, candidate_index, words, match_mode = overlap
        finding = {
            "code": "VERBATIM_RUN",
            "detail": f"{len(words)} consecutive shared words over the unit's authored spans (limit {limit})",
            "words": words, "run_length": len(words), "limit": limit, "match_mode": match_mode,
            "source_word_index": source_index, "candidate_word_index": candidate_index,
        }
        for span in owned:
            found[span.span_id] = finding
    return found

PATCH_SCHEMA = json_text({
        "type": "object",
        "properties": {
            "patches": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "span_id": {"type": "string"},
                        "replacement_text": {"type": "string"},
                    },
                    "required": ["span_id", "replacement_text"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["patches"],
        "additionalProperties": False,
    }, separators=(",", ":"))

SYSTEM_PROMPT = "Follow the source-bound authoring contract in the request. Return only the requested JSON."

REPAIR_HEADER = """Your previous replacements were rejected by the deterministic checker.

Rewrite ONLY the spans listed below. Each one names why it failed. Apply the same rules as
before, and this time rebuild each sentence structurally rather than substituting words: change
the clause order, the subject, and the connectives, while keeping every technical token.

Return one patch for EACH span listed below, using the span_id shown.
"""

_REPAIR_CONTEXT_TEXT = {
    "heading": "EARLIER ENGINE ASSESSMENT",
    "stage": "Earlier engine rejection stage: {stage}",
    "scope": (
        "These findings describe the earlier submitted candidate. They have not been "
        "reassessed against the latest replacement."
    ),
    "findings": "earlier engine findings:",
    "guidance": "earlier engine repair guidance:",
    "replacement": "earlier engine-rejected replacement for this span:",
    "unavailable": "The earlier span replacement is unavailable in this repair packet.",
    "local_stage": "Rejection stage: local",
    "local_findings": "latest local findings:",
    "local_replacement": "latest locally rejected replacement:",
}


def _envelope(packet: Mapping[str, Any]) -> Mapping[str, Any]:
    value = packet.get("rejection")
    if (
        isinstance(value, Mapping)
        and value.get("kind") == "reprose-rejection-context"
        and value.get("schema_version") == 1
    ):
        return value
    return {}


def previous_patches(packet: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Return exact prior patch values from an authenticated repair envelope."""

    rows = _envelope(packet).get("previous_patches") or []
    return [dict(row) for row in rows if isinstance(row, Mapping)]


def _finding_text(finding: Any) -> str:
    if not isinstance(finding, Mapping):
        return str(finding)
    code = str(finding.get("code") or "REJECT")
    message = str(finding.get("message") or finding.get("detail") or "")
    details = finding.get("details")
    suffix = "" if not details else f"; details={json_text(details, sort_keys=True)}"
    return f"{code}: {message}{suffix}".strip()


def _dedupe(items: list[Any]) -> list[Any]:
    """Deduplicate presentation values without changing retained rejection evidence."""

    seen: set[str] = set()
    result: list[Any] = []
    for item in items:
        key = (
            json_text(item, sort_keys=True)
            if isinstance(item, Mapping)
            else str(item)
        )
        if key not in seen:
            seen.add(key)
            result.append(item)
    return result


def _guidance(packet: Mapping[str, Any], findings: list[Any]) -> list[str]:
    codes = {
        str(item.get("code") or "REJECT")
        for item in findings
        if isinstance(item, Mapping)
    }
    rows = _envelope(packet).get("guidance") or []
    selected: list[str] = []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        row_codes = {str(code) for code in row.get("finding_codes") or []}
        instruction = row.get("instruction")
        if isinstance(instruction, str) and (not codes or codes & row_codes):
            selected.append(instruction)
    return [str(item) for item in _dedupe(selected)]


_LOCAL_GUIDANCE = {
    "critical-token": (
        "Restore every protected token in its source count and relative order; use the "
        "finding details as the exact lost, added, or reordered token list."
    ),
    "overlap": (
        "Rebuild the reported shared run structurally; keep protected tokens but change "
        "clause order, subject, and connective prose."
    ),
    "meaning": (
        "Match the source's exact negation, modality, qualification, number, direction, and "
        "conditions identified by the finding."
    ),
    "structure": (
        "Restore the exact single-line replacement structure named by the finding. Use "
        "printable ASCII plus characters already present in this span's text, heading or "
        "context; preserve protected characters verbatim without changing unrelated prose."
    ),
    "filler": (
        "Remove the reported repetition while preserving the source meaning and protected "
        "tokens."
    ),
    "identity": "Produce a substantive non-empty rewrite rather than returning the source.",
    "coverage": "Return one replacement for this exact span_id and leave other spans out.",
}


def _local_guidance(findings: Sequence[Mapping[str, Any]]) -> list[str]:
    """Return only the guidance families implicated by local structured findings."""

    families: list[str] = []
    for finding in findings:
        code = str(finding.get("code") or "").upper()
        if "CRITICAL_TOKEN" in code or code == "NUMBER_CHANGED":
            family = "critical-token"
        elif "VERBATIM" in code:
            family = "overlap"
        elif code.startswith(("MODALITY_", "NEGATION_")):
            family = "meaning"
        elif "REPEAT" in code:
            family = "filler"
        elif code in {"NOOP_RISK", "LOCAL_EMPTY", "LOCAL_IDENTICAL"}:
            family = "identity"
        elif code == "LOCAL_PATCH_MISSING":
            family = "coverage"
        else:
            family = "structure"
        if family not in families:
            families.append(family)
    return [_LOCAL_GUIDANCE[family] for family in families]


def repair_defects(
    packet: dict[str, Any],
    spans: list[dict[str, Any]],
    attributed: Mapping[str, list[Any]],
    document_findings: list[Any] | None = None,
) -> list[dict[str, Any]]:
    """Join raw findings and exact previous text to the spans a repair may change."""

    previous = {
        str(row.get("span_id")): str(row.get("replacement_text", ""))
        for row in previous_patches(packet)
    }
    document_rows = list(document_findings or [])
    result: list[dict[str, Any]] = []
    for span in spans:
        span_id = str(span.get("span_id"))
        rows = [*list(attributed.get(span_id) or []), *document_rows]
        if not rows:
            continue
        result.append(
            {
                "span": span,
                "findings": rows,
                "reasons": [_finding_text(item) for item in rows],
                "guidance": _guidance(packet, rows),
                "previous_replacement": previous.get(span_id, ""),
            }
        )
    return result


def attach_repair_context(
    packet: dict[str, Any],
    defects: list[dict[str, Any]],
    attributed: Mapping[str, list[Any]],
    document_findings: list[Any],
) -> list[dict[str, Any]]:
    """Retain the earlier engine assessment separately from the latest local defects."""

    previous_ids = {str(row.get("span_id")) for row in previous_patches(packet)}
    result: list[dict[str, Any]] = []
    for defect in defects:
        local = {**defect, "local_assessment": True} if packet.get("action") == "repair" else defect
        context = repair_defects(packet, [defect["span"]], attributed, document_findings)
        if not context:
            result.append(local)
            continue
        merged = dict(local)
        merged["engine_context"] = {
            **context[0], "stage": _envelope(packet).get("stage") or "unknown",
            "previous_replacement_available": str(defect["span"].get("span_id")) in previous_ids,
        }
        result.append(merged)
    return result


def prompt_text(
    packet: dict[str, Any],
    preamble: str = "",
    complaints: dict[str, list[str]] | None = None,
) -> str:
    """Render the packet as the authoring request sent to one session.

    `complaints` names spans the engine already rejected once and why. They are stated before the
    spans themselves, because a model that reads the complaint first writes the span differently.
    """

    if "authoring_units" in packet:
        from kaizen_components.reprose_engine.runners.unit_requests import render_request

        return render_request(packet, preamble=preamble)
    spans = packet.get("spans") or []
    lines = [
        *([preamble] if preamble else []),
        f"Document: {packet.get('rel')}",
        f"Spans to rewrite: {len(spans)}",
        "",
        "AUTHOR CONTRACT",
        json_text(packet.get("author_contract") or {}, indent=2, sort_keys=True),
        "",
        "ASSIGNED SPANS",
    ]
    if complaints:
        lines[-1:-1] = [
            "THE CHECKER REJECTED YOUR PREVIOUS ANSWER FOR THESE SPANS",
            *(
                f"  {span_id}: "
                + "; ".join(_finding_text(reason) for reason in _dedupe(reasons))
                for span_id, reasons in sorted(complaints.items())
            ),
            "",
            "Rebuild those spans structurally. Change the clause order, the subject, and the",
            "connectives while keeping every technical token. Return every assigned span.",
            "",
        ]
    for index, span in enumerate(spans, start=1):
        lines.append("")
        lines.append(f"--- span {index} of {len(spans)} ---")
        lines.append(f"span_id: {span.get('span_id')}")
        heading = span.get("heading")
        if heading:
            lines.append(f"heading: {heading}")
        context = span.get("context")
        if context:
            lines.append(f"read-only context (not replacement scope): {context}")
        lines.append("source text:")
        lines.append(str(span.get("text", "")))
    lines.append("")
    lines.append(
        f"Return exactly {len(spans)} patches in the listed order, one per span_id above."
    )
    return "\n".join(lines)


def _repair_history_lines(context: Mapping[str, Any]) -> list[str]:
    """Render retained engine evidence without attributing it to a later local candidate."""

    lines = [
        _REPAIR_CONTEXT_TEXT["heading"],
        _REPAIR_CONTEXT_TEXT["stage"].format(stage=context["stage"]),
        _REPAIR_CONTEXT_TEXT["scope"],
        _REPAIR_CONTEXT_TEXT["findings"],
    ]
    for finding in _dedupe(list(context.get("findings") or [])):
        rendered = json_text(finding, sort_keys=True) if isinstance(finding, Mapping) else str(finding)
        lines.append(f"  - {rendered}")
    guidance = _dedupe(list(context.get("guidance") or []))
    if guidance:
        lines.append(_REPAIR_CONTEXT_TEXT["guidance"])
        lines.extend(f"  - {instruction}" for instruction in guidance)
    lines.append(_REPAIR_CONTEXT_TEXT["replacement"])
    lines.append(
        str(context.get("previous_replacement", "")) if context["previous_replacement_available"]
        else _REPAIR_CONTEXT_TEXT["unavailable"]
    )
    lines.append("")
    return lines


def repair_text(
    packet: dict[str, Any],
    defects: list[dict[str, Any]],
    preamble: str = "",
    *,
    whole_file: bool = False,
    document_findings: list[Any] | None = None,
) -> str:
    """Render a follow-up request naming only the spans that must change."""

    if "authoring_units" in packet:
        from kaizen_components.reprose_engine.runners.unit_requests import render_request

        return render_request(packet, defects=defects, preamble=preamble)
    has_local = any(defect.get("local_assessment") or defect.get("engine_context") for defect in defects)
    lines = [
        *([preamble] if preamble else []),
        REPAIR_HEADER,
        *(
            [
                "WHOLE-FILE REPAIR FALLBACK",
                "The checker reported a genuinely document-wide defect, so every span is in",
                "scope for this repair. Return a complete replacement set for this document.",
                "",
            ]
            if whole_file
            else []
        ),
        f"Document: {packet.get('rel')}",
        (
            _REPAIR_CONTEXT_TEXT["local_stage"] if has_local
            else f"Rejection stage: {_envelope(packet).get('stage') or 'unknown'}"
        ),
        f"Spans to repair: {len(defects)}",
        "",
        "AUTHOR CONTRACT",
        json_text(packet.get("author_contract") or {}, indent=2, sort_keys=True),
        "",
        "SPANS TO REPAIR",
    ]
    shown_document = [] if has_local else _dedupe(list(document_findings or []))
    if shown_document:
        lines.extend(["", "DOCUMENT-WIDE FINDINGS"])
        for finding in shown_document:
            lines.append(
                json_text(finding, sort_keys=True)
                if isinstance(finding, Mapping)
                else str(finding)
            )
    for index, defect in enumerate(defects, start=1):
        span = defect["span"]
        lines.append("")
        lines.append(f"--- repair {index} of {len(defects)} ---")
        lines.append(f"span_id: {span.get('span_id')}")
        history = defect.get("engine_context")
        local = defect.get("local_assessment") or history
        if history:
            lines.extend(_repair_history_lines(history))
        lines.append(_REPAIR_CONTEXT_TEXT["local_findings"] if local else "rejected because:")
        structured = [
            item
            for item in _dedupe(list(defect.get("findings") or []))
            if item not in shown_document
        ]
        if structured:
            for finding in structured:
                lines.append(
                    "  - "
                    + (
                        json_text(finding, sort_keys=True)
                        if isinstance(finding, Mapping)
                        else str(finding)
                    )
                )
        elif not shown_document:
            for reason in _dedupe(list(defect.get("reasons") or [])):
                lines.append(f"  - {_finding_text(reason)}")
        else:
            lines.append("  - See the document-wide findings above.")
        guidance = _dedupe(list(defect.get("guidance") or []))
        if guidance:
            lines.append("targeted repair guidance:")
            for instruction in guidance:
                lines.append(f"  - {instruction}")
        heading = span.get("heading")
        if heading:
            lines.append(f"heading: {heading}")
        context = span.get("context")
        if context:
            lines.append(f"read-only context (not replacement scope): {context}")
        lines.append("source text:")
        lines.append(str(span.get("text", "")))
        lines.append(
            _REPAIR_CONTEXT_TEXT["local_replacement"] if local else "previous rejected replacement:"
        )
        lines.append(str(defect.get("previous_replacement", "")))
    lines.append("")
    lines.append(f"Return exactly {len(defects)} patches, one per span_id listed above.")
    return "\n".join(lines)


def engine_defects(
    packet: dict[str, Any], spans: list[dict[str, Any]]
) -> tuple[dict[str, list[Any]], list[Any]]:
    """Split a repair packet's findings into per-span complaints and document-wide ones.

    A finding reads span_id:code:detail. The head names the span when the check knew one, and
    reads "deterministic" when the rejection was a statement about the whole document. Only an
    authoring action carries no findings at all, so an author packet yields nothing here.
    """

    if packet.get("action") != "repair":
        return {}, []
    known = {str(span.get("span_id")): span for span in spans}
    attributed: dict[str, list[Any]] = {}
    unattributed: list[Any] = []
    structured = _envelope(packet).get("findings") or []
    for finding in structured:
        if not isinstance(finding, Mapping):
            unattributed.append(finding)
            continue
        span_ids: list[str] = []
        direct = finding.get("span_id")
        if isinstance(direct, str):
            span_ids.append(direct)
        grouped = finding.get("span_ids")
        if isinstance(grouped, list):
            span_ids.extend(value for value in grouped if isinstance(value, str))
        details = finding.get("details")
        if isinstance(details, Mapping):
            span_ids.extend(
                str(value)
                for value in details.get("span_ids") or []
                if isinstance(value, str)
            )
        targets = list(dict.fromkeys(span_id for span_id in span_ids if span_id in known))
        if targets:
            for span_id in targets:
                attributed.setdefault(span_id, []).append(dict(finding))
        else:
            unattributed.append(dict(finding))
    if structured:
        return attributed, unattributed
    for finding in packet.get("findings") or []:
        text = str(finding)
        head, _, rest = text.partition(":")
        reason = rest.strip(": ") or text
        if head in known:
            attributed.setdefault(head, []).append(reason)
        else:
            unattributed.append(text)
    return attributed, unattributed


def count_refusal(found: Sequence[Mapping[str, Any]], inner: dict[str, int]) -> None:
    """Add the finding codes of one refusal to ``inner``, the running count of what the runner's local checks
    refused before an answer was repaired or given up, which the totals report as inner_codes."""

    for row in found:
        for finding in row.get("findings") or []:
            code = finding.get("code") if isinstance(finding, Mapping) else None
            if code:
                inner[str(code)] = inner.get(str(code), 0) + 1


def defects(
    spans: list[dict[str, Any]],
    patches: list[dict[str, Any]],
    units: Sequence[Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Name every span whose replacement the deterministic checks would reject.

    `units` are the packet's authoring units; a verbatim run is measured over each patched span's unit at the
    page limit, as the page verifier measures it.
    """

    by_id = {str(patch.get("span_id")): patch for patch in patches}
    overlaps = _unit_overlap_findings(spans, patches, units)
    found: list[dict[str, Any]] = []
    for span in spans:
        span_id = str(span.get("span_id"))
        patch = by_id.get(span_id)
        source = str(span.get("text", ""))
        if patch is None:
            missing = {
                "code": "LOCAL_PATCH_MISSING",
                "message": word('runtime.reprose_engine.answer.patch_returned_span'),
            }
            found.append(
                {
                    "span": span,
                    "reasons": [missing["message"]],
                    "findings": [missing],
                    "guidance": _local_guidance([missing]),
                    "previous_replacement": "",
                }
            )
            continue
        replacement = str(patch.get("replacement_text", ""))
        finding_rows: list[dict[str, Any]] = []

        def add(code: str, message: str) -> None:
            finding_rows.append({"code": code, "message": message})

        if not replacement:
            add("LOCAL_EMPTY", "replacement is empty")
        if replacement != replacement.strip():
            add("LOCAL_WHITESPACE", "replacement has leading or trailing whitespace")
        if any(character in replacement for character in "\r\n\t"):
            add("LOCAL_MULTILINE", "replacement contains a newline or tab")
        if replacement == source and span.get("allow_unchanged") is not True:
            add("LOCAL_IDENTICAL", "replacement is identical to the source")
        stray = unusable_characters(replacement, span)
        if stray:
            characters = [f"U+{ord(char):04X}" for char in stray]
            finding_rows.append({
                "code": "LOCAL_CHARACTERS", "characters": characters,
                "message": word('runtime.reprose_engine.answer.replacement_introduces_characters_absent', characters=" ".join(characters)),
            })
        if replacement and replacement != source:
            lint = prelint.lint_span(
                source,
                replacement,
                include_verbatim=False,
                include_fidelity=False,
                # A fragment cannot establish scope across protected inline atoms.
                # The managed submission gate checks negation on the full unit.
                include_negation=False,
            )
            for warning in lint["warnings"]:
                finding_rows.append(dict(warning))
            if span_id in overlaps:
                finding_rows.append(dict(overlaps[span_id]))
            if span_id in overlaps:
                finding_rows.append(dict(overlaps[span_id]))
        if finding_rows:
            found.append(
                {
                    "span": span,
                    "reasons": [_finding_text(row) for row in finding_rows],
                    "findings": finding_rows,
                    "guidance": _local_guidance(finding_rows),
                    "previous_replacement": replacement,
                }
            )
    return found
