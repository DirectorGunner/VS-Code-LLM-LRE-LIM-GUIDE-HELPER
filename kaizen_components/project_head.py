"""Read a code folder's git HEAD in process, ask git whether a commit is in the repository, and keep the commit the
project's Kaizen folder last saw (specification section 2.5).

Imported by the per-command project check, so it imports nothing from kaizen_components.paths. head reads HEAD and its
ref from the .git folder without starting git, which every command run from a project does; git starts only for a
reftable repository whose table list changed, and for contains, which the check calls once after HEAD moved.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

RECORDED_COMMIT = Path("runtime") / "recorded_commit"
_COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_FLAGS = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
_TIMEOUT_SECONDS = 10


def _git(folder: Path, *arguments: str) -> subprocess.CompletedProcess | None:
    """One read-only git call, or None when git is missing or does not answer within the timeout."""

    try:
        return subprocess.run(["git", "--no-optional-locks", "-C", str(folder), *arguments], capture_output=True,
                              text=True, encoding="utf-8", timeout=_TIMEOUT_SECONDS, creationflags=_FLAGS)
    except (OSError, subprocess.TimeoutExpired):
        return None


def git_folder(folder: Path) -> Path | None:
    """The folder's .git folder, or the folder a .git file names with 'gitdir: <path>' as a worktree or submodule
    writes it; None without a .git entry."""

    entry = folder / ".git"
    if entry.is_dir():
        return entry
    if entry.is_file():
        try:
            text = entry.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError):
            return None
        if text.startswith("gitdir:"):
            target = Path(text[len("gitdir:"):].strip())
            return target if target.is_absolute() else (folder / target).resolve()
    return None


def _common(gitdir: Path) -> Path:
    """The folder that holds the refs: a linked worktree names it in its commondir file."""

    try:
        named = (gitdir / "commondir").read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return gitdir
    path = Path(named)
    return path if path.is_absolute() else (gitdir / path).resolve()


def _stamp(path: Path) -> str | None:
    try:
        info = path.stat()
    except OSError:
        return None
    return f"{info.st_size}:{info.st_mtime_ns}"


def _ref(common: Path, name: str) -> str | None:
    """A ref's commit from its loose file, else from packed-refs; None when it has no commit yet."""

    try:
        loose = (common / name).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        loose = ""
    if _COMMIT.fullmatch(loose):
        return loose
    try:
        lines = (common / "packed-refs").read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    for line in lines:
        if not line.startswith(("#", "^")) and line.endswith(" " + name):
            commit = line.split(" ", 1)[0]
            return commit if _COMMIT.fullmatch(commit) else None
    return None


def head(folder: Path, stamp: str | None = None, known: str | None = None) -> tuple[str | None, str | None]:
    """The commit at the folder's HEAD and the reftable stamp, None and None without a .git entry or a commit.

    A detached HEAD names its commit; 'ref: <name>' resolves through the loose ref file, then packed-refs. A
    repository in git's reftable format answers through git rev-parse only when reftable/tables.list changed size or
    modification time since stamp; unchanged, it answers known, the commit the caller recorded with that stamp.
    """

    gitdir = git_folder(folder)
    if gitdir is None:
        return None, None
    common = _common(gitdir)
    tables = common / "reftable" / "tables.list"
    if tables.is_file():
        current = _stamp(tables)
        if stamp is not None and current == stamp and known is not None:
            return known, current
        done = _git(folder, "rev-parse", "--verify", "-q", "HEAD")
        commit = done.stdout.strip() if done is not None and done.returncode == 0 else ""
        return (commit if _COMMIT.fullmatch(commit) else None), current
    try:
        text = (gitdir / "HEAD").read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None, None
    if _COMMIT.fullmatch(text):
        return text, None
    if text.startswith("ref:"):
        return _ref(common, text[len("ref:"):].strip()), None
    return None, None


def contains(folder: Path, commit: str) -> bool:
    """Whether the folder's repository holds the commit, on any branch or on none. A missing git, or one that does
    not answer within the timeout, answers as a missing commit."""

    done = _git(folder, "cat-file", "-e", f"{commit}^{{commit}}")
    return done is not None and done.returncode == 0


def recorded(data_root: Path) -> tuple[str | None, str | None]:
    """The commit and the optional reftable stamp the Kaizen folder last recorded; None and None before the first."""

    try:
        lines = (data_root / RECORDED_COMMIT).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return None, None
    commit = lines[0].strip() if lines else ""
    if not _COMMIT.fullmatch(commit):
        return None, None
    return commit, (lines[1].strip() or None) if len(lines) > 1 else None


def record(data_root: Path, commit: str, stamp: str | None = None) -> None:
    """Write the commit, and the stamp when there is one, through a temporary file in the same folder."""

    path = data_root / RECORDED_COMMIT
    path.parent.mkdir(exist_ok=True)
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    temporary.write_bytes((commit + "\n" + (stamp + "\n" if stamp else "")).encode("ascii"))
    os.replace(temporary, path)


__all__ = ["RECORDED_COMMIT", "contains", "git_folder", "head", "record", "recorded"]
