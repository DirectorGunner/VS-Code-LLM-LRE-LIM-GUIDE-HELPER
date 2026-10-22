"""Immutable data models shared by Reprose progress readers and presenters."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class CompletionView:
    """One finished file: its manifest path, the worker that finished it, and when, in UTC seconds."""

    rel: str
    worker: str
    finished_at: float


@dataclass(frozen=True, slots=True)
class Snapshot:
    campaign_id: str | None
    total: int
    completed: int
    remaining: int
    # The campaign's stage, and the shard the snapshot shows, or None when it shows every shard.
    stage: str | None
    shard: int | None
    current_file: str | None
    phase: str | None
    spans_processed: int
    spans_total: int
    last_activity: str | None
    counts: dict[str, int]
    recent_completions: list[CompletionView]
    recent_events: list[dict[str, Any]]
    controller: dict[str, Any]
    errors: list[str]
    # File results and ended controllers, newest first.
    recent_results: tuple[dict[str, Any], ...] = ()
    # Call totals by role.
    usage: dict[str, Any] | None = None
    # Controller health: rows whose heartbeat lapsed and live rows whose process check failed or could not decide.
    warnings: tuple[str, ...] = ()
    # The campaign database's name for the campaign, or "" when the database does not hold it.
    campaign_name: str = ""


__all__ = ("CompletionView", "Snapshot")
