"""Prepare a packet, verify one exact patch submission, and finish a verified rewrite's task.

Verification returns the completion record, the rendered bytes and the working file they belong in, and writes
nothing. The task that finishes with them writes the working file and the record in one database transaction.
"""

from __future__ import annotations

from kaizen_components.language_text import word
from .message_display import exception as display_exception

import json
import os
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from pathlib import PurePosixPath
from typing import Any
from typing import Mapping
from typing import Sequence
from .. import authoring
from .. import campaign_layout
from .. import serialization
from ..database import tasks
from ..authoring import _thaw
from .configuration import (
    Campaign,
    ENGINE_COMPLETION_KIND,
    PatchSubmission,
    PipelineError,
    PreparedSource,
    SCHEMA_VERSION,
    VerificationRejected,
    render_findings,
    _PREPARED_SOURCE_MEMO,
    _VERIFICATION_MEMO,
    _bounded_memo_store,
    _campaign_authority_key,
    _is_within,
    _load_json,
    _manifest_rel_set,
    _normalise_rel,
    _plain_file,
    _required_hash,
    _sha256_file,
)
from .configuration_files import _canonical_bytes, _duplicate_rejecting_object, _reject_constant
from .span_selection import _required_narrative_spans, _verification_policy
from ..verification.mojibake_repair import repair_bytes


def _prepare_source(campaign: Campaign, rel: object) -> PreparedSource:
    from ..classification.catalog import active_catalog, using_catalog
    from ..classification.ownership import source_view

    with using_catalog(campaign.content_catalog or active_catalog()), source_view(
        functional_path_patterns=_verification_policy(campaign).get("functional_path_patterns", ())
    ):
        return _prepare_classified_source(campaign, rel)


def _prepare_classified_source(campaign: Campaign, rel: object) -> PreparedSource:
    from ..markdown.document_api import parse_document

    canonical = _normalise_rel(rel, campaign.skill)
    if canonical not in _manifest_rel_set(campaign):
        raise display_exception(PipelineError, 'campaign.message.submission.manifest_relation', canonical=canonical)
    source_raw = _source_path(campaign, canonical).read_bytes()
    original_hash = sha256(source_raw).hexdigest()
    source_raw, repaired = repair_bytes(source_raw)
    source_hash = sha256(source_raw).hexdigest() if repaired else original_hash
    key = (*_campaign_authority_key(campaign), canonical, source_hash)
    memoized = _PREPARED_SOURCE_MEMO.get(key)
    if memoized is not None:
        return memoized
    document = parse_document(source_raw, canonical)
    prepared = PreparedSource(
        rel=canonical,
        source_raw=source_raw,
        source_sha256=source_hash,
        document=document,
        required_spans=tuple(_required_narrative_spans(document)),
        mojibake_repaired=original_hash if repaired else None,
        content_catalog=campaign.content_catalog,
    )
    _bounded_memo_store(_PREPARED_SOURCE_MEMO, key, prepared)
    return prepared


def _patch_fingerprint(patches: Sequence[Mapping[str, Any]]) -> str:
    return sha256(_canonical_bytes({"patches": list(patches)})).hexdigest()


def _verify_prepared_submission(
    campaign: Campaign,
    prepared: PreparedSource,
    patches: Sequence[Mapping[str, Any]],
):
    from ..classification.catalog import active_catalog, using_catalog
    from ..classification.ownership import source_view

    with using_catalog(campaign.content_catalog or active_catalog()), source_view(
        functional_path_patterns=_verification_policy(campaign).get("functional_path_patterns", ())
    ):
        return _verify_classified_submission(campaign, prepared, patches)


def _verify_classified_submission(campaign, prepared, patches):
    from ..verification.candidate_verification import verify_candidate

    policy = _verification_policy(campaign)
    key = (
        *_campaign_authority_key(campaign),
        prepared.rel,
        prepared.source_sha256,
        _patch_fingerprint(patches),
    )
    memoized = _VERIFICATION_MEMO.get(key)
    if memoized is not None:
        return memoized
    result = verify_candidate(
        prepared.source_raw,
        prepared.rel,
        patches,
        source_sha256=prepared.source_sha256,
        required_span_ids=[span.span_id for span in prepared.required_spans],
        document=prepared.document,
        policy=policy,
    )
    if result.rel != prepared.rel or result.source_sha256 != prepared.source_sha256:
        raise display_exception(PipelineError, 'campaign.message.submission.verifier_authority')
    _bounded_memo_store(_VERIFICATION_MEMO, key, result)
    return result


