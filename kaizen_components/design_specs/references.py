"""Typed specification references used by backup and artifact purge protection."""

from typing import Any

from .reading import parse_binding, spec_files
from .text import deny
from .validation import canonical, decode
from ..delegation_hashes import PACKET_FIELDS, packet_hash
from ..delegation_conversion import converted_originals


def bindings(conn) -> list[dict]:
    """Read admitted plan/revision bindings and the generated packet specification list only."""
    found = {}
    for table in ("plans", "plan_revision"):
        columns = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if "design_spec_json" not in columns:
            continue
        for row in conn.execute(f"SELECT design_spec_json FROM {table} WHERE design_spec_json IS NOT NULL").fetchall():
            binding = parse_binding(row[0])
            found[canonical(binding)] = binding
    packet_columns = {row[1] for row in conn.execute("PRAGMA table_info(subagent_packets)").fetchall()}
    fields = (*PACKET_FIELDS, "content_hash")
    rows = (conn.execute(f"SELECT {','.join(fields)} FROM subagent_packets").fetchall()
            if set(fields) <= packet_columns else [])
    originals = converted_originals(conn) if rows else {}
    for row in rows:
        packet: dict[str, Any] = dict(zip(fields, row, strict=True))
        if packet["id"] in originals:
            continue
        if packet_hash(packet) != packet["content_hash"]:
            deny("integrity", packet_id=packet["id"])
        payload = decode(packet["payload_json"].encode("utf-8"))
        if not isinstance(payload, dict):
            continue
        generated = payload.get("delegation")
        if not isinstance(generated, dict):
            continue
        specs = generated.get("design_specs", [])
        if not isinstance(specs, list):
            deny("integrity", packet_id=packet["id"])
        for item in specs:
            if not isinstance(item, dict) or not {"artifact_id", "sha256"} <= set(item):
                deny("integrity", packet_id=packet["id"])
            binding = parse_binding({key: item[key] for key in ("artifact_id", "sha256")})
            found[canonical(binding)] = binding
    return list(found.values())


def referenced_spec_files(conn) -> list[dict]:
    """Return deduplicated paths and expected byte hashes for retained specification bindings."""
    found = {}
    for binding in bindings(conn):
        for item in spec_files(conn, binding):
            found[item["path"]] = item
    return [found[key] for key in sorted(found)]


def assert_artifacts_unreferenced(conn, artifact_ids) -> None:
    ids = set(artifact_ids)
    references = sorted(binding["artifact_id"] for binding in bindings(conn) if binding["artifact_id"] in ids)
    if references:
        deny("referenced", artifact_ids=references)
