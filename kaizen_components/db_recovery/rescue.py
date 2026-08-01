"""The rescue ladder: a fresh snapshot, a validated rollback, and a terminal state (plan task 2.3).

A restore is the one operation whose failure mode is worse than the fault it was run to repair, so
the rollback source is established *before* anything moves and is proven usable at the moment it is
taken, not at the moment it is needed.

The snapshot comes from task 2.1's ``snapshot_control_db`` rather than a file copy, and that choice
decides two later ones. ``VACUUM INTO`` from a ``mode=ro`` connection folds every committed
write-ahead frame into the output, so the rescue copy is complete on its own -- which is what makes
the retired original merely corroborating evidence, and what makes it safe for ``staging`` to clear
the target's log a moment later. A source that will not open as a database is preserved byte for
byte instead, so a rescue never destroys the corrupt artefact a later forensic pass needs.

Nothing here removes a file. The terminal branch's entire contract is that every artefact survives
it, and the module is written so there is no deletion to review.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..denials import KaizenDenied
from ..hashing import file_sha256
from . import staging, verification

# Stable across releases: an operator scripting around a terminal recovery failure must be able to
# match one string, and a code that moves is a code nobody can depend on.
TERMINAL_CODE = "DENIED_RESTORE_TERMINAL_RESCUE_FAILED"


@dataclass(frozen=True)
class Rescue:
    """The pre-restore state, captured and measured before the first byte moves."""

    available: bool
    path: Path | None
    sha256: str | None
    integrity: str
    classification: str
    reason: str = ""
    # What a hot rollback journal beside the target cost this snapshot: ``none`` when there was no
    # journal fault, ``recovered`` when SQLite rolled one back before the snapshot could be taken,
    # ``held`` when another process had the database and nothing was attempted. A rescue copy of a
    # recovered database is a different artefact from a rescue copy of an untouched one, and the
    # operator reading the result payload has to be able to tell which one they hold.
    journal_recovery: str = "none"

    def record(self, render) -> dict[str, Any]:
        """The result-payload view, with the path rendered by the caller's rooting function."""
        return {
            "available": self.available,
            "path": render(self.path) if self.path is not None else None,
            "sha256": self.sha256,
            "integrity": self.integrity,
            "classification": self.classification,
            "journal_recovery": self.journal_recovery,
            "reason": self.reason,
        }


def new_rescue_dir(rescue_root: Path) -> Path:
    """Claim one fresh directory for this attempt's artefacts.

    Created without ``exist_ok``: the claim is the creation, so two attempts can never be handed the
    same directory and quietly overwrite each other's evidence. Mirrors ``backup_snapshot``'s
    ``new_backup_dir``.
    """
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    directory = Path(rescue_root) / f"{stamp}-{secrets.token_hex(4)}"
    directory.mkdir(parents=True)
    return directory


def take_rescue(target_db: Path, rescue_dir: Path) -> Rescue:
    """Snapshot the LIVE control database, right now, before anything is touched.

    The import is deferred rather than made at module scope because importing
    ``kaizen_components.database_lifecycle`` reaches ``db_support``, whose module scope calls
    ``ensure_runtime_dirs()`` and rebinds process-global temp variables. Deferring it keeps
    ``import kaizen_components.db_recovery`` free of data-plane side effects, exactly as
    ``process_absence`` defers its reach into the orchestration plane.
    """
    target_db = Path(target_db)
    if not target_db.is_file():
        return Rescue(
            available=False, path=None, sha256=None, integrity="missing", classification="absent",
            reason="there is no control database at the target to rescue",
        )
    from ..database_lifecycle.backup_snapshot import snapshot_control_db

    rescue_dir.mkdir(parents=True, exist_ok=True)
    destination = rescue_dir / f"rescue-{target_db.name}"
    try:
        outcome = snapshot_control_db(target_db, destination)
    except (KaizenDenied, OSError) as error:
        code = error.code if isinstance(error, KaizenDenied) else type(error).__name__
        fields = error.fields if isinstance(error, KaizenDenied) else {}
        return Rescue(
            available=False, path=None, sha256=None, integrity="unreadable",
            classification="failed", reason=f"the rescue snapshot could not be taken: {code}",
            journal_recovery=str(fields.get("journal_recovery", "none")),
        )
    return Rescue(
        available=True,
        path=destination,
        sha256=file_sha256(destination),
        integrity=verification.integrity_of(destination),
        classification=str(outcome.get("classification")),
        journal_recovery=str(outcome.get("journal_recovery", "none")),
    )


def restore_rescue(rescue: Rescue, target_db: Path) -> dict[str, Any]:
    """Put the rescue copy back into the target position and prove the result works.

    The rescue artefact is COPIED, never moved: it is the last known-good state, and a rollback that
    consumed it would leave a second attempt with nothing to fall back to.
    """
    if not rescue.available or rescue.path is None:
        return {"valid": False, "reason": rescue.reason or "no rescue copy was taken"}
    staged = staging.stage_sibling(rescue.path, target_db, kind="rollback")
    staging.swap_into_place(staged, target_db)
    return verification.validate_database(
        Path(target_db), expected_sha256=rescue.sha256, control=True)


def terminal_denial(*, target_db: Path, rescue: Rescue, reason: str,
                    preserved: list[str], render) -> KaizenDenied:
    """The stable terminal recovery code: name every artefact, delete none of them."""
    return KaizenDenied(
        TERMINAL_CODE,
        {
            "target_db": render(Path(target_db)),
            "reason": reason,
            "rescue": rescue.record(render),
            "preserved": preserved,
            "deleted": [],
            "required_action": (
                "stop automated recovery here. Every artefact above is preserved exactly as it "
                "was left; copy the whole set aside before any further attempt, then restore by "
                "hand from the rescue snapshot or from another backup"
            ),
        },
        exit_code=2,
    )


__all__ = ["TERMINAL_CODE", "Rescue", "new_rescue_dir", "restore_rescue", "take_rescue",
           "terminal_denial"]
