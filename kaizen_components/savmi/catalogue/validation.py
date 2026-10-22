"""Pure catalogue admission and token matching, independent of loading and rendering.

Every check reports a problem through the fail callable it is given and then moves past it, so a fail that records
gathers every problem of a pack, while a fail that raises stops at the first exactly as a refusal would.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from functools import cache
from string import Formatter
from typing import Any

Failure = Callable[..., Any]
_NAME = re.compile(r"[a-z][a-z0-9_]*")
_FIELD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_FORMATTER = Formatter()


@cache
def explicit_format_keys() -> frozenset[str]:
    """The keys whose text actual formatted consumers fill in; raw help may contain literal JSON braces.

    The format key modules load on the first check, never when a command only needs to match a token.
    """
    from .campaign_formats import CAMPAIGN_FORMAT_KEYS
    from .core_formats import CORE_FORMAT_KEYS
    from .runtime_formats import RUNTIME_FORMAT_KEYS
    from .shared_formats import SHARED_FORMAT_KEYS

    return SHARED_FORMAT_KEYS | CORE_FORMAT_KEYS | RUNTIME_FORMAT_KEYS | CAMPAIGN_FORMAT_KEYS


def __getattr__(name: str) -> Any:
    if name == "EXPLICIT_FORMAT_KEYS":
        return explicit_format_keys()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def normalize_token(text: str) -> str:
    """Compare canonical Unicode spellings and letter case without compatibility folding."""

    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", text).casefold())


def validate_name(name: object, *, fail: Failure) -> None:
    """Refuse anything other than one lowercase ASCII package segment before import."""

    if not isinstance(name, str):
        fail("name", value_type=type(name).__name__)
        return
    if _NAME.fullmatch(name) is None:
        fail("name", value=name)


def _usable(key: object, value: object, reference: Mapping[str, str] | None, *, fail: Failure,
            **location: Any) -> bool:
    """Whether one entry is a text key with a text value the reference declares, reporting why not."""

    if not isinstance(key, str):
        fail("key_type", key_type=type(key).__name__, **location)
        return False
    if not isinstance(value, str):
        fail("value_type", key=key, value_type=type(value).__name__, **location)
        return False
    if reference is not None and key not in reference:
        fail("unknown_key", key=key, **location)
        return False
    return True


def _entries(words: object, reference: Mapping[str, str] | None, *, fail: Failure,
             **location: Any) -> None:
    if not isinstance(words, Mapping):
        fail("mapping", value_type=type(words).__name__, **location)
        return
    for key, value in words.items():
        _usable(key, value, reference, fail=fail, **location)


def merge_translations(components: Iterable[tuple[str, object]], reference: Mapping[str, str],
                       *, fail: Failure) -> dict[str, str]:
    """Validate package exports and merge overlays: an unusable entry is left out, and of two declarations of one key
    the first is kept."""

    merged: dict[str, str] = {}
    declared: dict[str, tuple[str, int]] = {}
    for component, parts in components:
        if not isinstance(parts, tuple):
            fail("parts", component=component, value_type=type(parts).__name__)
            continue
        for index, part in enumerate(parts):
            location = {"component": component, "part_index": index}
            if not isinstance(part, Mapping):
                fail("mapping", value_type=type(part).__name__, **location)
                continue
            for key, value in part.items():
                if not _usable(key, value, reference, fail=fail, **location):
                    continue
                if key in declared:
                    first_component, first_index = declared[key]
                    fail("duplicate_key", key=key, first_component=first_component,
                         first_part_index=first_index, **location)
                    continue
                declared[key] = (component, index)
                merged[key] = value
    return merged


def formatted_keys(leaves: Mapping) -> frozenset[str]:
    """Extend explicit consumer metadata with the current leaf template declarations."""

    return explicit_format_keys() | {
        getattr(leaf, attribute) for leaf in leaves.values()
        for attribute in ("effect", "example", "remedy")
    }


def _signature(text: str, key: str, role: str, fail: Failure) -> frozenset[tuple[str, str | None, str]] | None:
    """The fields one template fills in, or None after reporting a template that cannot be read."""

    try:
        fields = list(_FORMATTER.parse(text))
    except ValueError:
        fail("template", key=key, role=role, issue="braces")
        return None
    signature = set()
    for _literal, field, specification, conversion in fields:
        if field is None:
            continue
        if _FIELD.fullmatch(field) is None:
            fail("template", key=key, role=role, issue="field", field=field)
            return None
        if conversion not in (None, "s", "r", "a"):
            fail("template", key=key, role=role, issue="conversion", field=field)
            return None
        signature.add((field, conversion, specification))
    return frozenset(signature)


def _templates(pack: Mapping[str, str], reference: Mapping[str, str], leaves: Mapping,
               fail: Failure) -> None:
    for key in sorted(formatted_keys(leaves)):
        if key not in reference:
            fail("missing_key", key=key, role="reference")
            continue
        if key not in pack:
            continue
        expected = _signature(reference[key], key, "reference", fail)
        actual = _signature(pack[key], key, "merged", fail)
        if expected is None or actual is None:
            continue
        if actual != expected:
            expected_fields = {field for field, _conversion, _specification in expected}
            actual_fields = {field for field, _conversion, _specification in actual}
            fail("template", key=key, issue="signature",
                 missing_fields=sorted(expected_fields - actual_fields),
                 extra_fields=sorted(actual_fields - expected_fields),
                 changed_fields=sorted({field for field, _conversion, _specification in expected ^ actual}
                                       & expected_fields & actual_fields))


def _token_body(text: str) -> bool:
    return bool(text and unicodedata.category(text[0]).startswith("L")
                and all(character in "_-" or unicodedata.category(character)[0] in "LMN"
                        for character in text[1:]))


def _domain(pack: Mapping[str, str], label: str, entries: Iterable[tuple[str, str]],
            fail: Failure) -> None:
    seen: dict[str, str] = {}
    for key, prefix in entries:
        if key not in pack:
            fail("missing_key", key=key, domain=label)
            continue
        value = unicodedata.normalize("NFC", pack[key])
        if not value.startswith(prefix) or not _token_body(value[len(prefix):]):
            fail("token", key=key, domain=label, value=pack[key], prefix=prefix)
            continue
        canonical = prefix + key.rsplit(".", 1)[-1]
        for token in (normalize_token(value), normalize_token(canonical)):
            other = seen.get(token)
            if other is not None and other != key:
                fail("collision", key=key, other_key=other, domain=label, token=token)
            seen[token] = key


def validate_merged(pack: Mapping[str, str], reference: Mapping[str, str], *, families: Iterable[str],
                    areas: Mapping[str, Iterable[str]], verbs: Mapping[tuple[str, str], Iterable[str]],
                    leaves: Mapping, fail: Failure,
                    finite_domains: Mapping[str, Iterable[str]] | None = None,
                    field_domains: Mapping[str, Iterable[str]] | None = None) -> None:
    """Validate complete fallback text and each admitted token domain, reporting every problem through fail."""

    _entries(reference, None, fail=fail, role="reference")
    _entries(pack, reference, fail=fail, role="merged")
    for key in reference:
        if key not in pack:
            fail("missing_key", key=key, role="merged")
    _templates(pack, reference, leaves, fail)
    _domain(pack, "family", (("family." + name, "") for name in families), fail)
    for family, names in areas.items():
        _domain(pack, "area." + family, (("area." + name, "") for name in names), fail)
    for (family, area), names in verbs.items():
        _domain(pack, f"verb.{family}.{area}", (("verb." + name, "") for name in names), fail)
    for path, leaf in leaves.items():
        entries = (("flag." + flag.lstrip("-"), "--" if flag.startswith("--") else "-")
                   for flag in (*leaf.flags, "--help"))
        _domain(pack, "flag." + ".".join(path), entries, fail)
    for label, keys in (finite_domains or {}).items():
        _domain(pack, label, ((key, "") for key in keys), fail)
    for label, names in (field_domains or {}).items():
        _domain(pack, "field." + label, (("field." + name, "") for name in names), fail)
