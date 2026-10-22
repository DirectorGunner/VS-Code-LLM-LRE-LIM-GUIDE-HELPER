"""Bounded, strict reads of the evidence a launch leaves behind: its controller consoles.

Startup refusals and interrupted startups prove what a launched process did from these files, so each read takes
one plain file with a single link, held under its directory's guard and within a byte bound, and decodes JSON that
has no duplicate keys and no non-finite numbers.
"""

from __future__ import annotations

from kaizen_components.language_text import word

import json
import os
import stat
from datetime import datetime, timezone
from typing import Any, NoReturn

_FILETIME_EPOCH = datetime(1601, 1, 1, tzinfo=timezone.utc)


def _filetime(value: datetime) -> int:
    """A UTC time in Windows FILETIME units, 100-nanosecond intervals since 1601, the unit of process births."""

    elapsed = value - _FILETIME_EPOCH
    return (elapsed.days * 86400 + elapsed.seconds) * 10_000_000 + elapsed.microseconds * 10


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate evidence key")
        result[key] = value
    return result


def _invalid_constant(_value: str) -> NoReturn:
    raise ValueError("nonfinite evidence value")


def _decode(raw: bytes) -> Any:
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object, parse_constant=_invalid_constant)


def _read(directory: Any, name: str, limit: int) -> tuple[bytes, tuple[int, int]]:
    """One plain, single-link file under a held directory guard, within ``limit`` bytes, and its file identity."""

    info = directory.entry_stat(name)
    if (
        not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & 0x400 or info.st_size > limit
    ):
        raise ValueError("handoff evidence is not a bounded plain file")
    label = word('runtime.reprose_engine.controllers.answer.launcher_handoff_evidence')
    with directory.binary_reader(name, info, label=label) as handle:
        if os.fstat(handle.fileno()).st_nlink != 1:
            raise ValueError("handoff evidence has multiple links")
        raw = handle.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("handoff evidence exceeds its byte bound")
    return raw, (info.st_dev, info.st_ino)


__all__: list[str] = []
