"""Apply: one deploy task's file outcome in a target root, checked before and after.

A task acts only on the live state it was planned against. A path that already holds what the task would leave (the
expected bytes, or nothing for a retirement), as after a run interrupted between the write and its record, counts as
done without touching it. Otherwise, when the path no longer holds the task's live hash (None for a file that must be
absent), it is left as it is and the task is skipped, reported with what was found, while the other files deploy; a
folder standing where the task expects a file or none is found as a folder. A create or edit writes the staged
candidate file, which must still hash to the task's expected hash, atomically (an exclusive temporary file in the same
folder, flushed and renamed over the target), and reads the result back. A retirement deletes the file, then each
folder the deletion left empty up to the target root; a folder that still holds anything stays. There are no rollback
copies or journals, since the campaign's source copy is the backup.
"""

from .. import serialization
from .contracts import require, sha
from .paths import no_links, within

FOLDER = "folder"


def current(path):
    """The SHA-256 of the file at a path, None where nothing is, or ``folder`` where a folder is."""

    if path.is_file():
        return sha(path.read_bytes())
    return FOLDER if path.exists() else None


def _prune(folder, root):
    """Remove each folder from ``folder`` up that is empty, stopping at the first that holds anything, or at root."""

    while folder != root and folder.is_relative_to(root):
        try:
            folder.rmdir()
        except OSError:
            return
        folder = folder.parent


def _outcome(task, outcome, found):
    return {"path": task["path"], "action": task["action"], "outcome": outcome, "live": task["live"],
            "found": found}


def apply(target, staged, task):
    """One deploy task's outcome in the target root, writing from the staged candidate tree.

    ``task`` holds ``path``, ``action`` (create, edit or retire), ``live`` and ``expected``. The outcome holds the
    path, the action, ``outcome`` (written, retired or skipped), the planned live hash and the state ``found``.
    """

    root = no_links(target)
    destination = within(root, task["path"])
    found = current(destination)
    if task["action"] == "retire" and found is None:
        _prune(destination.parent, root)
        return _outcome(task, "retired", found)
    if task["action"] != "retire" and found == task["expected"]:
        return _outcome(task, "written", found)
    if found != task["live"]:
        return _outcome(task, "skipped", found)
    if task["action"] == "retire":
        destination.unlink()
        _prune(destination.parent, root)
        require(current(destination) is None, "retire_check", task["path"])
        return _outcome(task, "retired", found)
    raw = within(staged, task["path"]).read_bytes()
    require(sha(raw) == task["expected"], "staged_mismatch", task["path"])
    serialization.atomic_bytes(destination, raw)
    require(current(destination) == task["expected"], "write_check", task["path"])
    return _outcome(task, "written", found)
