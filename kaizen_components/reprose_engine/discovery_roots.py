"""Read the declared list of directories that hold reprose subjects and campaign roots.

Where to look is data, not code. A search pattern spelled in a module is invisible at the call
site: a root deeper than the pattern reaches, or outside the tree it is anchored to, produces an
empty list rather than a refusal, and nothing distinguishes that from a tree with no campaigns.

Every declared path is relative to its root and must stay inside it: a subject root to the tool
root, a campaign root to the project data root. The file can be committed without carrying one
machine's layout to another. A path that must point outside its root does not belong in a
committed file and is refused here rather than accepted and committed.
Anchoring the search at ``__file__`` is a read: nothing in this module names a directory anything
writes to.
"""

from __future__ import annotations

from kaizen_components.message_display import capture as owned_capture, exception as display_exception, text as owned_text

import json
import os
import stat as stat_module
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from pathlib import PurePosixPath
from typing import Any
from typing import Callable
from typing import Iterator
from typing import TYPE_CHECKING

from .. import paths


if TYPE_CHECKING:
    from .monitor.contained_io import FileStat
    from .monitor.controller_publication_guard import GuardedDirectory


# This module's own directory. It is not paths.ENGINE_ROOT, which names the tree the package
# sits in, while this names the reprose engine package inside that tree.
MODULE_DIR = Path(__file__).resolve().parent

REGISTRY_PATH = MODULE_DIR / "parameters" / "discovery_roots.json"

# The reprose engine sits two directories below the tool root the declared paths are relative to.
TOOL_ROOT = MODULE_DIR.parents[1]

SCHEMA_VERSION = 1

REGISTRY_KIND = "reprose-discovery-roots"

SUBJECT_MARKER = "reprose-subject.json"

CAMPAIGN_MARKER = "campaign.json"

