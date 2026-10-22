"""The file that marks a Markdown source tree as something a campaign can be run against.

The marker sits in the source tree and says only what the tree is: which skill its paths belong to,
and which of its files are not prose to be rewritten. It is deliberately not ``campaign.json``,
because a directory holding that file is a campaign root and a campaign root is written to. A
subject is read from and never written to, so that the bytes a campaign authenticated stay the
bytes on disk.

A generated navigation page is not reprose work. It is a table of links regenerated from the files
around it, so rewriting its prose would be rewriting a build product, and the default exclusion
names it.
"""

from __future__ import annotations

from kaizen_components.message_display import capture, exception as display_exception

import json
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any
from typing import Sequence

from .discovery_roots import SUBJECT_MARKER


SCHEMA_VERSION = 1

MARKER_KIND = "reprose-subject"

# Navigation indexes are generated from the files beside them, so they carry no prose of their own.
DEFAULT_EXCLUDE: tuple[str, ...] = ("INDEX.md",)


class SubjectMarkerError(RuntimeError):
    """A subject marker cannot be read as written."""


@dataclass(frozen=True, slots=True)
class SubjectMarker:
    """What a source tree declares about itself."""

    skill: str
    manifest_exclude: tuple[str, ...]


def document(skill: str, manifest_exclude: Sequence[str] = DEFAULT_EXCLUDE) -> dict[str, Any]:
    """Return the marker object for one subject, so writer and reader agree on one shape."""

    return {
        "schema_version": SCHEMA_VERSION,
        "kind": MARKER_KIND,
        "skill": skill,
        "manifest_exclude": list(manifest_exclude),
    }


def marker_path(source_root: Path) -> Path:
    """Return where a source tree's marker sits."""

    return source_root / SUBJECT_MARKER


def load(source_root: Path) -> SubjectMarker | None:
    """Return what a source tree declares, or None when it carries no marker.

    An unmarked tree is a normal condition: it is a directory nobody has offered as a subject. A
    marker that exists but cannot be read is not, and refuses, because silently treating it as
    absent would drop the exclusions it carries and enroll files it excludes.
    """

    path = marker_path(source_root)
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise display_exception(SubjectMarkerError, 'campaign.helper.marker.load', path=capture(path), error=capture(exc)) from exc
    if not isinstance(raw, dict):
        raise display_exception(SubjectMarkerError, 'campaign.helper.marker.object', path=capture(path))
    if raw.get("schema_version") != SCHEMA_VERSION:
        raise display_exception(
            SubjectMarkerError,
            'campaign.helper.marker.schema',
            actual=capture(raw.get('schema_version'), conversion='r'),
            expected=capture(SCHEMA_VERSION),
            path=capture(path),
        )
    if raw.get("kind") != MARKER_KIND:
        raise display_exception(
            SubjectMarkerError,
            'campaign.helper.marker.kind',
            actual=capture(raw.get('kind'), conversion='r'),
            expected=capture(MARKER_KIND, conversion='r'),
            path=capture(path),
        )
    unknown = set(raw) - {"schema_version", "kind", "skill", "manifest_exclude"}
    if unknown:
        raise display_exception(
            SubjectMarkerError,
            'campaign.helper.marker.keys',
            fields=capture(sorted(unknown)),
            path=capture(path),
        )
    skill = raw.get("skill")
    if not isinstance(skill, str) or not skill or "/" in skill or "\\" in skill:
        raise display_exception(SubjectMarkerError, 'campaign.helper.marker.skill', path=capture(path))
    declared = raw.get("manifest_exclude", list(DEFAULT_EXCLUDE))
    if not isinstance(declared, list) or not all(
        isinstance(item, str) and item for item in declared
    ):
        raise display_exception(SubjectMarkerError, 'campaign.helper.marker.exclude', path=capture(path))
    return SubjectMarker(skill=skill, manifest_exclude=tuple(declared))


def excluded(relative: str, patterns: Sequence[str]) -> bool:
    """Return whether one source-relative path is excluded by any pattern.

    A pattern holding no slash matches the file name at any depth, which is how a generated page
    that appears once per directory is named once. A pattern holding a slash matches the whole
    source-relative path, for excluding one place rather than one name.
    """

    name = relative.rsplit("/", 1)[-1]
    for pattern in patterns:
        target = relative if "/" in pattern else name
        if fnmatchcase(target, pattern):
            return True
    return False


__all__ = (
    "DEFAULT_EXCLUDE",
    "MARKER_KIND",
    "SCHEMA_VERSION",
    "SUBJECT_MARKER",
    "SubjectMarker",
    "SubjectMarkerError",
    "document",
    "excluded",
    "load",
    "marker_path",
)
