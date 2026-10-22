"""Render catalog requests and keep response and repair scope aligned with whole units.

The model sees each span by a short alias, s<ordinal>, in the units, the response contract and the repair
evidence, and its answer is decoded back to the span ids before validation: a span id carries a 64-hex digest
that authenticates the packet, which a cheaper model cannot copy reliably and which it never needs to see.
"""
import re
from string import Template

from kaizen_components.json_text import json_text
from .. import authoring
from ..classification.catalog import active_catalog


def scope_ids(packet, requested):
    selected = set(requested)
    for unit in packet.get("authoring_units", []):
        ids = {part["span_id"] for part in unit["parts"] if part["kind"] == "editable"}
        if ids & selected:
            selected.update(ids)
    return [span["span_id"] for span in packet["spans"] if span["span_id"] in selected]


SPAN_ID = re.compile(r"span-(\d+)-[0-9a-f]{64}")


def alias_of(span_id):
    """The short name the model sees for a span: s<ordinal> for an engine span id, whose ordinal is unique in
    its document, and the id itself for any other form."""

    match = SPAN_ID.fullmatch(str(span_id))
    return f"s{int(match.group(1))}" if match else str(span_id)


def alias_map(packet):
    """Each span id of the packet's spans and units with its alias; ids that would share an alias keep their
    full ids."""

    ids = [span["span_id"] for span in packet.get("spans", [])]
    for unit in packet.get("authoring_units", []):
        ids.extend(part["span_id"] for part in unit["parts"] if part["kind"] == "editable")
    aliases = {span_id: alias_of(span_id) for span_id in dict.fromkeys(ids)}
    holders = {}
    for span_id, alias in aliases.items():
        holders.setdefault(alias, []).append(span_id)
    for shared in holders.values():
        if len(shared) > 1:
            for span_id in shared:
                aliases[span_id] = span_id
    return aliases


def aliased(value, aliases):
    """The value as the model sees it: every span id in it, as a whole string or inside one, replaced by its
    alias."""

    if isinstance(value, dict):
        return {key: aliased(item, aliases) for key, item in value.items()}
    if isinstance(value, list):
        return [aliased(item, aliases) for item in value]
    if isinstance(value, str):
        if value in aliases:
            return aliases[value]
        if "span-" in value:
            for span_id, alias in aliases.items():
                if alias != span_id and span_id in value:
                    value = value.replace(span_id, alias)
    return value


def decode_response(patches, packet):
    """The model's patches with each alias replaced by its span id; a name that is neither an alias nor a span
    id of the packet stays as it is, for validate_response to refuse."""

    if not isinstance(patches, list):
        return patches
    reverse = {alias: span_id for span_id, alias in alias_map(packet).items()}
    return [{**row, "span_id": reverse.get(row["span_id"], row["span_id"])}
            if isinstance(row, dict) and isinstance(row.get("span_id"), str) else row
            for row in patches]


def expand_defects(packet, defects, patches=()):
    if "authoring_units" not in packet or not defects:
        return defects
    by_id = {row["span"]["span_id"]: row for row in defects}
    previous = {row["span_id"]: row["replacement_text"] for row in patches}
    targets = set(scope_ids(packet, by_id))
    return [by_id.get(span["span_id"], {
        "span": span, "findings": [], "reasons": ["Repair this part with the other parts of its complete unit."],
        "guidance": [], "previous_replacement": previous.get(span["span_id"], ""),
    }) for span in packet["spans"] if span["span_id"] in targets]


def validate_response(patches, targets, *, complete=False):
    expected = [span["span_id"] for span in targets]
    if not isinstance(patches, list) or any(
        not isinstance(row, dict) or set(row) != {"span_id", "replacement_text"}
        or not isinstance(row["span_id"], str) or not isinstance(row["replacement_text"], str)
        for row in patches
    ):
        raise ValueError("authoring response must contain only span_id and replacement_text patches")
    actual = [row["span_id"] for row in patches]
    if len(set(actual)) != len(actual) or actual != [key for key in expected if key in actual]:
        raise ValueError("authoring response has unexpected, repeated, or reordered part IDs")
    if complete and actual != expected:
        raise ValueError("authoring response omitted required editable parts")


def render_request(packet, *, defects=None, preamble=""):
    catalog = active_catalog()
    requested = [row["span"]["span_id"] for row in defects] if defects is not None else [row["span_id"] for row in packet["spans"]]
    ids = scope_ids(packet, requested)
    selected = [unit for unit in packet["authoring_units"] if any(
        part.get("span_id") in ids for part in unit["parts"]
    )]
    # The instructions state the limits from the contract that owns them, its thresholds as placeholders.
    contract = packet.get("author_contract") or authoring.author_contract()
    thresholds = {str(key): str(value) for key, value in (contract.get("thresholds") or {}).items()}
    # The model sees aliases in place of span ids, in the units, the contract and the repair evidence.
    aliases = alias_map(packet)
    values = {
        "document_json": json_text(packet.get("rel")),
        "author_contract_json": json_text(packet.get("author_contract") or {}, sort_keys=True),
        "response_contract_json": json_text({"ordered_span_ids": [aliases.get(key, key) for key in ids]}),
    }
    result = [preamble] if preamble else []
    # The addenda the campaign's active guidance names, in the catalog's order; a name the catalog lacks is ignored.
    named = packet.get("guidance")
    addenda = [catalog.files[entry["file"]] for name, entry in catalog.guidance.items()
               if isinstance(named, list) and name in named]
    # Group adjacent units only: source order remains visible even with multiple policies.
    from itertools import groupby
    for name, grouped in groupby(selected, key=lambda unit: unit["presentation"]):
        presentation = catalog.presentations[name]
        group = list(grouped)
        fields = {**values, "units_json": json_text(aliased(group, aliases), indent=2)}
        if defects is not None:
            fields["defects_json"] = json_text(aliased(defects, aliases), indent=2)
        template = catalog.files[presentation["repair_file" if defects is not None else "request_file"]]
        result.extend((Template(catalog.files[presentation["instructions_file"]]).substitute(thresholds), *addenda,
                       Template(template).substitute(fields)))
    return "\n\n".join(result)
