"""Optional Git history discovery, independent of current-folder admission and source collection.

Unavailable history has a typed reason and never means an empty or clean source tree. Discovery reads local Git
metadata only; every subprocess uses the inert Git wrapper, with no trust or configuration changes.
"""
import hashlib
import os
from pathlib import Path

from .inputs import GitProcessFailed, GitUnavailable, git


def unavailable(error):
    """Classify an unavailable Git answer without misidentifying an ownership refusal as a missing repository."""
    detail = str(error)
    lowered = detail.lower()
    if isinstance(error, GitProcessFailed):
        reason = "timeout" if "did not finish" in lowered else "git_unavailable"
    elif "dubious ownership" in lowered or "safe.directory" in lowered:
        reason = "trust_refused"
    elif "permission denied" in lowered or "access is denied" in lowered:
        reason = "access_denied"
    elif "not a git repository" in lowered:
        reason = "not_repository"
    else:
        reason = "git_error"
    return {"available": False, "reason": reason, "detail": detail[:300], "head": None, "worktree": None, "project_id": None}


def absent(reason, detail):
    return {"available": False, "reason": reason, "detail": detail, "head": None, "worktree": None, "project_id": None}


def probe(root):
    """Discover history for exactly the selected folder; never borrow an enclosing repository's history."""
    root = Path(root)
    if not (root / ".git").exists():
        return absent("not_repository", "the selected folder has no Git checkout metadata")
    try:
        flags = git(["rev-parse", "--is-inside-work-tree", "--is-bare-repository"], root).decode().split()
        if flags[1:2] == ["true"]:
            return absent("bare_repository", "the selected folder has no Git working tree")
        if flags[:1] != ["true"]:
            return absent("not_repository", "the selected folder is not a Git working tree")
        top = git(["rev-parse", "--show-toplevel"], root).decode().strip()
        if os.path.normcase(str(Path(top).resolve())) != os.path.normcase(str(root.resolve())):
            return absent("enclosing_repository", "Git identifies a different checkout root")
        directories = git(["rev-parse", "--git-dir", "--git-common-dir"], root).decode().splitlines()
        try:
            head = git(["rev-parse", "--verify", "HEAD"], root).decode().strip()
        except GitProcessFailed:
            raise
        except GitUnavailable as error:
            # An unborn symbolic branch is the only failed HEAD lookup classified as no commits.
            branch = git(["symbolic-ref", "-q", "HEAD"], root).decode().strip()
            refs = git(["for-each-ref", "--format=%(refname)", branch], root).decode().splitlines()
            if branch and not refs:
                return absent("no_commits", "the Git checkout has no commit on its current branch")
            return unavailable(error)
        roots = git(["rev-list", "--max-parents=0", "HEAD"], root).decode().split()
    except GitUnavailable as error:
        return unavailable(error)
    resolved = [os.path.normcase(str((root / directory).resolve())) for directory in directories[:2]]
    lineage = hashlib.sha256("\n".join(sorted(roots)).encode("utf-8")).hexdigest()[:16]
    return {"available": True, "reason": None, "detail": None, "head": head,
            "worktree": "main" if resolved[0] == resolved[1] else "linked", "project_id": lineage}
