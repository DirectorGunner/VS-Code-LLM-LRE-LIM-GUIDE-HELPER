"""Compare structured verifier findings without confusing coordinates with meaning."""

from __future__ import annotations

from collections import defaultdict
from collections import deque
from collections.abc import Mapping
from collections.abc import Sequence
from typing import Any

from ..serialization import canonical_bytes


SCHEMA_VERSION = 1


def _semantic_value(value: Any) -> Any:
    """Remove only coordinates attached to an otherwise identified token."""

    if isinstance(value, Mapping):
        token = "kind" in value and "value" in value
        return {
            key: _semantic_value(item)
            for key, item in value.items()
            if not (token and key in {"start", "end"})
        }
    if isinstance(value, (list, tuple)):
        return [_semantic_value(item) for item in value]
    return value


def semantic_finding_projection(item: Mapping[str, Any]) -> dict[str, Any]:
    """Return the versioned, meaning-bearing identity projection for one finding."""

    return {
        "schema_version": SCHEMA_VERSION,
        "finding": _semantic_value(dict(item)),
    }


def _identity(item: Mapping[str, Any], *, semantic: bool) -> bytes:
    value: Any = semantic_finding_projection(item) if semantic else dict(item)
    return canonical_bytes(value)


def partition_findings(
    recorded: Sequence[Mapping[str, Any]],
    replayed: Sequence[Mapping[str, Any]],
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
]:
    """Match exact occurrences first, then pair coordinate-only detail changes."""

    exact: dict[bytes, deque[int]] = defaultdict(deque)
    for index, item in enumerate(replayed):
        exact[_identity(item, semantic=False)].append(index)
    consumed: set[int] = set()
    still: list[dict[str, Any]] = []
    pending_recorded: list[dict[str, Any]] = []
    for item in recorded:
        row = dict(item)
        matches = exact[_identity(row, semantic=False)]
        if matches:
            consumed.add(matches.popleft())
            still.append(row)
        else:
            pending_recorded.append(row)

    semantic: dict[bytes, deque[int]] = defaultdict(deque)
    for index, item in enumerate(replayed):
        if index not in consumed:
            semantic[_identity(item, semantic=True)].append(index)
    changed: list[dict[str, Any]] = []
    cleared: list[dict[str, Any]] = []
    for item in pending_recorded:
        matches = semantic[_identity(item, semantic=True)]
        if not matches:
            cleared.append(item)
            continue
        index = matches.popleft()
        consumed.add(index)
        changed.append({"recorded": item, "replayed": dict(replayed[index])})
    new = [dict(item) for index, item in enumerate(replayed) if index not in consumed]
    return still, changed, cleared, new


__all__ = ["SCHEMA_VERSION", "partition_findings", "semantic_finding_projection"]
