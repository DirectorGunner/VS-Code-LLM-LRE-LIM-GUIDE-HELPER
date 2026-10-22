"""Resolve every operator-declared value from configuration.toml: Kaizen's file declares them, and a
project's own file overrides them key by key for that project's work.

Kaizen's configuration.toml declares every adjustable value this codebase reads: a limit, a cap, a
bound, a model name, a path. None of them is duplicated in code. A number written at its point of
use is invisible to the operator who owns it, and a release default kept in code beside the key is a
second answer that wins silently whenever the file and the code disagree, so neither exists here. A
project the invocation directory selects may hold its own configuration.toml in its data root:
every setting that file states replaces Kaizen's value for the project's work, and every other
setting comes from Kaizen's file. Kaizen's own work reads Kaizen's file alone. A key neither file
declares refuses and names itself rather than guessing.

The file is the authority, not a projection of it, so an edit takes effect on the next read with no
sync step in between. The control database still records what the file held at each write, which is
what answers "what was I running yesterday", but nothing here reads that history: history explains
the past and must never decide the present.

A read is cached against the file's size and modification time, so a repeat costs one stat instead
of a parse. The cache is trusted only once the file has been at rest longer than the clock can
resolve. Until then every read re-reads, because two writes inside a single clock tick are
indistinguishable and serving the first would hand back a value the operator already replaced. A
caller that needs many values takes a `snapshot` instead, which reads once and yields a view every
value in it came from the same bytes of.
"""

from __future__ import annotations

import time
import tomllib
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping

from . import paths
from .denials import KaizenDenied
from .language_text import boundary_word
from .message_display import render_error

FILENAME = "configuration.toml"

# A file modified more recently than this has not demonstrably come to rest: a second write of the
# same byte length inside one clock tick leaves both size and modification time unchanged, and a
# cache hit would then serve the superseded value. The window is set by the system clock's tick
# rather than the filesystem's timestamp resolution, which is far finer, with room to spare. This
# one bound cannot live in configuration.toml, because it governs the reading of that file.
_AT_REST_NANOSECONDS = 2_000_000_000

# A file larger than this is not a declaration an operator wrote, and parsing it would hand an
# unbounded input to the parser. Like the at-rest window, this bound cannot live in
# configuration.toml, because it governs the reading of that file.
_MAXIMUM_BYTES = 65_536

# Resolved path -> (modification time, size, when it was read, the document read).
_CACHE: dict[Path, tuple[int, int, int, "ConfigurationDocument"]] = {}

# A project's file -> (Kaizen's read, the project's read, their merge), reused while both reads are
# the cached ones.
_MERGES: dict[Path, tuple["ConfigurationDocument", "ConfigurationDocument", "ConfigurationDocument"]] = {}

_EMPTY: Mapping[str, Any] = MappingProxyType({})


@dataclass(frozen=True)
class ConfigurationDocument:
    """One read: the exact bytes, the parsed tree, and the flattened key space.

    A consumer validating its own section reads ``parsed``, one resolving a declared value reads
    ``values``, and one fingerprinting what it validated reads ``raw``. All three come from the same
    read, so no two of them can describe different bytes. For a project with its own file, the read
    is the merge of both files and ``overrides`` holds the flattened keys the project's file states;
    for Kaizen's file read alone it is empty.
    """

    path: Path
    raw: bytes
    parsed: Mapping[str, Any]
    values: Mapping[str, Any]
    overrides: frozenset[str] = frozenset()


def source() -> Path:
    """Kaizen's file, resolved per call, which declares every setting.

    A project's own file in its data root overrides it key by key for that project's work, and
    source_of names the file a given key comes from. Kaizen's own work reads this file alone.
    """

    return paths.TOOL_ROOT / FILENAME


def _project_source() -> Path | None:
    """The selected project's own file, or None while Kaizen works on itself."""

    return None if paths.DATA_ROOT == paths.TOOL_ROOT else paths.DATA_ROOT / FILENAME


