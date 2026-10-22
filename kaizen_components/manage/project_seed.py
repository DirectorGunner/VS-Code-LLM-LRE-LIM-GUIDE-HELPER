"""Portable seed framing and collection integrity for project initialization."""
from __future__ import annotations

from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from kaizen_components.doctrine.document_metadata import document_metadata
from kaizen_components.doctrine.exact_packets import read_exact_packets
from kaizen_components.doctrine.integrity_manifest import item_entry, load_manifest, manifest_path, render_manifest
from kaizen_components.doctrine.source_configuration import SourceConfiguration


def portable_navigation(raw: bytes, packets, available: set[str]) -> bytes:
    """Prune unavailable destinations from navigation-only lines outside authored item spans."""
    output, offset = [], 0
    for line in raw.splitlines(keepends=True):
        end = offset + len(line)
        protected = any(start < end and stop > offset for packet in packets for start, stop in [packet.packet_span])
        if not protected:
            text = line.decode("utf-8")
            links = list(re.finditer(r"\[[^\]\r\n]+\]\(([^)\r\n]+)\)", text))
            remainder = re.sub(r"\[[^\]\r\n]+\]\([^)\r\n]+\)", "", text)
            if links and not remainder.strip(" ·|\t\r\n"):
                kept = [match[0] for match in links if urlsplit(match[1]).scheme or
                        unquote(urlsplit(match[1]).path) in available or not urlsplit(match[1]).path]
                ending = "\r\n" if text.endswith("\r\n") else "\n" if text.endswith("\n") else ""
                line = (" · ".join(kept) + ending).encode("utf-8")
        output.append(line)
        offset = end
    return b"".join(output)


def put_entries(root: Path, document: str, entries: dict) -> str:
    config = SourceConfiguration("project", ("docs",))
    manifest = load_manifest(root, config)
    manifest[document] = entries
    relative = manifest_path(config)
    (root / relative).write_bytes(render_manifest(manifest))
    return relative


def copy_seed(tool: Path, root: Path, name: str, available: set[str]) -> tuple[bytes, str | None]:
    path = "docs/" + name
    raw = (tool / path).read_bytes()
    metadata = document_metadata(raw.decode("utf-8"), path)
    if metadata is None or metadata["kind"] == "design-reference":
        return raw, None
    config = SourceConfiguration("seed", ("docs",))
    entries = load_manifest(tool, config).get(metadata["document_id"])
    packets = read_exact_packets(raw, path, manifest=entries)
    portable = portable_navigation(raw, packets, available)
    read_exact_packets(portable, path, manifest=entries)
    manifest = put_entries(root, metadata["document_id"], {item.entity_id: item_entry(item.fields) for item in packets})
    return portable, manifest


def published_seed(root: Path, relative: str) -> bytes | None:
    """Recover the project's own approved bytes, including owner additions to its framing."""
    from kaizen_components.db import read_retry
    from kaizen_components.doctrine.application_selection import published_document
    from kaizen_components.doctrine.publication_maintenance import _stored_bytes
    from kaizen_components.doctrine.publication_manifest import published_manifest

    config = SourceConfiguration("project", ("docs",))

    def read(conn):
        row = conn.execute("SELECT d.id FROM doctrine_document d JOIN doctrine_document_revision r "
                           "ON r.id=d.published_revision_id WHERE d.namespace_id=? AND r.path=?",
                           (config.namespace_id, relative)).fetchone()
        if row is None:
            return None, None, None
        document = published_document(conn, row[0])
        return _stored_bytes(conn, config.namespace_id, document), row[0], published_manifest(conn, config).get(row[0])

    raw, identity, entries = read_retry(read)
    if entries:
        put_entries(root, identity, entries)
    return raw


def restore_missing_manifest(root: Path) -> str | None:
    from kaizen_components.db import read_retry
    from kaizen_components.doctrine.publication_manifest import published_manifest

    config = SourceConfiguration("project", ("docs",))
    relative = manifest_path(config)
    if (root / relative).exists():
        return None
    documents = read_retry(lambda conn: published_manifest(conn, config))
    if documents:
        (root / relative).write_bytes(render_manifest(documents))
        return relative
    return None