def _source_path(campaign: Campaign, rel: str) -> Path:
    canonical = _normalise_rel(rel, campaign.skill)
    parts = PurePosixPath(canonical).parts[1:]
    path = _plain_file(campaign.source_root.joinpath(*parts), label=word('runtime.reprose_engine.campaign.answer.source_document'))
    if not _is_within(path, campaign.source_root):
        raise display_exception(PipelineError, 'campaign.message.submission.source_outside', rel=rel)
    return path


def _write_report(campaign: Campaign, relative: str, value: Mapping[str, Any]) -> Path:
    target = (campaign.report_root / relative).resolve(strict=False)
    if not _is_within(target, campaign.report_root):
        raise display_exception(PipelineError, 'campaign.message.submission.report_outside', target=target)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
        temporary.write_bytes(_canonical_bytes(value, newline=True))
        os.replace(temporary, target)
    except OSError as exc:
        raise display_exception(PipelineError, 'campaign.message.submission.report_write', target=target, exc=exc) from exc
    return target


def _source_refusals(campaign: Campaign, prepared: PreparedSource) -> list[str]:
    """The codes of the source's own publication marker findings, which refuse the file whatever an author writes."""

    from ..classification.catalog import active_catalog, using_catalog
    from ..verification.publication_render import _publication_render

    with using_catalog(campaign.content_catalog or active_catalog()):
        return [finding.code for finding in _publication_render(prepared.rel, prepared.source_raw, None)[1]]


def prepare_packet(campaign: Campaign, rel: str) -> dict[str, Any]:
    """The authoring packet of one file. A source its own marker findings refuse is refused here, before any author
    call, so the scheduler sets the file aside at once as a packet refusal."""

    from ..classification.authoring_units import authoring_units, part_authority

    prepared = _prepare_source(campaign, rel)
    refused = _source_refusals(campaign, prepared)
    if refused:
        raise display_exception(PipelineError, 'campaign.message.submission.source_refused',
                                codes=", ".join(refused), rel=prepared.rel)
    canonical = prepared.rel
    source_raw = prepared.source_raw
    required_spans = prepared.required_spans
    units = authoring_units(prepared.document, catalog=campaign.content_catalog)
    parts = part_authority(units)
    rel_digest = sha256(canonical.encode("utf-8")).hexdigest()
    packet: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "kind": "reprose-prose-patch-assignment",
        "rel": canonical,
        "source_sha256": prepared.source_sha256,
        "mojibake_repaired": prepared.mojibake_repaired,
        "parser_sha256": campaign.tool_hashes["parser"],
        "verifier_sha256": campaign.tool_hashes["verifier"],
        "content_catalog_sha256": prepared.document.content_catalog_sha256,
        "content_profile": prepared.document.content_profile,
        "author_contract": _thaw(authoring.author_contract()),
        "spans": [
            {
                "span_id": span.span_id,
                "text": span.text,
                "context": span.context,
                "heading": span.heading,
                "line_index": span.line_index,
                "cell_index": span.cell_index,
                **parts.get(span.span_id, {}),
            }
            for span in required_spans
        ],
    }
    if campaign.content_catalog and campaign.content_catalog.authoring:
        packet["authoring_units"] = units
    name = f"{rel_digest}.json"
    path = _write_report(campaign, f"packets/{name}", packet)
    packet["report_path"] = str(path)
    return packet


def _load_patch_submission(path: Path) -> PatchSubmission:
    resolved = _plain_file(path, label=word('runtime.reprose_engine.campaign.answer.patch_submission'))
    try:
        raw = resolved.read_bytes()
        text = raw.decode("utf-8", errors="strict")
        value = json.loads(
            text,
            object_pairs_hook=_duplicate_rejecting_object,
            parse_constant=_reject_constant,
        )
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        raise display_exception(PipelineError, 'campaign.message.submission.patch_load', resolved=resolved, exc=exc) from exc
    if not isinstance(value, Mapping) or set(value) != {"patches"}:
        raise display_exception(PipelineError, 'campaign.message.submission.patch_top_level')
    patches = value["patches"]
    if not isinstance(patches, list):
        raise display_exception(PipelineError, 'campaign.message.submission.patch_order')
    return PatchSubmission(
        raw_bytes=raw,
        raw_sha256=sha256(raw).hexdigest(),
        patches=tuple(patches),
    )


