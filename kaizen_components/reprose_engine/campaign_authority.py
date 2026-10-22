"""Serialize replacement of a campaign's configuration: repinning and content template activation."""

from __future__ import annotations

from pathlib import Path

from .file_lock import ByteRangeFileLock


LOCK_RELATIVE = Path("process") / "campaign-authority.lock"


def lock(campaign_root: Path, *, timeout: float = 10.0) -> ByteRangeFileLock:
    """Return the one lock guarding replacement of the campaign's configuration."""

    return ByteRangeFileLock(campaign_root / LOCK_RELATIVE, timeout=timeout)
