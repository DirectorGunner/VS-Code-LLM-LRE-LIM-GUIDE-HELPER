"""Independent authored, envelope, lineage and output integrity findings; never rehash."""

import hashlib
import json

from ..db import read_retry
from ..denials import KaizenDenied
from .authored_hashes import body_sha256, envelope_sha256, revision_envelope
from .exact_packets import packet_fields, read_exact_packets
from .item_queries import revision_candidates
from .import_origin import include_import_origin
from .integrity_manifest import load_manifest
from .source_configuration import confined_path, load_source_configuration


def revision_findings(record: dict, predecessor: dict | None) -> list[dict]:
    findings = []
    if body_sha256(record["body"]) != record["body_sha256"]:
        findings.append({"claim": "authored_body", "revision_id": record["id"]})
    envelope = revision_envelope(**{key: record[key] for key in (
        "entity_id", "kind", "body", "term", "metadata", "placement", "predecessor")})
    if envelope_sha256(envelope) != record["revision_sha256"] or record["id"] != "revision_" + record["revision_sha256"]:
        findings.append({"claim": "revision_envelope", "revision_id": record["id"]})
    valid = record["revision_number"] == 1 and predecessor is None and (
        record["predecessor"] is None or record.get("import_origin", {}).get("ancestry") == "unknown")
    if record["revision_number"] > 1 and predecessor is not None:
        valid = predecessor["entity_id"] == record["entity_id"] and \
            predecessor["revision_number"] == record["revision_number"] - 1 and \
            record["predecessor"] == {"revision_id": predecessor["id"], "sha256": predecessor["revision_sha256"]}
    if not valid:
        findings.append({"claim": "predecessor_link", "revision_id": record["id"]})
    return findings


def stored_revision(conn, revision_id):
    cursor = conn.execute("SELECT r.*,e.kind FROM doctrine_revision r JOIN doctrine_entity e ON e.id=r.entity_id WHERE r.id=?",
                          (revision_id,))
    row = cursor.fetchone()
    if row is None:
        return None
    record = dict(zip((column[0] for column in cursor.description), row, strict=True))
    record["metadata"] = json.loads(record.pop("metadata_json"))
    record["placement"] = json.loads(record.pop("placement_json"))
    record["predecessor"] = ({"revision_id": record["previous_revision_id"], "sha256": record["previous_sha256"]}
                             if record["previous_revision_id"] else None)
    return include_import_origin(conn, record)


def structural_selection(conn, packets, members) -> list:
    """Envelope each span read from a structural source with its member's recorded predecessor.

    A structural source file carries no lineage, so its reader envelopes every span as a first revision.
    """
    recorded = dict(members)
    selection = []
    for packet in packets:
        record = stored_revision(conn, recorded[packet.entity_id]) if packet.entity_id in recorded else None
        fields = packet.fields if record is None else packet_fields(
            entity_id=packet.entity_id, kind=packet.kind, body=packet.body, term=packet.fields["term"],
            metadata=packet.fields["metadata"], placement=packet.fields["placement"],
            predecessor=record["predecessor"])
        selection.append((packet.entity_id, fields["revision_id"]))
    return selection


