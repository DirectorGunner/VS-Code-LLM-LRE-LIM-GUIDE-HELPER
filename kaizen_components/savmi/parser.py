"""Exact three-selector parsing for the SAVMI surface.

Selectors match exactly against the active language pack's surface forms and resolve to their
canonical names: no prefix abbreviation, no case drift, no Unicode-confusable identities, and never
routing from an identifier prefix. Flag admission is leaf-only; an undeclared, duplicated, or
valueless flag is a typed denial raised before any handler import or effect. This module imports
only the contract, the catalogue, and the denial type, keeping every help and refusal path
effect-free.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

from ..denials import KaizenDenied
from .catalogue import (
    canonical,
    canonical_flag,
    leaf_phrase,
    normalize_token,
    remedy_text,
    surface,
    surface_flag,
    word,
)
from .contract import (
    AREAS,
    BOOLEAN_FLAGS,
    FAMILIES,
    LEAVES,
    PAIR_FLAGS,
    REPEATABLE_FLAGS,
    VERBS,
    Leaf,
)

HELP_FLAG = "--help"


@dataclass(frozen=True)
class HelpRequest:
    family: str | None = None
    area: str | None = None
    verb: str | None = None


@dataclass(frozen=True)
class Invocation:
    leaf: Leaf
    options: dict[str, str | bool | tuple[str, ...]]


def _selector_denial(kind: str, token: str, allowed: tuple[str, ...], context: str) -> KaizenDenied:
    shown = [surface(kind, name) for name in allowed]
    help_command = " ".join(part for part in ("kaizen.py", context, surface_flag(HELP_FLAG)) if part)
    fields = {
        kind: token,
        "allowed": shown,
        "required_action": word("deny.selectors_exact", help_command=help_command),
    }
    composed = unicodedata.normalize("NFC", token)
    normalized = unicodedata.normalize("NFKC", composed)
    folded = normalize_token(token)
    if normalized != composed:
        fields["note"] = word("deny.confusable")
    elif any(normalize_token(option).startswith(folded) for option in shown if normalize_token(option) != folded):
        fields["note"] = word("deny.prefix")
    return KaizenDenied(f"DENIED_UNKNOWN_{kind.upper()}", fields, exit_code=2)


def _match_selector(kind: str, token: str, allowed: tuple[str, ...], context: str) -> str:
    # Membership among the surface forms in any letter case; anything else is a typed denial that
    # explains which near-miss rule it tripped.
    name = canonical(kind, token, allowed)
    if name is not None:
        return name
    raise _selector_denial(kind, token, allowed, context)


def _is_help(token: str) -> bool:
    return normalize_token(token) in {normalize_token(surface_flag(HELP_FLAG)), HELP_FLAG}


def parse(argv: list[str]) -> HelpRequest | Invocation:
    """Parse a SAVMI argv into help or an invocation.

    An empty argv, or the help flag as the first token, is the root help."""
    tokens = list(argv)
    if not tokens or _is_help(tokens[0]):
        return HelpRequest()
    family = _match_selector("family", tokens.pop(0), FAMILIES, "")
    family_word = surface("family", family)
    if not tokens or _is_help(tokens[0]):
        return HelpRequest(family=family)
    if tokens[0].startswith("-"):
        raise KaizenDenied(
            "DENIED_AREA_REQUIRED",
            {
                "family": family_word,
                "allowed": [surface("area", area) for area in AREAS[family]],
                "required_action": word("deny.area_required", family=family_word),
            },
            exit_code=2,
        )
    area = _match_selector("area", tokens.pop(0), AREAS[family], family_word)
    area_word = surface("area", area)
    if not tokens or _is_help(tokens[0]):
        return HelpRequest(family=family, area=area)
    if tokens[0].startswith("-"):
        raise KaizenDenied(
            "DENIED_VERB_REQUIRED",
            {
                "family": family_word,
                "area": area_word,
                "allowed": [surface("verb", verb) for verb in VERBS[(family, area)]],
                "required_action": word("deny.verb_required", family=family_word, area=area_word),
            },
            exit_code=2,
        )
    verb = _match_selector("verb", tokens.pop(0), VERBS[(family, area)], f"{family_word} {area_word}")
    leaf = LEAVES[(family, area, verb)]
    if tokens and _is_help(tokens[0]):
        return HelpRequest(family=family, area=area, verb=verb)
    options = _parse_flags(leaf, tokens)
    return Invocation(leaf=leaf, options=options)


def _flag_denial(leaf: Leaf, code: str, **fields) -> KaizenDenied:
    fields.setdefault("leaf", leaf_phrase(leaf))
    fields.setdefault("declared", [surface_flag(flag) for flag in leaf.flags] + [surface_flag(HELP_FLAG)])
    fields.setdefault("required_action", remedy_text(leaf))
    return KaizenDenied(code, fields, exit_code=2)


def _parse_flags(leaf: Leaf, tokens: list[str]) -> dict[str, str | bool | tuple[str, ...]]:
    options: dict[str, str | bool | tuple[str, ...]] = {}
    index = 0
    while index < len(tokens):
        token = tokens[index]
        # A declared flag may be short (-yt) or long (--query); the leaf's own list decides.
        if not token.startswith("-"):
            raise _flag_denial(
                leaf, "DENIED_UNEXPECTED_ARGUMENT", argument=token,
            )
        shown, eq, inline_value = token.partition("=")
        if _is_help(shown):
            raise _flag_denial(
                leaf, "DENIED_FLAG_PLACEMENT", flag=shown,
                required_action=word(
                    "deny.help_placement", family=surface("family", leaf.family),
                    area=surface("area", leaf.area), verb=surface("verb", leaf.verb), flag_help=shown,
                ),
            )
        name = canonical_flag(shown, leaf.flags)
        if name is None:
            raise _flag_denial(leaf, "DENIED_UNDECLARED_FLAG", flag=shown)
        if name in options and name not in REPEATABLE_FLAGS:
            raise _flag_denial(leaf, "DENIED_DUPLICATE_FLAG", flag=shown)
        if name in BOOLEAN_FLAGS:
            if eq:
                raise _flag_denial(
                    leaf, "DENIED_FLAG_VALUE_FORBIDDEN", flag=shown,
                    required_action=word("deny.flag_no_value", flag=shown),
                )
            options[name] = True
            index += 1
            continue
        if name in PAIR_FLAGS:
            # Two values, each its own token: an inline value, a missing value, or one beginning
            # with, refuses, because an inline form could carry only one of the two.
            pair = tokens[index + 1:index + 3]
            if eq or len(pair) < 2 or any(value == "" or value.startswith("--") for value in pair):
                raise _flag_denial(leaf, "DENIED_FLAG_VALUE_REQUIRED", flag=shown)
            options[name] = tuple(pair)
            index += 3
            continue
        if eq:
            value = inline_value
        else:
            if index + 1 >= len(tokens):
                raise _flag_denial(leaf, "DENIED_FLAG_VALUE_REQUIRED", flag=shown)
            value = tokens[index + 1]
            if value.startswith("--"):
                raise _flag_denial(
                    leaf, "DENIED_FLAG_VALUE_REQUIRED", flag=shown,
                    note=word("deny.flag_value_double_dash", flag=shown),
                )
            index += 1
        if value == "":
            raise _flag_denial(leaf, "DENIED_FLAG_VALUE_REQUIRED", flag=shown)
        if name in REPEATABLE_FLAGS:
            previous = options.get(name, ())
            assert isinstance(previous, tuple)
            options[name] = (*previous, value)
        else:
            options[name] = value
        index += 1
    return options
