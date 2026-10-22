"""Watch a campaign's shard roots as one, reading the campaign database rather than driving them.

Work split across a campaign's shards is one job to the person watching it, and the campaign database holds every
shard's tasks and controllers. These two adapters present the set through the same surface a single campaign offers
the viewer: a reader that returns the whole campaign's snapshot, and a controller-shaped view that reports every
live controller's claims together.

A group is observed, never driven. Each shard already has controllers holding its claims, so a second writer would
race them. Every action here refuses instead.
"""

from __future__ import annotations

from dataclasses import replace
from os.path import commonpath
from pathlib import Path
from typing import Any
from kaizen_components.paths import shown_error, shown_path
from .. import settings
from ..database.connection import DatabaseError
from ..database.status import campaign_status
from .controller_bounds import ControllerError
from .progress_models import Snapshot
from .progress_reader import campaign_scope
from .progress_reader import read_snapshot
from .progress_summaries import controller_view


REFUSAL = "a campaign group is watched, not driven: open one campaign to act on it"

MAX_GROUP_ROOTS = 64


def _common_root(roots: tuple[Path, ...]) -> Path:
    """The deepest folder holding every root, which the subtitle and the controller view name."""

    try:
        return Path(commonpath([str(root) for root in roots]))
    except ValueError:
        return roots[0].parent


class GroupReader:
    """Read the campaign a group's roots share once and return its standing as a single snapshot."""

    def __init__(
        self, roots: tuple[Path, ...] | list[Path], *, recent_limit: int | None = None, database: Path | None = None,
    ) -> None:
        resolved = tuple(Path(root).resolve(strict=False) for root in roots)
        if not resolved:
            raise ControllerError("a campaign group needs at least one campaign root")
        if len(resolved) > MAX_GROUP_ROOTS:
            raise ControllerError(f"a campaign group holds at most {MAX_GROUP_ROOTS} campaigns")
        limit = settings.load_settings().history_limit if recent_limit is None else recent_limit
        if type(limit) is not int or limit < 1 or limit > 1000:
            raise ControllerError("recent_limit must be between 1 and 1000")
        self.roots = resolved
        self.root = _common_root(resolved)
        self.recent_limit = limit
        self.database = database

    def read(self) -> Snapshot:
        """The campaign's snapshot. A group of more than one root says beside the campaign ID how many roots it reads,
        which the window's subtitle shows."""

        snapshot = read_snapshot(self.roots, root=self.root, recent_limit=self.recent_limit, database=self.database)
        if len(self.roots) > 1:
            snapshot = replace(snapshot, campaign_id=f"{snapshot.campaign_id} ({len(self.roots)} roots)")
        return snapshot


class GroupController:
    """Report the live claims of the campaign a group's roots share, and refuse every action that would write."""

    runner_command = None

    def __init__(
        self, roots: tuple[Path, ...] | list[Path], *, refusal: str = REFUSAL, database: Path | None = None,
    ) -> None:
        self.roots = tuple(Path(root).resolve(strict=False) for root in roots)
        self._refusal = refusal
        self.database = database

    def snapshot(self) -> dict[str, Any]:
        """Return one control view of the group: its live controllers and their claims, with every launch refused.

        Claims and span counts come only from live controllers, so a crashed controller's held tasks and an ended
        one's last work stop counting, and the table shows the work that is happening.
        """

        campaign_id, shard = campaign_scope(self.roots)
        try:
            status = campaign_status(campaign_id, shard=shard, path=self.database)
        except DatabaseError as exc:
            raise ControllerError(shown_error(exc)) from exc
        view, warnings = (
            ({}, ()) if status is None
            else controller_view(status, campaign=shown_path(_common_root(self.roots)))
        )
        return {
            **view,
            "launch_allowed": False,
            "runner_validated": False,
            "campaigns": len(self.roots),
            "roots": [str(root) for root in self.roots],
            "controller_warnings": list(warnings),
        }

    def validate_runner(self, timeout: float = 10.0) -> frozenset[str]:
        raise ControllerError(self._refusal)

    def start_one(self) -> dict[str, Any]:
        raise ControllerError(self._refusal)

    def pause_next_launch(self) -> dict[str, Any]:
        raise ControllerError(self._refusal)

    def resume_launches(self) -> dict[str, Any]:
        raise ControllerError(self._refusal)

    def stop_current(self) -> dict[str, Any]:
        raise ControllerError(self._refusal)

    def wait(self, timeout: float | None = None) -> dict[str, Any]:
        raise ControllerError(self._refusal)

    def close(self) -> None:
        """Nothing was opened, so nothing is released."""


__all__ = ("GroupController", "GroupReader", "MAX_GROUP_ROOTS", "REFUSAL")