def source_of(key: str) -> Path:
    """The file the current read takes a key from: the project's own file for a key it states,
    Kaizen's file otherwise."""

    project = _project_source()
    if project is not None and key in document().overrides:
        return project
    return source()


def _unreadable(path: Path, reason: str, required_action: str) -> KaizenDenied:
    """One refusal for one broken file, whichever command asked for it."""

    return KaizenDenied(
        "DENIED_CONFIGURATION_UNREADABLE",
        {"source": paths.shown_path(path), "reason": reason, "required_action": required_action},
        exit_code=2,
    )


def _read(path: Path) -> ConfigurationDocument:
    """The only parse of this file. Every consumer validates the result rather than reading again."""

    if path.is_symlink():
        raise _unreadable(path, boundary_word("runtime.savmi.configuration.symlink"),
                          boundary_word("runtime.savmi.configuration.regular_file", filename=FILENAME))
    try:
        raw = path.read_bytes()
    except OSError:
        # An absent file declares nothing, and each key refuses by name when it is asked for.
        return ConfigurationDocument(path, b"", _EMPTY, _EMPTY)
    if len(raw) > _MAXIMUM_BYTES:
        raise _unreadable(path, boundary_word("runtime.savmi.configuration.byte_bound", actual=len(raw), limit=_MAXIMUM_BYTES),
                          boundary_word("runtime.savmi.configuration.reduce", filename=FILENAME))
    try:
        parsed = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise _unreadable(path, paths.shown_error(error),
                          boundary_word("runtime.savmi.configuration.utf8", filename=FILENAME)) from error
    # One flatten defines the key space. A second one is how two consumers end up on different
    # keys for the same setting, so the projection's flatten is the only one used anywhere.
    from .configuration_generations import flatten_configuration

    try:
        values = MappingProxyType(dict(flatten_configuration(parsed)))
    except RuntimeError as error:
        raise _unreadable(path, render_error(error, resolver=boundary_word),
                          boundary_word("runtime.savmi.configuration.scalar", filename=FILENAME)) from error
    return ConfigurationDocument(path, raw, MappingProxyType(parsed), values)


def _file(path: Path) -> ConfigurationDocument | None:
    """One file's read, cached against its size and modification time; None when it is absent."""

    try:
        stat = path.stat()
    except OSError:
        _CACHE.pop(path, None)
        return None
    cached = _CACHE.get(path)
    if cached is not None:
        modified, size, read_at, held = cached
        if (modified, size) == (stat.st_mtime_ns, stat.st_size) \
                and modified + _AT_REST_NANOSECONDS < read_at:
            return held
    held = _read(path)
    _CACHE[path] = (stat.st_mtime_ns, stat.st_size, time.time_ns(), held)
    return held


def _merged(base: Mapping[str, Any], over: Mapping[str, Any]) -> dict[str, Any]:
    """base with every value over states: a table merges into a table, any other value replaces
    base's whole."""

    merged = dict(base)
    for key, value in over.items():
        current = merged.get(key)
        if isinstance(value, Mapping) and isinstance(current, Mapping):
            merged[key] = _merged(current, value)
        else:
            merged[key] = value
    return merged


def _merge(kaizen: ConfigurationDocument, project: ConfigurationDocument) -> ConfigurationDocument:
    """Kaizen's read with the project's over it. Both trees passed the one flatten in _read, so the
    merged tree flattens too; the bytes join with one NUL so a change to either file changes them."""

    from .configuration_generations import flatten_configuration

    parsed = _merged(kaizen.parsed, project.parsed)
    values = MappingProxyType(dict(flatten_configuration(parsed)))
    return ConfigurationDocument(kaizen.path, kaizen.raw + b"\0" + project.raw,
                                 MappingProxyType(parsed), values, frozenset(project.values))


