"""Read current source bytes and preserve their exact item spans for explicit migration."""

from kaizen_components import message_display as display

import hashlib
import re
from pathlib import PurePosixPath

from .document_metadata import document_metadata
from .exact_packets import ExactPacket, packet_fields
from .sync_packets import sync_candidates
from .itemizer import parse_doctrine_projection
from .portable_discovery import PortableDocument
from .portable_metadata import validate_document_metadata
from .source_archives import archive_denial
from .source_configuration import confined_path
from .structural_sources import read_structural_source


def _malformed_source_reason(path):
    reason = "source candidate is malformed: " + path
    if type(path) is not str:
        return reason
    return display.text('core.manage.source_workflow.read.candidate', path=path)


def source_identity(namespace, path, kind, label):
    value = "\n".join((namespace, path, kind, label)).encode("utf-8")
    return kind + "_" + hashlib.sha256(value).hexdigest()


def read_migration_sources(declarations, *, root, config, noun):
    if type(declarations) is not list or not declarations:
        archive_denial(display.text('core.manage.source_workflow.read.declarations'))
    projected_rules, projected_definitions, findings, _ = parse_doctrine_projection(root)
    projection = {(row["source_doc"], row["id"]): row for row in (*projected_rules, *projected_definitions)}
    definition_ids = {row["id"]: source_identity(config.namespace_id, row["source_doc"], "definition", row["id"])
                      for row in projected_definitions}
    documents, origins, selected_paths = [], {}, set()
    kinds = ("rules", "design-reference") if noun == "rules" else ("definitions",)
    for declaration in declarations:
        if type(declaration) is not dict or set(declaration) != {"path", "metadata", "expected_sha256"}:
            archive_denial(display.text('core.manage.source_workflow.read.fields'))
        path = declaration["path"]
        if not isinstance(path, str) or not any(PurePosixPath(source) in PurePosixPath(path).parents for source in config.source_roots):
            archive_denial(display.text('core.manage.source_workflow.read.root'))
        if path in selected_paths:
            archive_denial(display.text('core.manage.source_workflow.read.repeat'))
        selected_paths.add(path)
        metadata = validate_document_metadata(declaration["metadata"], path)
        if metadata["kind"] not in kinds or metadata["scope"] != config.scope:
            archive_denial(display.text('core.manage.source_workflow.read.kind'))
        raw = confined_path(root, path).read_bytes()
        if hashlib.sha256(raw).hexdigest() != declaration["expected_sha256"]:
            archive_denial(display.text('core.manage.source_workflow.read.fingerprint'))
        structural = config.adapters.get(path)
        if structural:
            source = read_structural_source(path, raw, structural)
            if metadata != source.metadata:
                archive_denial(display.text('core.manage.source_workflow.read.metadata'))
            packets = list(source.packets)
        else:
            declared = document_metadata(raw.decode("utf-8"), path)
            if declared is None or declared["schema_version"] != 1 or declared["kind"] != metadata["kind"]:
                archive_denial(display.text('core.manage.source_workflow.read.format'))
            packets = []
            if metadata["kind"] != "design-reference":
                kind = "rule" if noun == "rules" else "definition"
                for order, candidate in enumerate(sync_candidates(raw, path, kind), 1):
                    if (candidate.findings or candidate.fields is None or candidate.body is None
                            or candidate.body_span is None):
                        archive_denial(_malformed_source_reason(path))
                    label = candidate.fields["display_id"]
                    if (path, label) not in projection:
                        archive_denial(display.text('core.manage.source_workflow.read.item'))
                    row = projection[(path, label)]
                    item_metadata = dict(candidate.fields["metadata"])
                    references = row.get("definition_ids", [])
                    if references:
                        item_metadata["references"] = [{"entity_id": definition_ids[identity]} for identity in dict.fromkeys(references)]
                    fields = packet_fields(entity_id=source_identity(config.namespace_id, path, kind, label), kind=kind,
                        body=candidate.body, term=candidate.fields["term"], metadata=item_metadata,
                        placement={"document_id": metadata["document_id"], "display_id": label, "order": order}, predecessor=None)
                    packets.append(ExactPacket(kind, fields, candidate.body, candidate.body_span, candidate.packet_span))
        for packet in packets:
            label = packet.fields["placement"]["display_id"]
            if (path, label) not in projection:
                archive_denial(display.text('core.manage.source_workflow.read.structural_item'))
            row = projection[(path, label)]
            origins[packet.entity_id] = {"source_path": path, "display_id": label, "body_span": list(packet.body_span),
                "packet_span": list(packet.packet_span), "source_status": row["status"],
                "normalized_projection_hash": row["content_hash"], "source_kind": packet.kind}
            if row["status"] != "approved":
                findings.append({"source_doc": path, "display_id": label, "source_status": row["status"],
                                 "required_action": "review this individual draft before publication"})
        documents.append(PortableDocument(path, raw, metadata, tuple(packets)))
    return tuple(documents), origins, findings


def marker_span(document):
    markers = list(re.finditer(rb"<!-- kaizen-document(?:\r\n|\n).*?-->(?:\r\n|\n)?", document.raw, re.DOTALL))
    if len(markers) != 1:
        archive_denial(display.text('core.manage.source_workflow.read.marker'))
    return markers[0].span()
