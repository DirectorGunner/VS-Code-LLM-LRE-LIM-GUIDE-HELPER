"""Portable published checksums and exact boundaries, separate from instructional Markdown."""
from __future__ import annotations

from pathlib import Path
import re

from .authored_hashes import canonical_bytes
from .document_metadata import strict_object
from .source_configuration import SourceConfiguration, confined_path

NAME = "doctrine_manifest.json"
DIGEST = re.compile(r"[0-9a-f]{64}\Z")


def manifest_path(config: SourceConfiguration) -> str:
    return config.source_roots[0] + "/" + NAME


def invalid(source: str, field: str) -> None:
    from .exact_packets import _deny

    _deny(source, "shape", field=field)


def item_entry(fields: dict) -> dict:
    entry = {"revision": fields["revision_sha256"], "bytes": fields["body_bytes"],
             "order": fields["placement"]["order"]}
    if fields["predecessor"] is not None:
        entry["previous"] = fields["predecessor"]["sha256"]
    if fields["term"]:
        entry["term"] = fields["term"]
    return entry


def validate_entry(entry: object, source: str) -> dict:
    if type(entry) is not dict or not {"revision", "bytes", "order"} <= entry.keys() or \
            set(entry) - {"revision", "bytes", "order", "previous", "term"}:
        invalid(source, "integrity entry")
    assert isinstance(entry, dict)
    for field in ("revision", "previous"):
        if field in entry and (not isinstance(entry[field], str) or DIGEST.fullmatch(entry[field]) is None):
            invalid(source, field)
    for field in ("bytes", "order"):
        if type(entry[field]) is not int or entry[field] < 1:
            invalid(source, field)
    if "term" in entry and (not isinstance(entry["term"], str) or not entry["term"].strip() or
                            any(char in entry["term"] for char in "\r\n\x00")):
        invalid(source, "term")
    return entry


def load_manifest(root: Path, config: SourceConfiguration) -> dict:
    relative = manifest_path(config)
    path = confined_path(root, relative)
    if not path.exists():
        return {}
    try:
        envelope = strict_object(path.read_bytes().decode("utf-8"), relative)
    except (OSError, UnicodeError):
        invalid(relative, "readable UTF-8 integrity manifest")
        raise AssertionError("unreachable")
    if set(envelope) != {"schema_version", "documents"} or type(envelope["schema_version"]) is not int or \
            envelope["schema_version"] != 1 or type(envelope["documents"]) is not dict:
        invalid(relative, "integrity manifest")
    for document, entries in envelope["documents"].items():
        if not isinstance(document, str) or type(entries) is not dict or not entries:
            invalid(relative, "document entries")
        for identity, entry in entries.items():
            if not isinstance(identity, str):
                invalid(relative, "entity identity")
            validate_entry(entry, relative)
    return envelope["documents"]


def render_manifest(documents: dict) -> bytes:
    return canonical_bytes({"schema_version": 1, "documents": documents}) + b"\n"