def document() -> ConfigurationDocument:
    """The current read, each file cached against its size and modification time.

    Kaizen's work, and a project without its own file, read Kaizen's file alone; a project's file
    merges over Kaizen's. A consumer that validates its own section takes this rather than opening
    a file, so one malformed file produces one refusal instead of a different one per command.
    """

    path = source()
    kaizen = _file(path)
    if kaizen is None:
        kaizen = ConfigurationDocument(path, b"", _EMPTY, _EMPTY)
    project_path = _project_source()
    if project_path is None:
        return kaizen
    project = _file(project_path)
    if project is None:
        return kaizen
    held = _MERGES.get(project_path)
    if held is not None and held[0] is kaizen and held[1] is project:
        return held[2]
    merged = _merge(kaizen, project)
    _MERGES[project_path] = (kaizen, project, merged)
    return merged


def snapshot() -> Mapping[str, Any]:
    """Every declared value as one consistent view, read once.

    A loop that would otherwise resolve settings per item takes this once and passes it down: the
    parse happens a single time, and no value in it can disagree with another.
    """

    return document().values


def _declared(values: Mapping[str, Any] | None) -> Mapping[str, Any]:
    return snapshot() if values is None else values


def _refuse(key: str, value: Any, expected: str, leaf: str | None) -> KaizenDenied:
    fields: dict[str, Any] = {
        "setting": key,
        "value": value,
        "source": paths.shown_path(source_of(key)),
        "required_action": boundary_word("runtime.savmi.configuration.declare", expected=expected, setting=key, filename=FILENAME),
    }
    if leaf:
        fields["leaf"] = leaf
    return KaizenDenied("DENIED_SETTING_UNUSABLE", fields, exit_code=2)


def integers(
    *keys: str, leaf: str | None = None, values: Mapping[str, Any] | None = None
) -> dict[str, int]:
    """Resolve several declared positive integers in one read, keyed by their declared key.

    ``values`` reuses a snapshot the caller already holds. ``leaf`` names the operation in a
    refusal so an operator sees which command wanted the value.
    """

    declared = _declared(values)
    resolved: dict[str, int] = {}
    for key in keys:
        value = declared.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            raise _refuse(key, value, boundary_word("runtime.savmi.configuration.positive"), leaf)
        resolved[key] = value
    return resolved


def integer(
    key: str, *, leaf: str | None = None, values: Mapping[str, Any] | None = None
) -> int:
    """Resolve one declared positive integer. See :func:`integers`."""

    return integers(key, leaf=leaf, values=values)[key]


def count(
    key: str, *, leaf: str | None = None, values: Mapping[str, Any] | None = None
) -> int:
    """Resolve one declared integer of zero or more, such as a threshold that zero switches to always."""

    value = _declared(values).get(key)
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise _refuse(key, value, boundary_word("runtime.savmi.configuration.count"), leaf)
    return value


def text(
    key: str, *, leaf: str | None = None, values: Mapping[str, Any] | None = None
) -> str:
    """Resolve one declared nonempty string, such as a model name or a repository-relative path."""

    value = _declared(values).get(key)
    if not isinstance(value, str) or not value.strip():
        raise _refuse(key, value, boundary_word("runtime.savmi.configuration.nonempty"), leaf)
    return value


def boolean(
    key: str, *, leaf: str | None = None, values: Mapping[str, Any] | None = None
) -> bool:
    """Resolve one declared switch.

    An undeclared switch refuses rather than reading as off or on. Which way a missing switch
    should fail is a judgment about the operator's intent, and making it here would put that
    judgment in code where the operator cannot see or change it.
    """

    value = _declared(values).get(key)
    if not isinstance(value, bool):
        raise _refuse(key, value, boundary_word("runtime.savmi.configuration.boolean"), leaf)
    return value


def forget() -> None:
    """Drop every cached read. For a test that rewrites a file faster than the clock ticks."""

    _CACHE.clear()
    _MERGES.clear()


__all__ = [
    "ConfigurationDocument", "FILENAME", "boolean", "document", "forget", "integer", "integers",
    "snapshot", "source", "source_of", "text",
]
