"""Check every prose span and every logical prose unit a submission may have authored."""

from __future__ import annotations

from kaizen_components.language_text import word
from .critical_tokens import _critical_text_findings
from .critical_tokens import critical_token_delta
from .critical_tokens import _markdown_span_findings
from .encoding_checks import _encoding_findings
from .filler_checks import _filler_findings
from .filler_checks import _filler_text_findings
from .finding_text import text as finding_text
from .meaning_checks import meaning_findings
from .prose_units import _logical_prose_units
from .prose_punctuation import prose_parenthesis_delta
from .text_signature_spans import _is_exact_api_navigation_breadcrumb
from .text_signatures import _is_flattened_functional_code
from .verbatim_overlap import _model_owned_overlap
from .verbatim_overlap import _verbatim_overlap
from .verdicts import Finding
from .verdicts import VerificationPolicy
from .verdicts import _SpanView
from .verdicts import _exact_text_equal
from .verdicts import _finding
from collections.abc import Mapping
from collections.abc import Sequence
from collections.abc import Callable


_NUMERIC_KINDS = frozenset(
    {"numeric_literal", "version", "numeric_composite", "ordinal_numeric",
     "alphanumeric_technical", "numeric_unit", "user_defined_literal"}
)


class SpanAuthorityError(ValueError):
    """Well-formed patch rows name a different ordered source-span authority."""

    def __init__(self, expected: Sequence[str], actual: Sequence[str]) -> None:
        super().__init__("prepared source and patches do not have identical span authority")
        self.details = {"expected_span_ids": list(expected), "actual_span_ids": list(actual)}


def _prelint_fidelity_findings(source: str, candidate: str) -> list[dict]:
    """Return structured critical, numeric, ordering, and default fidelity findings."""

    delta = critical_token_delta(source, candidate)
    lost_numbers = [row for row in delta["lost"] if row["kind"] in _NUMERIC_KINDS]
    added_numbers = [row for row in delta["added"] if row["kind"] in _NUMERIC_KINDS]
    findings: list[dict] = []
    if lost_numbers or added_numbers:
        findings.append({
            "code": "NUMBER_CHANGED",
            "detail": word('runtime.reprose_engine.answer.replacement_changes_protected_numeric'),
            "lost": lost_numbers,
            "added": added_numbers,
        })
    lost = [row for row in delta["lost"] if row["kind"] not in _NUMERIC_KINDS]
    added = [row for row in delta["added"] if row["kind"] not in _NUMERIC_KINDS]
    if lost:
        findings.append({
            "code": "CRITICAL_TOKEN_LOST",
            "detail": word('runtime.reprose_engine.answer.replacement_loses_protected_tokens'),
            "tokens": lost,
        })
    if added:
        findings.append({
            "code": "CRITICAL_TOKEN_ADDED",
            "detail": word('runtime.reprose_engine.answer.replacement_adds_protected_tokens'),
            "tokens": added,
        })
    if delta["order_changed"] and not delta["lost"] and not delta["added"]:
        findings.append({
            "code": "CRITICAL_TOKEN_ORDER",
            "detail": word('runtime.reprose_engine.answer.replacement_reorders_protected_tokens'),
            "source": delta["source_common"],
            "candidate": delta["candidate_common"],
        })
    defaults = delta["default_concepts"]
    if defaults["changed"]:
        findings.append({
            "code": "DEFAULT_CONCEPT_CHANGED",
            "detail": word('runtime.reprose_engine.answer.replacement_changes_default_behavior'),
            **defaults,
        })
    return findings


