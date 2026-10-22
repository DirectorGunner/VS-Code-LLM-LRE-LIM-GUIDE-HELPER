"""Optional exact-span readers for configured framework paragraphs and setup list items."""

import re

from .document_metadata import markdown_tokens
from .exact_packets import ExactPacket, packet_fields, validate_body
from .portable_discovery import PortableDocument
from .portable_metadata import validate_document_metadata
from .source_configuration import invalid_configuration


def _record(raw, source, metadata, identity, label, order, span, packet_span, categories):
    body = raw[slice(*span)].decode("utf-8")
    validate_body(body, source)
    fields = packet_fields(entity_id=identity, kind="rule", body=body, term="",
                           metadata={"categories": categories},
                           placement={"document_id": metadata["document_id"], "display_id": label, "order": order},
                           predecessor=None)
    return ExactPacket("rule", fields, body, span, packet_span)


def _framework(source: str, raw: bytes, options: dict, metadata: dict) -> tuple:
    sections = options.get("sections")
    if type(sections) is not dict or not sections or any(
            type(heading) is not str or type(item) is not dict or set(item) != {"entity_id", "display_id"}
            for heading, item in sections.items()):
        invalid_configuration("shape", field="adapter.sections", path=source)
    text = raw.decode("utf-8")
    tokens = markdown_tokens(text, source)
    offsets = [0] + [match.end() for match in re.finditer(rb"\r\n|\r|\n", raw)] + [len(raw)]
    numbered = [(index, token) for index, token in enumerate(tokens) if token.type == "heading_open"
                and token.tag == "h2" and re.match(r"[0-9]+\. ", tokens[index + 1].content)]
    if len(numbered) != len(sections) or {tokens[index + 1].content for index, _ in numbered} != set(sections):
        invalid_configuration("shape", field="framework section count", path=source)
    records = []
    for order, (index, heading) in enumerate(numbered, 1):
        declared = sections[tokens[index + 1].content]
        if index + 5 >= len(tokens) or \
                tokens[index + 3].type != "paragraph_open":
            invalid_configuration("shape", field="framework first paragraph", path=source)
        paragraph = tokens[index + 3]
        assert paragraph.map is not None and heading.map is not None
        span = (offsets[paragraph.map[0]], offsets[paragraph.map[1]])
        records.append(_record(raw, source, metadata, declared["entity_id"], declared["display_id"],
                               order, span, (offsets[heading.map[0]], span[1]), ["all"]))
    return tuple(records)


_LIST_ITEM = re.compile(r'<li\s+id="(?P<id>[^"]+)"(?P<attrs>[^>]*)>'
                        r'<a\s+class="rule-id"\s+href="#[^"]+">(?P<label>[^<]+)</a>'
                        r'(?P<body>.*?)</li>', re.DOTALL)


def _setup(source: str, raw: bytes, options: dict, metadata: dict) -> tuple:
    identities = options.get("items")
    if type(identities) is not dict or not identities:
        invalid_configuration("shape", field="adapter.items", path=source)
    text = raw.decode("utf-8")
    matches = list(_LIST_ITEM.finditer(text))
    labels = [match["id"] for match in matches]
    if len(labels) != len(set(labels)) or set(labels) != set(identities) or \
            len(re.findall(r'<li\s+id=', text)) != len(matches):
        invalid_configuration("shape", field="setup item coverage", path=source)
    records = []
    for order, match in enumerate(matches, 1):
        if match["label"] != match["id"]:
            invalid_configuration("shape", field="setup item label", path=source)
        categories = re.findall(r'\sdata-categories="([^"]+)"', match["attrs"])
        if len(categories) != 1:
            invalid_configuration("shape", field="setup categories", path=source)
        start, end = match.span("body")
        span = len(text[:start].encode("utf-8")), len(text[:end].encode("utf-8"))
        packet_span = len(text[:match.start()].encode("utf-8")), len(text[:match.end()].encode("utf-8"))
        records.append(_record(raw, source, metadata, identities[match["id"]], match["id"], order,
                               span, packet_span, categories[0].split(",")))
    return tuple(records)


READERS = {"framework-paragraphs": _framework, "html-rule-list": _setup}


def read_structural_source(source: str, raw: bytes, options: dict) -> PortableDocument:
    if type(options) is not dict or options.get("reader") not in READERS or "metadata" not in options:
        invalid_configuration("shape", field="adapter", path=source)
    reader = options["reader"]
    allowed = {"reader", "metadata", "sections" if reader == "framework-paragraphs" else "items"}
    if set(options) != allowed:
        invalid_configuration("shape", field="adapter fields", path=source)
    metadata = validate_document_metadata(options["metadata"], source)
    if metadata["kind"] != "rules":
        invalid_configuration("shape", field="adapter kind", path=source)
    records = READERS[reader](source, raw, options, metadata)
    return PortableDocument(source, raw, metadata, records)
