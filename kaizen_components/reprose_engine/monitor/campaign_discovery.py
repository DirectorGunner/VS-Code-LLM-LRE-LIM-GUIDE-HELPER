"""Discover bounded, read-only campaign and subject candidates for the monitor.

The discovery registry declares where marker walks may run. Campaign candidates union those
walks with the campaign database, whose rows name campaigns by ID, then group every root
carrying the same valid campaign identifier. Each candidate root is the work folder of the
campaign-files folder holding its campaign.json, and a registered campaign's label leads with its
registered name. Discovery only offers candidates: opening a root performs campaign authentication.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from kaizen_components.paths import shown_path
from .. import campaign_layout
from .. import discovery_roots
from .. import subject_marker
from ..database.connection import database_path
from ..discovery_roots import CAMPAIGN_MARKER
from ..discovery_roots import SUBJECT_MARKER
from .campaign_discovery_records import (
    CampaignGroup,
    CampaignInventory,
    DiscoveredCampaign,
    DiscoveredSubject,
    DiscoveryError,
    MAX_CAMPAIGN_CANDIDATES,
    MAX_IDENTIFIER_CHARS,
    MAX_RESULTS,
    SubjectState,
    _CampaignCandidate,
    _bounded_display,
    _campaign_identity,
    _campaign_label,
    _database_inventory,
    _group_label,
    _has_control,
    _marker_inventory,
    _path_identity,
    _resolved_root,
    _source_root,
    _valid_identifier,
    _validated_limit,
    _warning,
)


def _campaign_candidates(
    *, tool_root: Path | None, database: Path | None, allow_partial: bool = False
) -> tuple[list[_CampaignCandidate], tuple[str, ...]]:
    """Return bounded candidates and inventory warnings, refusing partial strict reads.

    The registered campaigns come from ``database``, by default the campaign database of ``tool_root``.
    """

    inventory_warnings: list[str] = []

    def denied(path: Path, operation: str, error: PermissionError) -> None:
        detail = f"Excluded {shown_path(path)}: {operation}: {error}"
        inventory_warnings.append(
            "".join("?" if _has_control(char) else char for char in detail)
        )

    found = _marker_inventory(
        "campaign_roots",
        CAMPAIGN_MARKER,
        tool_root,
        on_permission_denied=denied if allow_partial else None,
    )
    if database is None and tool_root is not None:
        database = database_path(tool_root)
    registered, names = _database_inventory(database)
    for config, record in registered.items():
        found.setdefault(config, record)
    if len(found) > MAX_CAMPAIGN_CANDIDATES:
        raise DiscoveryError(
            f"campaign candidate inventory exceeds {MAX_CAMPAIGN_CANDIDATES} files"
        )

    ordered = sorted(
        found.items(),
        key=lambda row: (-row[1].modified_ns, str(row[0]).casefold()),
    )
    candidates: list[_CampaignCandidate] = []
    for config, record in ordered:
        try:
            folder, root = campaign_layout.pair(config.parent)
        except campaign_layout.CampaignLayoutError:
            folder = root = None
        if folder is None or root is None or folder != Path(os.path.abspath(config.parent)):
            inventory_warnings.append(_warning(f"campaign marker lies outside the campaigns folder: {config}"))
            continue
        value = record.value
        marker_warnings = record.warnings
        identifier, identity_warning = _campaign_identity(config, value)
        source_root, source_warning = _source_root(value)
        warnings = list(marker_warnings)
        warnings.extend(_warning(item) for item in (identity_warning, source_warning) if item)
        name = names.get(campaign_layout.campaign_id(folder), "")
        shown = f"{name} ({identifier})" if name else identifier
        campaign = DiscoveredCampaign(
            root=root,
            label=_campaign_label(shown, root),
            identifier=identifier,
            source_root=source_root,
            warnings=tuple(warnings),
        )
        candidates.append(
            _CampaignCandidate(
                campaign=campaign,
                modified_ns=record.modified_ns,
                shown=shown,
            )
        )
    return candidates, tuple(dict.fromkeys(inventory_warnings))


def find_campaigns(
    *,
    tool_root: Path | None = None,
    limit: int = MAX_RESULTS,
    database: Path | None = None,
) -> list[DiscoveredCampaign]:
    """Return bounded campaign candidates, most recently written first."""

    display_limit = _validated_limit(limit)
    candidates, inventory_warnings = _campaign_candidates(
        tool_root=tool_root, database=database
    )
    campaigns: list[DiscoveredCampaign] = []
    for candidate in candidates[:display_limit]:
        campaign = candidate.campaign
        campaigns.append(
            DiscoveredCampaign(
                root=campaign.root,
                label=campaign.label,
                identifier=campaign.identifier,
                source_root=campaign.source_root,
                warnings=(*campaign.warnings, *inventory_warnings),
            )
        )
    return campaigns


def _subject_details(
    marker: Path, value: dict[str, object] | None, marker_warnings: tuple[str, ...]
) -> tuple[str, tuple[str, ...]]:
    """Return a bounded subject skill and warnings without rereading the marker."""

    warnings = list(marker_warnings)
    allowed = {"schema_version", "kind", "skill", "manifest_exclude"}
    declared_exclusions = (
        value.get("manifest_exclude", list(subject_marker.DEFAULT_EXCLUDE))
        if value is not None
        else None
    )
    valid_exclusions = isinstance(declared_exclusions, list) and all(
        isinstance(item, str) and bool(item) for item in declared_exclusions
    )
    valid_shape = (
        value is not None
        and value.get("schema_version") == subject_marker.SCHEMA_VERSION
        and value.get("kind") == subject_marker.MARKER_KIND
        and not set(value) - allowed
        and valid_exclusions
    )
    skill = value.get("skill") if value is not None and valid_shape else None
    if (
        isinstance(skill, str)
        and _valid_identifier(skill)
        and "/" not in skill
        and "\\" not in skill
    ):
        return skill, tuple(warnings)
    warnings.append(_warning("subject marker has no valid skill; using directory label"))
    fallback = _bounded_display(
        marker.parent.name, fallback="subject", limit=MAX_IDENTIFIER_CHARS
    )
    return fallback, tuple(warnings)


def find_subjects(*, tool_root: Path | None = None) -> list[DiscoveredSubject]:
    """Return every subject in the complete bounded marker inventory, ordered by name."""

    found = _marker_inventory("subject_roots", SUBJECT_MARKER, tool_root)
    rows: list[DiscoveredSubject] = []
    for marker in sorted(found, key=lambda path: str(path).casefold()):
        record = found[marker]
        value = record.value
        marker_warnings = record.warnings
        skill, warnings = _subject_details(marker, value, marker_warnings)
        rows.append(
            DiscoveredSubject(root=marker.parent, skill=skill, label=skill, warnings=warnings)
        )
    return sorted(rows, key=lambda row: (row.skill.casefold(), str(row.root).casefold()))


def subject_states(
    *,
    tool_root: Path | None = None,
    limit: int = MAX_RESULTS,
    database: Path | None = None,
) -> list[SubjectState]:
    """Return every subject and every discovered campaign root that declares it as source."""

    state_limit = _validated_limit(limit)
    by_source: dict[Path, list[Path]] = {}
    candidates, _warnings = _campaign_candidates(tool_root=tool_root, database=database)
    for candidate in candidates:
        campaign = candidate.campaign
        if campaign.source_root is None:
            continue
        by_source.setdefault(campaign.source_root, []).append(campaign.root)
    states: list[SubjectState] = []
    for subject in find_subjects(tool_root=tool_root):
        roots = by_source.get(_resolved_root(subject.root), [])
        states.append(SubjectState(subject=subject, campaign_roots=tuple(sorted(roots))))
    return states[:state_limit]


def find_groups(
    *,
    tool_root: Path | None = None,
    limit: int = MAX_RESULTS,
    database: Path | None = None,
) -> list[CampaignGroup]:
    """Group the complete bounded candidate set, then apply the picker display limit."""

    display_limit = _validated_limit(limit)
    candidates, _warnings = _campaign_candidates(tool_root=tool_root, database=database)
    return _group_candidates(candidates, display_limit)


def discover_groups(
    *,
    tool_root: Path | None = None,
    limit: int = MAX_RESULTS,
    database: Path | None = None,
) -> CampaignInventory:
    """Offer safely read GUI candidates with explicit permission-exclusion warnings."""

    display_limit = _validated_limit(limit)
    candidates, warnings = _campaign_candidates(
        tool_root=tool_root, database=database, allow_partial=True
    )
    return CampaignInventory(
        groups=tuple(_group_candidates(candidates, display_limit)),
        warnings=warnings,
        complete=not warnings,
    )


def _group_candidates(
    candidates: list[_CampaignCandidate], display_limit: int
) -> list[CampaignGroup]:
    """Group every safely read candidate before imposing the display count."""

    order: list[str] = []
    roots: dict[str, list[Path]] = {}
    warnings: dict[str, list[str]] = {}
    shown: dict[str, str] = {}
    for item in candidates:
        candidate = item.campaign
        if candidate.identifier not in roots:
            roots[candidate.identifier] = []
            warnings[candidate.identifier] = []
            shown[candidate.identifier] = item.shown
            order.append(candidate.identifier)
        roots[candidate.identifier].append(candidate.root)
        root_identity = _path_identity(candidate.root)
        warnings[candidate.identifier].extend(
            _warning(f"{root_identity}: {message}") for message in candidate.warnings
        )
    groups: list[CampaignGroup] = []
    for identifier in order[:display_limit]:
        members = tuple(sorted(roots[identifier]))
        groups.append(
            CampaignGroup(
                identifier=identifier,
                roots=members,
                label=_group_label(shown[identifier], len(members)),
                warnings=tuple(warnings[identifier]),
            )
        )
    return groups


__all__ = (
    "discover_groups",
    "find_campaigns",
    "find_groups",
    "find_subjects",
    "subject_states",
)
