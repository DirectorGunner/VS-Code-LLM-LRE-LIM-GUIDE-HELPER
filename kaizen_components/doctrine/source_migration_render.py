"""Render candidate packet framing without rewriting source-authored item bodies."""

from kaizen_components import message_display as display

from .document_operations import render_document_marker
from .exact_packets import read_exact_packets, render_packet
from .integrity_manifest import item_entry
from .source_archives import archive_denial
from .source_migration_read import marker_span


def render_source_candidate(document, config):
    if document.metadata["edit_ownership"] == "human":
        return document.raw, [{"text": document.raw.decode()}]
    start, end = marker_span(document)
    slots: list[tuple[int, int, dict[str, object], bytes]] = [
        (start, end, {"document_metadata": True}, render_document_marker(document.metadata))]
    for packet in document.packets:
        slots.append((*packet.packet_span, {"entity_id": packet.entity_id}, render_packet(packet.kind, packet.fields, packet.body)))
    if config.adapters.get(document.path, {}).get("reader") == "html-rule-list":
        first, last = document.packets[0].packet_span[0], document.packets[-1].packet_span[1]
        opening = document.raw.rfind(b"<ul>", 0, first)
        closing = document.raw.find(b"</ul>", last)
        if opening < 0 or closing < 0 or document.raw[opening + 4:first].strip() or document.raw[last:closing].strip():
            archive_denial(display.text('core.manage.source_workflow.render.boundaries'))
        slots.extend(((opening, opening + 4, {"text": ""}, b""), (closing, closing + 5, {"text": ""}, b"")))
    output, framing, cursor = [], [], 0
    for start, end, slot, raw in sorted(slots, key=lambda value: value[0]):
        if start < cursor:
            archive_denial(display.text('core.manage.source_workflow.render.overlap'))
        if start > cursor:
            text = document.raw[cursor:start]
            output.append(text)
            framing.append({"text": text.decode()})
        output.append(raw)
        framing.append(slot)
        cursor = end
    if cursor < len(document.raw):
        output.append(document.raw[cursor:])
        framing.append({"text": document.raw[cursor:].decode()})
    rendered = b"".join(output)
    if document.metadata["kind"] != "design-reference":
        packets = read_exact_packets(rendered, document.path, manifest={
            packet.entity_id: item_entry(packet.fields) for packet in document.packets})
        if [(item.entity_id, item.body) for item in packets] != [(item.entity_id, item.body) for item in document.packets]:
            archive_denial(display.text('core.manage.source_workflow.render.identity'))
    return rendered, framing
