"""Distinguish explanatory parentheses from whitespace-separated invocations."""

from __future__ import annotations

import re

from ..classification.catalog import active_catalog, pattern
from .prose_patterns import _SPACED_CALL_CUE_RE, _TECH_IDENTIFIER_RE, _TECHNICAL_QUALIFIER_CUE_RE


_EXPLANATION_START = re.compile(
    r"(?:if|when|while|because|although|unless|where|which|that|"
    r"see|aside\s+from|distinct\s+from|except|otherwise|for|from|with|without|in|on|of|as|aka|"
    r"e\.g\.,?|i\.e\.,?|likewise,|or|and)[ \t]+"
    r"(?!(?:and|or|bitand|bitor|xor|not_eq|and_eq|or_eq|xor_eq)\b)(?=[A-Za-z_0-9])",
    re.IGNORECASE,
)
_ENGLISH_RELATION = re.compile(
    r"\b(?:can|cannot|could|should|would|must|may|might)\s+"
    r"(?:be|have|only|not)\b"
    r"|\b(?:is|are|was|were|has|have|does|do)\s+(?:a|an|the|not|to)\b"
    r"|\b(?:indexed|invoked|called|noted|used|loaded|treating)\s+"
    r"(?:by|from|in|for|as|each|the)\b"
    r"|\b(?:same|one|each|only|it|we|they|you)\s+(?:as|for|of|is|are|have|can|do)\b"
    r"|\b(?:by\s+default|seems\s+to|instance\s+data|shape\s+instance|use\s+only)\b"
    r"|\b(?:because|since|when)\s+(?:this|these|those|they|we|you|the|an?|it)\b"
    r"|\Aone\s+[a-z]+\s*,\s*one\s+[a-z]+\Z",
    re.IGNORECASE,
)
_NOUN_CONTEXT = re.compile(
    r"\b(?:a|an|the|this|that|these|those)\s+"
    r"(?:[a-z]+\s+){0,3}\Z",
    re.IGNORECASE,
)
_REFERENCE_PROSE = re.compile(
    r"\b(?:navigation[ \t]+system[ \t]+defaults|agents[ \t]+will[ \t]+operate[ \t]+on)\Z"
)
_QUALIFIED_REFERENCE = re.compile(
    r"[A-Za-z_]\w*(?:::[A-Za-z_]\w*)+(?:\[[0-9]+\])*\Z"
)
_NUMERIC_LEGEND_CONTEXT = re.compile(r"\bcurrently[ \t]+processed[ \t]+\Z", re.IGNORECASE)
_NUMERIC_LEGEND = re.compile(r"[-+]?[0-9]+[ \t]+=[ \t]+[a-z]+\Z")
_DEFAULT_CLAUSE = re.compile(
    r"(?i:the[ \t]+default[ \t]+is|defaults[ \t]+to)[ \t]+"
    r"(?P<reference>[A-Za-z_][A-Za-z0-9_]*(?:::[A-Za-z_][A-Za-z0-9_]*)*)"
    r"(?:[ \t]*<[ \t]*>)?\Z"
)


def is_default_clause(raw_argument: str) -> bool:
    """Recognize one raw default-reference clause, not quoted or nested expressions."""

    match = _DEFAULT_CLAUSE.fullmatch(raw_argument.strip(" \t"))
    return bool(match and (
        "::" in match["reference"] or _TECH_IDENTIFIER_RE.fullmatch(match["reference"])
    ))


def is_explanatory_argument(argument: str) -> bool:
    """Recognize bounded English cues, without treating arbitrary words as prose.

    Quoted arguments and expressions may contain English, so callers pass only
    unquoted argument text. This is not a C++ grammar: unrecognized arguments
    retain their existing call classification.
    """

    if "/*" in argument or "//" in argument or "{" in argument or "}" in argument:
        return False
    return bool(_EXPLANATION_START.match(argument) or _ENGLISH_RELATION.search(argument))


def has_noun_context(prefix: str) -> bool:
    """A numeric tuple does not turn a noun phrase into a call; technical qualifiers keep their priority."""

    return (_NOUN_CONTEXT.search(prefix) is not None
            and _TECHNICAL_QUALIFIER_CUE_RE.search(prefix) is None)


def is_parenthetical_reference(prefix: str, name: str, argument: str) -> bool:
    """Keep prose inventories and introduced formulas distinct from invocations."""

    if _SPACED_CALL_CUE_RE.search(prefix) or _TECHNICAL_QUALIFIER_CUE_RE.search(prefix):
        return False
    phrase = prefix + name
    available = active_catalog().patterns
    coordinate = "common.parenthetical.coordinate_annotation"
    if coordinate in available and pattern(coordinate).search(phrase + "(" + argument + ")"):
        return True
    comparison = "common.parenthetical.comparison"
    if comparison in available and (expression := pattern(comparison).fullmatch(argument)):
        for key in ("common.parenthetical.comparison_relation", "common.parenthetical.comparison_pair"):
            context = pattern(key).search(phrase) if key in available else None
            if context and all(context.group(side) == expression.group(side) for side in ("left", "right")):
                return True
    if (pattern("common.parenthetical.formula_intro").fullmatch(name)
            and pattern("common.parenthetical.arithmetic").fullmatch("(" + argument + ")")):
        return True
    if pattern("common.parenthetical.noun_prefix").search(prefix) is None:
        return False
    if pattern("common.parenthetical.extensions").fullmatch(argument):
        return True
    ordinary_noun = _TECH_IDENTIFIER_RE.fullmatch(name) is None or name.isupper()
    return bool(ordinary_noun and pattern("common.parenthetical.enumeration").fullmatch(argument))


def arithmetic_ranges(text: str) -> tuple[tuple[int, int], ...]:
    """Locate bounded formulas whose operators remain functional despite lowercase operands."""

    return tuple(match.span() for match in pattern("common.parenthetical.arithmetic").finditer(text))


def is_reference_prose(prefix: str, name: str, argument: str) -> bool:
    """Recognize witnessed noun/modal phrases, not short declaration-shaped pairs.

    The referenced identifier and indexes remain independently protected. Match
    raw arguments so markup, comments, expressions and nested calls cannot turn
    into a reference by normalization. Invocation cues before the phrase win.
    """

    if _QUALIFIED_REFERENCE.fullmatch(argument) is None:
        return False
    phrase = _REFERENCE_PROSE.search(prefix + name)
    return phrase is not None and _SPACED_CALL_CUE_RE.search(prefix[:phrase.start()]) is None


def is_numeric_legend(prefix: str, name: str, raw_argument: str) -> bool:
    """Recognize a numeric legend in witnessed prose, not arbitrary macro input.

    Literal-left assignment is not a C++ expression, but macros can accept it.
    Require the prose phrase too; retain raw markup and newline boundaries.
    """

    phrase = _NUMERIC_LEGEND_CONTEXT.search(prefix)
    if phrase is None or re.fullmatch(r"[a-z]+", name) is None:
        return False
    cue = prefix[:phrase.start()]
    return bool(
        _SPACED_CALL_CUE_RE.search(cue) is None
        and _TECHNICAL_QUALIFIER_CUE_RE.search(cue) is None
        and _NUMERIC_LEGEND.fullmatch(raw_argument.strip(" \t"))
    )
