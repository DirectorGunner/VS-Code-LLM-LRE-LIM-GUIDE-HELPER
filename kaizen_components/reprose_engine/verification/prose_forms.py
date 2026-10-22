"""Prose spellings whose protection their context decides: complete abbreviations, sentence joins
read as qualified names, and spaced dashes."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence

from .markdown_patterns import _QUALIFIED_IDENTIFIER_RE
from .prose_patterns import (
    _PROSE_CLAUSE_BEFORE_JOIN_RE,
    _PROSE_SENTENCE_JOIN_VERBS,
    _PROSE_SENTENCE_STARTERS,
    _TECHNICAL_QUALIFIER_CUE_RE,
)
from .verdicts import _CriticalToken


_PROSE_ABBREVIATIONS = frozenset({"i.e", "e.g"})
# Context alone decides whether these spellings are claimed, so a rewrite that only moves the
# words around one keeps the spelling when the other text holds it verbatim in the same form.
_CONTEXT_FORM_KEYS = frozenset(
    {("identifier", value) for value in _PROSE_ABBREVIATIONS} | {("operator_symbol", "-")}
)


def _has_context_form(text: str, start: int, end: int) -> bool:
    """Tell whether a span is a spaced dash or a complete abbreviation before its period."""

    if text[start:end] == "-":
        return text[start - 1:start] in {" ", "\t"} and text[end:end + 1] in {" ", "\t"}
    return text[start:end] in _PROSE_ABBREVIATIONS and text[end:end + 1] == "."


def _context_forms(
    text: str, tokens: Sequence[_CriticalToken]
) -> tuple[Counter[tuple[str, str]], Counter[tuple[str, str]]]:
    """Count the claimed and the unclaimed context forms of one text."""

    claimed: Counter[tuple[str, str]] = Counter()
    occupied = bytearray(len(text))
    for token in tokens:
        occupied[token.start:token.end] = b"\x01" * (token.end - token.start)
        if token.key in _CONTEXT_FORM_KEYS and _has_context_form(text, token.start, token.end):
            claimed[token.key] += 1
    unclaimed: Counter[tuple[str, str]] = Counter()
    spans = [match.span() for match in _QUALIFIED_IDENTIFIER_RE.finditer(text)]
    spans += [(index, index + 1) for index, character in enumerate(text) if character == "-"]
    for start, end in spans:
        if any(occupied[start:end]) or not _has_context_form(text, start, end):
            continue
        value = text[start:end]
        unclaimed[("operator_symbol", value) if value == "-" else ("identifier", value)] += 1
    return claimed, unclaimed


def _is_prose_abbreviation(text: str, match: re.Match[str]) -> bool:
    if match.group(0) not in _PROSE_ABBREVIATIONS:
        return False
    prefix, suffix = text[:match.start()], text[match.end():]
    if prefix and re.search(r"(?:^|[ \t])\(?\Z", prefix) is None:
        return False
    if _TECHNICAL_QUALIFIER_CUE_RE.search(prefix):
        return False
    if re.search(r"[=+*/%&|^!<>-][ \t]*\(?\Z", prefix):
        return False
    # A complete abbreviation introduces explanatory prose. A bare member name,
    # expression, or compact invocation does not qualify. Earlier literal/code
    # claims still protect quoted text and Markdown code verbatim.
    return re.match(r"\.,?[ \t]+[A-Za-z_]", suffix) is not None


def _is_obvious_prose_sentence_join(text: str, match: re.Match[str]) -> bool:
    value = match.group(0)
    if value.count(".") != 1:
        return False
    preceding_word, sentence_starter = value.split(".", 1)
    if (
        not preceding_word.isascii()
        or not preceding_word.isalpha()
        or not preceding_word.islower()
        or sentence_starter not in _PROSE_SENTENCE_STARTERS
    ):
        return False

    prefix = text[: match.start()]
    suffix = text[match.end() :]
    if preceding_word in _PROSE_SENTENCE_JOIN_VERBS:
        return suffix == "" or re.match(r"[ \t]+[A-Za-z_]", suffix) is not None
    if re.match(r"[ \t]+[A-Za-z_]", suffix) is None:
        return False
    if _PROSE_CLAUSE_BEFORE_JOIN_RE.search(prefix) is None:
        return False
    if _TECHNICAL_QUALIFIER_CUE_RE.search(prefix) is not None:
        return False
    return True
