"""Extract bounded Markdown rule/definition packets, identities, and visible prose."""

from __future__ import annotations

from kaizen_components import message_display as display

import re
from dataclasses import dataclass

from .document_metadata import directives, document_kind, invalid, markdown_tokens

_IDS = {"rule": re.compile(r"(?:EXT|FLT|KAI|SKILL)-[0-9]{3}"),
        "definition": re.compile(r"(?:DIC|KAI|EXT)-[0-9]{3}")}
_COMMON = {"id", "status", "approved-sha256"}
_FIELDS = {"rule": _COMMON | {"data-categories"},
           "definition": _COMMON | {"data-semantic-key", "data-category"}}
_INLINE = {"strong_open", "strong_close", "em_open", "em_close", "link_open", "link_close"}
_BLOCKS = {"paragraph_open", "paragraph_close", "bullet_list_open", "bullet_list_close",
           "ordered_list_open", "ordered_list_close", "list_item_open", "list_item_close",
           "blockquote_open", "blockquote_close", "table_open", "table_close", "thead_open",
           "thead_close", "tbody_open", "tbody_close", "tr_open", "tr_close", "th_open",
           "th_close", "td_open", "td_close"}


@dataclass(frozen=True)
class MarkdownRecord:
    metadata: dict[str, str]
    body: str
    term: str = ""
    category_label: str = ""
    # Zero-based half-open source line span, including both packet comments.
    line_span: tuple[int, int] = (0, 0)


def inline_text(token, source: str) -> str:
    pieces = []
    for child in token.children or ():
        if child.type in {"text", "code_inline"}:
            pieces.append(child.content)
        elif child.type in {"softbreak", "hardbreak"}:
            pieces.append(" ")
        elif child.type not in _INLINE:
            invalid(source, display.text('core.manage.source_messages.markdown.inline', token_type=display.capture(child.type)))
    return " ".join("".join(pieces).split())


def _metadata(data: dict, kind: str, source: str) -> None:
    if set(data) - _FIELDS[kind] or any(not isinstance(value, str) for value in data.values()):
        invalid(source, display.text('core.manage.source_messages.markdown.fields'))
    if _IDS[kind].fullmatch(data.get("id", "")) is None:
        invalid(source, display.text('core.manage.source_messages.markdown.identity'))
    if kind == "definition" and any(not data.get(key, "").strip()
                                    for key in ("data-semantic-key", "data-category")):
        invalid(source, display.text('core.manage.source_messages.markdown.definition_fields'))


def _body(segment: str, data: dict, kind: str, source: str, span: tuple) -> MarkdownRecord:
    tokens = markdown_tokens(segment, source)
    identifier = data["id"]
    # Empty explicit anchors survive GitHub rendering without affecting approval prose.
    anchor = f'<a name="{identifier}"></a>'
    if len(tokens) < 3 or tokens[0].type != "paragraph_open" \
            or tokens[1].type != "inline" or tokens[1].content != anchor \
            or tokens[2].type != "paragraph_close":
        invalid(source, display.text('core.manage.source_messages.markdown.anchor', identifier=display.capture(identifier)))
    if len(tokens) < 6 or tokens[3].type != "heading_open" or tokens[3].tag != "h3" \
            or tokens[4].type != "inline" or tokens[5].type != "heading_close":
        invalid(source, display.text('core.manage.source_messages.markdown.heading', identifier=display.capture(identifier)))
    title = inline_text(tokens[4], source)
    term, category, offset = "", "", 6
    if kind == "rule":
        if title != identifier:
            invalid(source, display.text('core.manage.source_messages.markdown.rule_heading'))
    else:
        prefix = identifier + ": "
        if not title.startswith(prefix) or not title[len(prefix):].strip():
            invalid(source, display.text('core.manage.source_messages.markdown.definition_heading'))
        term = title[len(prefix):]
        if len(tokens) < 9 or tokens[6].type != "paragraph_open" or tokens[7].type != "inline" \
                or tokens[8].type != "paragraph_close":
            invalid(source, display.text('core.manage.source_messages.markdown.category'))
        category, offset = inline_text(tokens[7], source), 9
    pieces = []
    for token in tokens[offset:]:
        if token.type == "inline":
            pieces.append(inline_text(token, source))
        elif token.type in {"fence", "code_block"}:
            pieces.append(token.content)
        elif token.type not in _BLOCKS:
            invalid(source, display.text('core.manage.source_messages.markdown.block', token_type=display.capture(token.type)))
    body = " ".join(" ".join(pieces).split())
    if not body:
        invalid(source, display.text('core.manage.source_messages.markdown.empty'))
    return MarkdownRecord(data, body, term, category, span)


def parse_records(text: str, source: str, kind: str) -> list[MarkdownRecord]:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    expected = {"rule": "rules", "definition": "definitions"}[kind]
    if document_kind(text, source) != expected:
        invalid(source, display.text('core.manage.source_messages.markdown.document', expected=display.capture(expected)))
    tokens = markdown_tokens(text, source)
    lines, records, opening, seen = text.split("\n"), [], None, set()
    for directive, data, span in directives(tokens, source):
        if directive == "document":
            continue
        if directive == kind:
            if opening is not None:
                invalid(source, display.text('core.manage.source_messages.markdown.nested'), line=span[0] + 1)
            assert data is not None
            _metadata(data, kind, source)
            if data["id"] in seen:
                invalid(source, display.text('core.manage.source_messages.markdown.duplicate'), line=span[0] + 1)
            seen.add(data["id"])
            opening = data, span
        elif directive == "/" + kind:
            if opening is None:
                invalid(source, display.text('core.manage.source_messages.markdown.close'), line=span[0] + 1)
            data, start = opening
            records.append(_body("\n".join(lines[start[1]:span[0]]), data, kind,
                                 source, (start[0], span[1])))
            opening = None
        else:
            invalid(source, display.text('core.manage.source_messages.markdown.kind'), line=span[0] + 1)
    if opening is not None or not records:
        invalid(source, display.text('core.manage.source_messages.markdown.unclosed'))
    for token in tokens:
        if token.type != "inline" or token.map is None:
            continue
        # An identity anchor outside its packet must not disappear from the projection.
        anchor = re.fullmatch(r'<a name="([A-Z]+-[0-9]+)"></a>', token.content)
        if anchor and not any(start <= token.map[0] < end for start, end in
                              (record.line_span for record in records)):
            invalid(source, display.text('core.manage.source_messages.markdown.outside'), line=token.map[0] + 1)
    return records
