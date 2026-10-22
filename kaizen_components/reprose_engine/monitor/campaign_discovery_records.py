"""The records of campaign and subject discovery.

Its error; the discovered campaign, subject, state, group and inventory dataclasses; the walk and display limits;
the identity and label helpers; the marker inventory; and the inventory of the campaigns the campaign database
registers.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import stat as stat_module
from typing import TYPE_CHECKING, Callable, TypeGuard
import unicodedata

from kaizen_components.paths import shown_error
from kaizen_components.language_text import word
from .. import campaign_layout
from .. import discovery_roots
from ..campaign import configuration
from ..database import campaigns as campaign_database
from ..database.connection import DatabaseError
from ..discovery_roots import CAMPAIGN_MARKER
from .contained_io import ContainedReadError
from .controller_bounds import ControllerError
from .controller_publication_guard import GuardedDirectory
from .controller_publication_guard import held_directory_guard

if TYPE_CHECKING:
    from .contained_io import FileStat


MAX_RESULTS = 24
MAX_MARKER_BYTES = 1_048_576
MAX_MARKER_FILES = 100_000
MAX_MARKER_SCAN_ENTRIES = 100_000
MAX_SOURCE_ROOT_CHARS = 4096
MAX_CAMPAIGN_CANDIDATES = 100_000
MAX_IDENTIFIER_CHARS = 160
MAX_LABEL_CHARS = 240
MAX_WARNING_CHARS = 320
_REPARSE_POINT = getattr(stat_module, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


class DiscoveryError(ValueError):
    """Discovery cannot produce a complete and trustworthy bounded inventory."""


@dataclass(frozen=True, slots=True)
class DiscoveredCampaign:
    """One candidate campaign root and the bounded metadata used to present it."""

    root: Path
    label: str
    identifier: str
    source_root: Path | None = None
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class DiscoveredSubject:
    """One marked source tree, whether or not a campaign has been run against it."""

    root: Path
    skill: str
    label: str
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SubjectState:
    """One subject and the campaign roots working it, derived by reading both sides."""

    subject: DiscoveredSubject
    campaign_roots: tuple[Path, ...]

    @property
    def started(self) -> bool:
        return bool(self.campaign_roots)

    @property
    def state(self) -> str:
        return "active" if self.campaign_roots else "unstarted"


@dataclass(frozen=True, slots=True)
class CampaignGroup:
    """Every root working one campaign, gathered under the identifier they share."""

    identifier: str
    roots: tuple[Path, ...]
    label: str
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class CampaignInventory:
    """Selectable groups and discovery health, including an incomplete empty inventory."""

    groups: tuple[CampaignGroup, ...]
    warnings: tuple[str, ...] = ()
    complete: bool = True


@dataclass(frozen=True, slots=True)
class _CampaignCandidate:
    """One displayed campaign row paired with its inventory ordering evidence and its group's display text."""

    campaign: DiscoveredCampaign
    modified_ns: int
    shown: str


@dataclass(frozen=True, slots=True)
class _MarkerRecord:
    """One marker read through the directory handle that discovered it."""

    modified_ns: int
    value: dict[str, object] | None
    warnings: tuple[str, ...]


def _is_link_or_reparse(file_stat: FileStat) -> bool:
    """Return whether a directory entry redirects traversal away from its named path."""

    attributes = getattr(file_stat, "st_file_attributes", 0)
    return stat_module.S_ISLNK(file_stat.st_mode) or bool(attributes & _REPARSE_POINT)


def _has_control(value: str) -> bool:
    """Return whether text carries a control, format, surrogate, or other unsafe code point."""

    return any(
        unicodedata.category(character).startswith("C")
        or unicodedata.category(character) in {"Zl", "Zp"}
        for character in value
    )


def _valid_identifier(value: object) -> TypeGuard[str]:
    """Return whether a declared identifier is bounded, untrimmed display text."""

    return (
        isinstance(value, str)
        and bool(value)
        and value == value.strip()
        and len(value) <= MAX_IDENTIFIER_CHARS
        and not _has_control(value)
    )


def _bounded_display(value: str, *, fallback: str, limit: int) -> str:
    """Return bounded display text with every unsafe code point replaced."""

    cleaned = "".join("?" if _has_control(char) else char for char in value)
    cleaned = cleaned.strip() or fallback
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 3].rstrip() + "..."


