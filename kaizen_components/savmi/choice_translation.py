"""Normalize declared finite values and describe those same choices in active-language help."""
from typing import TypeVar

from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi.catalogue import canonical, surface_flag, word
from kaizen_components.savmi.choice_contract import (
    DOMAINS, LIST_ONLY_VALUE_FIELDS, LIST_VALUE_FIELDS, OPTION_CHOICES, PAYLOAD_CHOICES,
)


Options = TypeVar("Options", bound=dict)


def translated(domain: str) -> list[str]:
    return [word(f"choice.{domain}.{value}") for value in DOMAINS[domain]]


def _value(value, domain: str):
    return canonical("choice." + domain, value, DOMAINS[domain]) if isinstance(value, str) else None


def normalize_options(leaf, options: Options) -> Options:
    """Closed flag choices refuse unknown values instead of silently producing an empty search."""

    domains = OPTION_CHOICES.get((leaf.family, leaf.area, leaf.verb), {})
    for flag, domain in domains.items():
        if flag not in options:
            continue
        value = options[flag]
        canonical_value = _value(value, domain)
        if canonical_value is None:
            raise KaizenDenied("DENIED_FLAG_VALUE_INVALID", {
                "flag": surface_flag(flag), "value": value, "allowed": translated(domain),
                "canonical_allowed": list(DOMAINS[domain]), "required_action": word("choice.required_action"),
                "example": surface_flag(flag) + " " + translated(domain)[0],
            }, exit_code=2)
        options[flag] = canonical_value
    return options


def normalize_values(leaf, payload: dict) -> dict:
    """Leave unknown or wrongly typed payload values for the original domain validator."""

    domains = PAYLOAD_CHOICES.get((leaf.family, leaf.area, leaf.verb), {})
    for field, domain in domains.items():
        if field in payload:
            supplied = payload[field]
            location = (leaf.family, leaf.area, leaf.verb, field)
            if isinstance(supplied, list) and location in LIST_VALUE_FIELDS:
                payload[field] = [_value(item, domain) or item for item in supplied]
            elif location in LIST_ONLY_VALUE_FIELDS:
                continue
            else:
                value = _value(supplied, domain)
                if value is not None:
                    payload[field] = value
    return payload


def describe_choices(leaf, name: str, text: str, *, flag: bool = False) -> str:
    domains = OPTION_CHOICES if flag else PAYLOAD_CHOICES
    domain = domains.get((leaf.family, leaf.area, leaf.verb), {}).get(name)
    if domain is None:
        return text
    allowed = word("choice.allowed") + ": " + " | ".join(translated(domain)) + "."
    sentence = text.rstrip()
    if not sentence:
        return allowed
    return sentence + ("" if sentence.endswith((".", "!", "?")) else ".") + " " + allowed
