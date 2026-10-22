"""Bounded Git provenance probe for record handlers that must remain process-pure."""

from __future__ import annotations

import subprocess
from pathlib import Path

from ..paths import SOURCE_ROOT


def capture_git_state(repo_root: str | Path = SOURCE_ROOT) -> tuple[str | None, int | None]:
    """Return one repository's HEAD SHA and dirty bit, or truthful NULLs when unavailable.

    The default is the source root, so a task record names the commit of the tree the work edited
    rather than the engine's own commit, which for any project other than Kaizen is a different
    repository and would date the work to an unrelated history.
    """

    root = str(repo_root)
    try:
        status = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=10,
            check=False,
        )
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None, None
    sha = (head.stdout or "").strip()
    if status.returncode != 0 or head.returncode != 0 or not sha:
        return None, None
    return sha, int(bool((status.stdout or "").strip()))


__all__ = ["capture_git_state"]
