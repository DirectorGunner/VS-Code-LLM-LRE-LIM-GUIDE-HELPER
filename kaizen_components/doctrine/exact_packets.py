"""Exact authored revision records and compact instructional Markdown rendering."""

from __future__ import annotations

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

from dataclasses import dataclass
import hashlib
import re
from typing import NoReturn

from ..denials import KaizenDenied
from .authored_hashes import authored_bytes, canonical_bytes, envelope_sha256, revision_envelope
from .document_metadata import markdown_tokens
from .item_metadata import DRAFT, in_force
from .markdown_records import _BLOCKS, inline_text
from .portable_metadata import IDENTITY

FIELDS = {"schema_version", "entity_id", "revision_id", "revision_sha256", "body_sha256",
          "body_bytes", "term", "metadata", "placement", "predecessor"}
TEXT = {
    "action": "correct the named packet without changing its approved authored body",
    "shape": "invalid exact packet fields or values",
    "document": "exact packets require a version 2 rule or definition document",
    "boundary": "packet framing or declared body byte boundaries do not match",
    "hash": "authored body or revision metadata checksum does not match",
    "syntax": "unsupported body syntax; use supported Markdown without external reference definitions",
    "empty": "a marked item document requires at least one nonempty item",
    "duplicate": "an entity occurs more than once in the document",
}


_OWNED_TEXT = TEXT
_DEFAULT_TEXT = TEXT.copy()


def _message(name):
    value = TEXT[name]
    if TEXT is not _OWNED_TEXT or value is not _DEFAULT_TEXT.get(name):
        return value
    if name == 'action':
        return display.text('core.manage.source_messages.packet.action')
    if name == 'shape':
        return display.text('core.manage.source_messages.packet.shape')
    if name == 'document':
        return display.text('core.manage.source_messages.packet.document')
    if name == 'boundary':
        return display.text('core.manage.source_messages.packet.boundary')
    if name == 'hash':
        return display.text('core.manage.source_messages.packet.hash')
    if name == 'syntax':
        return display.text('core.manage.source_messages.packet.syntax')
    if name == 'empty':
        return display.text('core.manage.source_messages.packet.empty')
    if name == 'duplicate':
        return display.text('core.manage.source_messages.packet.duplicate')
    return value


def _deny(source: str, reason: str, **details) -> NoReturn:
    owned_reason, action = _message(reason), _message("action")
    raise attach_denial(KaizenDenied('DENIED_RULE_PACKET', {
        "source_doc": source, "reason": owned_reason.canonical if isinstance(owned_reason, display.Message) else owned_reason,
        **details, "required_action": action.canonical if isinstance(action, display.Message) else action,
    }, exit_code=2), reason=owned_reason, required_action=action)


@dataclass(frozen=True)
class ExactPacket:
    kind: str
    fields: dict
    body: str
    body_span: tuple[int, int]
    packet_span: tuple[int, int]

    @property
    def entity_id(self) -> str:
        return self.fields["entity_id"]

    @property
    def revision_id(self) -> str:
        return self.fields["revision_id"]


def validate_body(body: str, source: str) -> None:
    """Validate display grammar independently; the token view never supplies stored prose."""
    if not body.strip() or "\x00" in body:
        _deny(source, "empty")
    for token in markdown_tokens(body, source):
        if token.type == "inline":
            inline_text(token, source)
        elif token.type == "fence":
            # An unterminated fence would display generated packet framing as code.
            span = token.map
            assert span is not None
            last = body.replace("\r\n", "\n").replace("\r", "\n").split("\n")[span[1] - 1]
            closing = r" {0,3}" + re.escape(token.markup[0]) + "{" + str(len(token.markup)) + r",}[ \t]*"
            if span[1] - span[0] < 2 or re.fullmatch(closing, last) is None:
                _deny(source, "syntax", block="unclosed fence")
        elif token.type not in _BLOCKS | {"code_block"}:
            _deny(source, "syntax", block=token.type)


def _escape_heading(text: str) -> str:
    return re.sub(r"([\\`*_{}\[\]()#+.!<>|~&])", r"\\\1", text)


def heading_label(kind: str, fields: dict) -> str:
    label = fields["placement"]["display_id"]
    if kind == "definition":
        label += ": " + fields["term"]
    if not in_force(fields["metadata"]):
        label += f" ({DRAFT})"
    return label


