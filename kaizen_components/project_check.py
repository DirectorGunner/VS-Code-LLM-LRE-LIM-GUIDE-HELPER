"""The per-command project check: refuse a project that cannot run, follow a renamed code folder, and confirm the code
folder is still the project (specification sections 2.3 to 2.5).

check() runs before every command the CLI dispatches, its internal bridges included, except manage projects
initialize, which repairs what it refuses. It does nothing for Kaizen and runs at most once per process. In order:

1. A project with no pointer, a Kaizen folder no pointer names, and a pointer whose code folder is gone are refused.
2. A renamed code folder renames its Kaizen folder to match, then the pointer and both host settings files follow; a
   rename the operating system refuses changes nothing and is refused.
3. work/, db/, and docs/ must exist in the Kaizen folder.
4. The code folder must still be the project: with git history, the recorded commit is HEAD or is still in the
   repository; without it, the folder's identity is the pointer's. A folder accepted with another identity gives the
   pointer its new identity.
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

from kaizen_components import project_head
from kaizen_components.denials import KaizenDenied
from kaizen_components.language_text import boundary_word
from kaizen_components.project_selection import (
    FOLDER_MISSING, KAIZEN, RENAME, SELECTION, UNINITIALIZED, UNREGISTERED, Selection,
)

REQUIRED_FOLDERS = ("work", "db", "docs")
# Windows releases a folder up to half a second after the process holding it exits
# (work/202610061451_project_data_root_relocation/verify/rename_busy_probe.py), so a rename retries this long.
_RENAME_SECONDS = 1.0
_RENAME_PAUSE = 0.1
_checked = False


def _denied(code: str, required_action: str, **fields: Any) -> KaizenDenied:
    return KaizenDenied(code, {**fields, "required_action": required_action}, exit_code=2)


def _mismatch(code_folder: Path, data_root: Path, differs: str) -> KaizenDenied:
    return _denied("DENIED_PROJECT_MISMATCH",
                   boundary_word('runtime.savmi.boundary.project_mismatch', project=code_folder.name,
                                 data_root=data_root.name),
                   project=code_folder.name, data_root=data_root.name, differs=differs)


def _rename(selection: Selection) -> None:
    """Rename the Kaizen folder to the selection's data root inside the registry write that moves the pointer to it,
    which renames it back when the write does not commit, then move the host settings to the renamed code folder."""

    from kaizen_components import project_hosts, project_registry, project_vscode

    pointer = selection.pointer
    assert pointer is not None  # a rename selection names its current pointer
    current = selection.data_root.parent / pointer["data_root"]

    def move() -> None:
        deadline = time.monotonic() + _RENAME_SECONDS
        while True:
            try:
                os.rename(current, selection.data_root)
                return
            except OSError:
                if time.monotonic() >= deadline:
                    raise _denied("DENIED_PROJECT_DATA_ROOT_BUSY",
                                  boundary_word('runtime.savmi.boundary.project_busy', data_root=current.name,
                                                project=selection.source_root.name),
                                  project=selection.source_root.name, data_root=current.name) from None
                time.sleep(_RENAME_PAUSE)

    project_registry.update(pointer["project_id"], move=move, undo=lambda: os.rename(selection.data_root, current),
                            project=selection.source_root.name, data_root=selection.data_root.name)
    old_folder = selection.source_root.parent / pointer["project"]
    project_hosts.rewrite(selection.data_root, old_folder, selection.source_root)
    project_vscode.rewrite(selection.data_root, old_folder, selection.source_root, current.name)


def _confirm_folder(selection: Selection) -> None:
    """Refuse a code folder that is no longer the project; record a moved HEAD the repository explains."""

    code, data_root = selection.source_root, selection.data_root
    recorded, stamp = project_head.recorded(data_root)
    commit, current_stamp = project_head.head(code, stamp, recorded)
    if recorded is not None:
        if commit == recorded:
            if current_stamp != stamp:
                project_head.record(data_root, recorded, current_stamp)
            return
        if project_head.git_folder(code) is not None and project_head.contains(code, recorded):
            if commit is not None:
                project_head.record(data_root, commit, current_stamp)
            return
        raise _mismatch(code, data_root, "recorded_commit")
    if commit is not None:
        project_head.record(data_root, commit, current_stamp)
        return
    pointer = selection.pointer
    assert pointer is not None  # a ready or renamed project carries its pointer
    if selection.identity != pointer["identity"]:
        raise _mismatch(code, data_root, "identity")


def check(selection: Selection | None = None) -> None:
    """Apply the rules of the module docstring to the process's selection, once."""

    global _checked
    selection = SELECTION if selection is None else selection
    if selection.kind == KAIZEN or (_checked and selection is SELECTION):
        return
    project, data_root = selection.source_root.name, selection.data_root.name
    if selection.state == UNINITIALIZED:
        raise _denied("DENIED_PROJECT_UNINITIALIZED",
                      boundary_word('runtime.savmi.boundary.project_uninitialized', project=project),
                      project=project, data_root=data_root)
    if selection.state == UNREGISTERED:
        raise _denied("DENIED_PROJECT_UNREGISTERED",
                      boundary_word('runtime.savmi.boundary.project_unregistered', data_root=data_root),
                      data_root=data_root)
    if selection.state == FOLDER_MISSING:
        raise _denied("DENIED_PROJECT_FOLDER_MISSING",
                      boundary_word('runtime.savmi.boundary.project_folder_missing', project=project,
                                    data_root=data_root),
                      project=project, data_root=data_root)
    if selection.state == RENAME:
        _rename(selection)
    missing = [name for name in REQUIRED_FOLDERS if not (selection.data_root / name).is_dir()]
    if missing:
        raise KaizenDenied("DENIED_PROJECT_FOLDERS_MISSING", {
            "data_root": data_root, "missing": missing,
            "required_action": boundary_word('runtime.savmi.boundary.project_folders_missing',
                                             missing=", ".join(f"{name}/" for name in missing)),
        }, exit_code=2)
    _confirm_folder(selection)
    pointer = selection.pointer
    assert pointer is not None  # a ready or renamed project carries its pointer
    if selection.identity is not None and selection.identity != pointer["identity"]:
        from kaizen_components import project_registry

        project_registry.update(pointer["project_id"], identity=selection.identity)
    if selection is SELECTION:
        _checked = True


__all__ = ["REQUIRED_FOLDERS", "check"]
