"""Re-verify retained rejections and accepted completions against the running verifier.

This is the regression gate for a verifier or prelint change. For every retained rejection
it says which recorded findings still fire, which cleared, and which are new. For every
accepted completion it says whether the current verifier would still accept it, which is
what separates a loosened rule from a corrected one. An accepted completion is a finished
author task in the campaign database: its row holds the completion record and the patches
that record accepted.

    python -m kaizen_components.reprose_engine.analysis.rejection_replay --campaign <json>
        [--rel <rel> ...] [--accepted] [--json]
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Iterable, Sequence

from kaizen_components.paths import shown_error
from . import accepted_evidence, historical_reconstruction
from . import rejection_summary
from .rejection_render import render_text
from .. import campaign_root
from ..campaign import completion_catalog, configuration, submission
from ..campaign.configuration import Campaign
from ..campaign.configuration import PipelineError
from ..database.connection import DatabaseError
from ..verification import prelint
from ..serialization import canonical_bytes
from .rejection_replay_records import (
    SCHEMA_VERSION,
    _check_accepted_candidate,
    _protected_line_rejection,
    _rendered_bytes,
    replay_rejected,
    tool_authority,
)

# The accepted patches a finished task row holds, and the patches recovered from the rendered bytes its record pins.
ROW_PATCHES = "task-row-patches"
RENDERED_RECONSTRUCTION = "record-rendered-reconstruction"


def _row_check(
    campaign: Campaign,
    prepared: Any,
    evidence: dict[str, Any],
    rendered_raw: bytes,
    fallbacks: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Replay the patches the finished task row holds, or return None, noting why, when the row holds none or their
    span authority changed, so the rendered bytes are reconstructed instead. Malformed patches raise, and the file
    shows as an error rather than a recovery.

    A clean replay must reproduce the record's candidate digest and rendered bytes exactly.
    """

    rel, record = evidence["rel"], evidence["record"]
    if evidence.get("patches") is None:
        fallbacks.append({"rel": rel, "task_id": evidence["task_id"], "evidence": ROW_PATCHES,
                          "error": "finished task row holds no accepted patches"})
        return None
    patch_rows = accepted_evidence.recorded_patches(evidence)
    try:
        check = _check_accepted_candidate(campaign, prepared, record, rendered_raw, patch_rows)
    except prelint.PrelintAuthorityError as exc:
        fallbacks.append({
            "rel": rel,
            "task_id": evidence["task_id"],
            "evidence": ROW_PATCHES,
            "error": shown_error(exc),
            "error_type": type(exc).__name__,
            "error_stage": "prelint",
            "code": "ACCEPTED_ATTEMPT_SPAN_AUTHORITY_CHANGED",
            "details": dict(exc.details),
        })
        return None
    if not check["prelint_findings"] and not check["blocking_findings"]:
        if not check["candidate_digest_match"]:
            raise PipelineError("replayed patches do not match the completion record's candidate digest")
        if not check["rerender_match"]:
            raise PipelineError("current verifier did not exactly rerender authenticated completion bytes")
    return check


