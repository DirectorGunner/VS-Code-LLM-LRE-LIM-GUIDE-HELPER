"""Collect the tokens a rewrite must preserve verbatim and report any that changed."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any
from .call_context import (
    arithmetic_ranges, has_noun_context, is_default_clause, is_explanatory_argument,
    is_numeric_legend, is_parenthetical_reference, is_reference_prose,
)
from .default_concepts import default_concept_counts
from .cpp_patterns import (
    _CPP_PREFIXED_QUOTED_LITERAL_RE,
    _CPP_RAW_LITERAL_RE,
    _CPP_SCALAR_RE,
    _CPP_USER_DEFINED_LITERAL_RE,
    _HEX_FLOAT_RE,
    _HTML_ENTITY_RE,
    _OPERATOR_SIGNATURE_RE,
    _OPERATOR_SYMBOL_RE,
    _QUOTED_LITERAL_RE,
    _SINGLE_OPERATOR_RE,
    _UNICODE_OPERATOR_RE,
)
from .doxygen_claims import _doxygen_argument_claims
from .markdown_patterns import (
    _AUTOLINK_RE,
    _BARE_URL_RE,
    _COLON_NUMERIC_RE,
    _COMMAND_SWITCH_RE,
    _COMPACT_ALPHANUMERIC_RE,
    _DEFAULT_LITERAL_RE,
    _HTML_CODE_ELEMENT_RE,
    _INLINE_CODE_RE,
    _INLINE_LINK_RE,
    _NUMBER_UNIT_RE,
    _ORDINAL_NUMERIC_RE,
    _PATH_RE,
    _QUALIFIED_IDENTIFIER_RE,
    _RAW_HTML_CODE_RE,
    _REFERENCE_DEFINITION_RE,
    _REFERENCE_LINK_RE,
    _SHORTCUT_REFERENCE_RE,
    _VERSION_RE,
)
from .prose_forms import (
    _CONTEXT_FORM_KEYS,
    _context_forms,
    _is_obvious_prose_sentence_join,
    _is_prose_abbreviation,
)
from .prose_patterns import (
    _CALL_IDENTIFIER_RE,
    _CPP_LITERAL_RE,
    _DOCUMENTATION_COMMAND_RE,
    _DOCUMENTATION_TAG_RE,
    _DOXYGEN_CONTROL_RE,
    _PREFIXED_IDENTIFIER_RE,
    _SPACED_CALL_CANDIDATE_RE,
    _SPACED_CALL_CUE_RE,
    _SPACED_CALL_TECHNICAL_ARGUMENT_RE,
    _TECH_IDENTIFIER_RE,
    _UPPER_TECH_TOKEN_RE,
)
from .structure_checks import _structure_findings
from .text_signatures import _is_narrative_operator_parenthetical
from .text_signature_spans import _matching_parenthesis, _visible_markdown_text
from .unicode_security import _unescaped_pipe_count
from .verdicts import Finding, _CriticalToken, _SpanView, _finding
if TYPE_CHECKING:
    from ..classification.catalog import CatalogPattern


def _markdown_span_findings(span: _SpanView, candidate: str) -> list[Finding]:
    findings: list[Finding] = []
    source_breaks = re.findall(r"\r\n|\r|\n", span.text)
    candidate_breaks = re.findall(r"\r\n|\r|\n", candidate)
    if source_breaks != candidate_breaks:
        findings.append(
            _finding(
                "MD",
                "MD_LINE_BREAK_DRIFT",
                "A prose patch may not add, remove, or change line endings.",
                span_id=span.span_id,
                source=source_breaks,
                candidate=candidate_breaks,
            )
        )
    findings.extend(_structure_findings(span.text, candidate, span_id=span.span_id))
    source_pipes = _unescaped_pipe_count(span.text)
    candidate_pipes = _unescaped_pipe_count(candidate)
    if "|" in candidate:
        findings.append(
            _finding(
                "MD",
                "MD_TABLE_DELIMITER_DRIFT",
                "A prose patch contains a forbidden table delimiter.",
                span_id=span.span_id,
                source_count=source_pipes,
                candidate_count=candidate_pipes,
            )
        )
    inline_markers = ("`", "**", "__", "~~", "<!--", "-->", "](", "![", "\\(", "\\[")
    added_markers = [
        marker
        for marker in inline_markers
        if candidate.count(marker) > span.text.count(marker)
    ]
    if added_markers:
        findings.append(
            _finding(
                "MD",
                "MD_INLINE_STRUCTURE_DRIFT",
                "A prose patch introduces inline Markdown structure.",
                span_id=span.span_id,
                markers=added_markers,
            )
        )
    return findings


def _critical_token_findings(span: _SpanView, candidate: str) -> list[Finding]:
    return _critical_text_findings(
        span.text,
        candidate,
        span_id=span.span_id,
    )


def _selected_token_rows(
    tokens: Sequence[_CriticalToken], counts: Counter[tuple[str, str]]
) -> list[dict[str, Any]]:
    remaining = counts.copy()
    rows: list[dict[str, Any]] = []
    for token in tokens:
        if remaining[token.key] <= 0:
            continue
        rows.append(
            {
                "kind": token.kind,
                "value": token.value,
                "start": token.start,
                "end": token.end,
            }
        )
        remaining[token.key] -= 1
    return rows


def critical_token_delta(source: str, candidate: str) -> dict[str, Any]:
    """Return the complete, ordered protected-token difference between two texts."""

    source_tokens = _critical_tokens(source)
    candidate_tokens = _critical_tokens(candidate)
    source_defaults, candidate_defaults = default_concept_counts(source, candidate)
    source_counter = Counter(token.key for token in source_tokens)
    candidate_counter = Counter(token.key for token in candidate_tokens)
    common = source_counter & candidate_counter
    source_common = _selected_token_rows(source_tokens, common)
    candidate_common = _selected_token_rows(candidate_tokens, common)
    lost = source_counter - candidate_counter
    added = candidate_counter - source_counter
    if any(key in _CONTEXT_FORM_KEYS for key in (*lost, *added)):
        source_claimed, source_unclaimed = _context_forms(source, source_tokens)
        candidate_claimed, candidate_unclaimed = _context_forms(candidate, candidate_tokens)
        lost -= lost & source_claimed & candidate_unclaimed
        added -= added & candidate_claimed & source_unclaimed
    return {
        "schema_version": 2,
        "source": _selected_token_rows(source_tokens, source_counter),
        "candidate": _selected_token_rows(candidate_tokens, candidate_counter),
        "lost": _selected_token_rows(source_tokens, lost),
        "added": _selected_token_rows(candidate_tokens, added),
        "source_common": source_common,
        "candidate_common": candidate_common,
        "order_changed": [
            (row["kind"], row["value"]) for row in source_common
        ]
        != [(row["kind"], row["value"]) for row in candidate_common],
        "default_concepts": {
            "source_count": source_defaults,
            "candidate_count": candidate_defaults,
            "changed": source_defaults != candidate_defaults,
        },
    }


def _critical_text_findings(
    source: str,
    candidate: str,
    *,
    span_id: str,
    span_ids: Sequence[str] | None = None,
    line_index: int | None = None,
    cell_index: int | None = None,
) -> list[Finding]:
    delta = critical_token_delta(source, candidate)
    findings: list[Finding] = []
    context: dict[str, Any] = {}
    if span_ids is not None:
        context["span_ids"] = list(span_ids)
    if line_index is not None:
        context["line_index"] = line_index
    if cell_index is not None:
        context["cell_index"] = cell_index
    lost = [(row["kind"], row["value"]) for row in delta["lost"]]
    added = [(row["kind"], row["value"]) for row in delta["added"]]
    if lost:
        findings.append(
            _finding(
                "FID",
                "FID_CRITICAL_TOKEN_LOST",
                "Candidate loses a source-protected technical token.",
                span_id=span_id,
                tokens=delta["lost"],
                **context,
            )
        )
    if added:
        findings.append(
            _finding(
                "FID",
                "FID_CRITICAL_TOKEN_ADDED",
                "Candidate adds a technical token absent from the source span.",
                span_id=span_id,
                tokens=delta["added"],
                **context,
            )
        )
    if delta["order_changed"]:
        findings.append(
            _finding(
                "ORG",
                "ORG_CRITICAL_TOKEN_ORDER",
                "Candidate reorders source-protected technical tokens.",
                span_id=span_id,
                source=delta["source_common"],
                candidate=delta["candidate_common"],
                **context,
            )
        )
    defaults = delta["default_concepts"]
    if defaults["changed"]:
        findings.append(
            _finding(
                "FID",
                "FID_DEFAULT_CONCEPT_CHANGED",
                "Candidate changes the number of default-behavior concepts.",
                span_id=span_id,
                source_count=defaults["source_count"],
                candidate_count=defaults["candidate_count"],
                **context,
            )
        )
    return findings


def _critical_tokens(text: str) -> list[_CriticalToken]:
    occupied = bytearray(len(text))
    tokens: list[_CriticalToken] = []
    claimed_link_syntax: list[tuple[int, int]] = []

    def claim_pattern(
        pattern: re.Pattern[str] | CatalogPattern,
        kind: str,
        *,
        group: int = 0,
        trim_trailing_punctuation: bool = False,
        skip_match: Callable[[re.Match[str]], bool] | None = None,
    ) -> None:
        for match in pattern.finditer(text):
            start, end = match.span(group)
            if trim_trailing_punctuation:
                while end > start and text[end - 1] in ".,;:!?)]}":
                    end -= 1
            if start == end or any(occupied[start:end]):
                continue
            if skip_match is not None and skip_match(match):
                continue
            value = text[start:end]
            tokens.append(_CriticalToken(kind, value, start, end))
            occupied[start:end] = b"\x01" * (end - start)

    def claim_links(
        pattern: re.Pattern[str],
        fields: Sequence[tuple[int, str, int | None]],
        *,
        occupy_syntax: bool = True,
    ) -> None:
        for match in pattern.finditer(text):
            syntax_start, syntax_end = match.span(0)
            if any(
                start < syntax_end and syntax_start < end
                for start, end in claimed_link_syntax
            ) or any(occupied[syntax_start:syntax_end]):
                continue
            claimed_link_syntax.append((syntax_start, syntax_end))
            for group, kind, fallback_group in fields:
                start, end = match.span(group)
                value = match.group(group)
                if value is None and fallback_group is not None:
                    start, end = match.span(fallback_group)
                    value = match.group(fallback_group)
                if value is None:
                    continue
                if value == "" and fallback_group is not None:
                    start, end = match.span(fallback_group)
                    value = match.group(fallback_group)
                if value.startswith("<") and value.endswith(">"):
                    value = value[1:-1]
                    start += 1
                    end -= 1
                tokens.append(_CriticalToken(kind, value, start, end))
                occupied[start:end] = b"\x01" * (end - start)
            if occupy_syntax:
                occupied[syntax_start:syntax_end] = b"\x01" * (
                    syntax_end - syntax_start
                )

    def claim_doxygen_arguments() -> None:
        for syntax_start, syntax_end, argument_tokens in (
            _doxygen_argument_claims(text)
        ):
            if any(occupied[syntax_start:syntax_end]):
                continue
            tokens.extend(argument_tokens)
            occupied[syntax_start:syntax_end] = b"\x01" * (
                syntax_end - syntax_start
            )

    def claim_spaced_calls() -> None:
        """Protect conservatively technical calls whose name precedes whitespace.

        Markdown prose commonly uses ``word (explanation)``.  Treat that form as
        a call only when its immediate context says to invoke it or its argument
        has code-like syntax.  This same contextual rule applies to every name,
        including macro-like words: ``likely (but not certain)`` and ``Please
        check (and confirm)`` remain prose, while ``Call likely (Result)`` and
        ``Call check (Value)`` are protected invocations.
        """

        for match in _SPACED_CALL_CANDIDATE_RE.finditer(text):
            start, end = match.span(0)
            if any(occupied[start:end]):
                continue
            name = match.group(0)
            open_index = end
            while open_index < len(text) and text[open_index] in " \t":
                open_index += 1
            if open_index >= len(text) or text[open_index] != "(":
                continue
            close_index = _matching_parenthesis(text, open_index)
            if close_index is None:
                continue
            argument = text[open_index + 1 : close_index].strip()
            visible_argument = _visible_markdown_text(argument).strip()
            prefix = text[max(0, start - 80) : start]
            has_call_cue = _SPACED_CALL_CUE_RE.search(prefix) is not None
            if not has_call_cue and is_parenthetical_reference(prefix, name, argument):
                continue
            argument_without_literals = _CPP_RAW_LITERAL_RE.sub("0", argument)
            argument_without_literals = _CPP_PREFIXED_QUOTED_LITERAL_RE.sub("0", argument_without_literals)
            argument_without_literals = _QUOTED_LITERAL_RE.sub("0", argument_without_literals)
            for link in _INLINE_LINK_RE.finditer(argument_without_literals):
                target_start, target_end = link.span(2)
                argument_without_literals = (argument_without_literals[:target_start]
                                             + " " * (target_end - target_start)
                                             + argument_without_literals[target_end:])
            if not has_call_cue and is_explanatory_argument(argument_without_literals):
                continue
            if not has_call_cue and re.match(
                r"(?:a|the)[ \t]+(?-i:default)(?:[ \t]+[a-z]+)*\Z",
                visible_argument,
                re.IGNORECASE,
            ):
                continue
            comma_arguments = [
                part.strip() for part in visible_argument.split(",")
            ]
            has_technical_comma_arguments = (
                len(comma_arguments) > 1
                and all(
                    _SPACED_CALL_TECHNICAL_ARGUMENT_RE.fullmatch(part)
                    is not None
                    or _QUOTED_LITERAL_RE.fullmatch(part) is not None
                    for part in comma_arguments
                )
            )
            single_technical = (
                _SPACED_CALL_TECHNICAL_ARGUMENT_RE.fullmatch(visible_argument)
                is not None
            )
            has_strong_single_argument = single_technical and (
                "_" in visible_argument
                or any(character.isdigit() for character in visible_argument)
                or visible_argument.isupper()
            )
            has_code_like_callee = _TECH_IDENTIFIER_RE.fullmatch(name) is not None
            line_start = max(text.rfind("\n", 0, start), text.rfind("\r", 0, start)) + 1
            if (not has_call_cue and not has_code_like_callee
                    and (is_reference_prose(text[line_start:start], name, argument)
                         or is_numeric_legend(text[line_start:start], name, text[open_index + 1:close_index])
                         or is_default_clause(text[open_index + 1:close_index]))):
                continue
            numeric_tuple = len(comma_arguments) > 1 and all(
                re.fullmatch(r"[-+]?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?", part)
                for part in comma_arguments
            )
            if (numeric_tuple and not has_call_cue and not has_code_like_callee
                    and has_noun_context(prefix)):
                continue
            has_technical_argument = (
                has_strong_single_argument
                or has_technical_comma_arguments
                or bool(re.search(r"::|->|[&*=<>\[\]]", visible_argument))
                or bool(_QUOTED_LITERAL_RE.fullmatch(visible_argument))
            )
            if not (has_call_cue or has_code_like_callee or has_technical_argument):
                continue
            tokens.append(_CriticalToken("call_identifier", name, start, end))
            occupied[start:end] = b"\x01" * (end - start)

    def claim_contextual_operators() -> None:
        """Claim single operators only when both sides look like operands.

        This covers compact and conventionally spaced technical expressions
        without turning ordinary separators into code.  ``+``, ``-``, and
        ``|`` require an overtly technical neighbour (number, uppercase
        identifier, underscore, or grouping delimiter); the less ambiguous
        code operators may join any alphanumeric operands, including ``x=y``.
        """

        formulas = arithmetic_ranges(text)
        for index, character in enumerate(text):
            if character not in "+-*/%^=<>|" or occupied[index]:
                continue
            left_index = index - 1
            while left_index >= 0 and text[left_index] in " \t":
                left_index -= 1
            right_index = index + 1
            while right_index < len(text) and text[right_index] in " \t":
                right_index += 1
            if left_index < 0 or right_index >= len(text):
                continue
            left = text[left_index]
            right = text[right_index]
            left_operand = left.isalnum() or left in "_)]"
            right_operand = right.isalnum() or right in "_(["
            if not (left_operand and right_operand):
                continue
            technical_neighbour = (
                left.isdigit()
                or right.isdigit()
                or left.isupper()
                or right.isupper()
                or left in "_)]"
                or right in "_(["
            )
            # An inserted article must not hide the same dash after a code identifier.
            if character == "-" and not technical_neighbour:
                technical_neighbour = bool(
                    re.match(r"(?:a|an|the)[ \t]+[A-Z0-9_]", text[right_index:])
                    and any(token.end == left_index + 1
                            and token.kind in {"identifier", "call_identifier"}
                            for token in tokens)
                )
            in_formula = any(start < index < end for start, end in formulas)
            if character in "+-|" and not (technical_neighbour or in_formula):
                continue
            tokens.append(
                _CriticalToken("operator_symbol", character, index, index + 1)
            )
            occupied[index] = 1

    claim_pattern(_INLINE_CODE_RE, "inline_code")
    claim_pattern(_HTML_CODE_ELEMENT_RE, "html_code")
    claim_pattern(_RAW_HTML_CODE_RE, "html_code")
    claim_doxygen_arguments()
    claim_links(
        _REFERENCE_DEFINITION_RE,
        ((1, "link_label", None), (2, "link_target", 3)),
    )
    claim_links(
        _INLINE_LINK_RE,
        ((2, "link_target", None),),
        occupy_syntax=False,
    )
    claim_links(
        _REFERENCE_LINK_RE,
        ((2, "reference_id", 1),),
        occupy_syntax=False,
    )
    claim_links(
        _SHORTCUT_REFERENCE_RE,
        ((1, "reference_id", None),),
    )
    claim_pattern(_CPP_USER_DEFINED_LITERAL_RE, "user_defined_literal")
    claim_pattern(_CPP_RAW_LITERAL_RE, "quoted_literal")
    claim_pattern(_CPP_PREFIXED_QUOTED_LITERAL_RE, "quoted_literal")
    claim_pattern(_QUOTED_LITERAL_RE, "quoted_literal")
    claim_pattern(_HTML_ENTITY_RE, "html_entity")
    claim_pattern(_AUTOLINK_RE, "link_target")
    claim_pattern(_BARE_URL_RE, "link_target", trim_trailing_punctuation=True)
    claim_pattern(_COMMAND_SWITCH_RE, "command_switch")
    claim_pattern(_PATH_RE, "path", trim_trailing_punctuation=True)
    claim_pattern(_HEX_FLOAT_RE, "numeric_literal")
    claim_pattern(_VERSION_RE, "version")
    claim_pattern(_COLON_NUMERIC_RE, "numeric_composite")
    claim_pattern(_ORDINAL_NUMERIC_RE, "ordinal_numeric")
    claim_pattern(_COMPACT_ALPHANUMERIC_RE, "alphanumeric_technical")
    claim_pattern(_NUMBER_UNIT_RE, "numeric_unit", trim_trailing_punctuation=True)
    claim_pattern(_DEFAULT_LITERAL_RE, "default_literal")
    claim_pattern(
        _OPERATOR_SIGNATURE_RE,
        "operator_signature",
        skip_match=lambda match: _is_narrative_operator_parenthetical(text, match),
    )
    claim_pattern(
        _QUALIFIED_IDENTIFIER_RE,
        "identifier",
        skip_match=lambda match: (
            _is_prose_abbreviation(text, match)
            or _is_obvious_prose_sentence_join(text, match)
        ),
    )
    claim_pattern(_CALL_IDENTIFIER_RE, "call_identifier")
    claim_spaced_calls()
    claim_pattern(_CPP_LITERAL_RE, "identifier")
    claim_pattern(_DOXYGEN_CONTROL_RE, "documentation_control")
    claim_pattern(_DOCUMENTATION_COMMAND_RE, "documentation_command")
    claim_pattern(_DOCUMENTATION_TAG_RE, "documentation_tag")
    claim_pattern(_UPPER_TECH_TOKEN_RE, "identifier")
    claim_pattern(_PREFIXED_IDENTIFIER_RE, "identifier")
    claim_pattern(_TECH_IDENTIFIER_RE, "identifier")
    claim_pattern(_CPP_SCALAR_RE, "identifier")
    claim_pattern(_OPERATOR_SYMBOL_RE, "operator_symbol")
    claim_pattern(_UNICODE_OPERATOR_RE, "operator_symbol")
    claim_contextual_operators()
    claim_pattern(_SINGLE_OPERATOR_RE, "operator_symbol")
    tokens.sort(key=lambda item: (item.start, item.end, item.kind, item.value))
    return tokens


__all__ = ["critical_token_delta"]
