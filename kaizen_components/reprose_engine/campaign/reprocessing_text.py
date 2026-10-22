"""Replaceable wording for completion reprocessing help and refusals."""

from __future__ import annotations


TEXT = {
    "a_finished_file_needs_its_completion_sha256": (
        "a finished file needs --completion-sha256 naming its current completion record"
    ),
    "cannot_reprocess_a_file_a_worker_holds_rel": "cannot reprocess a file a worker holds: {rel}",
    "completion_sha256_does_not_match_the_current_completion_record": (
        "--completion-sha256 does not match the current completion record"
    ),
    "exact_current_completion_record_digest": (
        "exact digest of the file's current completion record, which inspection shows"
    ),
    "inspect_a_file_apply_returns_it_to_ready": (
        "inspect a rejected, damaged, set-aside or skipped file; --apply returns it to ready and keeps its previous "
        "result as an event"
    ),
    "reprocessing_authority_unavailable_exc": "reprocessing authority unavailable: {exc}",
    "reprocessing_has_nothing_to_return_rel": "{rel} is already waiting to be authored; nothing to reprocess",
    "reprocessing_requires_a_fresh_rejection_or_an_invalid_record": (
        "reprocessing a finished file requires a fresh rejection or an invalid completion record; a clean completion "
        "is refused"
    ),
    "reprocessing_requires_a_registered_task_rel": "the campaign database has no author task for {rel}",
    "reprocessing_requires_an_exact_manifest_relation": "reprocessing requires an exact manifest relation",
    "return_the_file_to_ready_never_launch_a_runner": "return the file to ready; never launch a runner",
}


def text(key: str, **values: object) -> str:
    """Resolve presentation text without changing the machine-facing result schema."""
    return TEXT[key].format(**values)
