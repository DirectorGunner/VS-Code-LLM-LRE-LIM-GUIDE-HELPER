"""Command declarations for SAVMI family components."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Command:
    """Admitted arguments and explicit effect/example metadata for one verb."""

    # Where a search declares --status, it filters its noun's stored state.
    # An effect's --limit has the meaning stated in that leaf's help, not a shared row cap.
    # A create that mints its target record takes a payload without a preexisting identifier.
    # Effects on a whole store, a file, a running process, or a record named in the payload
    # omit --id because no separate record target is needed.
    flags: tuple[str, ...]
    # Computed reads explicitly use effect.none even when their verb is not search or return.
    # This describes their lack of store mutation; it does not relax any handler gate.
    # An override names the exact effect when the default verb-on-store description would
    # name a nonexistent store or a store the command does not write.
    effect: str | None = None
    example: str | None = None
    identifier: str | None = None
