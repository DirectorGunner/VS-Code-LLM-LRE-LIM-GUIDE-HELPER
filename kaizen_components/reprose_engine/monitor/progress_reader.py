"""Read one campaign's standing from the campaign database into a single bounded progress snapshot.

A root is a campaign's work folder, or one shard's folder below it, and it shows that shard; a campaign without
shards keeps every author task in shard 0, so its one root shows all of it. A group of roots shows the whole
campaign they share. The campaign ID comes from the root's folder, so a read opens no campaign file and writes
nothing.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Sequence
from kaizen_components.paths import shown_error, shown_path
from .. import campaign_layout
from .. import settings
from ..database import records
from ..database.connection import DatabaseError
from ..database.status import campaign_status
from .controller_bounds import ControllerError
from .progress_models import Snapshot
from .progress_summaries import activity
from .progress_summaries import completions
from .progress_summaries import controller_view
from .progress_summaries import results
from .progress_summaries import task_counts


def campaign_scope(roots: Sequence[Path]) -> tuple[str, int | None]:
    """The campaign the roots belong to, and the shard one root shows, or None for a group of roots.

    A root below neither campaign anchor, and roots of different campaigns, refuse.
    """

    try:
        identifiers = {campaign_layout.campaign_id(root) for root in roots}
        shard = campaign_layout.shard_of(roots[0]) if len(roots) == 1 else None
    except campaign_layout.CampaignLayoutError as exc:
        raise ControllerError(shown_error(exc)) from exc
    if len(identifiers) != 1:
        raise ControllerError("campaign group roots declare different campaign identities")
    return identifiers.pop(), shard


def read_snapshot(
    roots: Sequence[Path], *, root: Path, recent_limit: int, database: Path | None = None
) -> Snapshot:
    """One snapshot of the campaign the roots belong to, from one status read and one event read.

    ``root`` is the folder the snapshot's view names. An unregistered campaign is a snapshot error, and a database
    that cannot be read raises ControllerError, so a window keeps its last good sample.
    """

    campaign_id, shard = campaign_scope(roots)
    window = min(recent_limit * 4, 200)
    try:
        status = campaign_status(campaign_id, shard=shard, recent=window, path=database)
        events = records.recent_events(campaign_id, limit=window, path=database) if status is not None else []
    except DatabaseError as exc:
        raise ControllerError(shown_error(exc)) from exc
    if status is None:
        return Snapshot(
            campaign_id=campaign_id, total=0, completed=0, remaining=0, stage=None, shard=shard,
            current_file=None, phase=None, spans_processed=0, spans_total=0, last_activity=None, counts={},
            recent_completions=[], recent_events=[], controller={},
            errors=[f"campaign {campaign_id} is not registered in the campaign database"],
        )
    view, warnings = controller_view(status, campaign=shown_path(root))
    lines = activity(events, status, recent_limit)
    authoring = status["authoring"]
    return Snapshot(
        campaign_id=campaign_id,
        campaign_name=str(status["name"]),
        total=authoring["total"],
        completed=authoring["done"],
        remaining=authoring["remaining"],
        stage=status["stage"],
        shard=shard,
        current_file=view["current_rel"],
        phase=view["phase"],
        spans_processed=view["spans_processed"],
        spans_total=view["spans_total"],
        last_activity=view["last_activity"] or (lines[-1]["time"] if lines else None),
        counts=task_counts(status),
        recent_completions=completions(status, recent_limit),
        recent_events=lines,
        controller=view,
        errors=[],
        recent_results=results(status, {campaign_layout.shard_of(item): shown_path(item) for item in roots}),
        usage=status["usage"],
        warnings=warnings,
    )


class ProgressReader:
    """Read one campaign root's snapshot from the campaign database without requiring a runner or GUI toolkit."""

    def __init__(self, root: Path, *, recent_limit: int | None = None, database: Path | None = None) -> None:
        if recent_limit is None:
            recent_limit = settings.load_settings().history_limit
        if type(recent_limit) is not int or recent_limit < 1 or recent_limit > 1000:
            raise ControllerError("recent_limit must be between 1 and 1000")
        self.root = Path(os.path.abspath(root))
        self.recent_limit = recent_limit
        self.database = database

    def read(self) -> Snapshot:
        return read_snapshot((self.root,), root=self.root, recent_limit=self.recent_limit, database=self.database)


__all__ = ("ProgressReader", "Snapshot", "campaign_scope", "read_snapshot")