def _submission_prelint(
    prepared: object,
    patches: Sequence[Mapping[str, str]],
    span_linter: Callable[[str, str], Mapping[str, Sequence[Mapping[str, object]]]],
    unit_linter: Callable[[str, str], Mapping[str, Sequence[Mapping[str, object]]]],
) -> dict[str, list[dict]]:
    """Lint authenticated spans locally, then compare each reconstructed unit once."""

    document = getattr(prepared, "document", None)
    required = tuple(getattr(prepared, "required_spans", ()))
    expected = tuple(span_id for span in required if type(span_id := getattr(span, "span_id", None)) is str and span_id)
    if document is None or len(expected) != len(required):
        raise ValueError("prepared source and patches do not have identical span authority")
    if len(set(expected)) != len(expected):
        raise ValueError("prepared source span authority contains duplicate IDs")
    if any(
        not isinstance(patch, Mapping) or set(patch) != {"span_id", "replacement_text"}
        or type(patch.get("span_id")) is not str or not patch["span_id"]
        or type(patch.get("replacement_text")) is not str or not patch["replacement_text"]
        for patch in patches
    ):
        raise ValueError("patch rows must have valid schema and nonempty string values")
    actual = tuple(patch["span_id"] for patch in patches)
    if len(set(actual)) != len(actual):
        raise ValueError("patch rows must have unique span IDs")
    if expected != actual:
        raise SpanAuthorityError(expected, actual)
    warnings: list[dict] = []
    notes: list[dict] = []
    patch_map = {str(patch["span_id"]): str(patch["replacement_text"]) for patch in patches}
    from ..classification.authoring_units import unchanged_parts

    allowed_unchanged = unchanged_parts(document)
    for span in required:
        if span.span_id in allowed_unchanged and patch_map[span.span_id] == span.text:
            continue
        result = span_linter(span.text, patch_map[span.span_id])
        warnings.extend({"span_id": span.span_id, **dict(row)} for row in result["warnings"])
        notes.extend({"span_id": span.span_id, **dict(row)} for row in result["notes"])
    for unit in _logical_prose_units(document.spans, patch_map, document.text):
        if not any(span_id in patch_map for span_id in unit["span_ids"]):
            continue
        context = {
            "span_id": unit["span_ids"][0],
            "span_ids": unit["span_ids"],
            "line_index": unit["line_index"],
            "cell_index": unit["cell_index"],
            "source_raw": unit["source_raw"],
            "candidate_raw": unit["candidate_raw"],
        }
        result = unit_linter(unit["source_raw"], unit["candidate_raw"])
        warnings.extend({**context, **dict(row)} for row in result["warnings"])
        notes.extend({**context, **dict(row)} for row in result["notes"])
        punctuation = prose_parenthesis_delta(unit["source_raw"], unit["candidate_raw"])
        if not punctuation["assessed"] and not _exact_text_equal(unit["source_raw"], unit["candidate_raw"]):
            notes.append({**context, "code": "PUNCTUATION_UNASSESSED",
                          "detail": finding_text("punctuation_unassessed"),
                          **punctuation})
        elif punctuation["blocking"]:
            warnings.append({**context, "code": "UNMATCHED_PROSE_PARENTHESIS",
                             "detail": finding_text("punctuation_unmatched_closing"),
                             **punctuation})
        warnings.extend({**context, **row} for row in _prelint_fidelity_findings(
            unit["source_raw"], unit["candidate_raw"]
        ))
    return {"warnings": warnings, "notes": notes}


