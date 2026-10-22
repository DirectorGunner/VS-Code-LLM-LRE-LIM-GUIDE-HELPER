"""Prepare exact document operations for Scope authorization and managed publication."""

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

from dataclasses import dataclass, field
import hashlib
from pathlib import Path, PurePosixPath
from typing import NoReturn

from ..denials import KaizenDenied
from .authored_hashes import canonical_bytes, envelope_sha256
from .bootstrap_template import TEMPLATE_PATH
from .document_metadata import document_metadata
from .exact_packets import packet_fields, read_exact_packets, render_packet
from .portable_metadata import validate_document_metadata
from .integrity_manifest import item_entry
from .source_configuration import SourceConfiguration, confined_path
from .source_ownership import assert_model_editable

TEXT = {
    "shape": "supply exact document metadata, framing and selected item revisions, or HTML content for a rules design reference",
    "path": "place the document under a configured source root, never at the instruction-file template",
    "kind": "rules owns rule documents and HTML design references; definitions owns definition documents",
    "member": "select each exact item revision once with matching document identity, kind and order",
    "framing": "framing must contain one document_metadata slot and one slot per selected entity",
    "html": "HTML content must contain the exact approved design-reference metadata",
}


_OWNED_TEXT = TEXT
_DEFAULT_TEXT = TEXT.copy()


def _action(name):
    value = TEXT[name]
    if TEXT is not _OWNED_TEXT or value is not _DEFAULT_TEXT.get(name):
        return value
    if name == 'shape':
        return display.text('core.manage.publication_messages.document.shape')
    if name == 'path':
        return display.text('core.manage.publication_messages.document.path')
    if name == 'kind':
        return display.text('core.manage.publication_messages.document.kind')
    if name == 'member':
        return display.text('core.manage.publication_messages.document.member')
    if name == 'framing':
        return display.text('core.manage.publication_messages.document.framing')
    if name == 'html':
        return display.text('core.manage.publication_messages.document.html')
    return value


def _deny(reason: str, **details) -> NoReturn:
    action = _action(reason)
    raise attach_denial(KaizenDenied("DENIED_RULE_DOCUMENT_OPERATION", {"reason": reason, **details,
        "required_action": action.canonical if isinstance(action, display.Message) else action}, exit_code=2),
        required_action=action)


@dataclass(frozen=True)
class PreparedDocument:
    path: str
    metadata: dict
    raw: bytes | None
    members: tuple[dict, ...]
    operation_sha256: str
    integrity: dict = field(default_factory=dict)

    @property
    def file_sha256(self):
        return hashlib.sha256(self.raw).hexdigest() if self.raw is not None else None


def render_document_marker(metadata: dict) -> bytes:
    serialized = canonical_bytes(metadata).replace(b"<", b"\\u003c").replace(b">", b"\\u003e")
    return b"<!-- kaizen-document\n" + serialized + b"\n-->\n"


def prepare_document(root: Path, config: SourceConfiguration, operation: dict, revisions: dict, *, noun: str) -> PreparedDocument:
    """Pure preparation creates no records or files; the publisher verifies the Scope selection."""
    if type(operation) is not dict or not {"path", "metadata"} <= operation.keys():
        _deny("shape")
    path = operation["path"]
    target = confined_path(root, path)
    location = PurePosixPath(path)
    if path == TEMPLATE_PATH or not any(PurePosixPath(source) in location.parents for source in config.source_roots):
        _deny("path", path=path)
    if type(operation["metadata"]) is not dict:
        _deny("shape")
    metadata = validate_document_metadata(operation["metadata"], path)
    if "preserve" in operation:
        from .preserved_document import prepare_preserved

        return prepare_preserved(root, config, operation, revisions, noun=noun)
    assert_model_editable(metadata, path)
    if target.is_file():
        current = document_metadata(target.read_bytes().decode("utf-8"), path)
        if current and current.get("schema_version") == 2:
            assert_model_editable(current, path)
    if path in config.adapters:
        assert_model_editable(config.adapters[path]["metadata"], path)
    allowed = {"rules": {"rules", "design-reference"}, "definitions": {"definitions"}}
    if noun not in allowed or metadata["kind"] not in allowed[noun] or metadata["scope"] != config.scope:
        _deny("kind")
    if set(operation) == {"path", "metadata", "remove"} and operation["remove"] is True:
        if not target.is_file():
            _deny("path", path=path)
        return PreparedDocument(path, metadata, None, (), envelope_sha256(operation))
    if metadata["kind"] == "design-reference":
        if set(operation) != {"path", "metadata", "content"} or not isinstance(operation["content"], str):
            _deny("shape")
        raw = operation["content"].encode("utf-8")
        if document_metadata(operation["content"], path) != metadata:
            _deny("html")
        return PreparedDocument(path, metadata, raw, (), envelope_sha256(operation))
    if set(operation) != {"path", "metadata", "framing", "members"} or \
            type(operation["framing"]) is not list or type(operation["members"]) is not list or not operation["members"]:
        _deny("shape")
    members, rendered, integrity = [], {}, {}
    expected_kind = "rule" if noun == "rules" else "definition"
    previous_order = 0
    for selected in operation["members"]:
        if type(selected) is not dict or set(selected) != {"entity_id", "revision_id", "revision_sha256"}:
            _deny("member")
        record = revisions.get(selected["revision_id"])
        if record is None or record["entity_id"] != selected["entity_id"] or \
                record["revision_sha256"] != selected["revision_sha256"] or record["kind"] != expected_kind:
            _deny("member")
        if record["namespace_id"] != config.namespace_id or record["audience"] != config.scope:
            _deny("member")
        identity = record["entity_id"]
        placement = record["placement"]
        if identity in rendered or placement["document_id"] != metadata["document_id"] or placement["order"] <= previous_order:
            _deny("member", entity_id=identity)
        # Publishing a subset must not renumber untouched revisions around withheld drafts.
        previous_order = placement["order"]
        fields = packet_fields(**{key: record[key] for key in (
            "entity_id", "kind", "body", "term", "metadata", "placement", "predecessor")})
        if fields["revision_id"] != selected["revision_id"]:
            _deny("member", entity_id=identity)
        rendered[identity] = render_packet(expected_kind, fields, record["body"])
        integrity[identity] = item_entry(fields)
        members.append(dict(selected))
    parts, identities, markers = [], [], 0
    for segment in operation["framing"]:
        if type(segment) is not dict or len(segment) != 1:
            _deny("framing")
        if set(segment) == {"text"} and isinstance(segment["text"], str):
            parts.append(segment["text"].encode("utf-8"))
        elif segment == {"document_metadata": True}:
            parts.append(render_document_marker(metadata))
            markers += 1
        elif set(segment) == {"entity_id"} and isinstance(segment["entity_id"], str) and segment["entity_id"] in rendered:
            identities.append(segment["entity_id"])
            parts.append(rendered[segment["entity_id"]])
        else:
            _deny("framing")
    if markers != 1 or identities != [member["entity_id"] for member in members]:
        _deny("framing")
    raw = b"".join(parts)
    readback = read_exact_packets(raw, path, manifest=integrity)
    if [item.revision_id for item in readback] != [member["revision_id"] for member in members]:
        _deny("member")
    return PreparedDocument(path, metadata, raw, tuple(members), envelope_sha256(operation), integrity)
