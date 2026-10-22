"""Replaceable presentation text for prose punctuation findings."""

TEXT = {
    "punctuation_unassessed": "Source or candidate notation cannot be assessed as balanced prose.",
    "punctuation_unmatched_closing": "Candidate introduces unmatched closing parentheses in source-balanced prose.",
}


def text(key: str) -> str:
    return TEXT[key]
