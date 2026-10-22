"""Replay of retained rejection records: the retained evidence error, prelint and verifier findings of one record, the record digest, the rejected population replay, and the attempt helpers of accepted completions."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from kaizen_components.paths import shown_error
from . import accepted_evidence, finding_comparison, historical_reconstruction
from . import rejection_reader
from . import rejection_retention
from . import rejection_summary
from .rejection_text import text as replay_text
from ..campaign import submission
from ..campaign.configuration import Campaign
from ..campaign.configuration import PipelineError
from ..verification import prelint
from ..serialization import canonical_bytes


SCHEMA_VERSION = 5


class RetainedEvidenceError(PipelineError):
    """The retained candidate contradicts its own recorded integrity evidence."""

    code = "RETAINED_CANDIDATE_DIGEST_MISMATCH"


def _prepared_prelint_findings(
    prepared: Any, patches: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    linted = prelint.lint_submission(prepared, patches)
    if not isinstance(linted, Mapping) or "warnings" not in linted:
        raise PipelineError("current prelint result has no structured warnings")
    return rejection_summary.current_finding_rows(linted["warnings"], source="prelint")


def _prelint_findings(
    campaign: Campaign, rel: str, patches: Sequence[Mapping[str, Any]], *, prepared: Any = None
) -> list[dict[str, Any]]:
    if prepared is None:
        prepared = submission._prepare_source(campaign, rel)
    return _prepared_prelint_findings(prepared, patches)


def _verifier_result(
    campaign: Campaign, rel: str, patches: Sequence[Mapping[str, Any]], *, prepared: Any = None
):
    if prepared is None:
        prepared = submission._prepare_source(campaign, rel)
    return submission._verify_prepared_submission(campaign, prepared, patches)


def _verifier_result_findings(result: Any) -> list[dict[str, Any]]:
    try:
        blocking = result.blocking
    except AttributeError as exc:
        raise PipelineError("current verifier result has no structured findings") from exc
    return rejection_summary.current_finding_rows(
        (item.to_dict() for item in blocking), source="verifier"
    )


def _verifier_findings(
    campaign: Campaign, rel: str, patches: Sequence[Mapping[str, Any]], *, prepared: Any = None
) -> list[dict[str, Any]]:
    return _verifier_result_findings(_verifier_result(campaign, rel, patches, prepared=prepared))


def _retained_record_digest(campaign: Campaign, record: Mapping[str, Any]) -> str:
    """Bind replay to the unchanged raw retained record."""
    text = record.get("record_path")
    if type(text) is not str or not text:
        raise PipelineError(replay_text("record_path_missing"))
    path = Path(text)
    try:
        relative = path.relative_to(campaign.report_root / rejection_retention.REJECTED_DIRECTORY)
        if len(relative.parts) != 1:
            raise ValueError(replay_text("record_not_immediate_child"))
        parts = path.relative_to(campaign.root).parts
    except ValueError as exc:
        raise PipelineError(replay_text("record_outside_evidence")) from exc
    _, raw = rejection_reader.read_bounded_relative(
        campaign.root, parts, max_bytes=rejection_reader.MAX_RECORD_BYTES,
        label=replay_text("record_evidence_label"),
    )
    value = rejection_reader._strict_json(raw, path)
    problem = rejection_retention._record_problem(value, path)
    if problem or any(key not in record or record[key] != item for key, item in value.items()):
        raise PipelineError(replay_text("record_evidence_changed"))
    return sha256(raw).hexdigest()


def replay_record(campaign: Campaign, record: Mapping[str, Any]) -> dict[str, Any]:
    """Replay one retained rejection through prelint and the verifier."""

    rel = str(record.get("rel"))
    patches = [dict(patch) for patch in record.get("patches") or ()]
    stage = str(record.get("stage"))
    record_authenticated = record.get("authenticated") is True
    recorded_tools = rejection_summary.recorded_tool_hashes(record)
    tool_status = rejection_summary.tool_evidence_status(record, campaign)
    authenticated_evidence = rejection_summary.has_authenticated_evidence(
        record, campaign
    )
    row: dict[str, Any] = {
        "rel": rel,
        "stage": stage,
        "attempt_count": record.get("attempt_count"),
        "authenticated": authenticated_evidence,
        "record_authenticated": record_authenticated,
        "authenticated_evidence": authenticated_evidence,
        "evidence_status": record.get("evidence_status", "unclassified"),
        "recorded_tool_hashes": recorded_tools,
        "tool_evidence_status": tool_status,
        "record_path": record.get("record_path"),
    }
    recorded_findings = rejection_summary.finding_rows(record.get("findings") or ())
    row["recorded_findings"] = recorded_findings
    row["recorded"] = rejection_summary.finding_keys(recorded_findings)
    row["comparison_available"] = authenticated_evidence and bool(recorded_findings)
    row["historical_baseline_status"] = (
        "authenticated" if authenticated_evidence else "unauthenticated"
    )
    try:
        record_digest = _retained_record_digest(campaign, record)
        input_digest = sha256(canonical_bytes({"patches": patches})).hexdigest()
        row["record_file_sha256"] = record_digest
        row["current_input_candidate_sha256"] = input_digest
        if "candidate_sha256" in record and record["candidate_sha256"] != input_digest:
            raise RetainedEvidenceError(replay_text("recovery_candidate_digest"))
        row["retained_candidate_digest_status"] = "matched" if "candidate_sha256" in record else "absent"
    except (PipelineError, OSError, ValueError) as exc:
        row["error_type"] = type(exc).__name__
        if isinstance(exc, RetainedEvidenceError):
            row["evidence_error_code"] = exc.code
        return rejection_summary.failed_record_replay(row, exc, error_stage="retained-evidence")
    source_evidence: dict[str, Any] = {}
    row["source_evidence"] = source_evidence
    try:
        prepared = submission._prepare_source(campaign, rel)
        historical_reconstruction.validate_source(campaign, prepared, source_evidence)
    except (PipelineError, OSError, ValueError) as exc:
        return rejection_summary.failed_record_replay(row, exc, error_stage="source-evidence")
    recovered_prepared, recovered_rendered = None, None
    try:
        prelint_findings = _prelint_findings(campaign, rel, patches, prepared=prepared)
    except prelint.PrelintAuthorityError as exc:
        failure = {
            "error": shown_error(exc), "error_stage": "prelint", "error_type": type(exc).__name__,
            "details": dict(exc.details), "record_file_sha256": record_digest,
        }
        row["authority_failure"] = failure
        recovery: dict[str, Any] = {"record_file_sha256": record_digest,
                                    "recorded_candidate_sha256": record.get("candidate_sha256"),
                                    "replay_tool_hashes": dict(campaign.tool_hashes)}
        row["recovery"] = recovery
        try:
            recovered_prepared, patches, recovered_rendered = historical_reconstruction.recover(
                campaign, record, recovery
            )
        except historical_reconstruction.RecoveryUnavailable as recovery_error:
            recovery.update(status="unavailable", reason=recovery_error.reason, error=shown_error(recovery_error))
            row = rejection_summary.failed_record_replay(row, exc, error_stage="prelint")
            row.update({
                "replay_status": "unreplayable",
                "unreplayable_reason": "span-authority-changed",
                "error_type": type(exc).__name__,
                "details": dict(exc.details),
                "record_file_sha256": record_digest,
                "recorded_candidate_sha256": record.get("candidate_sha256"),
                "recorded_record_sha256": record.get("record_sha256"),
                "replay_tool_hashes": dict(campaign.tool_hashes),
                "comparison_reason": replay_text("span_authority_comparison"),
                "would_accept": False,
            })
            return row
        except (PipelineError, OSError, ValueError) as recovery_error:
            recovery.update(status="error", error=shown_error(recovery_error))
            return rejection_summary.failed_record_replay(
                row, recovery_error, error_stage="historical-evidence"
            )
        else:
            recovery["status"] = "recovered"
            row["comparison_available"] = False
            row["comparison_reason"] = replay_text("recovered_comparison")
            row["replay_status"] = "recovered"
            try:
                prelint_findings = _prepared_prelint_findings(recovered_prepared, patches)
            except (PipelineError, OSError, ValueError) as recovery_error:
                return rejection_summary.failed_record_replay(row, recovery_error, error_stage="prelint")
    except (PipelineError, OSError, ValueError) as exc:
        return rejection_summary.failed_record_replay(
            row, exc, error_stage="prelint"
        )
    row["prelint_findings"] = prelint_findings
    row["prelint"] = rejection_summary.finding_keys(prelint_findings)
    try:
        if recovered_prepared is None:
            verifier_findings = _verifier_findings(campaign, rel, patches, prepared=prepared)
        else:
            result = submission._verify_prepared_submission(campaign, recovered_prepared, patches)
            verifier_findings = _verifier_result_findings(result)
            if not prelint_findings and not verifier_findings and result.rendered_bytes != recovered_rendered:
                raise PipelineError(replay_text("recovery_rerender_changed"))
    except (PipelineError, OSError, ValueError) as exc:
        return rejection_summary.failed_record_replay(
            row,
            exc,
            error_stage="verifier",
            prelint_findings=prelint_findings,
        )
    row["verifier_findings"] = verifier_findings
    row["verifier"] = rejection_summary.finding_keys(verifier_findings)
    replayed_findings = verifier_findings if stage == "verifier" else prelint_findings
    if row["comparison_available"]:
        still, detail_changed, cleared, new = finding_comparison.partition_findings(
            recorded_findings, replayed_findings
        )
        unclassified: list[dict[str, Any]] = []
    else:
        still, detail_changed, cleared, new = [], [], [], []
        unclassified = replayed_findings
        row["comparison_reason"] = row.get("comparison_reason") or (
            "recorded tool hashes are not campaign-authorized"
            if record_authenticated and tool_status not in {"configured", "superseded"}
            else (
                "rejection evidence is unauthenticated"
                if not authenticated_evidence
                else "structured findings unavailable"
            )
        )
    if stage == "verifier":
        if row["comparison_available"]:
            # Reaching verifier proved that prelint produced no findings when retained.
            new = [*prelint_findings, *new]
        else:
            # An unauthenticated baseline cannot label either stage's finding as new.
            unclassified = [*prelint_findings, *verifier_findings]
            new = []
        unclassified_downstream: list[dict[str, Any]] = []
    else:
        # A prelint rejection never established a verifier baseline. Preserve every
        # downstream occurrence without falsely calling it new or silently passing it.
        unclassified_downstream = verifier_findings
    row["still_findings"] = still
    row["detail_changed_findings"] = detail_changed
    row["cleared_findings"] = cleared
    row["new_findings"] = new
    row["unclassified_current_findings"] = unclassified
    row["unclassified_downstream_findings"] = unclassified_downstream
    row["still"] = rejection_summary.finding_keys(still)
    row["detail_changed"] = [
        rejection_summary.finding_key(item["recorded"]) for item in detail_changed
    ]
    row["cleared"] = rejection_summary.finding_keys(cleared)
    row["new"] = rejection_summary.finding_keys(new)
    row["unclassified_current"] = rejection_summary.finding_keys(unclassified)
    row["unclassified_downstream"] = rejection_summary.finding_keys(
        unclassified_downstream
    )
    row["would_accept"] = not prelint_findings and not verifier_findings
    row["current_verification_status"] = "passed" if row["would_accept"] else "blocked"
    return row


def replay_rejected(campaign: Campaign, *, rels: Iterable[str] | None = None) -> dict[str, Any]:
    record_issues: list[dict[str, str]] = []
    records = rejection_retention.read_records(
        campaign, rels=rels, issues=record_issues
    )
    rows = [replay_record(campaign, record) for record in records]
    summary = rejection_summary.summarise_rejection_rows(
        rows, record_issue_count=len(record_issues)
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "finding_comparison_schema_version": finding_comparison.SCHEMA_VERSION,
        "kind": "reprose-rejection-replay",
        **summary,
        "record_issues": record_issues,
        "rows": rows,
    }


def _rendered_bytes(campaign: Campaign, evidence: Mapping[str, Any]) -> bytes:
    return accepted_evidence.read_rendered_evidence(campaign, evidence)


def tool_authority(campaign: Campaign) -> dict[str, Any]:
    configured = {
        name: str(campaign.raw[f"{name}_sha256"])
        for name in ("parser", "verifier")
    }
    running = dict(campaign.tool_hashes)
    return {
        "configured_tool_hashes": configured,
        "running_tool_hashes": running,
        "tool_hash_drift": configured != running,
        "content_catalog_sha256": getattr(campaign.content_catalog, "digest", None),
        "content_profile": getattr(campaign.content_catalog, "profile", None),
    }


def _check_accepted_candidate(
    campaign: Campaign,
    prepared: Any,
    record: Mapping[str, Any],
    rendered_raw: bytes,
    patch_rows: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    prelint_findings = _prepared_prelint_findings(prepared, patch_rows)
    try:
        result = submission._verify_prepared_submission(campaign, prepared, patch_rows)
        verifier_findings = _verifier_result_findings(result)
        replayed_digest = result.candidate_sha256
        record_digest = record["patches_sha256"]
        rerender_match = result.rendered_bytes == rendered_raw
    except (
        KeyError,
        PipelineError,
        OSError,
        ValueError,
        AttributeError,
        TypeError,
    ) as exc:
        raise rejection_summary.AcceptedVerifierError(
            shown_error(exc), prelint_findings
        ) from exc
    return {
        "prelint": rejection_summary.finding_keys(prelint_findings),
        "prelint_findings": prelint_findings,
        "blocking": rejection_summary.finding_keys(verifier_findings),
        "blocking_findings": verifier_findings,
        "record_candidate_sha256": record_digest,
        "replayed_candidate_sha256": replayed_digest,
        "candidate_digest_match": replayed_digest == record_digest,
        "rerender_match": rerender_match,
    }


def _protected_line_rejection(
    record: Mapping[str, Any], error: accepted_evidence.ReconstructionMismatch
) -> dict[str, Any]:
    finding = {
        "code": "ACCEPTED_PROTECTED_LINE_CHANGED",
        "category": "FID",
        "blocking": True,
        "message": str(error),
        "details": dict(error.details),
    }
    return {
        "prelint": [],
        "prelint_findings": [],
        "prelint_status": "not-run",
        "verifier_status": "not-run",
        "blocking": rejection_summary.finding_keys([finding]),
        "blocking_findings": [finding],
        "record_candidate_sha256": record["patches_sha256"],
        "replayed_candidate_sha256": None,
        "candidate_digest_match": None,
        "rerender_match": False,
        "reconstruction_mismatch": True,
    }