def _prose_findings(
    prose_spans: Sequence[_SpanView],
    spans: Sequence[_SpanView],
    patch_map: Mapping[str, str],
    document_text: str,
    effective_policy: VerificationPolicy,
    required_span_ids: tuple[str, ...] | None,
) -> tuple[list[Finding], list[Finding]]:
    """Return blockers and review evidence for authored spans and logical units: the meaning differences of a
    patched unit, which no declared equivalence resolved, are review evidence against the file, never blockers."""

    blocking: list[Finding] = []
    review: list[Finding] = []
    # Span-level checks use pristine source ownership, never candidate parsing.
    for span in prose_spans:
        candidate_text = patch_map.get(span.span_id, span.text)
        blocking.extend(
            _encoding_findings(span, candidate_text, effective_policy)
        )
        blocking.extend(_markdown_span_findings(span, candidate_text))
        # Filler and originality checks police authored output. An unpatched span's
        # candidate text is the pristine source, which carries no author liability.
        if span.span_id in patch_map and not (
            _is_flattened_functional_code(span.text)
            and _exact_text_equal(span.text, candidate_text)
        ):
            blocking.extend(
                _filler_findings(span, candidate_text, effective_policy)
            )

    for unit in _logical_prose_units(spans, patch_map, document_text):
        # A unit holding no patched span is byte-identical to pristine source by
        # construction, so nothing in it is author output and unit-level originality
        # and fidelity checks do not apply.
        if not any(span_id in patch_map for span_id in unit["span_ids"]):
            continue
        punctuation = prose_parenthesis_delta(unit["source_raw"], unit["candidate_raw"])
        if not punctuation["assessed"] and not _exact_text_equal(unit["source_raw"], unit["candidate_raw"]):
            review.append(Finding(
                category="MD", code="MD_PUNCTUATION_UNASSESSED",
                message=finding_text("punctuation_unassessed"), blocking=False,
                span_id=unit["span_ids"][0],
                details={"span_ids": unit["span_ids"], "line_index": unit["line_index"],
                         "cell_index": unit["cell_index"], "source_raw": unit["source_raw"],
                         "candidate_raw": unit["candidate_raw"], "punctuation": punctuation},
            ))
        elif punctuation["blocking"]:
            blocking.append(_finding(
                "MD", "MD_UNMATCHED_PROSE_PARENTHESIS",
                finding_text("punctuation_unmatched_closing"),
                span_id=unit["span_ids"][0], span_ids=unit["span_ids"],
                line_index=unit["line_index"], cell_index=unit["cell_index"],
                source_raw=unit["source_raw"], candidate_raw=unit["candidate_raw"],
                punctuation=punctuation,
            ))
        if _is_exact_api_navigation_breadcrumb(unit["source_raw"]):
            if not _exact_text_equal(unit["source_raw"], unit["candidate_raw"]):
                blocking.append(
                    _finding(
                        "FID",
                        "FID_FUNCTIONAL_NAVIGATION_PATCH",
                        "An API navigation breadcrumb line must remain byte-exact.",
                        span_id=unit["span_ids"][0],
                        span_ids=unit["span_ids"],
                        line_index=unit["line_index"],
                        cell_index=unit["cell_index"],
                    )
                )
            continue
        if _is_flattened_functional_code(unit["source_raw"]):
            if not _exact_text_equal(unit["source_raw"], unit["candidate_raw"]):
                blocking.append(
                    _finding(
                        "FID",
                        "FID_FUNCTIONAL_CODE_PATCH",
                        "A flattened source declaration must remain byte-exact.",
                        span_id=unit["span_ids"][0],
                        span_ids=unit["span_ids"],
                        line_index=unit["line_index"],
                        cell_index=unit["cell_index"],
                    )
                )
            continue
        full_overlap = _verbatim_overlap(
            unit["source"], unit["candidate"], effective_policy.verbatim_run_words
        )
        authenticated, owned_overlap = _model_owned_overlap(
            document_text,
            unit,
            patch_map,
            effective_policy.verbatim_run_words,
            required_span_ids,
        )
        # Required-span authentication lets originality measure author output alone.
        # Without it, preserve the full-unit result so missing authority fails closed.
        overlap = owned_overlap if authenticated else full_overlap
        if overlap is not None:
            source_index, candidate_index, words, match_mode = overlap
            blocking.append(
                _finding(
                    "FID",
                    "FID_VERBATIM_OVERLAP",
                    "Candidate retains a prohibited logical source-prose word run.",
                    span_id=unit["span_ids"][0],
                    words=words,
                    source_word_index=source_index,
                    candidate_word_index=candidate_index,
                    run_length=effective_policy.verbatim_run_words,
                    match_mode=match_mode,
                    span_ids=unit["span_ids"],
                    line_index=unit["line_index"],
                    cell_index=unit["cell_index"],
                )
            )
        blocking.extend(
            _critical_text_findings(
                unit["source_raw"],
                unit["candidate_raw"],
                span_id=unit["span_ids"][0],
                span_ids=unit["span_ids"],
                line_index=unit["line_index"],
                cell_index=unit["cell_index"],
            )
        )
        for found in meaning_findings(unit["source_raw"], unit["candidate_raw"]):
            review.append(Finding(
                category="SEM", code=str(found["code"]), message=str(found["detail"]), blocking=False,
                span_id=unit["span_ids"][0],
                details={**{key: value for key, value in found.items() if key not in {"code", "detail"}},
                         "span_ids": unit["span_ids"], "line_index": unit["line_index"],
                         "cell_index": unit["cell_index"], "source_raw": unit["source_raw"],
                         "candidate_raw": unit["candidate_raw"]},
            ))
        if len(unit["span_ids"]) > 1:
            blocking.extend(
                _filler_text_findings(
                    unit["candidate_prose"],
                    effective_policy,
                    source=unit["source_prose"],
                    adjacency_text=unit["filler_text"],
                    span_id=unit["span_ids"][0],
                    span_ids=unit["span_ids"],
                    line_index=unit["line_index"],
                    cell_index=unit["cell_index"],
                )
            )

    return blocking, review
