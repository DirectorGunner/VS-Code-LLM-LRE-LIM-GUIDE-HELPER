"""Read versioned document declarations from Markdown blocks and HTML comments."""

from __future__ import annotations

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

import json
import re
from html.parser import HTMLParser
from typing import NoReturn

from markdown_it import MarkdownIt

from ..denials import KaizenDenied

# A translated page opens with a kaizen-language-pack comment. It names the page's language and declares no doctrine.
_DIRECTIVE = re.compile(r"<!--\s*/?kaizen-(?!language-pack\b)", re.IGNORECASE)
_PACKET = re.compile(r"<!-- kaizen-(document|rule|definition)\s+(.*?)\s*-->", re.DOTALL)
_END = re.compile(r"<!-- /kaizen-(rule|definition) -->")
_BODY_BOUNDARY = re.compile(r"<!-- (/?)kaizen-body -->")
_DISCLOSURE_BOUNDARY = re.compile(r"<!-- /?kaizen-disclosure -->")


def invalid(source: str, reason: str | display.Message, *, line: int | None = None) -> NoReturn:
    action = display.text('core.manage.source_messages.document.action')
    fields: dict[str, str | int] = {"source_doc": source,
                                    "reason": reason.canonical if isinstance(reason, display.Message) else reason,
                                    "required_action": action.canonical}
    if line is not None:
        fields["line"] = line
    raise attach_denial(KaizenDenied("DENIED_DOCTRINE_DOCUMENT_INVALID", fields, exit_code=2),
                        reason=reason, required_action=action)


def strict_object(value: str, source: str) -> dict:
    def unique(pairs):
        result = {}
        for key, item in pairs:
            if key in result:
                invalid(source, display.text('core.manage.source_messages.document.duplicate', entry=display.capture(key)))
            result[key] = item
        return result

    try:
        result = json.loads(value, object_pairs_hook=unique)
    except ValueError:
        invalid(source, display.text('core.manage.source_messages.document.json'))
    if not isinstance(result, dict):
        invalid(source, display.text('core.manage.source_messages.document.object'))
    return result


def markdown_tokens(text: str, source: str):
    """CommonMark with tables; references cannot acquire meaning outside their packet."""
    env = {}
    tokens = MarkdownIt("commonmark").enable("table").parse(text, env)
    if env.get("references"):
        invalid(source, display.text('core.manage.source_messages.document.links'))
    return tokens


def directives(tokens, source: str):
    """Yield only top-level comment declarations; code examples never declare records."""
    for token in tokens:
        candidates = [token] if token.type == "html_block" else [
            child for child in (token.children or ()) if child.type == "html_inline"
        ]
        for candidate in candidates:
            content = candidate.content.strip()
            if not _DIRECTIVE.search(content):
                continue
            line = token.map[0] + 1 if token.map else None
            if token.type != "html_block" or token.level != 0:
                invalid(source, display.text('core.manage.source_messages.document.standalone'), line=line)
            if _DISCLOSURE_BOUNDARY.fullmatch(content):
                continue
            opening = _PACKET.fullmatch(content)
            closing = _END.fullmatch(content)
            boundary = _BODY_BOUNDARY.fullmatch(content)
            if opening:
                yield opening[1], strict_object(opening[2], source), token.map
            elif closing:
                yield "/" + closing[1], None, token.map
            elif boundary:
                yield boundary[1] + "body", None, token.map
            else:
                invalid(source, display.text('core.manage.source_messages.document.comment'), line=line)


class _HtmlMarkers(HTMLParser):
    """Only comments before the HTML element can declare the document."""

    def __init__(self):
        super().__init__()
        self.started = False
        self.markers = []

    def handle_starttag(self, tag, attrs):
        self.started = True

    def handle_comment(self, data):
        content = "<!--" + data + "-->"
        if _DIRECTIVE.search(content):
            self.markers.append((content, self.started))

    def handle_data(self, data):
        if not self.started and _DIRECTIVE.search(data):
            self.markers.append((data, False))


def document_metadata(text: str, source: str) -> dict | None:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if source.lower().endswith(".html"):
        parser = _HtmlMarkers()
        parser.feed(text)
        if parser.cdata_elem is None and _DIRECTIVE.search(parser.rawdata):
            invalid(source, display.text('core.manage.source_messages.document.unterminated'))
        parser.close()
        markers = []
        for content, started in parser.markers:
            match = _PACKET.fullmatch(content)
            if started or match is None or match[1] != "document":
                invalid(source, display.text('core.manage.source_messages.document.html'))
            markers.append(strict_object(match[2], source))
    else:
        # Unmarked manuals may freely use reference links. Validate the full grammar only
        # after finding an actual declaration outside code examples.
        tokens = MarkdownIt("commonmark").enable("table").parse(text)
        declarations = list(directives(tokens, source))
        markers = [data for kind, data, _span in declarations if kind == "document" and data is not None]
        if declarations and (not markers or declarations[0][0] != "document"):
            invalid(source, display.text('core.manage.source_messages.document.first'))
    if not markers:
        return None
    if len(markers) != 1:
        invalid(source, display.text('core.manage.source_messages.document.count'))
    metadata = markers[0]
    if metadata.get("schema_version") == 2:
        from .portable_metadata import validate_document_metadata

        return validate_document_metadata(metadata, source)
    if set(metadata) != {"schema_version", "kind"} or type(metadata["schema_version"]) is not int \
            or metadata["schema_version"] != 1:
        invalid(source, display.text('core.manage.source_messages.document.version'))
    allowed = {"design-reference"} if source.lower().endswith(".html") else {"rules", "definitions"}
    if not isinstance(metadata["kind"], str) or metadata["kind"] not in allowed:
        invalid(source, display.text('core.manage.source_messages.document.kind'))
    return metadata


def document_kind(text: str, source: str) -> str | None:
    metadata = document_metadata(text, source)
    return metadata["kind"] if metadata else None