# A declared root may not ask for an unbounded walk. The bound is generous enough for any layout
# the engine has seen and small enough that a mistyped root cannot cost a full-tree scan.
MAX_DEPTH = 8
MAX_REGISTRY_BYTES = 256 * 1024
MAX_ROOTS_PER_KIND = 64
MAX_MARKER_FILES = 100_000
MAX_MARKER_SCAN_ENTRIES = 100_000
_REPARSE_POINT = getattr(stat_module, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


class DiscoveryRootsError(RuntimeError):
    """The declared list of search directories cannot be trusted as written."""


@dataclass(frozen=True, slots=True)
class DiscoveryRoot:
    """One declared directory and how far below it a marker may sit."""

    path: Path
    declared: str
    depth: int


@dataclass(frozen=True, slots=True)
class DiscoveryRoots:
    """Where subjects are looked for, and where campaign roots are looked for."""

    subject_roots: tuple[DiscoveryRoot, ...]
    campaign_roots: tuple[DiscoveryRoot, ...]


def _redirected(file_stat: FileStat) -> bool:
    attributes = getattr(file_stat, "st_file_attributes", 0)
    return stat_module.S_ISLNK(file_stat.st_mode) or bool(attributes & _REPARSE_POINT)


def _read_registry(source: Path, tool_root: Path) -> bytes:
    """Read one bounded regular registry while its lexical containment remains stable."""

    from .monitor.controller_bounds import ControllerError
    from .monitor.controller_publication_guard import held_directory_guard

    root = Path(os.path.abspath(tool_root))
    target = Path(os.path.abspath(source))
    try:
        relative = target.relative_to(root)
    except ValueError as exc:
        raise display_exception(DiscoveryRootsError, 'discovery.registry.escape', target=owned_capture(target)) from exc
    try:
        with held_directory_guard(root, relative.parts[:-1]) as guard:
            before = guard.entry_stat(relative.name)
            if _redirected(before) or not stat_module.S_ISREG(before.st_mode):
                raise display_exception(DiscoveryRootsError, 'discovery.registry.regular')
            with guard.binary_reader(
                relative.name,
                before,
                label=owned_text('guard.label.discovery'),
            ) as handle:
                raw = handle.read(MAX_REGISTRY_BYTES + 1)
    except DiscoveryRootsError:
        raise
    except (ControllerError, OSError) as exc:
        raise display_exception(DiscoveryRootsError, 'discovery.registry.read', error=owned_capture(exc)) from exc
    if len(raw) > MAX_REGISTRY_BYTES:
        raise display_exception(DiscoveryRootsError, 'discovery.registry.bytes')
    return raw


def _resolve_declared(value: str, tool_root: Path) -> Path:
    """Return the absolute path a declared entry names, refusing anything outside its root."""

    if not value or value.strip() != value:
        raise display_exception(DiscoveryRootsError, 'discovery.path.blank', value=owned_capture(value, conversion='r'))
    pure = PurePosixPath(value)
    if pure.is_absolute() or "\\" in value or Path(value).is_absolute():
        raise display_exception(DiscoveryRootsError, 'discovery.path.relative', value=owned_capture(value, conversion='r'))
    if any(part in {"..", "."} for part in pure.parts):
        raise display_exception(DiscoveryRootsError, 'discovery.path.segments', value=owned_capture(value, conversion='r'))
    try:
        resolved = (tool_root / pure).resolve(strict=False)
        root = tool_root.resolve(strict=False)
    except (OSError, RuntimeError) as exc:
        raise display_exception(DiscoveryRootsError, 'discovery.path.resolve', value=owned_capture(value, conversion='r')) from exc
    if resolved != root and root not in resolved.parents:
        raise display_exception(DiscoveryRootsError, 'discovery.path.escape', value=owned_capture(value, conversion='r'))
    return resolved


def _read_roots(raw: Any, field: str, tool_root: Path) -> tuple[DiscoveryRoot, ...]:
    """Return one field's declared roots, refusing a shape the search cannot act on."""

    if not isinstance(raw, list):
        raise display_exception(DiscoveryRootsError, 'discovery.roots.list', field=owned_capture(field))
    if len(raw) > MAX_ROOTS_PER_KIND:
        raise display_exception(
            DiscoveryRootsError,
            'discovery.roots.bound',
            field=owned_capture(field),
            maximum=owned_capture(MAX_ROOTS_PER_KIND),
        )
    roots: list[DiscoveryRoot] = []
    seen: set[str] = set()
    for index, entry in enumerate(raw):
        where = f"{field}[{index}]"
        if not isinstance(entry, dict):
            raise display_exception(DiscoveryRootsError, 'discovery.entry.object', location=owned_capture(where))
        unknown = set(entry) - {"path", "depth"}
        if unknown:
            raise display_exception(
                DiscoveryRootsError,
                'discovery.entry.keys',
                location=owned_capture(where),
                fields=owned_capture(sorted(unknown)),
            )
        declared = entry.get("path")
        if not isinstance(declared, str):
            raise display_exception(DiscoveryRootsError, 'discovery.entry.path', location=owned_capture(where))
        depth = entry.get("depth")
        if type(depth) is not int or not 1 <= depth <= MAX_DEPTH:
            raise display_exception(
                DiscoveryRootsError,
                'discovery.entry.depth',
                location=owned_capture(where),
                maximum=owned_capture(MAX_DEPTH),
            )
        if declared in seen:
            raise display_exception(
                DiscoveryRootsError,
                'discovery.entry.duplicate',
                location=owned_capture(where),
                declared=owned_capture(declared, conversion='r'),
            )
        seen.add(declared)
        roots.append(
            DiscoveryRoot(
                path=_resolve_declared(declared, tool_root),
                declared=declared,
                depth=depth,
            )
        )
    return tuple(roots)


def load(path: Path | None = None, *, tool_root: Path | None = None) -> DiscoveryRoots:
    """Return the declared search directories, refusing a file that cannot be read as written.

    A malformed registry refuses rather than yielding an empty search, because an empty search and
    a search that found nothing are indistinguishable to every caller downstream. A substitute
    tool_root anchors both kinds of root; without one, campaign roots resolve against the project
    data root.
    """

    source = path if path is not None else REGISTRY_PATH
    base = tool_root if tool_root is not None else TOOL_ROOT
    campaign_base = tool_root if tool_root is not None else paths.DATA_ROOT
    registry_root = base if path is not None else TOOL_ROOT
    try:
        text = _read_registry(Path(source), Path(registry_root)).decode(
            "utf-8", errors="strict"
        )
        raw = json.loads(text)
    except DiscoveryRootsError:
        raise
    except (RecursionError, UnicodeError, ValueError) as exc:
        raise display_exception(
            DiscoveryRootsError,
            'discovery.registry.load',
            source=owned_capture(source),
            error=owned_capture(exc),
        ) from exc
    if not isinstance(raw, dict):
        raise display_exception(DiscoveryRootsError, 'discovery.registry.object', source=owned_capture(source))
    if (
        type(raw.get("schema_version")) is not int
        or raw.get("schema_version") != SCHEMA_VERSION
    ):
        raise display_exception(
            DiscoveryRootsError,
            'discovery.registry.schema',
            actual=owned_capture(raw.get('schema_version'), conversion='r'),
            expected=owned_capture(SCHEMA_VERSION),
        )
    if raw.get("kind") != REGISTRY_KIND:
        raise display_exception(
            DiscoveryRootsError,
            'discovery.registry.kind',
            actual=owned_capture(raw.get('kind'), conversion='r'),
            expected=owned_capture(REGISTRY_KIND, conversion='r'),
        )
    unknown = set(raw) - {"schema_version", "kind", "subject_roots", "campaign_roots"}
    if unknown:
        raise display_exception(DiscoveryRootsError, 'discovery.registry.keys', fields=owned_capture(sorted(unknown)))
    return DiscoveryRoots(
        subject_roots=_read_roots(raw.get("subject_roots", []), "subject_roots", base),
        campaign_roots=_read_roots(raw.get("campaign_roots", []), "campaign_roots", campaign_base),
    )


def _visit_marker_files(
    root: DiscoveryRoot,
    marker: str,
    visitor: Callable[["GuardedDirectory", str, FileStat, Path], None],
    *,
    entry_limit: int = MAX_MARKER_SCAN_ENTRIES,
    marker_limit: int = MAX_MARKER_FILES,
    on_permission_denied: Callable[[Path, str, PermissionError], None] | None = None,
) -> None:
    """Visit held markers, optionally reporting inaccessible entries without admitting them."""

    from .monitor.controller_bounds import ControllerError
    from .monitor.controller_publication_guard import held_directory_guard

    if (
        not marker
        or marker in {".", ".."}
        or "/" in marker
        or "\\" in marker
    ):
        raise display_exception(DiscoveryRootsError, 'discovery.marker.name')
    if type(entry_limit) is not int or entry_limit < 1:
        raise display_exception(DiscoveryRootsError, 'discovery.marker.entries_positive')
    if type(marker_limit) is not int or marker_limit < 1:
        raise display_exception(DiscoveryRootsError, 'discovery.marker.files_positive')
    absolute = Path(os.path.abspath(root.path))
    try:
        initial = absolute.lstat()
    except FileNotFoundError:
        return
    except OSError as exc:
        raise display_exception(
            DiscoveryRootsError,
            'discovery.root.inspect',
            declared=owned_capture(root.declared),
            error=owned_capture(exc),
        ) from exc
    if _redirected(initial) or not stat_module.S_ISDIR(initial.st_mode):
        raise display_exception(DiscoveryRootsError, 'discovery.root.directory', declared=owned_capture(root.declared))

    inspected = 0
    found = 0

    def denied(path: Path, operation: str, error: PermissionError) -> None:
        if on_permission_denied is None or getattr(error, "__notes__", ()):
            raise error
        on_permission_denied(path, operation, error)

    def walk(guard: "GuardedDirectory", depth: int) -> None:
        nonlocal inspected, found
        remaining = entry_limit - inspected
        names, overflow = guard.scan_names(remaining + 1)
        if overflow or len(names) > remaining:
            raise display_exception(
                DiscoveryRootsError,
                'discovery.marker.scan',
                maximum=owned_capture(entry_limit),
                declared=owned_capture(root.declared),
            )
        for name in sorted(names, key=str.casefold):
            if inspected >= entry_limit:
                raise display_exception(
                    DiscoveryRootsError,
                    'discovery.marker.scan',
                    maximum=owned_capture(entry_limit),
                    declared=owned_capture(root.declared),
                )
            inspected += 1
            path = guard.path / name
            try:
                info = guard.entry_stat(name)
            except PermissionError as exc:
                denied(path, "inspect entry", exc)
                continue
            redirected = _redirected(info)
            if depth >= 1 and name == marker:
                if redirected:
                    raise display_exception(DiscoveryRootsError, 'discovery.marker.redirected', path=owned_capture(path))
                if stat_module.S_ISREG(info.st_mode):
                    found += 1
                    if found > marker_limit:
                        raise display_exception(
                            DiscoveryRootsError,
                            'discovery.marker.inventory',
                            maximum=owned_capture(marker_limit),
                            declared=owned_capture(root.declared),
                        )
                    visitor(guard, name, info, path)
                continue
            if depth < root.depth and not redirected and stat_module.S_ISDIR(info.st_mode):
                with ExitStack() as held:
                    try:
                        child = held.enter_context(guard.subdirectory(name, info))
                    except PermissionError as exc:
                        denied(path, "open directory", exc)
                        continue
                    walk(child, depth + 1)

    try:
        with held_directory_guard(absolute, ()) as guarded_root:
            walk(guarded_root, 0)
    except DiscoveryRootsError:
        raise
    except (ControllerError, OSError) as exc:
        raise display_exception(
            DiscoveryRootsError,
            'discovery.root.scan',
            declared=owned_capture(root.declared),
            error=owned_capture(exc),
        ) from exc


def marker_paths(
    root: DiscoveryRoot, marker: str, *,
    on_permission_denied: Callable[[Path, str, PermissionError], None] | None = None,
) -> Iterator[Path]:
    """Yield every path where ``marker`` may sit below one declared root.

    A directory that does not exist yields nothing. That is not the same condition as a registry
    that cannot be read, which refuses in ``load``.
    """

    found: list[Path] = []
    _visit_marker_files(
        root,
        marker,
        lambda _guard, _name, _info, path: found.append(path),
        entry_limit=MAX_MARKER_SCAN_ENTRIES,
        marker_limit=MAX_MARKER_FILES,
        on_permission_denied=on_permission_denied,
    )
    return iter(found)


__all__ = (
    "CAMPAIGN_MARKER",
    "DiscoveryRoot",
    "DiscoveryRoots",
    "DiscoveryRootsError",
    "MAX_DEPTH",
    "MAX_MARKER_FILES",
    "MAX_MARKER_SCAN_ENTRIES",
    "MAX_REGISTRY_BYTES",
    "MAX_ROOTS_PER_KIND",
    "MODULE_DIR",
    "REGISTRY_KIND",
    "REGISTRY_PATH",
    "SCHEMA_VERSION",
    "SUBJECT_MARKER",
    "TOOL_ROOT",
    "load",
    "marker_paths",
)
