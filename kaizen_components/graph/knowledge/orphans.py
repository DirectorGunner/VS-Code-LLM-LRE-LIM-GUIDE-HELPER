"""Checkout folders no registration names. A data root keeps one store, page and staging folder per checkout id under
db/graph, graph/knowledge and runtime/graph/knowledge; a first build that never registered, or a test that wrote outside
its scratch root, leaves folders that no select, search or return reaches, and only kaizen.py may remove them. A sweep
removes each such checkout's folders while holding its build lock, so a running build of that checkout keeps them, then
removes the lock file: while held on POSIX, and after release on Windows, where any open handle refuses the removal. A
build.lock at the staging root itself, which no build takes, goes the same way."""
import hashlib
import os
import re
import shutil

from ...denials import KaizenDenied
from ...orchestration.workspace_path_authority import WorkspacePathAuthority, WorkspacePathError
from .build import LOCK_NAME, acquire_lock, release_lock
from .project import ID_DIGITS, error_text, shown

CHECKOUT = re.compile(f"[0-9a-f]{{{ID_DIGITS}}}")
LOCK_BYTES = b"\0"
LOCK_LIMIT = 1024


def roots(data_root):
    """The store, page and staging roots of a data root's graphs."""
    return data_root / "db" / "graph", data_root / "graph" / "knowledge", data_root / "runtime" / "graph" / "knowledge"


def real_folder(path):
    """Whether the path is a folder itself, never a link or junction to one."""
    return path.is_dir() and not path.is_symlink() and not path.is_junction()


def unregistered(data_root, registered):
    """The checkout ids that name a folder under the data root's graph roots and no registration, in order."""
    found = set()
    for root in roots(data_root):
        if real_folder(root):
            found.update(entry.name for entry in root.iterdir() if CHECKOUT.fullmatch(entry.name) and real_folder(entry))
    return sorted(found - set(registered))


def _unlink_lock(authority):
    authority.unlink_exact(LOCK_NAME, sha256=hashlib.sha256(LOCK_BYTES).hexdigest(), size=len(LOCK_BYTES),
                           max_bytes=LOCK_LIMIT)


def _unlink_released(staging):
    """Remove a released lock file; the reason it stays when another handle holds it open, else None."""
    try:
        authority = WorkspacePathAuthority(staging)
    except (OSError, WorkspacePathError) as error:
        return error_text(error)
    try:
        _unlink_lock(authority)
    except (OSError, WorkspacePathError) as error:
        return error_text(error)
    finally:
        authority.close()
    return None


def _cleared(staging, folders, entries):
    """Under the staging folder's build lock, remove the folders and, with entries, the staging folder's other entries,
    then its lock file; the folders removed and the reason something stays, None when nothing does."""
    try:
        authority, lock = acquire_lock(staging)
    except KaizenDenied as denied:
        return [], denied.code
    removed, reason = [], None
    try:
        for folder in folders:
            if real_folder(folder):
                shutil.rmtree(folder)
                removed.append(folder)
        for entry in list(staging.iterdir()) if entries else []:
            if entry.name == LOCK_NAME:
                continue
            if real_folder(entry):
                shutil.rmtree(entry)
            else:
                entry.unlink()
        if os.name != "nt":
            _unlink_lock(authority)
    except (OSError, WorkspacePathError) as error:
        reason = error_text(error)
    finally:
        failures = release_lock(authority, lock)
    if reason is None and failures:
        reason = failures[0]
    if reason is None and os.name == "nt":
        reason = _unlink_released(staging)
    return removed, reason


def remove(data_root, checkout_id):
    """Remove one unregistered checkout's store, page and staging folders under its build lock; the folders removed and
    the reason a folder stays, None when none does."""
    stores, pages, staging_root = roots(data_root)
    staging = staging_root / checkout_id
    existed = staging.exists()
    staging.mkdir(parents=True, exist_ok=True)
    removed, reason = _cleared(staging, [stores / checkout_id, pages / checkout_id], entries=True)
    if reason is None:
        try:
            staging.rmdir()
        except OSError as error:
            return removed, error_text(error)
        if existed:
            removed.append(staging)
    return removed, reason


def sweep(data_root, registered, keep=()):
    """Remove the folders of every checkout the data root keeps without a registration, except the kept ids, and a lock
    file at the staging root; the paths removed as answers show them, and each path kept with its reason."""
    removed, kept = [], []
    staging_root = roots(data_root)[2]
    for checkout_id in unregistered(data_root, [*registered, *keep]):
        gone, reason = remove(data_root, checkout_id)
        removed += gone
        if reason is not None:
            kept.append({"path": shown(staging_root / checkout_id), "reason": reason})
    stray = staging_root / LOCK_NAME
    if stray.is_file() and not stray.is_symlink():
        _, reason = _cleared(staging_root, [], entries=False)
        if reason is None:
            removed.append(stray)
        else:
            kept.append({"path": shown(stray), "reason": reason})
    return {"removed": [shown(path) for path in removed], "kept": kept}
