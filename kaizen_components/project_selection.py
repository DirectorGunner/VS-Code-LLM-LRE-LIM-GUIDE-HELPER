"""Select the project a kaizen.py process works for, from the folder it runs in and the KAIZEN and DEVROOT variables.

This module is imported before kaizen_components.paths and imports nothing from it. SELECTION, computed once at
import, names the tool root, the project's code folder, and its Kaizen folder, with the state the per-command check
(kaizen_components.project_check) acts on. Selecting creates nothing and writes nothing.

The rules, in order:

1. KAIZEN must name an existing folder. A working directory inside it selects Kaizen, every root $KAIZEN.
2. DEVROOT must name an existing folder for any other working directory.
3. Inside a Kaizen folder of $DEVROOT/PROJECTS, the pointer naming that folder selects its project: its code folder
   at $DEVROOT/<project>, else the direct child of $DEVROOT with the pointer's identity, a rename; else the code
   folder is missing. No pointer naming the folder leaves it unregistered, and Kaizen leaves it alone.
4. Inside a direct child of $DEVROOT other than PROJECTS, at any depth, that child is the code folder: the pointer
   with its identity, a rename when that pointer carries another name, else the pointer with its name, else the
   project is uninitialized.
5. Anywhere else is refused.

Pointers come from the export $KAIZEN/runtime/projects.json when an entry matches the folder's name, identity, and
Kaizen folder, which is every ordinary command; any other case reads Kaizen's control database, read only. A pointer
whose Kaizen folder no longer exists is skipped.
"""

from __future__ import annotations

import json
import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from kaizen_components.denials import KaizenDenied
from kaizen_components.language_text import boundary_word

# The allowed locations (ruling 6), widened here alone: a project's code folder is a direct child of $DEVROOT other
# than PROJECTS, and its Kaizen folder is $DEVROOT/PROJECTS/Kaizen_<name>, or Kaizen_<name>_<n> from 2 when that
# name is taken.
PROJECTS = "PROJECTS"
PREFIX = "Kaizen_"
FIRST_SUFFIX = 2

# The pointer table of Kaizen's control database, which kaizen_components.project_registry declares and writes, and
# the export every registry write rewrites.
POINTER_TABLE = "project_pointers"
POINTER_COLUMNS = ("project_id", "project", "data_root", "identity", "created_at", "updated_at")
EXPORT = Path("runtime") / "projects.json"
DATABASE = Path("db") / "kaizen.db"

KAIZEN = "kaizen"
PROJECT = "project"
READY = "ready"
UNINITIALIZED = "uninitialized"
UNREGISTERED = "unregistered"
FOLDER_MISSING = "folder_missing"
RENAME = "rename"


@dataclass(frozen=True)
class Selection:
    """The selected project. kind is 'kaizen' or 'project'; state is 'kaizen' for Kaizen, else 'ready',
    'uninitialized', 'unregistered', 'folder_missing', or 'rename'. For a rename, data_root is the Kaizen folder's
    new name and pointer still names the current one. For an unregistered Kaizen folder, which every command refuses,
    source_root is that folder. identity is the code folder's, when it exists."""

    kind: str
    state: str
    tool_root: Path
    source_root: Path
    data_root: Path
    pointer: Mapping[str, Any] | None
    identity: str | None


def identity(folder: Path) -> str:
    """A folder's file-system identity from one os.stat: the volume and the file index, or the volume and the creation
    time when the volume reports no file index."""

    info = os.stat(folder)
    if info.st_ino:
        return f"{info.st_dev}:{info.st_ino}"
    return f"{info.st_dev}:b{getattr(info, 'st_birthtime_ns', 0)}"


def same_name(first: str, second: str) -> bool:
    return os.path.normcase(first) == os.path.normcase(second)


def _unresolved(variable: str, reason: str) -> KaizenDenied:
    return KaizenDenied("DENIED_PATH_VARIABLE_UNRESOLVED", {
        "variable": variable, "reason": reason,
        "required_action": boundary_word('runtime.savmi.boundary.variable_unresolved', variable=variable),
    }, exit_code=2)


def resolve_variable(name: str, environment: Mapping[str, str] | None = None) -> Path:
    """The folder a path variable names, refused when it is unset, blank, or not an existing folder."""

    text = ((os.environ if environment is None else environment).get(name) or "").strip()
    if not text:
        raise _unresolved(name, "unset")
    path = Path(text).expanduser()
    if not path.is_dir():
        raise _unresolved(name, "not_a_folder")
    return path.resolve()


def read_pointers(tool_root: Path | None = None) -> list[dict[str, Any]] | None:
    """Every pointer of the export, or None when it is missing or unreadable."""

    root = SELECTION.tool_root if tool_root is None else tool_root
    try:
        rows = json.loads((root / EXPORT).read_text(encoding="utf-8"))["projects"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        return None
    return rows


def read_database_pointers(tool_root: Path | None = None) -> list[dict[str, Any]]:
    """Every pointer of Kaizen's control database, opened read only through sqlite3 itself, since the database layer
    imports paths. A database without the table, or no database yet, holds none."""

    path = (SELECTION.tool_root if tool_root is None else tool_root) / DATABASE
    if not path.is_file():
        return []
    try:
        conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=5.0)
        try:
            conn.execute("PRAGMA query_only=ON")
            rows = conn.execute(f"SELECT {', '.join(POINTER_COLUMNS)} FROM {POINTER_TABLE}").fetchall()
        finally:
            conn.close()
    except sqlite3.OperationalError as error:
        if "no such table" in str(error):
            return []
        raise KaizenDenied("DENIED_PROJECT_REGISTRY_UNAVAILABLE", {
            "reason": str(error), "required_action": boundary_word('runtime.savmi.boundary.registry_unavailable'),
        }, exit_code=2) from error
    return [dict(zip(POINTER_COLUMNS, row)) for row in rows]


