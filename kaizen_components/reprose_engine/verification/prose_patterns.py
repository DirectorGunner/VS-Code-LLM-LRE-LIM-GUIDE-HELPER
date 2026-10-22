"""Compiled patterns describing sentence starters, clause joins, and technical qualifier cues."""

from __future__ import annotations

import re


_TABLE_DEPRECATION_PROSE_RE = re.compile(
    r"[ \t]*DEPRECATED,[ \t]+(?:will[ \t]+be[ \t]+removed\b|"
    r"please[ \t]+use[ \t]+[A-Za-z_][A-Za-z0-9_:]*)"
)


_PROSE_SENTENCE_STARTERS = frozenset(
    {
        "A",
        "An",
        "As",
        "Because",
        "But",
        "For",
        "However",
        "If",
        "In",
        "It",
        "Meanwhile",
        "Since",
        "So",
        "The",
        "Then",
        "Therefore",
        "These",
        "This",
        "Those",
        "Thus",
        "To",
        "When",
        "Where",
        "While",
        "With",
    }
)


_PROSE_SENTENCE_JOIN_VERBS = frozenset({"used"})


_PROSE_CLAUSE_BEFORE_JOIN_RE = re.compile(
    r"(?:\b[a-z][a-z']*[ \t]+){3,}\Z"
)


_TECHNICAL_QUALIFIER_CUE_RE = re.compile(
    r"\b(?:api|call|class|enum|field|function|identifier|member|method|"
    r"namespace|property|symbol|type)[ \t]+\Z",
    re.IGNORECASE,
)


_CALL_IDENTIFIER_RE = re.compile(
    r"\b(?:[A-Za-z_]\w*::)*[A-Za-z_]\w*(?=\()"
)


_SPACED_CALL_CANDIDATE_RE = re.compile(
    r"\b[A-Za-z_]\w*(?=[ \t]+\()"
)


_SPACED_CALL_CUE_RE = re.compile(
    r"\b(?:call|called|calling|execute|executed|invoke|invoked|invokes)"
    r"[ \t]+\Z",
    re.IGNORECASE,
)


_SPACED_CALL_TECHNICAL_ARGUMENT_RE = re.compile(
    r"(?:"
    r"[A-Z][A-Za-z0-9_]*"
    r"|[A-Za-z_]\w*_[A-Za-z0-9_]+"
    r"|[-+]?(?:0[xX][0-9A-Fa-f]+|\d+(?:\.\d*)?(?:[eE][-+]?\d+)?)"
    r")\Z"
)


_TECH_IDENTIFIER_RE = re.compile(
    r"\b(?:"
    r"[A-Z][A-Z0-9_]*_[A-Z0-9_]+"
    r"|[A-Z][A-Z0-9]{2,}"
    r"|[UAFSTIE][A-Z][A-Za-z0-9_]*"
    r"|[A-Za-z][A-Za-z0-9]*_[A-Za-z0-9_]+"
    r"|[a-z][A-Za-z0-9]*[A-Z][A-Za-z0-9]*"
    r"|[A-Z][a-z0-9]+(?:[A-Z][A-Za-z0-9]*)+"
    r")\b"
)


_PREFIXED_IDENTIFIER_RE = re.compile(
    r"\b(?:"
    r"G[A-Z][A-Za-z0-9_]*"
    r"|CVar[A-Z][A-Za-z0-9_]*"
    r"|[A-Z]{2,}(?:[A-Z][a-z0-9]+)(?:[A-Z][A-Za-z0-9]*)*"
    r")\b"
)


_CPP_LITERAL_RE = re.compile(r"(?<!\w)C\+\+(?!\w)")


_UPPER_TECH_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_])[A-Z][A-Z0-9]{1,}(?![A-Za-z0-9_])")


_DOCUMENTATION_TAG_RE = re.compile(
    r"(?<![\w@])@[A-Za-z_][A-Za-z0-9_]*"
    r"(?:(?:::|\.)[A-Za-z_][A-Za-z0-9_]*)*"
)


_DOCUMENTATION_COMMAND_RE = re.compile(
    r"(?<!\\)\\[A-Za-z_][A-Za-z0-9_]*"
)


_DOXYGEN_CONTROL_RE = re.compile(
    r"(?:"
    r"(?<![\w@])@(?:[{}]|f(?:\$|\[|\]|\}|\{[A-Za-z_][A-Za-z0-9_.:-]*\*?\}\{))"
    r"|(?<!\\)\\f(?:\$|\[|\]|\}|\{[A-Za-z_][A-Za-z0-9_.:-]*\*?\}\{)"
    r")"
)


_DOXYGEN_COMMAND_HEAD_RE = re.compile(
    r"(?:(?<![\w@])@|(?<!\\)\\)([A-Za-z_][A-Za-z0-9_]*)"
)