def _campaign_input(campaign: Campaign, path: Path, *, label: str) -> Path:
    resolved = _plain_file(path, label=label)
    if not _is_within(resolved, campaign.root):
        raise display_exception(PipelineError, 'campaign.message.submission.input_outside', label=label, resolved=resolved)
    return resolved


def verify_submission(campaign: Campaign, rel: str, patch_path: Path) -> dict[str, Any]:
    prepared = _prepare_source(campaign, rel)
    patch_path = _campaign_input(campaign, patch_path, label=word('runtime.reprose_engine.campaign.answer.patch_submission'))
    submission = _load_patch_submission(patch_path)
    result = _verify_prepared_submission(campaign, prepared, submission.patches)
    if not result.deterministic_ok:
        state = "deterministic-reject"
    elif result.requires_semantic_review:
        state = "ready-to-integrate"
    else:
        state = "no-rewrite-needed"
    report: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "kind": "reprose-lean-verification",
        "state": state,
        "verification": result.to_dict(include_rendered_bytes=False),
        "acceptance": None,
    }
    name = f"{sha256(prepared.rel.encode('utf-8')).hexdigest()}.json"
    path = _write_report(campaign, f"verifications/{name}", report)
    report["report_path"] = str(path)
    return report


def _review_receipt(
    campaign: Campaign,
    review_path: Path,
    *,
    rel: str,
    source_sha256: str,
    patch_sha256: str,
) -> tuple[Mapping[str, Any], str]:
    path = _campaign_input(campaign, review_path, label=word('runtime.reprose_engine.campaign.answer.semantic_review'))
    value = _load_json(path)
    expected_keys = {
        "schema_version",
        "kind",
        "rel",
        "source_sha256",
        "patch_sha256",
        "verdict",
        "findings",
    }
    if not isinstance(value, Mapping) or set(value) != expected_keys:
        raise display_exception(PipelineError, 'campaign.message.submission.review_schema')
    expected = {
        "schema_version": 1,
        "kind": "reprose-lean-semantic-review",
        "rel": rel,
        "source_sha256": source_sha256,
        "patch_sha256": patch_sha256,
        "verdict": "PASS",
        "findings": [],
    }
    if dict(value) != expected:
        raise display_exception(PipelineError, 'campaign.message.submission.review_pass')
    return value, _sha256_file(path)


@dataclass(frozen=True)
class Completion:
    """One verified submission: the completion record its task finishes with, the rendered bytes, the working file
    they belong in, and the verifier's review findings other than the independent-review requirement, each as its
    dict. Nothing is written until the finishing transaction writes the file and the record."""

    record: dict[str, Any]
    rendered: bytes
    target: Path
    review: tuple[dict[str, Any], ...] = ()


def attempt_bytes(patches: Sequence[Mapping[str, Any]]) -> bytes:
    """The canonical bytes of one patch list, whose hash is the completion record's ``patch_file_sha256`` when the
    patches came from a runner rather than a file."""

    return serialization.canonical_bytes({"patches": [dict(patch) for patch in patches]}, indent=2, sort_keys=False)


