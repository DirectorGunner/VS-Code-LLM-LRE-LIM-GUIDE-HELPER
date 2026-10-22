"""Read independent sync candidates while retaining exact original UTF-8 byte spans."""

from dataclasses import dataclass
import re

from markdown_it import MarkdownIt

from ..denials import KaizenDenied
from ..paths import shown_error
from .document_metadata import strict_object
from .exact_packets import validate_body

OPEN = re.compile(r"<!-- kaizen-(rule|definition)\s+(.*?)\s*-->", re.DOTALL)
START = re.compile(r"<!--\s*kaizen-(rule|definition)\b")


@dataclass(frozen=True)
class SyncCandidate:
    packet_span: tuple[int, int]
    body_span: tuple[int, int] | None
    fields: dict | None
    body: str | None
    findings: tuple[dict, ...] = ()


def sync_candidates(raw: bytes, source: str, kind: str) -> list[SyncCandidate]:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return [SyncCandidate((0, len(raw)), None, None, None, ({"reason": "source is not valid UTF-8"},))]
    offsets = [0] + [match.end() for match in re.finditer(rb"\r\n|\r|\n", raw)]
    if offsets[-1] != len(raw):
        offsets.append(len(raw))
    tokens = MarkdownIt("commonmark").enable("table").parse(text)
    comments = [(token, token.map[0]) for token in tokens
                if token.type == "html_block" and token.level == 0 and token.map]
    packets, pending = [], None
    for comment, first_line in comments:
        content = comment.content.strip()
        if START.match(content):
            if pending:
                packets.append(_candidate(raw, source, kind, pending, first_line, offsets, tokens, False))
            pending = comment
        elif re.fullmatch(r"<!-- /kaizen-(rule|definition) -->", content) and pending:
            packets.append(_candidate(raw, source, kind, pending, first_line, offsets, tokens,
                                       content == f"<!-- /kaizen-{kind} -->"))
            pending = None
    if pending:
        packets.append(_candidate(raw, source, kind, pending, len(offsets) - 1, offsets, tokens, False))
    return packets or [SyncCandidate((0, len(raw)), None, None, None,
                                      ({"reason": "no standalone rule or definition packets found"},))]


def _candidate(raw, source, kind, opening, end_line, offsets, tokens, closed):
    start, end = offsets[opening.map[0]], offsets[end_line]
    packet_end = end
    if closed:
        closing = next(token for token in tokens if token.type == "html_block" and token.map and token.map[0] == end_line)
        packet_end = offsets[closing.map[1]]
    span = (start, packet_end)
    body_span = None
    try:
        match = OPEN.fullmatch(opening.content.strip())
        if match is None or match[1] != kind or not closed:
            return SyncCandidate(span, None, None, None, ({"reason": "malformed or unclosed item packet"},))
        fields = strict_object(match[2], source)
        inner = [token for token in tokens if token.map and opening.map[1] <= token.map[0] < end_line]
        if "entity_id" in fields:
            body_span, fields, item_start = _compact_body(kind, fields, raw, opening, offsets, tokens, end)
            span = (item_start, packet_end)
        else:
            body_span, term = _initial_body(kind, fields, raw, inner, offsets, end)
            fields = {"term": term, "metadata": ({"categories": [value.strip() for value in fields.get("data-categories", "").split(",")]}
                if kind == "rule" else {"semantic_key": fields.get("data-semantic-key"), "category": fields.get("data-category")}),
                "display_id": fields.get("id")}
        body = raw[body_span[0]:body_span[1]].decode("utf-8")
        validate_body(body, source)
        return SyncCandidate(span, body_span, fields, body)
    except (KaizenDenied, ValueError, KeyError, IndexError, TypeError) as error:
        detail = {"code": error.code, **error.fields} if isinstance(error, KaizenDenied) else {"reason": shown_error(error)}
        return SyncCandidate(span, body_span, None, None, (detail,))


def _compact_body(kind, fields, raw, opening, offsets, tokens, end):
    headings = [token for token in tokens if token.type == "heading_open" and token.tag == "h3"
                and token.map[1] <= opening.map[0]
                and not raw[offsets[token.map[1]]:offsets[opening.map[0]]].strip()]
    if len(headings) != 1:
        raise ValueError("item requires one adjacent level-three heading")
    heading = headings[0]
    line = raw[offsets[heading.map[0]]:offsets[heading.map[1]]].decode().rstrip("\r\n")
    label = re.sub(r"^ {0,3}###[ \t]+", "", line, count=1)
    label = re.sub(r"\\([\\`*_{}\[\]()#+.!<>|~&-])", r"\1", label)
    if fields.get("status") == "draft" and label.endswith(" (draft)"):
        label = label[:-8]
    display, separator, term = label.partition(": ") if kind == "definition" else (label, "", "")
    if kind == "definition" and not separator:
        raise ValueError("definition heading requires its display ID and exact term")
    start = offsets[opening.map[1]]
    boundary = re.search(rb"(\r\n|\r(?!\n)|\n)\1\Z", raw[:end])
    if boundary is None or boundary.start() < start:
        raise ValueError("item closing separator requires two line endings")
    return (start, boundary.start()), {"entity_id": fields["entity_id"], "term": term, "display_id": display,
        "metadata": {key: value for key, value in fields.items() if key != "entity_id"}}, offsets[heading.map[0]]


def _initial_body(kind, fields, raw, tokens, offsets, end):
    headings = [token for token in tokens if token.type == "heading_open"]
    if len(headings) != 1 or headings[0].tag != "h3":
        raise ValueError("item requires its single level-three identity heading")
    heading = headings[0]
    line = raw[offsets[heading.map[0]]:offsets[heading.map[1]]].decode("utf-8").rstrip("\r\n")
    prefix = "### " + str(fields.get("id"))
    term = ""
    if kind == "definition":
        prefix += ": "
        if not line.startswith(prefix):
            raise ValueError("definition heading does not match its metadata identity")
        term = line[len(prefix):]
    elif line != prefix:
        raise ValueError("rule heading does not match its metadata identity")
    following = [token for token in tokens if token.map and token.map[0] >= heading.map[1]]
    if kind == "definition":
        if not following or following[0].type != "paragraph_open":
            raise ValueError("definition category paragraph is missing")
        boundary = following[0].map[1]
        following = [token for token in following if token.map[0] >= boundary]
    if not following:
        raise ValueError("item body is empty")
    return (offsets[following[0].map[0]], end), term
