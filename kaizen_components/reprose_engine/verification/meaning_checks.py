"""The meaning checks: whether a rewording keeps the negations and the modals its source states.

Both texts are read as prose, code spans and identifiers out, and canonicalized with the catalog's meaning words
(``meaning_words``), so a recast between two forms the templates declare equivalent is the same negation or modal.
What is left is compared: each negation by count, order, word and the scope anchor it shares with the other text, and
each modal by count after the bounded recast proofs of ``text_signatures`` pair the occurrences that say the same
thing. Every difference is a review note, never a refusal: the whole-file verifier records it against the file and the
supervisor judges it, since a count cannot tell a faithful recast from a lost constraint.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from . import meaning_words
from .semantic_scope import ACTION_PAIR_PATTERN, equivalent_coordinated_scope
from .text_signatures import _modal_synonym_pairs, _semantic_recasts

_WORD_RE = re.compile(r"[A-Za-z']+")
_CODE_SPAN_RE = re.compile(r"`[^`]*`")
_IDENTIFIER_RE = re.compile(r"\b(?:[A-Z][a-z0-9]+){2,}\b|\b[A-Z0-9_]{2,}\b|\b\w+::\w+\b")
_ROLLBACK_NEGATED_RE = re.compile(r"\b(?:won't|will not) be rolled back\b", re.I)
_ROLLBACK_EXCLUDED_RE = re.compile(
    r"\b(?:(?:is|are|was|were)[ \t]+)?left out of[ \t]+(?:the[ \t]+)?rollback\b",
    re.I,
)
_ACTIVE_PERMISSION_RE = re.compile(
    r"\b(?:allow|allows|allowed|allowing|permit|permits|permitted|permitting)"
    r"(?:[ \t]+[A-Za-z]+){1,3}?[ \t]+to[ \t]+[A-Za-z]",
    re.I,
)
_NEED_PARTICIPLE_RE = re.compile(r"\b([A-Za-z]+)[ \t]+(required|needed)[ \t]+(?:to|for|by)\b", re.I)
_NOT_A_HEAD = frozenset({"is", "are", "was", "were", "be", "been", "being", "not", "if", "when", "as"})


def _plain_prose(text: str) -> str:
    return _IDENTIFIER_RE.sub(" ", _CODE_SPAN_RE.sub(" ", text))


def _active_permissions(text: str) -> int:
    """Count the active "allow X to" permissions of the prose."""

    return len(_ACTIVE_PERMISSION_RE.findall(_plain_prose(text)))


def _need_heads(text: str) -> tuple[Counter[str], Counter[str]]:
    """Count the nouns that "required to|for|by" and "needed to|for|by" follow in the prose."""

    required: Counter[str] = Counter()
    needed: Counter[str] = Counter()
    for match in _NEED_PARTICIPLE_RE.finditer(_plain_prose(text)):
        head = match.group(1).casefold()
        if head not in _NOT_A_HEAD:
            (required if match.group(2).casefold() == "required" else needed)[head] += 1
    return required, needed


def _words(text: str) -> list[str]:
    return [w.lower() for w in _WORD_RE.findall(text)]


def _prose_only(text: str) -> str:
    """Strip code spans and identifiers so word checks look at prose, with each equivalent phrase and form read as
    its canonical words."""

    words = meaning_words.words()
    text = _CODE_SPAN_RE.sub(" ", text)
    text = words.lower_emphasis(text)
    text = _IDENTIFIER_RE.sub(" ", text)
    return words.canonical_phrases(text)


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def _rollback_recast(source: str, replacement: str, recasts: dict[str, int]) -> tuple[str, str]:
    """Both texts with the rollback idiom pair read as one word when the recast proof holds."""

    if not recasts["rollback_exclusion"]:
        return source, replacement
    return (_ROLLBACK_NEGATED_RE.sub("rollbackexcluded", source),
            _ROLLBACK_EXCLUDED_RE.sub("rollbackexcluded", replacement))


def _negation_rows(text: str, common_words: set[str], words: meaning_words.MeaningWords) -> list[dict[str, object]]:
    """Return canonical negations and bounded shared scope anchors."""

    matches = list(_WORD_RE.finditer(text))
    sequence = [match.group().lower() for match in matches]
    rows: list[dict[str, object]] = []
    for index, word in enumerate(sequence):
        if word not in words.negations:
            continue
        following = text[matches[index].end():]
        boundary = re.search(r"[.!?;\r\n]", following)
        limit = matches[index].end() + boundary.start() if boundary else len(text)
        scope = next(
            (
                candidate
                for position, candidate in enumerate(sequence[index + 1:index + 7], index + 1)
                if candidate in common_words
                and candidate not in words.negations
                and candidate not in words.scope_skip
                and matches[position].start() < limit
            ),
            None,
        )
        coordinated = re.match(r"[ \t]+" + ACTION_PAIR_PATTERN, following, re.I)
        coordination = None
        if coordinated and word in {"not", "never"}:
            terms = tuple(term.lower() for term in coordinated.groups())
            if all(term in common_words and term not in words.negations | words.scope_skip for term in terms):
                tail_start = matches[index].end() + coordinated.end()
                coordination = {
                    "actions": sorted(terms),
                    "scope_tail": _normalize(text[tail_start:limit]),
                }
        rows.append(
            {
                "token": word,
                "canonical": words.canonical_negation(word),
                "word_index": index,
                "scope_anchor": scope,
                "coordination": coordination,
            }
        )
    return rows


def negation_findings(source: str, replacement: str) -> list[dict[str, Any]]:
    """Compare the negations of one complete source-owned unit and its rewording; each difference is a review note."""

    words = meaning_words.words()
    recasts = _semantic_recasts(source, replacement)
    semantic_source, semantic_replacement = _rollback_recast(source, replacement, recasts)
    src_prose, rep_prose = _prose_only(semantic_source), _prose_only(semantic_replacement)
    # Compare count first. One-for-one ``not``/determiner ``no`` recasts are
    # accepted only when a nearby shared scope anchor proves the same object.
    common_words = set(_words(src_prose)) & set(_words(rep_prose))
    src_neg = _negation_rows(src_prose, common_words, words)
    rep_neg = _negation_rows(rep_prose, common_words, words)
    src_canonical = [str(row["canonical"]) for row in src_neg]
    rep_canonical = [str(row["canonical"]) for row in rep_neg]
    source_scopes = [row["scope_anchor"] for row in src_neg]
    candidate_scopes = [row["scope_anchor"] for row in rep_neg]
    same_raw_scope = equivalent_coordinated_scope(semantic_source, semantic_replacement)
    for index, (source_row, candidate_row) in enumerate(zip(src_neg, rep_neg)):
        coordinated = source_row["coordination"]
        if same_raw_scope and coordinated is not None and coordinated == candidate_row["coordination"]:
            candidate_scopes[index] = source_scopes[index]
    evidence = {
        "source": [str(row["token"]) for row in src_neg],
        "candidate": [str(row["token"]) for row in rep_neg],
        "source_details": src_neg,
        "candidate_details": rep_neg,
    }
    if len(src_neg) != len(rep_neg):
        detail = f"negation count differs: {len(src_neg)} -> {len(rep_neg)}"
    elif src_canonical != rep_canonical and Counter(src_canonical) == Counter(rep_canonical):
        detail = "negation order differs"
    elif (
        src_canonical == rep_canonical
        and [row["token"] for row in src_neg] != [row["token"] for row in rep_neg]
        and not recasts["not_no"]
    ):
        detail = "not/no recast lacks matching action and scope evidence"
    elif src_neg and source_scopes != candidate_scopes and all(
        scope is not None for scope in source_scopes + candidate_scopes
    ):
        detail = "negation has moved to a different shared scope anchor"
    elif src_canonical != rep_canonical or (src_neg and source_scopes != candidate_scopes):
        return [{"code": "NEGATION_REVIEW",
                 "detail": "negation wording or scope changed without deterministic loss/add evidence", **evidence}]
    else:
        return []
    return [{"code": "NEGATION_CHANGED", "detail": detail, **evidence}]


def modality_findings(source: str, replacement: str) -> list[dict[str, Any]]:
    """Compare the modals and qualifiers of a text and its rewording; each difference is a review note."""

    words = meaning_words.words()
    notes: list[dict[str, Any]] = []

    def note(code: str, detail: str, **details: object) -> None:
        notes.append({"code": code, "detail": detail, **details})

    recasts = _semantic_recasts(source, replacement)
    semantic_source, semantic_replacement = _rollback_recast(source, replacement, recasts)
    src_sequence = _words(_prose_only(semantic_source))
    rep_sequence = _words(_prose_only(semantic_replacement))
    src_modal_counts = Counter(word for word in src_sequence if word in words.modals)
    rep_modal_counts = Counter(word for word in rep_sequence if word in words.modals)
    src_modal_counts.subtract({
        "should": recasts["whether_should"],
        "intended": recasts["intended_imperative"],
        "required": recasts["required_source"],
    })
    rep_modal_counts.subtract({
        "should": recasts["whether_should_candidate"],
        "intended": recasts["intended_imperative_candidate"],
        "required": recasts["required_candidate"],
    })
    # "allow X to" grants the permission that "may" and the passive "allowed to" state, so a change
    # between those forms neither adds nor drops a "may".
    source_active = _active_permissions(semantic_source)
    candidate_active = _active_permissions(semantic_replacement)
    src_modal_counts["may"] -= min(max(src_modal_counts["may"], 0), candidate_active)
    rep_modal_counts["may"] -= min(max(rep_modal_counts["may"], 0), source_active)
    # "<noun> required to" and "<noun> needed to" state one need of the same noun.
    source_required, source_needed = _need_heads(semantic_source)
    candidate_required, candidate_needed = _need_heads(semantic_replacement)
    src_modal_counts["required"] -= min(
        max(src_modal_counts["required"], 0), sum((source_required & candidate_needed).values())
    )
    rep_modal_counts["required"] -= min(
        max(rep_modal_counts["required"], 0), sum((candidate_required & source_needed).values())
    )
    for pair in _modal_synonym_pairs(source, replacement, words.modal_strength, _prose_only,
                                     synonyms=words.modal_synonyms):
        source_word = pair["source"]["word"]
        candidate_word = pair["candidate"]["word"]
        if src_modal_counts[source_word] > 0 and rep_modal_counts[candidate_word] > 0:
            src_modal_counts[source_word] -= 1
            rep_modal_counts[candidate_word] -= 1
    src_modals = {word for word, count in src_modal_counts.items() if count > 0}
    rep_modals = {word for word, count in rep_modal_counts.items() if count > 0}
    for word, key, reason in (
        ("should", "whether_should", "indirect whether-clause recast"),
        ("intended", "intended_imperative", "intent phrase recast as an imperative"),
    ):
        if recasts[key]:
            note(
                "MODALITY_REVIEW",
                f"{recasts[key]} source '{word}' occurrence(s) are structurally recast",
                source=[word],
                reason=reason,
            )
    for word in sorted(src_modals & rep_modals):
        source_count = src_modal_counts[word]
        candidate_count = rep_modal_counts[word]
        if source_count != candidate_count:
            note(
                "MODALITY_DROPPED" if source_count > candidate_count else "MODALITY_ADDED",
                f"modal/qualifier '{word}' count differs: {source_count} -> {candidate_count}",
                source_count=source_count,
                candidate_count=candidate_count,
            )
    dropped = src_modals - rep_modals
    added = rep_modals - src_modals
    swap_reported: set[str] = set()
    for d in sorted(dropped - swap_reported):
        for a in sorted(added - swap_reported):
            sd, sa = words.modal_strength.get(d), words.modal_strength.get(a)
            if sd is not None and sa is not None and sd != sa:
                note("MODALITY_SWAPPED", f"'{d}' (strength {sd}) -> '{a}' (strength {sa})")
                swap_reported.update((d, a))
    for d in sorted(dropped - swap_reported):
        note("MODALITY_DROPPED", f"source modal/qualifier '{d}' missing from replacement")
    for a in sorted(added - swap_reported):
        note("MODALITY_ADDED", f"replacement adds modal/qualifier '{a}' not in source")
    return notes


def meaning_findings(source: str, candidate: str) -> list[dict[str, Any]]:
    """Every review note of one logical unit's rewording: its modality differences, then its negation differences."""

    return [*modality_findings(source, candidate), *negation_findings(source, candidate)]


__all__ = ["meaning_findings", "modality_findings", "negation_findings"]
