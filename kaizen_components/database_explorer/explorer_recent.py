"""The explorer's recently opened databases, read from and written to one JSON file beside the settings file.

The list is a convenience, not a setting, so it is forgiving where the settings are strict: a missing file, one that
cannot be read, a document that is not a list, and an entry that is not a string each answer an empty list rather than a
fault the window has to show. A lost list costs the reader one trip through the open dialog, while a lost setting would
restyle the whole window, which is why the two are kept in separate files with separate rules. The file holds each
database in its stored form, db/kaizen.db for the control database and $DEVROOT/PROJECTS/... for a project's, and a
database under no named folder is not written. Nothing here imports the toolkit.
"""

from __future__ import annotations

import json
import os
import tempfile
from contextlib import suppress
from pathlib import Path
from typing import Sequence

from kaizen_components.json_text import json_text
from ..denials import KaizenDenied
from ..paths import named_join, shown_error, stored_path

RECENT_FILE_NAME = "explorer_recent.json"
RECENT_LIMIT = 5
JSON_INDENT = 2
TEMPORARY_SUFFIX = ".tmp"


def recent_path(settings_path: Path) -> Path:
    """The recent list's file, beside the settings file it accompanies."""
    return Path(settings_path).with_name(RECENT_FILE_NAME)


def comparable(path: Path) -> str:
    """One path as the key that decides whether two spellings name the same database, so opening the same file by a
    relative and an absolute path leaves one entry rather than two."""
    with suppress(OSError):
        return str(Path(path).resolve()).casefold()
    return str(path).casefold()


def load_recent(path: Path) -> tuple[Path, ...]:
    """The remembered paths, newest first, cut to the limit; an empty tuple when the file is missing, unreadable, or
    holds anything but a list of strings."""
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return ()
    if not isinstance(document, list) or any(not isinstance(entry, str) for entry in document):
        return ()
    return tuple(named_join(entry)[1] for entry in document[:RECENT_LIMIT])


def remember(paths: Sequence[Path], opened: Path, limit: int = RECENT_LIMIT) -> tuple[Path, ...]:
    """The list with one database at its head and no second entry for that same file, cut to the limit."""
    opened = Path(opened)
    key = comparable(opened)
    kept = [path for path in paths if comparable(path) != key]
    return tuple([opened, *kept][:limit])


def save_recent(path: Path, paths: Sequence[Path]) -> str:
    """Write the paths as JSON, each in its stored form, through a temporary file replaced into place; empty on success,
    else the reason, with no temporary file left behind. A path under no named folder is left out."""
    path = Path(path)
    stored = []
    for entry in paths:
        with suppress(KaizenDenied):
            stored.append(stored_path(Path(entry)))
    payload = (json_text(stored, indent=JSON_INDENT) + "\n").encode("utf-8")
    temporary: Path | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=f"{path.stem}.", suffix=TEMPORARY_SUFFIX)
        temporary = Path(name)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
        os.replace(temporary, path)
    except OSError as error:
        if temporary is not None:
            with suppress(OSError):
                temporary.unlink(missing_ok=True)
        return shown_error(error)
    return ""