def packet_fields(*, entity_id: str, kind: str, body: str, term: str, metadata: dict,
                  placement: dict, predecessor: dict | None) -> dict:
    envelope = revision_envelope(entity_id=entity_id, kind=kind, body=body, term=term,
                                 metadata=metadata, placement=placement, predecessor=predecessor)
    checksum = envelope_sha256(envelope)
    return {key: value for key, value in envelope.items() if key != "kind"} | {
        "schema_version": 2, "revision_id": "revision_" + checksum,
        "revision_sha256": checksum, "body_bytes": len(authored_bytes(body)),
    }


def _validate_fields(fields: dict, kind: str, source: str) -> None:
    if set(fields) != FIELDS or type(fields["schema_version"]) is not int or fields["schema_version"] != 2:
        _deny(source, "shape")
    if not isinstance(fields["entity_id"], str) or not IDENTITY.fullmatch(fields["entity_id"]):
        _deny(source, "shape", field="entity_id")
    if type(fields["body_bytes"]) is not int or fields["body_bytes"] < 1:
        _deny(source, "shape", field="body_bytes")
    for key in ("body_sha256", "revision_sha256"):
        if not isinstance(fields[key], str) or re.fullmatch(r"[0-9a-f]{64}", fields[key]) is None:
            _deny(source, "shape", field=key)
    if fields["revision_id"] != "revision_" + fields["revision_sha256"]:
        _deny(source, "hash", field="revision_id")
    term = fields["term"]
    if not isinstance(term, str) or any(c in term for c in "\r\n\x00") or \
            (kind == "rule" and term != "") or (kind == "definition" and not term.strip()):
        _deny(source, "shape", field="term")
    placement = fields["placement"]
    if type(placement) is not dict or set(placement) != {"document_id", "display_id", "order"}:
        _deny(source, "shape", field="placement")
    if not isinstance(placement["document_id"], str) or not IDENTITY.fullmatch(placement["document_id"]):
        _deny(source, "shape", field="document_id")
    label = placement["display_id"]
    if not isinstance(label, str) or not label.strip() or any(c in label for c in "\r\n\x00"):
        _deny(source, "shape", field="display_id")
    if type(placement["order"]) is not int or placement["order"] < 1 or type(fields["metadata"]) is not dict:
        _deny(source, "shape", field="metadata/order")
    if {"approval", "draft"} & fields["metadata"].keys() or fields["metadata"].get("status", DRAFT) != DRAFT:
        _deny(source, "shape", field="status")
    previous = fields["predecessor"]
    if previous is not None and (type(previous) is not dict or set(previous) != {"revision_id", "sha256"}
                                 or not isinstance(previous["sha256"], str)
                                 or re.fullmatch(r"[0-9a-f]{64}", previous["sha256"]) is None
                                 or previous["revision_id"] != "revision_" + previous["sha256"]):
        _deny(source, "shape", field="predecessor")
    try:
        canonical_bytes(fields)
    except (TypeError, ValueError, UnicodeEncodeError):
        _deny(source, "shape", field="metadata encoding")


def render_packet(kind: str, fields: dict, body: str) -> bytes:
    source = "publication packet"
    if kind not in ("rule", "definition"):
        _deny(source, "shape", field="kind")
    _validate_fields(fields, kind, source)
    _verify_body(fields, kind, body, source)
    # Escape comment delimiters in JSON without changing decoded metadata strings.
    metadata = canonical_bytes({"entity_id": fields["entity_id"], **fields["metadata"]})
    metadata = metadata.replace(b"<", b"\\u003c").replace(b">", b"\\u003e")
    heading = ("### " + _escape_heading(heading_label(kind, fields)) + "\n\n").encode("utf-8")
    opening = b"<!-- kaizen-" + kind.encode("ascii") + b" " + metadata + b" -->\n"
    return heading + opening + authored_bytes(body) + f"\n\n<!-- /kaizen-{kind} -->\n".encode("ascii")


def _verify_body(fields: dict, kind: str, body: str, source: str) -> None:
    try:
        raw = authored_bytes(body)
    except (TypeError, UnicodeEncodeError):
        _deny(source, "shape", field="body encoding")
    if len(raw) != fields["body_bytes"] or hashlib.sha256(raw).hexdigest() != fields["body_sha256"]:
        _deny(source, "hash", field="body")
    envelope = revision_envelope(kind=kind, body=body, **{
        key: fields[key] for key in ("entity_id", "term", "metadata", "placement", "predecessor")})
    if envelope_sha256(envelope) != fields["revision_sha256"]:
        _deny(source, "hash", field="revision")
    validate_body(body, source)


def read_exact_packets(raw: bytes, source: str, *, manifest: dict | None = None) -> tuple[ExactPacket, ...]:
    from .compact_reader import read_items

    return read_items(raw, source, manifest=manifest)
