"""Explicit portable-file fixtures for doctrine readers and publication tests."""
from kaizen_components.doctrine.document_metadata import document_metadata
from kaizen_components.doctrine.exact_packets import packet_fields, read_exact_packets
from kaizen_components.doctrine.integrity_manifest import item_entry, load_manifest, manifest_path, render_manifest
from kaizen_components.doctrine.source_configuration import SourceConfiguration
from kaizen_components.doctrine.sync_packets import sync_candidates


def read_published(root, config, raw, source):
    document = document_metadata(raw.decode(), source)
    assert document is not None
    return read_exact_packets(raw, source, manifest=load_manifest(root, config).get(document["document_id"]))


def write_fixture(root, source, raw, *, source_root="docs"):
    """Write a first-revision fixture and its independently declared publication manifest."""
    path = root / source
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    if b"<!-- kaizen-document" not in raw:
        return
    document = document_metadata(raw.decode(), source)
    if document is None or document["kind"] == "design-reference":
        return
    kind = "rule" if document["kind"] == "rules" else "definition"
    entries = {}
    for order, candidate in enumerate(sync_candidates(raw, source, kind), 1):
        assert not candidate.findings, candidate.findings
        fields = candidate.fields
        assert fields is not None
        assert candidate.body is not None
        record = packet_fields(entity_id=fields["entity_id"], kind=kind, body=candidate.body,
            term=fields["term"], metadata=fields["metadata"], predecessor=None,
            placement={"document_id": document["document_id"], "display_id": fields["display_id"], "order": order})
        entries[fields["entity_id"]] = item_entry(record)
    config = SourceConfiguration("fixture", (source_root,))
    manifest = load_manifest(root, config)
    manifest.setdefault(document["document_id"], entries)
    (root / manifest_path(config)).write_bytes(render_manifest(manifest))
