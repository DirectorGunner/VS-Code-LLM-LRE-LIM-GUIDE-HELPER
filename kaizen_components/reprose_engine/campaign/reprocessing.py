"""Return one finished, set-aside or skipped file to ready, keeping its previous result as an event.

Inspection is the default and changes nothing; ``apply`` returns the file's author task to ready in one database
transaction, with its verdicts cleared, and the previous state and completion record become an event. A file a
worker holds, or one already waiting, refuses.

A finished file is returned only when ``completion_sha256`` names its current completion record, and only when that
record no longer validates or the current verifier rejects its accepted patches, so a clean completion is never
discarded. A set-aside or skipped file needs no completion hash, so the owner can retry it after fixing its cause.
"""

from __future__ import annotations

from hashlib import sha256
from typing import Any, Mapping

from kaizen_components.paths import shown_error
from . import completion_catalog, configuration
from . import reprocessing_text as text_source
from .message_display import exception as display_exception
from ..database import tasks
from ..database.connection import DatabaseError

KIND = "reprose-completion-reprocessing"

MESSAGE_KEYS = {
    "reprocessing_requires_an_exact_manifest_relation": "campaign.message.reprocessing.manifest_relation_required",
    "reprocessing_requires_a_registered_task_rel": "campaign.message.reprocessing.task_unregistered",
    "cannot_reprocess_a_file_a_worker_holds_rel": "campaign.message.reprocessing.active_claim",
    "reprocessing_has_nothing_to_return_rel": "campaign.message.reprocessing.nothing_to_return",
    "a_finished_file_needs_its_completion_sha256": "campaign.message.reprocessing.completion_required",
    "completion_sha256_does_not_match_the_current_completion_record":
        "campaign.message.reprocessing.record_digest_mismatch",
    "reprocessing_requires_a_fresh_rejection_or_an_invalid_record":
        "campaign.message.reprocessing.fresh_rejection_required",
    "reprocessing_authority_unavailable_exc": "campaign.message.reprocessing.authority_unavailable",
}


class ReprocessingError(configuration.PipelineError):
    """A file cannot safely be returned to ready."""


def failure(key: str, **values: Any) -> ReprocessingError:
    return display_exception(ReprocessingError, MESSAGE_KEYS[key],
                             _canonical_template=text_source.TEXT[key], **values)


def canonical_rel(campaign: configuration.Campaign, rel: str) -> str:
    canonical = configuration._normalise_rel(rel, campaign.skill)
    if canonical != rel or canonical not in configuration._manifest_rel_set(campaign):
        raise failure("reprocessing_requires_an_exact_manifest_relation")
    return canonical


def record_sha256(record: Mapping[str, Any]) -> str:
    """The digest ``completion_sha256`` names: the canonical bytes of a completion record, as the completion
    catalog's evidence reports it."""

    return sha256(completion_catalog._record_bytes(record)).hexdigest()


def _rejected(replay: Mapping[str, Any], rel: str) -> dict[str, Any] | None:
    """The current verifier's rejection of a file's accepted patches, or None when the completion is still clean."""

    regressed = replay.get("regressed")
    if (replay.get("checked") == 1 and replay.get("errors") == [] and type(regressed) is list
            and len(regressed) == 1 and regressed[0].get("rel") == rel
            and (regressed[0].get("prelint_findings") or regressed[0].get("blocking_findings"))):
        return dict(regressed[0])
    return None


def _finished_reason(campaign: configuration.Campaign, task: tasks.Task, rel: str,
                     completion_sha256: str | None, apply: bool) -> dict[str, Any]:
    """Why a finished file may return to ready: its record no longer validates, or the verifier now rejects it.

    Inspection shows the record's digest, which applying must then name.
    """

    record = task.result if isinstance(task.result, Mapping) else {}
    digest = record_sha256(record)
    if completion_sha256 is not None and digest != completion_sha256:
        raise failure("completion_sha256_does_not_match_the_current_completion_record")
    if apply and completion_sha256 is None:
        raise failure("a_finished_file_needs_its_completion_sha256")
    _valid, invalid = completion_catalog.audit_completions(campaign, (rel,))
    if rel in invalid:
        return {"completion_sha256": digest, "invalid_record": invalid[rel]}
    from ..analysis import rejection_replay

    rejection = _rejected(rejection_replay.replay_accepted(campaign, rels=(rel,)), rel)
    if rejection is None:
        raise failure("reprocessing_requires_a_fresh_rejection_or_an_invalid_record")
    return {"completion_sha256": digest, "findings": rejection}


def reprocess(campaign: configuration.Campaign, rel: str, *, completion_sha256: str | None = None,
              apply: bool = False, database=None) -> dict[str, Any]:
    """Inspect by default; with ``apply``, return the file's author task to ready and keep its previous result."""

    rel = canonical_rel(campaign, rel)
    if completion_sha256 is not None:
        configuration._required_hash(completion_sha256, label="completion_sha256")
    campaign_id, shard = completion_catalog.campaign_scope(campaign)
    try:
        task = tasks.find(campaign_id, rel, shard=shard, path=database)
        if task is None:
            raise failure("reprocessing_requires_a_registered_task_rel", rel=rel)
        if task.state == "claimed":
            raise failure("cannot_reprocess_a_file_a_worker_holds_rel", rel=rel)
        if task.state == "ready":
            raise failure("reprocessing_has_nothing_to_return_rel", rel=rel)
        reason = (_finished_reason(campaign, task, rel, completion_sha256, apply) if task.state == "done"
                  else {"state": task.state, "verdicts": task.verdicts})
        summary: dict[str, Any] = {
            "schema_version": 1, "kind": KIND, "rel": rel, "task_id": task.task_id, "previous_state": task.state,
            "applied": False, "state": "prepared", "reason": reason,
        }
        if not apply:
            return summary
        tasks.reprocess(campaign_id, rel, shard=shard, reason="owner reprocess", path=database)
    except tasks.TaskRefused as exc:
        if exc.reason == "state" and exc.detail.get("state") == "claimed":
            raise failure("cannot_reprocess_a_file_a_worker_holds_rel", rel=rel) from exc
        raise failure("reprocessing_authority_unavailable_exc", exc=shown_error(exc)) from exc
    except DatabaseError as exc:
        raise failure("reprocessing_authority_unavailable_exc", exc=shown_error(exc)) from exc
    return {**summary, "applied": True, "state": "ready"}