def _warning(value: str) -> str:
    """Return one bounded, control-free diagnostic string."""

    return _bounded_display(value, fallback="campaign marker warning", limit=MAX_WARNING_CHARS)


def _resolved_root(root: Path) -> Path:
    """Return a stable absolute root for identity and joins."""

    try:
        return root.resolve(strict=False)
    except (OSError, RuntimeError):
        return root.absolute()


def _path_identity(root: Path) -> str:
    """Return a bounded identity derived from the complete resolved root path."""

    resolved = os.path.normcase(str(_resolved_root(root)))
    digest = sha256(resolved.encode("utf-8", errors="surrogatepass")).hexdigest()
    return f"path-sha256:{digest}"


def _campaign_identity(config: Path, value: dict[str, object] | None) -> tuple[str, str | None]:
    """Return a valid declared campaign id or a root-unique fallback with a warning."""

    declared = value.get("campaign_id") if value is not None else None
    if _valid_identifier(declared):
        return declared, None
    issue = "campaign marker has no valid campaign_id; using resolved-root identity"
    return _path_identity(config.parent), issue


def _campaign_label(identifier: str, root: Path) -> str:
    """Return the bounded picker label for one root."""

    root_name = _bounded_display(root.name, fallback="campaign root", limit=MAX_IDENTIFIER_CHARS)
    return _bounded_display(
        f"{identifier} - {root_name}", fallback=identifier, limit=MAX_LABEL_CHARS
    )


def _group_label(identifier: str, member_count: int) -> str:
    """Return a bounded group label whose root count remains visible."""

    suffix = f" ({member_count} roots)" if member_count > 1 else ""
    available = MAX_LABEL_CHARS - len(suffix)
    prefix = identifier if len(identifier) <= available else identifier[: available - 3] + "..."
    return prefix + suffix


def _read_guarded_marker(
    guard: GuardedDirectory,
    name: str,
    expected: FileStat,
    kind: str,
) -> tuple[dict[str, object] | None, tuple[str, ...]]:
    """Read and decode one marker relative to its held, verified parent directory."""

    if _is_link_or_reparse(expected) or not stat_module.S_ISREG(expected.st_mode):
        raise DiscoveryError(f"{kind} marker is not a real regular file")
    try:
        with guard.binary_reader(name, expected, label=word('runtime.reprose_engine.monitor.answer.marker', kind=kind)) as handle:
            raw = handle.read(MAX_MARKER_BYTES + 1)
    except (ContainedReadError, ControllerError, OSError) as exc:
        raise DiscoveryError(f"cannot safely read {kind} marker: {_warning(shown_error(exc))}") from exc
    if len(raw) > MAX_MARKER_BYTES:
        return None, (_warning(f"{kind} marker exceeds {MAX_MARKER_BYTES} bytes"),)
    try:
        value = json.loads(raw.decode("utf-8", errors="strict"))
    except (UnicodeError, ValueError, RecursionError):
        return None, (_warning(f"{kind} marker is not valid UTF-8 JSON"),)
    if not isinstance(value, dict):
        return None, (_warning(f"{kind} marker must be a JSON object"),)
    return value, ()


def _load_marker(path: Path, kind: str) -> tuple[dict[str, object] | None, tuple[str, ...]]:
    """Safely read one marker while holding its absolute parent chain."""

    absolute = Path(os.path.abspath(path))
    try:
        with held_directory_guard(absolute.parent, ()) as guard:
            expected = guard.entry_stat(absolute.name)
            return _read_guarded_marker(guard, absolute.name, expected, kind)
    except DiscoveryError:
        raise
    except (ControllerError, OSError) as exc:
        raise DiscoveryError(f"cannot safely inspect {kind} marker: {_warning(shown_error(exc))}") from exc


def _source_root(value: dict[str, object] | None) -> tuple[Path | None, str | None]:
    """Return a declared source tree, read back as the campaign loader reads it, and any warning to ignore it."""

    if value is None or "source_root" not in value:
        return None, None
    declared = value.get("source_root")
    if (
        not isinstance(declared, str)
        or not declared
        or len(declared) > MAX_SOURCE_ROOT_CHARS
        or _has_control(declared)
    ):
        return None, "campaign marker source_root is not valid bounded path text"
    try:
        return configuration.stored_source_root(declared), None
    except configuration.PipelineError as exc:
        return None, f"campaign marker source_root cannot be read back: {shown_error(exc)}"


