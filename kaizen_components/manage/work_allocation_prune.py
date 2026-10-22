"""Remove recorded work allocations that no plan holds and whose folders hold no file.

Each unbound allocation's folder is missing, empty (no file anywhere beneath it; empty subfolders are allowed), or
holding files. A missing or empty allocation loses its work_allocation row in one write, and then its empty folder
tree is removed. A folder holding any file, PLAN_INITIALIZE.json included, is kept and reported with its file count.
A folder under work/ that no allocation records is never touched.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from kaizen_components.db import read_retry, write_tx
from kaizen_components.paths import DATA_ROOT, shown_path


def _file_count(folder: Path) -> int:
    return sum(1 for path in folder.rglob("*") if not path.is_dir())


def _remove_empty_tree(folder: Path) -> None:
    """Remove a folder whose tree holds only folders, deepest first; rmdir refuses any folder that gained a file."""

    for path in sorted((item for item in folder.rglob("*") if item.is_dir()), key=lambda item: len(item.parts),
                       reverse=True):
        path.rmdir()
    folder.rmdir()


def prune_abandoned_work() -> dict[str, Any]:
    """Delete every unbound allocation whose folder is missing or empty, then its empty folder tree."""

    from kaizen_components.plan_request_files import unbound_allocations

    work_root = (DATA_ROOT / "work").resolve()
    removable: list[tuple[str, Path]] = []
    retained: dict[str, int] = {}
    for allocation in read_retry(unbound_allocations):
        work_path = allocation["work_path"]
        folder = (DATA_ROOT / work_path).resolve()
        if folder == work_root or work_root not in folder.parents:
            raise ValueError(f"work allocation {work_path} resolves outside {shown_path(work_root)}")
        count = _file_count(folder) if folder.is_dir() else 0
        if count:
            retained[work_path] = count
        else:
            removable.append((work_path, folder))

    def operation(conn: Any, _attempt: int) -> list[tuple[str, Path]]:
        deleted = []
        for work_path, folder in removable:
            # The row goes only while it is still unbound, so a plan bound since the read keeps its folder.
            cursor = conn.execute(
                "DELETE FROM work_allocation WHERE work_path=? AND NOT EXISTS "
                "(SELECT 1 FROM plans WHERE plans.work_path = work_allocation.work_path)",
                (work_path,),
            )
            if cursor.rowcount:
                deleted.append((work_path, folder))
        return deleted

    deleted = write_tx(operation)
    for _work_path, folder in deleted:
        if folder.is_dir():
            _remove_empty_tree(folder)
    removed = [work_path for work_path, _folder in deleted]
    return {"status": "OK", "removed": removed, "retained": retained, "removed_count": len(removed),
            "retained_count": len(retained)}


__all__ = ["prune_abandoned_work"]
