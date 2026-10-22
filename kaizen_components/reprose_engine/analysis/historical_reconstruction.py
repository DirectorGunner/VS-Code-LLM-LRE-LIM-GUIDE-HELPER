"""Recover retained rejected candidates from exact packet-bound source coordinates."""

from __future__ import annotations

from hashlib import sha256
from pathlib import PurePosixPath
import re
from typing import Any, Mapping

from kaizen_components.paths import shown_error
from . import accepted_evidence, rejection_reader, rejection_summary
from .rejection_text import text
from ..campaign import configuration, submission
from ..campaign.configuration import Campaign, PipelineError, PreparedSource
from ..markdown.segment_builder import _context, _span_id
from ..serialization import canonical_bytes
from ..verification.mojibake_repair import repair_bytes
from ..verification.publication_render import _publication_render


class RecoveryUnavailable(PipelineError):
    """Retained evidence cannot establish a unique current candidate."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


def validate_source(
    campaign: Campaign, prepared: PreparedSource, evidence: dict, *, record: Mapping | None = None
) -> None:
    """Bind prepared bytes to the pinned original and to the source digest of an available completion record."""
    relative = PurePosixPath(prepared.rel).parts[1:]
    path, raw = rejection_reader.read_bounded_relative(
        campaign.source_root, relative, max_bytes=rejection_reader.MAX_RECORD_BYTES,
        label=text("recovery_source_label"),
    )
    digest = sha256(raw).hexdigest()
    canonical, repaired = repair_bytes(raw)
    evidence.update(source_path=str(path), source_sha256=digest,
                    prepared_source_sha256=sha256(canonical).hexdigest())
    if (canonical != prepared.source_raw or sha256(canonical).hexdigest() != prepared.source_sha256
            or prepared.mojibake_repaired != (digest if repaired else None)):
        raise PipelineError(text("recovery_prepared_source"))
    manifest_path, manifest_raw = rejection_reader.read_bounded_relative(
        campaign.config_root, campaign.source_manifest.relative_to(campaign.config_root).parts,
        max_bytes=rejection_reader.MAX_RECORD_BYTES, label=text("recovery_manifest_label"),
    )
    manifest_digest = sha256(manifest_raw).hexdigest()
    evidence.update(manifest_path=str(manifest_path), manifest_sha256=manifest_digest)
    if manifest_digest != campaign.raw.get("source_manifest_sha256"):
        raise PipelineError(text("recovery_manifest_changed"))
    manifest = rejection_reader._strict_json(manifest_raw, manifest_path)
    entries = manifest.get("entries") if isinstance(manifest, Mapping) else None
    if not isinstance(entries, list) or not all(isinstance(row, Mapping) for row in entries):
        raise PipelineError(text("recovery_manifest_invalid"))
    matches = [row for row in entries if row.get("file") == prepared.rel]
    if len(matches) != 1 or matches[0].get("sha256") != digest:
        raise PipelineError(text("recovery_source_changed"))
    if record is not None and "source_sha256" in record and record["source_sha256"] != prepared.source_sha256:
        raise PipelineError(text("recovery_record_source"))


def _packet(campaign: Campaign, record: Mapping, prepared: PreparedSource, evidence: dict) -> Mapping:
    name = sha256(prepared.rel.encode("utf-8")).hexdigest() + ".json"
    path = campaign.report_root / "packets" / name
    evidence["packet_path"] = str(path)
    try:
        _, raw = rejection_reader.read_bounded_relative(
            campaign.root, path.relative_to(campaign.root).parts,
            max_bytes=rejection_reader.MAX_RECORD_BYTES, label=text("recovery_packet_label"),
        )
    except FileNotFoundError as exc:
        raise RecoveryUnavailable("historical-packet-unavailable", text("recovery_packet_missing")) from exc
    evidence["packet_sha256"] = sha256(raw).hexdigest()
    packet = rejection_reader._strict_json(raw, path)
    if not isinstance(packet, Mapping) or (
        type(packet.get("schema_version")) is not int or packet["schema_version"] != 1
        or packet.get("kind") != "reprose-prose-patch-assignment"
        or packet.get("rel") != prepared.rel
    ):
        raise PipelineError(text("recovery_packet_invalid"))
    pair = {key: packet.get(key + "_sha256") for key in ("parser", "verifier")}
    evidence["packet_tool_hashes"] = pair
    if pair != record.get("tool_hashes") or rejection_summary.tool_evidence_status(
        record, campaign
    ) not in {"configured", "superseded"}:
        raise RecoveryUnavailable("historical-packet-authority-changed", text("recovery_packet_tools"))
    if packet.get("source_sha256") != prepared.source_sha256 or packet.get("mojibake_repaired"):
        raise PipelineError(text("recovery_packet_source"))
    return packet


def _coordinates(prepared: PreparedSource, packet: Mapping, record: Mapping) -> list[dict[str, Any]]:
    spans, patches = packet.get("spans"), record.get("patches")
    retained = record.get("spans")
    if not isinstance(spans, list) or not spans or not isinstance(patches, list):
        raise PipelineError(text("recovery_span_schema"))
    fields = {"span_id", "text", "context", "heading", "line_index", "cell_index"}
    extended = fields | {"unit_id", "allow_unchanged"}
    if any(not isinstance(span, Mapping) or set(span) not in (fields, extended)
           or ("unit_id" in span and (type(span["unit_id"]) is not str or not span["unit_id"]
                                     or type(span["allow_unchanged"]) is not bool)) for span in spans):
        raise PipelineError(text("recovery_span_schema"))
    pairs = [{"span_id": span["span_id"], "text": span["text"]} for span in spans]
    if pairs != retained:
        raise RecoveryUnavailable("historical-packet-authority-changed", text("recovery_packet_spans"))
    if len(patches) != len(spans) or any(
        not isinstance(patch, Mapping) or set(patch) != {"span_id", "replacement_text"}
        or patch.get("span_id") != span["span_id"] or type(patch.get("replacement_text")) is not str
        for patch, span in zip(patches, spans)
    ):
        raise PipelineError(text("recovery_patch_order"))
    digest = sha256(canonical_bytes({"patches": patches})).hexdigest()
    if "candidate_sha256" in record and digest != record["candidate_sha256"]:
        raise PipelineError(text("recovery_candidate_digest"))
    source = prepared.document.text
    lines = accepted_evidence._lines(source)
    result = []
    previous_end, previous_ordinal = -1, -1
    for span, patch in zip(spans, patches):
        identity, value, line_index = span["span_id"], span["text"], span["line_index"]
        match = re.fullmatch(r"span-(\d{6,})-([0-9a-f]{64})", identity) if type(identity) is str else None
        if (not match or type(value) is not str or not value or any(c in value for c in "\r\n\x00")
                or type(line_index) is not int or not 1 <= line_index <= len(lines)
                or type(span["context"]) is not str
                or (span["heading"] is not None and type(span["heading"]) is not str)
                or (span["cell_index"] is not None and
                    (type(span["cell_index"]) is not int or span["cell_index"] < 0))):
            raise PipelineError(text("recovery_span_schema"))
        ordinal = int(match[1])
        if ordinal <= previous_ordinal or identity != _span_id(prepared.rel, ordinal, value):
            raise PipelineError(text("recovery_span_identity"))
        line_start, line_end = lines[line_index - 1]
        line = source[line_start:line_end]
        offset = line.find(value)
        if offset < 0 or line.find(value, offset + 1) >= 0:
            raise RecoveryUnavailable("historical-coordinate-unavailable", text("recovery_coordinate"))
        start, end = line_start + offset, line_start + offset + len(value)
        if start < previous_end or span["context"] != _context(source, start, end):
            raise PipelineError(text("recovery_coordinate_overlap"))
        result.append({"span_id": identity, "line_index": line_index, "start": start,
                       "end": end, "replacement_text": patch["replacement_text"]})
        previous_end, previous_ordinal = end, ordinal
    return result


def recover(
    campaign: Campaign, record: Mapping, evidence: dict[str, Any]
) -> tuple[PreparedSource, list[dict[str, str]], bytes]:
    """Bind existing evidence, recover exact bytes, and prove current patch ownership."""
    rel = configuration._normalise_rel(record.get("rel"), campaign.skill)
    prepared = submission._prepare_source(campaign, rel)
    validate_source(campaign, prepared, evidence)
    if prepared.mojibake_repaired:
        raise RecoveryUnavailable("source-transform-unavailable", text("recovery_source_transform"))
    packet = _packet(campaign, record, prepared, evidence)
    coordinates = _coordinates(prepared, packet, record)
    evidence["historical_coordinates"] = coordinates
    parts, cursor = [], 0
    for row in coordinates:
        parts.extend((prepared.document.text[cursor:row["start"]], row["replacement_text"]))
        cursor = row["end"]
    parts.append(prepared.document.text[cursor:])
    candidate = prepared.document.bom + "".join(parts).encode("utf-8", errors="strict")
    evidence["historical_candidate_sha256"] = sha256(candidate).hexdigest()
    rendered, findings = _publication_render(rel, prepared.source_raw, candidate)
    if findings or rendered is None:
        evidence["publication_findings"] = [item.to_dict() for item in findings]
        raise RecoveryUnavailable("historical-publication-unavailable", text("recovery_publication"))
    evidence["historical_rendered_sha256"] = sha256(rendered).hexdigest()
    try:
        patches = accepted_evidence.reconstruct_patches(prepared, rendered)
    except PipelineError as exc:
        evidence["reconstruction_error"] = shown_error(exc)
        evidence["reconstruction_details"] = dict(getattr(exc, "details", {}))
        raise RecoveryUnavailable("current-ownership-incompatible", text("recovery_ownership")) from exc
    evidence.update(
        current_candidate_sha256=sha256(canonical_bytes({"patches": patches})).hexdigest(),
        current_patches=patches,
        current_required_span_ids=[span.span_id for span in prepared.required_spans],
        unchanged_required_span_ids=[span.span_id for span, patch in zip(prepared.required_spans, patches)
                                     if span.text == patch["replacement_text"]],
    )
    return prepared, patches, rendered
