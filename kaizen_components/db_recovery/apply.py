"""Execute a confirmed restore plan (plan task 2.3; CLAUDE F-18 second half, CODEX R-03).

Apply is sequencing and nothing else. The filesystem mechanics live in ``staging``, the rollback
source and the terminal state live in ``rescue``, and the read-only checks live in ``verification``,
so this module can be read as the order of events -- which is the thing that has to be right.

The order is chosen so that every interruption lands in one of exactly three states: the old control
database still in place and valid, the restored database in place and valid, or a set of preserved
artefacts from which one of those two can be reconstructed by hand. Nothing here is retried. A plan
that no longer reproduces its own hash is refused before a byte moves; a swap that fails is reported
once and stopped; and a rollback that fails is the end of the automated road, with every artefact
left exactly where it fell.

One asymmetry is deliberate. A control-database failure is fatal to the operation, because the
record plane is the workspace. A shard failure is not, because shard content is derived (ARC-051):
it is quarantined, the corpus is marked for rebuild, and the restore continues.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from ..denials import KaizenDenied
from . import planning, rescue as rescue_support, staging, verification
from .backup_root import rooted

RESULT_NAME = "restore-result.json"


def _deny(code: str, **fields: Any) -> KaizenDenied:
    return KaizenDenied(code, dict(fields), exit_code=2)


def _absolute(repo_root: Path, value: str) -> Path:
    """Turn a plan's rendering of a path back into a path.

    The plan renders root-relative where it can and absolute where the path lies outside the root,
    so both spellings have to survive the round trip.
    """
    candidate = Path(value)
    return candidate if candidate.is_absolute() else repo_root / candidate


class _Attempt:
    """Every artefact this attempt created or moved, so the terminal branch can name them all."""

    def __init__(self, targets: planning.RestoreTargets) -> None:
        self.targets = targets
        self._artifacts: list[Path] = []

    def keep(self, path: str | os.PathLike[str] | None) -> None:
        if path is None:
            return
        resolved = Path(path)
        if resolved not in self._artifacts:
            self._artifacts.append(resolved)

    def render(self, path: Path) -> str:
        return rooted(self.targets.repo_root, Path(path))

    def preserved(self) -> list[str]:
        """Root-relative names of every artefact that still exists. Nothing is removed to build it."""
        return sorted({self.render(path) for path in self._artifacts if path.exists()})


def _write_result(rescue_dir: Path, payload: dict[str, Any]) -> None:
    """Leave the outcome beside the rescue snapshot, durably.

    ``rebuild_required`` has to outlive the process that decided it, and the operator reading a
    terminal denial tomorrow needs the artefact list without the console scrollback. Written into
    the rescue directory rather than the backup because a backup is immutable evidence.
    """
    path = rescue_dir / RESULT_NAME
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    staging.flush_directory(rescue_dir)


def _restore_one_shard(disposition: dict[str, Any], targets: planning.RestoreTargets,
                       attempt: _Attempt, rescue_dir: Path) -> dict[str, Any]:
    """Install one verified shard. Any failure quarantines and marks; none of them propagate.

    Shard content is derived (ARC-051), so losing a shard costs a rebuild while failing the control
    restore over one would cost the workspace its record plane. The two failures are therefore not
    permitted to be the same failure.
    """
    source = _absolute(targets.repo_root, str(disposition["source"]))
    target = _absolute(targets.repo_root, str(disposition["target"]))
    expected = disposition["sha256"]
    staged: Path | None = None
    try:
        staging.clear_exact_sidecars(target, preserve_into=rescue_dir)
        staged = staging.stage_sibling(source, target)
        check = verification.validate_database(staged, expected_sha256=expected)
        if not check["valid"]:
            raise _deny("DENIED_RESTORE_SHARD_INVALID", corpus_id=disposition["corpus_id"],
                        stage="staged", reason=str(check.get("reason", "")))
        swap = staging.swap_into_place(staged, target)
        staged = None
        installed = verification.validate_database(target, expected_sha256=expected)
        if not installed["valid"]:
            raise _deny("DENIED_RESTORE_SHARD_INVALID", corpus_id=disposition["corpus_id"],
                        stage="installed", reason=str(installed.get("reason", "")))
        staging.discard_retired(swap["retired"])
        return {"outcome": "restored", "sha256": expected, "reason": ""}
    except Exception as error:  # noqa: BLE001 -- containment is the contract, see below
        # Every ordinary failure is caught, including one raised while handling another. A shard
        # defect that escaped here would fail an apply whose control database is already restored
        # and validated, which is precisely the outcome the stop condition forbids. Crash markers
        # are BaseException subclasses and still pass through, so the drills stay honest.
        aside = None
        try:
            aside = staging.quarantine(staged if staged is not None else target)
        except OSError as quarantine_error:
            error = quarantine_error
        attempt.keep(aside)
        reason = error.code if isinstance(error, KaizenDenied) else str(error)[:200]
        return {
            "outcome": "quarantined",
            "rebuild_required": True,
            "quarantined": attempt.render(aside) if aside is not None else None,
            "reason": reason,
        }


def _restore_shards(plan: dict[str, Any], targets: planning.RestoreTargets,
                    attempt: _Attempt, rescue_dir: Path) -> tuple[list[dict[str, Any]], list[str]]:
    """Give every corpus an outcome, and collect the ones that now need a rebuild."""
    records: list[dict[str, Any]] = []
    for disposition in plan["shards"]:
        record: dict[str, Any] = {
            "corpus_id": disposition["corpus_id"],
            "disposition": disposition["disposition"],
            "rebuild_required": bool(disposition["rebuild_required"]),
            "outcome": "skipped",
            "reason": str(disposition.get("reason", "")),
        }
        if disposition["disposition"] == "restore":
            record.update(_restore_one_shard(disposition, targets, attempt, rescue_dir))
        elif disposition["disposition"] in ("quarantine", "rebuild"):
            record["outcome"] = "marked"
        records.append(record)
    rebuild = sorted(record["corpus_id"] for record in records if record["rebuild_required"])
    return records, rebuild


def _roll_back(attempt: _Attempt, snapshot: rescue_support.Rescue, rescue_dir: Path,
               targets: planning.RestoreTargets, reason: str) -> KaizenDenied:
    """The failure ladder. Every rung preserves; none of them deletes.

    The database that failed validation is moved aside rather than overwritten, because it is the
    only evidence of *how* the restore failed, and the next step deliberately writes over the name
    it was occupying.
    """
    target_db = targets.target_db
    attempt.keep(staging.quarantine(target_db, kind="failed-validation"))
    staging.clear_exact_sidecars(target_db, preserve_into=rescue_dir)

    def terminal(detail: str) -> KaizenDenied:
        attempt.keep(target_db)
        return rescue_support.terminal_denial(
            target_db=target_db, rescue=snapshot, reason=detail,
            preserved=attempt.preserved(), render=attempt.render)

    if not snapshot.available:
        return terminal(f"{reason}; no rescue copy was available to restore")
    try:
        check = rescue_support.restore_rescue(snapshot, target_db)
    except (KaizenDenied, OSError) as error:
        code = error.code if isinstance(error, KaizenDenied) else type(error).__name__
        return terminal(f"{reason}; restoring the rescue copy failed with {code}")
    if not check["valid"]:
        return terminal(f"{reason}; the restored rescue copy failed validation")
    return _deny(
        "DENIED_RESTORE_VALIDATION_FAILED",
        target_db=attempt.render(target_db),
        reason=reason,
        rolled_back=True,
        rescue=snapshot.record(attempt.render),
        rescue_validation=check,
        preserved=attempt.preserved(),
        required_action=(
            "the pre-restore database is back in place and validated; investigate the preserved "
            "artefacts before attempting another restore from this backup"
        ),
    )


def apply_restore(raw_backup: object, *, targets: planning.RestoreTargets,
                  confirm_plan: object, accept_missing_rescue: bool = False) -> dict[str, Any]:
    """Apply one confirmed restore plan, or refuse before anything moves.

    The plan is recomputed here rather than accepted from the caller. That is what makes the
    confirmation hash mean something: it proves the operator authorised *these* bytes, this schema
    classification, this shard disposition, and this quiescent workspace -- and a funnel that
    started since planning changes the recomputed hash, so it cannot be applied past.

    ``accept_missing_rescue`` is the second confirmation, and it exists because the first one cannot
    cover this. The plan is assembled without opening the target at all -- being unreadable is the
    usual reason a restore is happening -- so whether a rollback copy can be taken is not knowable
    until the moment it is attempted, which is after the operator has already confirmed. A restore
    that replaced a live control database with no rollback copy in existence and reported that only
    in a nested boolean would be reporting the loss, not asking about it. So the default is a
    refusal, and proceeding requires the operator to say the words.
    """
    confirmed = str(confirm_plan or "").strip().lower()
    if not confirmed:
        raise _deny(
            "DENIED_RESTORE_CONFIRM_REQUIRED",
            required_action=(
                "run K4 --action plan first and pass its plan_sha256 back as --confirm-plan"
            ),
        )
    plan = planning.plan_restore(raw_backup, targets=targets)
    if plan["plan_sha256"] != confirmed:
        raise _deny(
            "DENIED_RESTORE_PLAN_STALE",
            expected=plan["plan_sha256"],
            confirmed=confirmed,
            applicable=plan["applicable"],
            blockers=plan["blockers"],
            required_action=(
                "something changed since the plan was taken; re-run K4 --action plan, read it, and "
                "confirm the hash it reports now"
            ),
        )
    if not plan["applicable"]:
        raise _deny(
            "DENIED_RESTORE_NOT_APPLICABLE",
            blockers=plan["blockers"],
            backup_dir=plan["backup_dir"],
            required_action="clear every blocker above, then re-plan and confirm the new hash",
        )

    attempt = _Attempt(targets)
    target_db = targets.target_db
    rescue_dir = rescue_support.new_rescue_dir(targets.rescue_root)
    attempt.keep(rescue_dir)
    snapshot = rescue_support.take_rescue(target_db, rescue_dir)
    attempt.keep(snapshot.path)
    # An ABSENT target is not this refusal's business: there is no live database to replace, so
    # there is nothing a rollback could return to and nothing the operator would be accepting.
    if not snapshot.available and target_db.is_file() and not accept_missing_rescue:
        raise _deny(
            "DENIED_RESTORE_NO_RESCUE",
            target_db=attempt.render(target_db),
            rescue=snapshot.record(attempt.render),
            rescue_dir=attempt.render(rescue_dir),
            required_action=(
                "a control database exists at the target and no rollback copy of it could be "
                "taken, so this restore would be one-way. Clear the fault the rescue reports and "
                "re-plan, or pass --accept-missing-rescue to replace the live database knowing "
                "there is nothing to roll back to"
            ),
        )

    sidecars = staging.clear_exact_sidecars(target_db, preserve_into=rescue_dir)
    expected = plan["control"]["sha256"]
    staged = staging.stage_sibling(
        _absolute(targets.repo_root, str(plan["control"]["source"])), target_db)
    attempt.keep(staged)
    staged_check = verification.validate_database(staged, expected_sha256=expected, control=True)
    if not staged_check["valid"]:
        # Nothing has moved yet, so this is a refusal rather than a rollback. The staged copy stays
        # where it is: it is the evidence of what the backup produced on this filesystem.
        raise _deny(
            "DENIED_RESTORE_STAGING_INVALID",
            staged=attempt.render(staged),
            validation=staged_check,
            rescue=snapshot.record(attempt.render),
            required_action=(
                "the staged copy of the backup is not what the plan verified; the target database "
                "is untouched. Re-plan and investigate the backup before retrying"
            ),
        )
    try:
        swap = staging.swap_into_place(staged, target_db)
    except KaizenDenied as denial:
        if denial.code != "DENIED_RESTORE_SWAP_UNWIND_FAILED":
            raise
        raise _roll_back(attempt, snapshot, rescue_dir, targets,
                         f"the cutover could not be undone: {denial.code}") from denial
    attempt.keep(swap["retired"])

    installed = verification.validate_database(target_db, expected_sha256=expected, control=True)
    if not installed["valid"]:
        raise _roll_back(attempt, snapshot, rescue_dir, targets,
                         str(installed.get("reason", "the restored database failed validation")))

    shards, rebuild_required = _restore_shards(plan, targets, attempt, rescue_dir)
    result: dict[str, Any] = {
        "operation": "db-restore",
        "action": "apply",
        "plan_sha256": plan["plan_sha256"],
        "backup_dir": plan["backup_dir"],
        "target_db": plan["target_db"],
        "rescue": snapshot.record(attempt.render),
        "rescue_dir": attempt.render(rescue_dir),
        # The audit trail of the second confirmation. This records that the operator overrode the
        # refusal; it is never what authorised the override.
        "rescue_accepted_absent": bool(accept_missing_rescue and not snapshot.available),
        "control": {
            "source": plan["control"]["source"],
            "sha256": expected,
            "sidecars": sidecars,
            "validation": installed,
        },
        "shards": shards,
        "rebuild_required": rebuild_required,
        "retired_removed": staging.discard_retired(swap["retired"]),
        "restored": True,
    }
    _write_result(rescue_dir, result)
    return result


__all__ = ["RESULT_NAME", "apply_restore"]
