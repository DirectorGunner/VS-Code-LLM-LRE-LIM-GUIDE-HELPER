"""Prove bounded raw-text equivalences without discarding semantic scope."""

from __future__ import annotations

import re
from collections import Counter


ACTION_PAIR_PATTERN = r"([A-Za-z]+)[ \t]+or[ \t]+([A-Za-z]+)(?![\w'\u2019\u2010-\u2015-])"
_COORDINATED_RE = re.compile(r"\b(?:not|never)[ \t]+" + ACTION_PAIR_PATTERN, re.I)
_CLASSIFICATION_RE = re.compile(
    r"(?:(?:Treat|Regard) (?:every|each) (?P<direct>[a-z]+)"
    r"|(?:A|An) (?P<qualified>[a-z]+) of any kind)"
    r" \((?P<examples>[^()\r\n;.!?]+)\) "
    r"(?P<link>as|is|qualifies as) (?P<property>[a-z]+(?: [a-z]+)*)"
)
_CLASSIFIED_RULE_RE = re.compile(
    r"(?P<context>.+?)(?: - |, so )(?P<rule>do not " + ACTION_PAIR_PATTERN + r" .+)"
)


def coordinated_text(text: str) -> str:
    """Sort complete bare actions only; preserve raw subjects, objects and boundaries."""

    def ordered(match: re.Match[str]) -> str:
        actions = " or ".join(sorted(match.groups()))
        return match.group()[:match.start(1) - match.start()] + actions

    return _COORDINATED_RE.sub(ordered, text)


def _classification(text: str) -> tuple[str, tuple, str] | None:
    match = _CLASSIFICATION_RE.fullmatch(text)
    if match is None:
        return None
    if bool(match["qualified"]) != (match["link"] == "qualifies as"):
        return None
    examples = [re.sub(r"^(?:a|an|the) ", "", item.strip())
                for item in match["examples"].split(",")]
    if not all(examples) or len(examples) < 2:
        return None
    return (match["direct"] or match["qualified"],
            tuple(sorted(Counter(examples).items())), match["property"])


def equivalent_coordinated_scope(source: str, candidate: str) -> bool:
    """Accept action permutations only under identical or proven classification scope."""

    if coordinated_text(source) == coordinated_text(candidate):
        return True
    # This is a paired grammar, not a prefix waiver: both classifications must
    # preserve their entity, example members and property before the same rule.
    source_rule = _CLASSIFIED_RULE_RE.fullmatch(source.strip())
    candidate_rule = _CLASSIFIED_RULE_RE.fullmatch(candidate.strip())
    if source_rule is None or candidate_rule is None:
        return False
    source_class = _classification(source_rule["context"])
    candidate_class = _classification(candidate_rule["context"])
    return (source_class is not None and source_class == candidate_class
            and coordinated_text(source_rule["rule"]) == coordinated_text(candidate_rule["rule"]))