def live_pointers(projects: Path, pointers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The pointers whose Kaizen folder still exists; every read skips the others (ruling 3)."""

    return [row for row in pointers if isinstance(row.get("data_root"), str) and (projects / row["data_root"]).is_dir()]


def free_data_root(devroot: Path, name: str, pointers: list[dict[str, Any]] | None = None) -> Path:
    """The Kaizen folder a project named name takes: Kaizen_<name> when no folder of that name exists and no pointer
    names it, else the next Kaizen_<name>_<n> from 2 with neither. A folder no pointer names is left alone (section
    2.6, rulings 2 and 3)."""

    projects = devroot / PROJECTS
    rows = live_pointers(projects, read_database_pointers() if pointers is None else pointers)
    named = {os.path.normcase(row["data_root"]) for row in rows}
    candidate, number = f"{PREFIX}{name}", FIRST_SUFFIX
    while (projects / candidate).exists() or os.path.normcase(candidate) in named:
        candidate, number = f"{PREFIX}{name}_{number}", number + 1
    return projects / candidate


def _project(state: str, tool_root: Path, source_root: Path, data_root: Path, pointer: Mapping[str, Any] | None,
             folder_identity: str | None) -> Selection:
    return Selection(PROJECT, state, tool_root, source_root, data_root, pointer, folder_identity)


def _from_kaizen_folder(tool_root: Path, devroot: Path, folder: Path) -> Selection:
    """Rule 3: the working directory lies inside the Kaizen folder folder."""

    projects = devroot / PROJECTS
    for row in read_pointers(tool_root) or []:
        if same_name(str(row.get("data_root", "")), folder.name) and isinstance(row.get("project"), str):
            code = devroot / row["project"]
            if code.is_dir() and row.get("identity") == identity(code):
                return _project(READY, tool_root, code, folder, row, row["identity"])
    pointers = read_database_pointers(tool_root)
    pointer = next((row for row in pointers if same_name(row["data_root"], folder.name)), None)
    if pointer is None:
        return _project(UNREGISTERED, tool_root, folder, folder, None, None)
    code = devroot / pointer["project"]
    if code.is_dir():
        return _project(READY, tool_root, code, folder, pointer, identity(code))
    for entry in sorted(os.scandir(devroot), key=lambda item: item.name):
        if entry.is_dir() and not same_name(entry.name, PROJECTS):
            found = Path(entry.path)
            if identity(found) == pointer["identity"]:
                data_root = free_data_root(devroot, found.name, pointers)
                return _project(RENAME, tool_root, found, data_root, pointer, pointer["identity"])
    return _project(FOLDER_MISSING, tool_root, code, folder, pointer, None)


def _from_code_folder(tool_root: Path, devroot: Path, folder: Path) -> Selection:
    """Rule 4: the working directory lies inside the code folder folder, a direct child of $DEVROOT."""

    projects = devroot / PROJECTS
    folder_identity = identity(folder)
    for row in read_pointers(tool_root) or []:
        if same_name(str(row.get("project", "")), folder.name) and row.get("identity") == folder_identity \
                and isinstance(row.get("data_root"), str) and (projects / row["data_root"]).is_dir():
            return _project(READY, tool_root, folder, projects / row["data_root"], row, folder_identity)
    pointers = live_pointers(projects, read_database_pointers(tool_root))
    pointer = next((row for row in pointers if row["identity"] == folder_identity), None)
    if pointer is not None and not same_name(pointer["project"], folder.name):
        data_root = free_data_root(devroot, folder.name, pointers)
        return _project(RENAME, tool_root, folder, data_root, pointer, folder_identity)
    pointer = pointer or next((row for row in pointers if same_name(row["project"], folder.name)), None)
    if pointer is None:
        data_root = free_data_root(devroot, folder.name, pointers)
        return _project(UNINITIALIZED, tool_root, folder, data_root, None, folder_identity)
    return _project(READY, tool_root, folder, projects / pointer["data_root"], pointer, folder_identity)


def select(cwd: Path, environment: Mapping[str, str]) -> Selection:
    """Apply the rules of the module docstring to a working directory and an environment."""

    tool_root = resolve_variable("KAIZEN", environment)
    working = Path(cwd).resolve()
    if working.is_relative_to(tool_root):
        return Selection(KAIZEN, KAIZEN, tool_root, tool_root, tool_root, None, None)
    devroot = resolve_variable("DEVROOT", environment)
    if working.is_relative_to(devroot) and working != devroot:
        parts = working.relative_to(devroot).parts
        if same_name(parts[0], PROJECTS):
            if len(parts) > 1 and parts[1].startswith(PREFIX):
                return _from_kaizen_folder(tool_root, devroot, devroot / PROJECTS / parts[1])
        else:
            return _from_code_folder(tool_root, devroot, devroot / parts[0])
    raise KaizenDenied("DENIED_PROJECT_OUTSIDE", {
        "required_action": boundary_word('runtime.savmi.boundary.project_outside'),
    }, exit_code=2)


SELECTION = select(Path.cwd(), os.environ)


__all__ = [
    "DATABASE", "EXPORT", "FIRST_SUFFIX", "POINTER_COLUMNS", "POINTER_TABLE", "PREFIX", "PROJECTS", "SELECTION",
    "Selection", "free_data_root", "identity", "live_pointers", "read_database_pointers", "read_pointers",
    "resolve_variable", "same_name", "select",
]