def complete_submission(
    campaign: Campaign,
    rel: str,
    patches: Sequence[Mapping[str, Any]],
    *,
    patch_raw: bytes | None = None,
    review_path: Path | None = None,
    expected_source_sha256: str | None = None,
    expected_patch_sha256: str | None = None,
) -> Completion:
    """Verify one patch list against the campaign's prepared source and return its completion, writing nothing.

    A rejected candidate raises VerificationRejected. ``patch_raw`` is the patch file's bytes when the patches came
    from a file, and the record pins their hash, else the hash of the patches' canonical bytes.
    """

    if expected_source_sha256 is not None:
        expected_source_sha256 = _required_hash(
            expected_source_sha256, label="expected_source_sha256"
        )
    if expected_patch_sha256 is not None:
        expected_patch_sha256 = _required_hash(
            expected_patch_sha256, label="expected_patch_sha256"
        )
    prepared = _prepare_source(campaign, rel)
    if (
        expected_source_sha256 is not None
        and prepared.source_sha256 != expected_source_sha256
    ):
        raise PipelineError(
            "expected source hash mismatch: "
            f"expected {expected_source_sha256}, got {prepared.source_sha256}"
        )
    canonical = prepared.rel
    raw_patch_hash = sha256(attempt_bytes(patches) if patch_raw is None else patch_raw).hexdigest()
    if (
        expected_patch_sha256 is not None
        and raw_patch_hash != expected_patch_sha256
    ):
        raise PipelineError(
            "expected patch hash mismatch: "
            f"expected {expected_patch_sha256}, got {raw_patch_hash}"
        )
    verified = _verify_prepared_submission(campaign, prepared, patches)
    if not verified.deterministic_ok or verified.rendered_bytes is None:
        raise VerificationRejected(
            verified.blocking_codes, [item.to_dict() for item in verified.blocking]
        )
    review_hash: str | None = None
    if review_path is not None:
        if not verified.requires_semantic_review:
            raise display_exception(PipelineError, 'campaign.message.submission.review_unneeded')
        _, review_hash = _review_receipt(
            campaign,
            review_path,
            rel=canonical,
            source_sha256=prepared.source_sha256,
            patch_sha256=raw_patch_hash,
        )

    relative_parts = PurePosixPath(canonical).parts[1:]
    target = campaign.working_root.joinpath(*relative_parts).resolve(strict=False)
    if not _is_within(target, campaign.working_root):
        raise display_exception(PipelineError, 'campaign.message.submission.working_outside', target=target)
    record: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "kind": ENGINE_COMPLETION_KIND,
        "state": "completed",
        "rel": canonical,
        "source_sha256": prepared.source_sha256,
        "mojibake_repaired": prepared.mojibake_repaired,
        "policy_sha256": _required_hash(
            campaign.raw.get("policy_sha256"), label="policy_sha256"
        ),
        "patch_file_sha256": raw_patch_hash,
        "patches_sha256": verified.candidate_sha256,
        "review_sha256": review_hash,
        "rendered_sha256": sha256(verified.rendered_bytes).hexdigest(),
        "rendered_bytes": len(verified.rendered_bytes),
        "working_path": target.relative_to(campaign.root.resolve(strict=False)).as_posix(),
        "tool_hashes": dict(campaign.tool_hashes),
    }
    if campaign.raw.get("content_catalog_sha256"):
        record.update(content_catalog_sha256=prepared.document.content_catalog_sha256,
                      content_profile=prepared.document.content_profile)
    # The meaning differences the verifier recorded against the accepted file, rendered into the record when there
    # are any, so the task's completion keeps them for the owner and the supervisor.
    review = tuple(item.to_dict() for item in verified.review if item.code != "SEM_REVIEW_REQUIRED")
    if review:
        record["review"] = render_findings(review)
    return Completion(record, verified.rendered_bytes, target, review)


def integrate_submission(
    campaign: Campaign,
    rel: str,
    patch_path: Path,
    review_path: Path | None,
    *,
    expected_source_sha256: str | None = None,
    expected_patch_sha256: str | None = None,
    holder: str | None = None,
    database: Path | None = None,
) -> dict[str, Any]:
    """Verify one patch file and finish the file's author task with it, writing the working file in that transaction.

    The task must not be held by a worker or be done already. ``holder`` names who finished it, by default this
    process. The answer is the completion record with the finished task's ID.
    """

    patch_path = _campaign_input(campaign, patch_path, label=word('runtime.reprose_engine.campaign.answer.patch_submission'))
    submission = _load_patch_submission(patch_path)
    completion = complete_submission(
        campaign,
        rel,
        submission.patches,
        patch_raw=submission.raw_bytes,
        review_path=review_path,
        expected_source_sha256=expected_source_sha256,
        expected_patch_sha256=expected_patch_sha256,
    )
    finished = tasks.finish_subject(
        campaign_layout.campaign_id(campaign.root),
        completion.record["rel"],
        holder or tasks.holder_for(f"integrate-{os.getpid()}", 0),
        completion.record,
        shard=campaign_layout.shard_of(campaign.root),
        patches=[dict(patch) for patch in submission.patches],
        output=(completion.target, completion.rendered),
        path=database,
    )
    return {**completion.record, "task_id": finished.task_id}
