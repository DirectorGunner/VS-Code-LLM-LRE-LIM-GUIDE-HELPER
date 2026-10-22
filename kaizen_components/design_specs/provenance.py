"""Validate selected Q&A identities and assemble an immutable specification bundle."""

from urllib.parse import quote
from typing import Any

from kaizen_components.scope.plan_qa_records import _ANCHOR_REVISIONS
from kaizen_components.scope.plan_qa_records import _ROW_FIELDS
from kaizen_components.scope.plan_qa_records import _ROW_SELECT
from kaizen_components.scope.plan_qa_records import _anchor_table
from ..plan_qa_schema import plan_qa_content_hash
from .text import TEXT, deny
from .validation import CapturedSpec, canonical, digest


def capture_sources(conn, captured: CapturedSpec) -> list[dict]:
    """Read, hash-check and snapshot Q&A on the caller's serialized write connection."""
    snapshots = []
    for source in captured.manifest["sources"]:
        row = conn.execute(f"SELECT {_ROW_SELECT} FROM plan_qa WHERE id=?", (source["id"],)).fetchone()
        if row is None:
            deny("source", id=source["id"])
        record: dict[str, Any] = dict(zip(_ROW_FIELDS, row, strict=True))
        revision = record["answered_at_revision_id"] or record["asked_at_revision_id"]
        if (record["content_hash"] != source["content_hash"]
                or plan_qa_content_hash(record) != source["content_hash"]
                or record["record_id"] != source["record_id"] or revision != source["revision_id"]):
            deny("source", id=source["id"])
        table = _anchor_table(record["record_id"])
        revision_table, parent = _ANCHOR_REVISIONS[table]
        actual_revision = conn.execute(
            f"SELECT r.content_hash FROM {revision_table} r JOIN {table} p ON p.id=r.{parent} "
            f"WHERE r.id=? AND p.id=?", (revision, record["record_id"])).fetchone()
        expected_revision_hash = (record["answered_at_revision_content_hash"]
                                  if record["answered_at_revision_id"] else record["asked_at_revision_content_hash"])
        if actual_revision is None or actual_revision[0] != expected_revision_hash:
            deny("source", id=source["id"], revision_id=revision)
        if source["role"] == "binding" and (record["status"] != "answered"
                or record["answered_by"] not in ("owner", "joint")):
            deny("source", id=source["id"], status=record["status"], answered_by=record["answered_by"])
        snapshots.append({"role": source["role"], "record": record})
    return snapshots


def assemble(captured: CapturedSpec, snapshots: list[dict]) -> tuple[dict, dict[str, bytes], str]:
    """Generate only the navigation, provenance and manifest files; preserve source bytes."""
    manifest = captured.manifest
    files = dict(captured.files)
    index = TEXT["index"] + TEXT["core"] + files[manifest["core"]["path"]].decode("utf-8")
    index += TEXT["sections"]
    for section in manifest["sections"]:
        index += TEXT["section"].format(**{**section, "path": quote(section["path"], safe="/._-")})
    files["INDEX.md"] = index.encode("utf-8")
    files["PROVENANCE.json"] = canonical({"sources": snapshots}).encode("utf-8")
    normalized = {**manifest, "files": {name: digest(data) for name, data in sorted(files.items())}}
    files["MANIFEST.json"] = canonical(normalized).encode("utf-8")
    return normalized, files, digest(files["MANIFEST.json"])
