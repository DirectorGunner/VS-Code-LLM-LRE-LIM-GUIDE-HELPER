"""Check complete file candidates against the same source authority as acceptance."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from kaizen_components.paths import shown_error
from kaizen_components.reprose_engine.analysis.rejection_retention import rejection_envelope
from kaizen_components.reprose_engine.campaign import configuration, submission
from kaizen_components.reprose_engine.coordination.patch_validation import assess_patch_content
from kaizen_components.reprose_engine.runners.authoring_contract import (
    defects, engine_defects, repair_defects,
)
from kaizen_components.reprose_engine.verification import prelint


_TEXT = {
    "authority": "file assessment source, tools, or assigned spans differ from the packet",
}
_SPAN_FIELDS = ("span_id", "text", "context", "heading", "line_index", "cell_index")


class FileAssessment:
    """Authenticate once; reassess each merged candidate without writing campaign evidence."""

    def __init__(self, root: Path, packet: dict[str, Any]) -> None:
        from ..classification.authoring_units import authoring_units, part_authority

        self.packet = packet
        self.campaign = configuration.load_campaign(root)
        self.prepared = submission._prepare_source(self.campaign, packet.get("rel"))
        spans = packet.get("spans")
        expected = [
            {key: getattr(span, key) for key in _SPAN_FIELDS}
            for span in self.prepared.required_spans
        ]
        units = authoring_units(self.prepared.document, catalog=self.campaign.content_catalog)
        parts = part_authority(units)
        if "authoring_units" in packet or (self.campaign.raw.get("content_catalog_sha256") and self.campaign.content_catalog.authoring):
            if submission._canonical_bytes(packet.get("authoring_units")) != submission._canonical_bytes(units) or any(
                submission._canonical_bytes({key: row.get(key) for key in ("unit_id", "allow_unchanged")})
                != submission._canonical_bytes(parts.get(row.get("span_id")))
                for row in (spans or []) if isinstance(row, dict)
            ):
                raise ValueError(_TEXT["authority"])
        # Use recomputed authority for local checks, never untrusted optional flags.
        self.local_spans = [{**row, **parts.get(row["span_id"], {})} for row in expected]
        if (
            packet.get("source_sha256") != self.prepared.source_sha256
            or packet.get("parser_sha256") != self.campaign.tool_hashes["parser"]
            or packet.get("verifier_sha256") != self.campaign.tool_hashes["verifier"]
            or (self.campaign.raw.get("content_catalog_sha256") and (
                packet.get("content_catalog_sha256") != self.campaign.content_catalog.digest
                or packet.get("content_profile") != self.campaign.content_catalog.profile
            ))
            or not isinstance(spans, list)
            or any(not isinstance(span, dict) for span in spans)
            or any(not set(_SPAN_FIELDS) <= set(span) for span in spans)
            or [{key: span.get(key) for key in _SPAN_FIELDS} for span in spans] != expected
        ):
            raise ValueError(_TEXT["authority"])
        self.spans: list[dict[str, Any]] = spans
        self.document_findings: list[Any] = []

    def check(self, patches: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Join current fragment, logical-unit and whole-document blocking findings."""
        from ..classification.catalog import using_catalog

        with using_catalog(self.campaign.content_catalog):
            from .unit_requests import expand_defects

            return expand_defects(self.packet, self._check(patches), patches)

    def for_spans(self, span_ids):
        """Retain full source authority while assessing one complete authoring group."""
        from copy import copy
        from dataclasses import replace

        selected = set(span_ids)
        result = copy(self)
        result.spans = [span for span in self.spans if span["span_id"] in selected]
        result.local_spans = [span for span in self.local_spans if span["span_id"] in selected]
        result.packet = {**self.packet, "spans": result.spans}
        result.prepared = replace(self.prepared, required_spans=tuple(
            span for span in self.prepared.required_spans if span.span_id in selected
        ))
        return result

    def _check(self, patches):

        local = defects(self.local_spans, patches, self.packet.get("authoring_units"))
        self.document_findings = []
        expected_ids = [span["span_id"] for span in self.spans]
        actual_ids = [patch.get("span_id") for patch in patches]
        # Incomplete answers first repair coverage. Canonical full-source checks
        # require exactly the assigned ordered set, never invented source patches.
        if actual_ids != expected_ids:
            if len(set(actual_ids)) == len(actual_ids) and set(actual_ids) < set(expected_ids):
                return [{**row, "local_assessment": True} for row in local]
            raise ValueError(_TEXT["authority"])
        _, content_findings = assess_patch_content(patches, self.local_spans, error=ValueError)
        stages: list[tuple[str, list[dict[str, Any]]]] = []
        if content_findings:
            stages.append(("prelint", content_findings))
        else:
            try:
                stages.append(("prelint", [dict(row) for row in prelint.lint_submission(
                    self.prepared, patches
                )["warnings"]]))
                verified = submission._verify_prepared_submission(self.campaign, self.prepared, patches)
                stages.append(("verifier", [row.to_dict() for row in verified.blocking]))
            except prelint.PrelintError as exc:
                stages.append(("prelint", [{"code": "LOCAL_SUBMISSION_INVALID", "message": shown_error(exc)}]))
        grouped = []
        for stage, current in stages:
            if not current:
                continue
            packet = {
                **self.packet,
                "action": "repair",
                "rejection": rejection_envelope(stage=stage, patches=patches, findings=current),
            }
            attributed, document_findings = engine_defects(packet, self.spans)
            self.document_findings.extend(document_findings)
            grouped.extend(repair_defects(packet, self.spans, attributed, document_findings))
        merged = {str(row["span"]["span_id"]): dict(row) for row in local}
        for row in grouped:
            span_id = str(row["span"]["span_id"])
            if span_id not in merged:
                merged[span_id] = row
                continue
            previous = merged[span_id]
            merged[span_id] = {
                **row,
                **{key: [*previous[key], *row[key]] for key in ("findings", "reasons", "guidance")},
            }
        return [
            {**merged[span_id], "local_assessment": True}
            for span_id in expected_ids if span_id in merged
        ]
