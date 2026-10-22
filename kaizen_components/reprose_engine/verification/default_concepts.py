"""Count default concepts with narrowly paired implicit-fallback evidence."""

from __future__ import annotations

import re


_DEFAULT_RE = re.compile(r"\b(?:by[ \t]+default|default(?:s|ed|ing)?(?:[ \t]+to)?)\b", re.I)
_FALLBACK_RE = re.compile(r"\botherwise\b((?:[^.!?;\r\n]|\.(?!\s|$))*)", re.I)
_EXPLICIT_RE = re.compile(r",?\s*defaults to ([a-z]+) (.+)")
_IMPLICIT_RE = re.compile(r",?\s*it ([a-z]+) (.+)")


def _same_action(gerund: str, finite: str) -> bool:
    if not gerund.endswith("ing") or len(gerund) < 5:
        return False
    stem = gerund[:-3]
    forms = {stem + "s", stem + "es"}
    if len(stem) >= 2 and stem[-1] == stem[-2]:
        forms.add(stem[:-1] + "s")
    return finite in forms


def _paired_fallback(explicit: str, implicit: str) -> bool:
    left, right = _EXPLICIT_RE.fullmatch(explicit), _IMPLICIT_RE.fullmatch(implicit)
    return bool(left and right and left[2] == right[2] and _same_action(left[1], right[1]))


def default_concept_counts(source: str, candidate: str) -> tuple[int, int]:
    """Keep literal counts unless the same otherwise-action makes default implicit.

    The pair must retain branch order, verb and exact object tail. Otherwise is
    not independently counted: its unrelated paraphrases do not gain a new gate.
    """

    source_count, candidate_count = len(_DEFAULT_RE.findall(source)), len(_DEFAULT_RE.findall(candidate))
    if source_count == candidate_count:
        return source_count, candidate_count
    source_branches, candidate_branches = _FALLBACK_RE.findall(source), _FALLBACK_RE.findall(candidate)
    if len(source_branches) != len(candidate_branches):
        return source_count, candidate_count
    for left, right in zip(source_branches, candidate_branches):
        if _paired_fallback(left.strip(), right.strip()):
            candidate_count += 1
        elif _paired_fallback(right.strip(), left.strip()):
            source_count += 1
    return source_count, candidate_count