def _marker_inventory(
    field: str,
    marker: str,
    tool_root: Path | None,
    *,
    on_permission_denied: Callable[[Path, str, PermissionError], None] | None = None,
) -> dict[Path, _MarkerRecord]:
    """Return one complete bounded marker inventory, refusing overflow."""

    try:
        roots = discovery_roots.load(tool_root=tool_root)
    except discovery_roots.DiscoveryRootsError as exc:
        detail = _warning(shown_error(exc))
        raise DiscoveryError(f"cannot load discovery roots: {detail}") from exc
    declared = roots.subject_roots if field == "subject_roots" else roots.campaign_roots
    found: dict[Path, _MarkerRecord] = {}
    for root in declared:
        kind = "subject" if field == "subject_roots" else "campaign"

        def collect(
            guard: GuardedDirectory,
            name: str,
            expected: FileStat,
            path: Path,
        ) -> None:
            candidate = Path(os.path.abspath(path))
            if candidate in found:
                return
            value, warnings = _read_guarded_marker(guard, name, expected, kind)
            found[candidate] = _MarkerRecord(
                modified_ns=expected.st_mtime_ns,
                value=value,
                warnings=warnings,
            )
            if len(found) > MAX_MARKER_FILES:
                raise DiscoveryError(
                    f"{field} marker inventory exceeds {MAX_MARKER_FILES} files"
                )

        try:
            discovery_roots._visit_marker_files(
                root,
                marker,
                collect,
                entry_limit=MAX_MARKER_SCAN_ENTRIES,
                marker_limit=MAX_MARKER_FILES,
                on_permission_denied=on_permission_denied,
            )
        except discovery_roots.DiscoveryRootsError as exc:
            raise DiscoveryError(_warning(shown_error(exc))) from exc
    return found


def _database_inventory(
    database: Path | None,
) -> tuple[dict[Path, _MarkerRecord], dict[str, str]]:
    """Return the marker of every campaign the campaign database registers, and each one's registered name.

    One read of the database lists the registered campaigns; a registered campaign whose campaign.json no longer
    exists is left out, and the campaign listing marks it missing. ``database`` names the campaign database, by
    default the one beside the campaigns anchor.
    """

    try:
        rows = campaign_database.registered(path=database)
    except DatabaseError as exc:
        raise DiscoveryError(_warning(shown_error(exc))) from exc
    configs: list[Path] = []
    names: dict[str, str] = {}
    for identifier, row in rows.items():
        names[identifier] = _bounded_display(str(row["name"]), fallback="", limit=MAX_IDENTIFIER_CHARS)
        configs.extend(campaign_layout.config_paths(identifier, row["shards"]))
        if len(configs) > MAX_CAMPAIGN_CANDIDATES:
            raise DiscoveryError(
                f"campaign database inventory exceeds {MAX_CAMPAIGN_CANDIDATES} campaign files"
            )
    found: dict[Path, _MarkerRecord] = {}
    for config in configs:
        campaign_root = config.parent
        try:
            campaign_root.lstat()
            config.lstat()
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise DiscoveryError("cannot inspect registered campaign root") from exc
        try:
            with held_directory_guard(campaign_root, ()) as guard:
                config_stat = guard.entry_stat(CAMPAIGN_MARKER)
                if _is_link_or_reparse(config_stat):
                    raise DiscoveryError("registered campaign marker is a link or reparse point")
                if not stat_module.S_ISREG(config_stat.st_mode):
                    raise DiscoveryError("registered campaign marker is not a regular file")
                value, warnings = _read_guarded_marker(
                    guard,
                    CAMPAIGN_MARKER,
                    config_stat,
                    "campaign",
                )
        except FileNotFoundError as exc:
            raise DiscoveryError("registered campaign root changed during inspection") from exc
        except ControllerError as exc:
            raise DiscoveryError("registered campaign root contains an unsafe ancestor") from exc
        except DiscoveryError:
            raise
        except OSError as exc:
            raise DiscoveryError("cannot inspect registered campaign root") from exc
        found[config] = _MarkerRecord(
            modified_ns=config_stat.st_mtime_ns,
            value=value,
            warnings=warnings,
        )
    return found, names


def _validated_limit(limit: int) -> int:
    """Return a public result limit or refuse an incoherent request."""

    if type(limit) is not int or not 0 <= limit <= MAX_CAMPAIGN_CANDIDATES:
        raise DiscoveryError(
            f"result limit must be an integer from 0 to {MAX_CAMPAIGN_CANDIDATES}"
        )
    return limit
