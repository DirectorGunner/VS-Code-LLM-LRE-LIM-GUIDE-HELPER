"""Make one folder with its parents, through the data root's binding check when the folder lies in that root."""

from __future__ import annotations

from pathlib import Path

from . import paths


def make_folder(folder: Path) -> Path:
    """Make a folder with its parents and return it.

    A folder in the selected project's data root is made through paths.ensure_data_folder, which binds a data root
    removed after import again and refuses one bound to another project or to none before anything is made in it. Any
    other folder, such as the engine-wide runtime folder while another project is selected, is made with a plain mkdir.
    """

    folder = Path(folder)
    if paths.path_in_root(paths.DATA_ROOT, folder):
        return paths.ensure_data_folder(folder)
    folder.mkdir(parents=True, exist_ok=True)
    return folder