def replay_accepted(
    campaign: Campaign, *, rels: Iterable[str] | None = None, database: Path | None = None,
) -> dict[str, Any]:
    """Run prelint and final verification over every finished author task whose completion record checks out.

    The patches come from the finished task row. When the row holds none, or their span authority changed, they are
    recovered from the rendered bytes the completion record pins; malformed patches are an error for that file.
    """

    supplied = rels if rels is not None else configuration._manifest_rels(campaign)
    candidates: list[str] = []
    seen_candidates: set[str] = set()
    for value in supplied:
        rel = configuration._normalise_rel(value, campaign.skill)
        if rel not in seen_candidates:
            seen_candidates.add(rel)
            candidates.append(rel)
    checked = 0
    regressed: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    evidence_rows, catalog_digest = completion_catalog.load_completion_catalog_snapshot(
        campaign, candidates, database=database
    )
    eligible = len(evidence_rows)
    not_completed = len(candidates) - eligible
    evidence_counts: Counter[str] = Counter()
    fallbacks: list[dict[str, Any]] = []
    reconstructions: list[dict[str, Any]] = []
    for rel, evidence in evidence_rows.items():
        record = evidence["record"]
        evidence_source = ROW_PATCHES
        source_evidence: dict[str, Any] = {}
        try:
            rendered_raw = _rendered_bytes(campaign, evidence)
            prepared = submission._prepare_source(campaign, rel)
            historical_reconstruction.validate_source(campaign, prepared, source_evidence, record=record)
            check = _row_check(campaign, prepared, evidence, rendered_raw, fallbacks)
            if check is None:
                evidence_source = RENDERED_RECONSTRUCTION
                try:
                    patch_rows = accepted_evidence.reconstruct_patches(prepared, rendered_raw)
                except accepted_evidence.ReconstructionMismatch as exc:
                    check = _protected_line_rejection(record, exc)
                except (PipelineError, OSError, ValueError, AttributeError, TypeError) as exc:
                    skipped.append({
                        "rel": rel,
                        "reason": "rendered-reconstruction-unavailable",
                        "error": shown_error(exc),
                        "evidence": evidence_source,
                    })
                    continue
                else:
                    check = _check_accepted_candidate(campaign, prepared, record, rendered_raw, patch_rows)
                    reconstructions.append({
                        "rel": rel,
                        "record_candidate_sha256": check["record_candidate_sha256"],
                        "replayed_candidate_sha256": check["replayed_candidate_sha256"],
                        "candidate_digest_match": check["candidate_digest_match"],
                    })
                if not check["prelint_findings"] and not check["blocking_findings"] and not check["rerender_match"]:
                    raise PipelineError("current verifier did not exactly rerender authenticated completion bytes")
        except rejection_summary.AcceptedVerifierError as exc:
            prelint_findings = list(exc.prelint_findings)
            errors.append({
                "rel": rel,
                "task_id": evidence["task_id"],
                "error": shown_error(exc),
                "error_stage": "verifier",
                "evidence": evidence_source,
                "prelint": rejection_summary.finding_keys(prelint_findings),
                "prelint_findings": prelint_findings,
            })
            continue
        except (PipelineError, OSError, ValueError, AttributeError, TypeError) as exc:
            errors.append({
                "rel": rel,
                "task_id": evidence["task_id"],
                "error": shown_error(exc),
                "evidence": evidence_source,
                "source_evidence": source_evidence,
            })
            continue
        checked += 1
        evidence_counts[evidence_source] += 1
        if check["prelint_findings"] or check["blocking_findings"]:
            regressed.append({"rel": rel, "evidence": evidence_source, "source_evidence": source_evidence, **check})
    skipped_by_reason = Counter(row["reason"] for row in skipped)
    completion_catalog.validate_completion_catalog_snapshot(campaign, catalog_digest, candidates, database=database)
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": "reprose-accepted-replay",
        "candidates": len(candidates),
        "eligible": eligible,
        "not_completed": not_completed,
        "checked": checked,
        "clean": checked - len(regressed),
        "authenticated_rendered": len(evidence_rows),
        "semantic_review": dict(sorted(Counter(row["fidelity_status"] for row in evidence_rows.values()).items())),
        "evidence_by_source": dict(sorted(evidence_counts.items())),
        "attempt_fallbacks": fallbacks,
        "reconstructions": reconstructions,
        "skipped_count": len(skipped),
        "skipped_by_reason": dict(sorted(skipped_by_reason.items())),
        "skipped": skipped,
        "regressed": regressed,
        "errors": errors,
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="reprose-rejection-replay",
        description=(__doc__ or "").split("\n\n")[0],
    )
    parser.add_argument("--campaign", default=None, help="campaign.json path")
    parser.add_argument("--rel", action="append", default=None)
    parser.add_argument(
        "--accepted",
        action="store_true",
        help="also re-verify accepted completions",
    )
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        campaign = configuration.load_campaign_for_replay(
            args.campaign or campaign_root.configuration_path()
        )
        rejected = replay_rejected(campaign, rels=args.rel)
        accepted = replay_accepted(campaign, rels=args.rel) if args.accepted else None
    except (PipelineError, campaign_root.CampaignRootError, DatabaseError, OSError) as exc:
        sys.stderr.write(f"reprose-rejection-replay: {shown_error(exc)}\n")
        return 3
    if args.json:
        payload = {
            "authority": tool_authority(campaign),
            "rejected": rejected,
            "accepted": accepted,
        }
        sys.stdout.write(canonical_bytes(payload, ascii_only=False, indent=2, newline=True).decode("utf-8"))
    else:
        sys.stdout.write(render_text(rejected, accepted, tool_authority(campaign)))
    accepted_failed = bool(
        accepted
        and (
            accepted["regressed"]
            or accepted["errors"]
            or accepted["skipped_count"]
        )
    )
    rejected_failed = bool(
        rejected.get("errors")
        or rejected.get("unreplayable")
        or rejected.get("new_by_code")
        or rejected.get("comparison_unavailable")
        or rejected.get("unauthenticated_evidence")
        or rejected.get("unclassified_current_by_code")
        or rejected.get("unclassified_downstream_by_code")
    )
    return 1 if rejected_failed or accepted_failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
