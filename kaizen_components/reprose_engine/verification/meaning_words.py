"""The meaning words: the negations, the modals with their force and the recasts that keep a statement's meaning, read
from the content template catalog.

A statement's force lives in its negations and modals, and a rewording keeps it when it keeps them. Which words carry
it and which phrases say the same thing are facts of the language, so they are template data
(``content_templates/common/meaning.toml``) read here from the active catalog, never engine code. Before its negations
and modals are counted a text is canonicalized: a negation or modal written in capitals for emphasis reads as the word,
then each equivalent phrase reads as its canonical words and each equivalent form (a pattern with a group) as its
replacement, both in their declared order and one pass each, so a phrase that another phrase's canonical words
complete, such as a contracted permission, is read through both. The words are built once per catalog digest.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from kaizen_components.message_display import capture as owned_capture, exception as display_exception

from ..classification.bounded_regex import ClassificationError, Pattern

PREFIX = "common.meaning."
# The three strengths a modal may have, weakest first, and the list that holds each.
STRENGTHS = ("modals_possible", "modals_advised", "modals_required")
_CAPITALS_RE = re.compile(r"\b[A-Z]+\b")
# The most catalogs whose meaning words stay built; a process holds one or two.
_CACHE_LIMIT = 8
_CACHE: dict[str, "MeaningWords"] = {}


@dataclass(frozen=True)
class MeaningWords:
    """One catalog's meaning words, with the canonicalization they define."""

    negations: frozenset[str]
    negation_canonical: Mapping[str, str]
    scope_skip: frozenset[str]
    modal_strength: Mapping[str, int]
    modals: frozenset[str]
    modal_synonyms: frozenset[str]
    emphasis: frozenset[str]
    phrases: tuple[tuple[Pattern, str], ...]
    forms: tuple[tuple[Pattern, str], ...]

    def canonical_negation(self, word: str) -> str:
        """The negation word a negation is compared as."""

        return self.negation_canonical.get(word, word)

    def lower_emphasis(self, text: str) -> str:
        """The text with each emphasis word written in capitals lowercased, so it reads as a word and not an
        identifier."""

        return _CAPITALS_RE.sub(lambda match: match.group(0).lower() if match.group(0).lower() in self.emphasis
                                else match.group(0), text)

    def canonical_phrases(self, text: str) -> str:
        """The text with each equivalent phrase read as its canonical words and each equivalent form as its
        replacement, in their declared order."""

        for pattern, replacement in (*self.phrases, *self.forms):
            text = pattern.sub(replacement, text)
        return text


def words() -> MeaningWords:
    """The meaning words of the active catalog."""

    from ..classification.catalog import active_catalog

    catalog = active_catalog()
    found = _CACHE.get(catalog.digest)
    if found is None:
        found = _CACHE[catalog.digest] = _build(catalog)
        while len(_CACHE) > _CACHE_LIMIT:
            _CACHE.pop(next(iter(_CACHE)))
    return found


def _word_list(catalog: Any, name: str) -> tuple[str, ...]:
    from ..classification.catalog import definition

    return tuple(str(item) for item in definition("words", PREFIX + name, catalog))


def _table(catalog: Any, name: str) -> dict[str, str]:
    from ..classification.catalog import definition

    return {str(key): str(value) for key, value in definition("maps", PREFIX + name, catalog).items()}


def _pattern(catalog: Any, key: str) -> Pattern:
    found = catalog.patterns.get(key)
    if found is None:
        raise display_exception(ClassificationError, 'template.validation.catalog.pattern_missing',
                                pattern_id=owned_capture(key))
    return Pattern(found["expression"], found.get("flags", 0), key)


def _build(catalog: Any) -> MeaningWords:
    strength: dict[str, int] = {}
    for force, name in enumerate(STRENGTHS, 1):
        for word in _word_list(catalog, name):
            strength[word] = force
    phrases = tuple(
        (Pattern(r"\b" + r"[ \t]+".join(re.escape(part) for part in key.split()) + r"\b", int(re.IGNORECASE),
                 PREFIX + "equivalent_phrases"), value)
        for key, value in _table(catalog, "equivalent_phrases").items()
    )
    return MeaningWords(
        negations=frozenset(_word_list(catalog, "negations")),
        negation_canonical=_table(catalog, "negation_canonical"),
        scope_skip=frozenset(_word_list(catalog, "negation_scope_skip")),
        modal_strength=strength,
        modals=frozenset(strength) | frozenset(_word_list(catalog, "modal_qualifiers")),
        modal_synonyms=frozenset(_word_list(catalog, "modal_synonyms")),
        emphasis=frozenset(_word_list(catalog, "emphasis")),
        phrases=phrases,
        forms=tuple((_pattern(catalog, key), replacement)
                    for key, replacement in _table(catalog, "equivalent_forms").items()),
    )


__all__ = ["MeaningWords", "PREFIX", "STRENGTHS", "words"]
