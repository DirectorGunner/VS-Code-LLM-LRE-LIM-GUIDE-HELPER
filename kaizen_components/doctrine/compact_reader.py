"""Read item prose by exact byte bounds while accepting equivalent Markdown framing."""
from __future__ import annotations

import re

from .document_metadata import directives, document_metadata, markdown_tokens
from .exact_packets import ExactPacket, _deny, _validate_fields, _verify_body, heading_label, packet_fields
from .integrity_manifest import validate_entry
from .item_metadata import in_force
from .markdown_records import inline_text


def read_items(raw: bytes, source: str, *, manifest: dict | None) -> tuple[ExactPacket, ...]:
    try:
        text = raw.decode("utf-8")
    except UnicodeError:
        _deny(source, "shape", field="UTF-8")
    document = document_metadata(text, source)
    if not document or document["schema_version"] != 2 or document["kind"] not in ("rules", "definitions"):
        _deny(source, "document")
    if type(manifest) is not dict or not manifest:
        _deny(source, "shape", field="published integrity manifest")
    kind = "rule" if document["kind"] == "rules" else "definition"
    offsets = [0] + [match.end() for match in re.finditer(rb"\r\n|\r|\n", raw)] + [len(raw)]
    tokens = markdown_tokens(text, source)
    declared = list(directives(tokens, source))
    headings = [(token.map, tokens[index + 1]) for index, token in enumerate(tokens)
                if token.type == "heading_open" and token.tag == "h3" and token.level == 0 and token.map is not None]
    records, seen, consumed = [], set(), set()
    for index, (name, metadata, span) in enumerate(declared):
        if name == "document" or index in consumed:
            continue
        if name != kind or type(metadata) is not dict or "entity_id" not in metadata:
            _deny(source, "shape", field="item declaration")
        identity = metadata["entity_id"]
        if not isinstance(identity, str):
            _deny(source, "shape", field="entity_id")
        if identity in seen:
            _deny(source, "duplicate", entity_id=identity)
        entry = validate_entry(manifest.get(identity), source)
        candidates = [(heading, title) for heading, title in headings
                      if heading[1] <= span[0] and not raw[offsets[heading[1]]:offsets[span[0]]].strip()]
        if len(candidates) != 1:
            _deny(source, "boundary", field="item heading")
        heading, title = candidates[0]
        label = inline_text(title, source)
        item_metadata = {key: value for key, value in metadata.items() if key != "entity_id"}
        display_id = label.split(":", 1)[0] if kind == "definition" else label
        if kind == "rule" and not in_force(item_metadata) and display_id.endswith(" (draft)"):
            display_id = display_id[:-8]
        start = offsets[span[1]]
        end = start + entry["bytes"]
        if index + 1 >= len(declared) or declared[index + 1][0] != "/" + kind:
            _deny(source, "boundary", field="closing item declaration")
        closing = declared[index + 1][2]
        if end > offsets[closing[0]] or raw[end:offsets[closing[0]]].strip():
            _deny(source, "boundary", field="authored body length")
        try:
            body = raw[start:end].decode("utf-8")
        except UnicodeError:
            _deny(source, "boundary", field="UTF-8 split")
        previous = entry.get("previous")
        fields = packet_fields(entity_id=identity, kind=kind, body=body, term=entry.get("term", ""),
                               metadata=item_metadata,
                               placement={"document_id": document["document_id"], "display_id": display_id,
                                          "order": entry["order"]},
                               predecessor={"revision_id": "revision_" + previous, "sha256": previous} if previous else None)
        _validate_fields(fields, kind, source)
        if fields["revision_sha256"] != entry["revision"] or label != " ".join(heading_label(kind, fields).split()):
            _deny(source, "hash", field="published revision")
        _verify_body(fields, kind, body, source)
        packet_span = (offsets[heading[0]], offsets[closing[1]])
        if records and packet_span[0] < records[-1].packet_span[1]:
            _deny(source, "boundary", field="overlapping items")
        records.append(ExactPacket(kind, fields, body, (start, end), packet_span))
        seen.add(identity)
        consumed.add(index + 1)
    if not records or seen != set(manifest):
        _deny(source, "shape", field="integrity manifest membership")
    return tuple(records)
