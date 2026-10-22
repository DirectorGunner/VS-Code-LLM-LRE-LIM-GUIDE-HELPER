"""Declared CLI field aliases; opaque caller data never participates in translation."""
from __future__ import annotations

from typing import Any

from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi.catalogue import canonical, surface, word
from kaizen_components.savmi.leaf_inputs import LEAF_INPUTS

_BINDING_FIELDS = ("skill", "path", "line_start", "line_end", "content_sha256", "reason", "discovery_source")
_TASK_FIELDS = ("title", "summary", "body", "action", "target", "destination")
_MEMBER_FIELDS = ("plan_id", "plan_revision_id")
# The leaves that take --batch, each with the field a batch line names its record by.
BATCH_ID_FIELDS: dict[tuple[str, str, str], str] = {
    ("adapt", "task", "complete"): "task_id",
    ("adapt", "task", "abandon"): "task_id",
    ("scope", "task", "revise"): "task_id",
}


def nested_fields(key: tuple[str, str, str]) -> dict[str, tuple[str, ...]]:
    """Only these list-of-object locations have a CLI-owned nested schema."""

    declaration = LEAF_INPUTS.get(key)
    fields = {name for name, _ in (*declaration.required, *declaration.optional)} if declaration else set()
    nested = {}
    if "skill_bindings" in fields:
        nested["skill_bindings"] = _BINDING_FIELDS
    if key in {("scope", "plan", "create"), ("scope", "research", "create"),
               ("scope", "plan", "revise"), ("scope", "research", "revise")}:
        nested["tasks"] = _TASK_FIELDS
    if key in {("scope", "program", "create"), ("scope", "program", "revise")}:
        nested["members"] = _MEMBER_FIELDS
    return nested


def top_level_names(key: tuple[str, str, str]) -> tuple[str, ...]:
    """A leaf's translatable top-level keys: its declared fields, then each nested location it declares, such as the
    tasks of a TASKLIST file, which create reads from its own file rather than accepting as a declared field."""

    declaration = LEAF_INPUTS.get(key)
    declared = (*declaration.required, *declaration.optional) if declaration else ()
    return tuple(dict.fromkeys((*(name for name, _ in declared), *nested_fields(key))))


def batch_names(key: tuple[str, str, str]) -> tuple[str, ...]:
    """The names a batch line of a leaf may hold: the field naming its record, then the fields one call takes."""

    return (BATCH_ID_FIELDS[key], *top_level_names(key))


def field_domains() -> dict[str, tuple[str, ...]]:
    """Pure domain declarations consumed by catalogue admission, without resolving any text."""

    domains = {}
    for key in LEAF_INPUTS:
        root = ".".join(key)
        domains[root] = top_level_names(key)
        for location, names in nested_fields(key).items():
            domains[root + "." + location + "[]"] = names
        if key in BATCH_ID_FIELDS:
            domains[root + ".batch[]"] = batch_names(key)
    return domains


def _object(payload: dict[str, Any], names: tuple[str, ...], location: str) -> dict[str, Any]:
    result = {}
    authored = {}
    for supplied, value in payload.items():
        name = canonical("field", supplied, names) or supplied
        if name in result:
            raise KaizenDenied("DENIED_PAYLOAD_FIELD_DUPLICATE", {
                "field": name, "location": location, "keys": [authored[name], supplied],
                "required_action": word("request.duplicate_field"),
                "example": {surface("field", name): word("request.example_value")},
            }, exit_code=2)
        result[name] = value
        authored[name] = supplied
    return result


def normalize_payload(leaf, payload: dict[str, Any]) -> dict[str, Any]:
    """Translate declared keys while retaining missing values, types and opaque structures."""

    key = (leaf.family, leaf.area, leaf.verb)
    declaration = LEAF_INPUTS.get(key)
    if declaration is None:
        return payload
    result = _object(payload, top_level_names(key), ".".join(key))
    for field, children in nested_fields(key).items():
        value = result.get(field)
        if isinstance(value, list):
            result[field] = [_object(item, children, f"{field}[{index}]") if isinstance(item, dict) else item
                             for index, item in enumerate(value)]
    from kaizen_components.savmi.choice_translation import normalize_values

    return normalize_values(leaf, result)


def normalize_batch_line(leaf, line: dict[str, Any], number: int) -> dict[str, Any]:
    """Translate one batch line's names as a single payload's are translated, the record's id field included."""

    key = (leaf.family, leaf.area, leaf.verb)
    from kaizen_components.savmi.choice_translation import normalize_values

    return normalize_values(leaf, _object(line, batch_names(key), ".".join(key) + f".batch[{number}]"))
