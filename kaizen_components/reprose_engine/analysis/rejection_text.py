"""Replaceable wording for rejected-replay coverage and retained-evidence refusals."""

from __future__ import annotations


TEXT = {
    "coverage_summary": (
        "retained rejections: {records} (eligible {eligible}, replayed {replayed}, "
        "unreplayable {unreplayable}, errors {errors}, would now be accepted {would_accept}, "
        "exact comparison unavailable {comparison_unavailable}, "
        "unauthenticated evidence {unauthenticated_evidence})"
    ),
    "unreplayable_heading": "unreplayable retained records:",
    "unreplayable_group": "unreplayable records",
    "unreplayable_row": "UNREPLAYABLE {rel} [{record_path}] {reason}: {error}",
    "record_path_missing": "unreplayable rejection lacks a retained record path",
    "record_not_immediate_child": "record is not an immediate rejected-evidence child",
    "record_outside_evidence": "unreplayable rejection record escapes its evidence directory",
    "record_evidence_label": "unreplayable rejection evidence",
    "record_evidence_changed": "retained rejection evidence changed before coverage reporting",
    "span_authority_comparison": "retained patches do not match current source-span authority",
    "recovered_comparison": "current recovered patches do not authenticate historical finding identity",
    "recovery_source_label": "historical reconstruction source",
    "recovery_manifest_label": "historical reconstruction manifest",
    "recovery_packet_label": "historical preparation packet",
    "recovery_source_transform": "historical source bytes require an unproven source transform",
    "recovery_manifest_changed": "historical reconstruction manifest digest changed",
    "recovery_manifest_invalid": "historical reconstruction manifest entries are invalid",
    "recovery_source_changed": "historical source bytes do not match their manifest entry",
    "recovery_prepared_source": "prepared replay source does not match the pinned source transform",
    "recovery_record_source": "completion record source digest does not match the prepared pinned source",
    "recovery_packet_missing": "historical preparation packet is unavailable",
    "recovery_packet_invalid": "historical preparation packet schema or rel is invalid",
    "recovery_packet_tools": "historical packet tools do not match campaign-authorized rejection evidence",
    "recovery_packet_source": "historical preparation packet source digest does not match exact source bytes",
    "recovery_span_schema": "historical preparation span schema or coordinates are invalid",
    "recovery_packet_spans": "historical preparation packet span authority differs from retained rejection",
    "recovery_patch_order": "historical patches do not match the complete ordered packet span authority",
    "recovery_candidate_digest": "retained historical patches do not match their candidate digest",
    "recovery_span_identity": "historical span identities are invalid, duplicated, or unordered",
    "recovery_coordinate": "historical span text has no unique location on its recorded source line",
    "recovery_coordinate_overlap": "historical source coordinates overlap or do not match retained context",
    "recovery_publication": "historical candidate cannot reproduce the source publication transform",
    "recovery_ownership": "historical candidate cannot be reconstructed under current source ownership",
    "recovery_rerender_changed": "current verification did not exactly render the recovered historical candidate",
    "protected_bytes_changed": "rendered reconstruction changed protected bytes on line {line_index}",
    "evaluation_summary": (
        "current evaluation: passed {current_passed}, blocked {current_blocked}, "
        "recovered {recovered}, unavailable {unreplayable}, errors {errors}"
    ),
    "baseline_summary": (
        "historical comparison: unavailable {comparison_unavailable}; "
        "legacy records lack authenticated historical finding provenance"
    ),
    "recovered_group": "recovered records",
    "recovered_row": "RECOVERED {rel}: current {status}; historical comparison remains unavailable",
}


def text(key: str, **values: object) -> str:
    """Resolve presentation text without changing machine-facing coverage fields."""
    return TEXT[key].format(**values)
