"""Paths conformance reads, writes and stores.

Containment refuses linked components, including Windows junctions, and every path below a root is a safe relative
POSIX path. An artifact stores a folder in its stored form, the POSIX path below $KAIZEN or a $NAME/<path> form, and
never an absolute path, so a copied campaign reads the same way. A campaign's artifacts live in ``conformance/`` in
its work folder. Writes are atomic: an exclusive temporary file is flushed to disk and then replaces its target.
"""

import os
import uuid
from pathlib import Path, PurePosixPath

from kaizen_components.paths import resolve_user_path, stored_path
from .contracts import canonical, require

RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(10)), *(f"LPT{i}" for i in range(10))}


def relative(value):
    """A safe relative POSIX path: no drive, root, backslash, empty, dot or parent part, and no part a Windows
    file system refuses."""

    require(isinstance(value, str) and value and "\\" not in value and ":" not in value, "path", str(value))
    parts = value.split("/")
    require(not value.startswith("/") and all(part not in ("", ".", "..") for part in parts), "path", value)
    require(all(not part.endswith((".", " ")) and not any(c in '*?<>|"' or ord(c) < 32 for c in part)
                for part in parts), "path", value)
    require(all(part.split(".")[0].upper() not in RESERVED for part in parts), "path", value)
    return PurePosixPath(value).as_posix()


def no_links(path):
    path = Path(os.path.abspath(path))
    for part in (*reversed(path.parents), path):
        require(not part.is_symlink() and not (hasattr(part, "is_junction") and part.is_junction()),
                "linked_path", str(part))
    return path


def within(root, rel):
    root = no_links(root)
    path = no_links(root / relative(rel))
    require(path.is_relative_to(root), "escape", rel)
    return path


def stored(path):
    """The stored form of a folder or file for an artifact."""

    return stored_path(no_links(path))


def located(value):
    """The folder or file a stored form names, with no linked component."""

    require(isinstance(value, str) and bool(value), "path", str(value))
    return no_links(resolve_user_path(value, require_file=False))


def artifacts(campaign_id):
    """The folder of one campaign's conformance artifacts, ``conformance/`` in its work folder, with no linked
    component."""

    from .. import campaign_layout
    return no_links(campaign_layout.pair_for(campaign_id).work_folder / "conformance")


def write_bytes(path, raw):
    path = no_links(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    with temporary.open("xb") as handle:
        handle.write(raw)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def write_json(path, value):
    write_bytes(path, canonical(value) + b"\n")