def check_items(*, root, namespace_id, kind, scope="project", state="published", config=None) -> dict:
    def operation(conn):
        findings, checked, documents, visited, unknown_ancestry = [], [], set(), set(), []
        manifest = None
        for candidate in revision_candidates(conn, namespace_id=namespace_id, kind=kind, scope=scope, state=state):
            record = stored_revision(conn, candidate["revision_id"])
            assert record is not None
            if record.get("import_origin", {}).get("ancestry") == "unknown":
                unknown_ancestry.append(record["id"])
            predecessor = stored_revision(conn, record["previous_revision_id"]) if record["previous_revision_id"] else None
            findings.extend(revision_findings(record, predecessor))
            while predecessor is not None and predecessor["id"] not in visited:
                visited.add(predecessor["id"])
                prior = stored_revision(conn, predecessor["previous_revision_id"]) if predecessor["previous_revision_id"] else None
                findings.extend(revision_findings(predecessor, prior))
                predecessor = prior
            checked.append(record["id"])
            documents.add(record["placement"]["document_id"])
            for reference in record["metadata"].get("references", []):
                target = conn.execute("SELECT namespace_id,audience FROM doctrine_entity WHERE id=?",
                                      (reference["entity_id"],)).fetchone()
                if target != (namespace_id, scope):
                    findings.append({"claim": "reference_target", "revision_id": record["id"],
                                     "entity_id": reference["entity_id"]})
                if "revision_id" in reference:
                    pinned = stored_revision(conn, reference["revision_id"])
                    if pinned is None or (pinned["entity_id"], pinned["revision_sha256"]) != (
                            reference["entity_id"], reference["revision_sha256"]):
                        findings.append({"claim": "reference_revision", "revision_id": record["id"],
                                         "entity_id": reference["entity_id"]})
        files = []
        kinds = ("rules", "design-reference") if kind == "rule" else ("definitions",)
        placeholders = ",".join("?" for _ in kinds)
        documents.update(row[0] for row in conn.execute(
            "SELECT id FROM doctrine_document WHERE namespace_id=? AND audience=? AND published_revision_id IS NOT NULL "
            f"AND kind IN ({placeholders})", (namespace_id, scope, *kinds)))
        for document in sorted(documents):
            row = conn.execute("SELECT r.path,r.file_sha256,d.kind,r.id FROM doctrine_document d "
                               "JOIN doctrine_document_revision r ON r.id=d.published_revision_id "
                               "WHERE d.id=? AND d.namespace_id=? AND d.audience=?", (document, namespace_id, scope)).fetchone()
            if row is None:
                continue
            path, checksum, document_kind, revision = row
            findings.extend(document_findings(conn, revision))
            files.append(path)
            location = confined_path(root, path)
            if not location.is_file() or hashlib.sha256(location.read_bytes()).hexdigest() != checksum:
                findings.append({"claim": "published_file", "path": path, "document_revision_id": revision})
            if location.is_file() and document_kind != "design-reference":
                try:
                    expected = list(conn.execute("SELECT entity_id,item_revision_id FROM doctrine_membership "
                                                  "WHERE document_revision_id=? ORDER BY position", (revision,)))
                    if config is not None and path in config.adapters:
                        from .structural_sources import read_structural_source

                        packets = read_structural_source(path, location.read_bytes(), config.adapters[path]).packets
                        actual = structural_selection(conn, packets, expected)
                    else:
                        if manifest is None:
                            manifest = load_manifest(root, config or load_source_configuration(root))
                        packets = read_exact_packets(location.read_bytes(), path, manifest=manifest.get(document))
                        actual = [(packet.entity_id, packet.revision_id) for packet in packets]
                    if actual != expected:
                        findings.append({"claim": "published_selection", "path": path})
                except KaizenDenied as denied:
                    findings.append({"claim": "source_packet", "path": path, "code": denied.code, **denied.fields})
        return {"status": "OK", "integrity": "failed" if findings else "passed",
                "checked_revisions": checked, "checked_files": files, "findings": findings} | (
                    {"unknown_ancestry": unknown_ancestry} if unknown_ancestry else {})

    return read_retry(operation)


def document_findings(conn, revision_id):
    cursor = conn.execute("SELECT * FROM doctrine_document_revision WHERE id=?", (revision_id,))
    record = dict(zip((column[0] for column in cursor.description), cursor.fetchone(), strict=True))
    members = [{"entity_id": identity, "revision_id": revision, "revision_sha256": checksum} for identity, revision, checksum in
               conn.execute("SELECT m.entity_id,m.item_revision_id,r.revision_sha256 FROM doctrine_membership m "
                            "JOIN doctrine_revision r ON r.id=m.item_revision_id WHERE m.document_revision_id=? ORDER BY m.position",
                            (revision_id,))]
    predecessor = {"revision_id": record["previous_revision_id"], "sha256": record["previous_sha256"]} if record["previous_revision_id"] else None
    envelope = {"document_id": record["document_id"], "path": record["path"], "metadata": json.loads(record["metadata_json"]),
                "framing": json.loads(record["framing_json"]), "members": members, "file_sha256": record["file_sha256"],
                "predecessor": predecessor}
    findings = []
    if envelope_sha256(envelope) != record["revision_sha256"] or revision_id != "document_revision_" + record["revision_sha256"]:
        findings.append({"claim": "document_envelope", "document_revision_id": revision_id})
    if predecessor:
        previous = conn.execute("SELECT document_id,revision_number,revision_sha256 FROM doctrine_document_revision WHERE id=?",
                                (predecessor["revision_id"],)).fetchone()
        if previous != (record["document_id"], record["revision_number"] - 1, predecessor["sha256"]):
            findings.append({"claim": "document_predecessor", "document_revision_id": revision_id})
    elif record["revision_number"] != 1:
        findings.append({"claim": "document_predecessor", "document_revision_id": revision_id})
    return findings
