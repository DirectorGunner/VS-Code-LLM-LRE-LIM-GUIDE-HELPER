"""Produce the exact bytes a completion record can be pinned to, and publish them without a torn read.

A completion record names the digest of the bytes it was written from, so the shape of those
bytes is part of the record rather than a formatting preference. Every writer in the engine
asks for its shape here: whether non-ASCII survives as itself or as an escape, whether keys
sort or keep authored order, whether the output is compact or indented, and whether a
trailing newline is present. One implementation decides all four, so two writers cannot
disagree about what canonical means.

Publication writes to a uniquely named sibling, flushes it to the device, then renames over
the target, so a reader either sees the previous bytes or the complete new bytes. The unique
name carries the process id and a random suffix, so two processes publishing the same target
never collide on the staging file.
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime
from datetime import timezone
from pathlib import Path
from typing import Any
from uuid import uuid4
from kaizen_components.json_text import json_text
from ..hashing import file_sha256


# On Windows, renaming over a file a reader momentarily holds open is refused with a
# permission error rather than queued. The state files published here are polled by watchers,
# so that refusal is a normal transient, retried briefly before it is treated as a failure.
REPLACE_ATTEMPTS = 8
REPLACE_RETRY_SLEEP = 0.025


def canonical_bytes(
    value: Any,
    *,
    ascii_only: bool = True,
    indent: int | None = None,
    sort_keys: bool = True,
    newline: bool = True,
) -> bytes:
    """Serialise one value to the exact bytes the caller's shape asks for.

    ``ascii_only`` escapes every non-ASCII code point and encodes the result as ASCII, which
    makes the bytes independent of any later transport that is not UTF-8 clean. Without it the
    text stays as authored and encodes as UTF-8. ``indent`` selects the compact separators or a
    block layout, ``sort_keys`` chooses between deterministic and authored key order, and
    ``newline`` appends the trailing byte a line-oriented reader expects. Not-a-number and
    infinity are refused, because neither round-trips through strict JSON.
    """

    shape: dict[str, Any] = dict(allow_nan=False, indent=indent, sort_keys=sort_keys,
                 separators=(",", ":") if indent is None else None)
    if ascii_only:
        # The digest shape: a completion record is pinned to these exact bytes, so every non-ASCII code
        # point stays an escape rather than coming from the JSON writer.
        text = json.dumps(value, ensure_ascii=True, **shape)
    else:
        text = json_text(value, **shape)
    if newline:
        text += "\n"
    return text.encode("ascii" if ascii_only else "utf-8")


def atomic_bytes(path: Path, raw: bytes) -> None:
    """Publish exact bytes at ``path`` so no reader can observe a partial write.

    The staging file is created exclusively, written, flushed to the device, and renamed over
    the target. A failure at any step removes the staging file and raises, so a failed
    publication leaves the previous bytes in place rather than a truncated file.
    """

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.{uuid4().hex}.tmp")
    try:
        with temporary.open("xb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        for attempt in range(REPLACE_ATTEMPTS):
            try:
                os.replace(temporary, path)
                break
            except PermissionError:
                if attempt == REPLACE_ATTEMPTS - 1:
                    raise
                time.sleep(REPLACE_RETRY_SLEEP)
    except OSError:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def load_json(path: Path, *, encoding: str = "utf-8") -> Any:
    """Return one file's JSON value, decoded strictly and refusing a truncated read."""

    return json.loads(path.read_bytes().decode(encoding, errors="strict"))


def file_digest(path: Path) -> str:
    """Return the lowercase SHA-256 of a file's bytes, read in bounded chunks."""

    return file_sha256(path)


def utc_now() -> str:
    """Return the current instant as a second-resolution UTC stamp ending in ``Z``."""

    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
