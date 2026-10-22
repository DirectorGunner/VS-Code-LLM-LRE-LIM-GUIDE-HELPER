"""The two folders of a reprose campaign and the one ID that names both.

A campaign ID is ``<yyyyMMddHHmm>_<name>``, where the name is a work subject of 3 to 4 lowercase nouns.
The campaign files (campaign.json, manifest.json and policy.json) live in the campaign-files folder
``generation/reprose/campaigns/<ID>`` and the campaign's work (process, sessions and working) in
the work folder ``work/<ID>``. Both anchors sit at the project data root: the tool root when Kaizen
works on itself, else the declared project's sibling data folder. A shard adds ``shard-N`` below both.
Each folder maps to the other by its path below its anchor, and a path below neither anchor refuses.
The campaign database sits at the same data root, in ``db/reprose.db``, and database.connection.database_path
names it from the campaigns anchor.

The anchors are module globals read at call time, so a test points both inside its own run.
"""

from __future__ import annotations

from kaizen_components.message_display import capture, exception as display_exception

import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .. import paths
from ..paths import shown_path
from ..workspace_allocation import (
    MAX_COLLISION_MINUTES,
    WorkContainmentError,
    format_work_name,
    parse_work_name,
    require_work_descendant,
    validate_subject,
)


CAMPAIGNS_ROOT = paths.DATA_ROOT / "generation" / "reprose" / "campaigns"
WORK_ROOT = paths.WORK_ROOT
CAMPAIGN_FILE = "campaign.json"


class CampaignLayoutError(WorkContainmentError):
    """A campaign location lies below neither the campaigns anchor nor the work anchor."""


@dataclass(frozen=True)
class CampaignPair:
    """One allocated campaign: its ID, its campaign-files folder and its work folder."""

    campaign_id: str
    campaign_folder: Path
    work_folder: Path


def _absolute(path: str | os.PathLike[str]) -> Path:
    return Path(os.path.abspath(os.fspath(path)))


def _below(anchor: Path, location: Path) -> tuple[str, ...] | None:
    """The parts of location below anchor, or None when location is the anchor or lies outside it."""

    base = _absolute(anchor).parts
    parts = location.parts
    if len(parts) <= len(base):
        return None
    if [os.path.normcase(part) for part in parts[:len(base)]] != [os.path.normcase(part) for part in base]:
        return None
    return parts[len(base):]


def pair(path: str | os.PathLike[str]) -> tuple[Path, Path]:
    """Return the campaign-files folder and the work folder of a folder below either anchor."""

    location = _absolute(path)
    below = _below(CAMPAIGNS_ROOT, location)
    if below is not None:
        return location, _absolute(WORK_ROOT).joinpath(*below)
    below = _below(WORK_ROOT, location)
    if below is not None:
        return _absolute(CAMPAIGNS_ROOT).joinpath(*below), location
    raise display_exception(
        CampaignLayoutError,
        'campaign.validation.layout.outside',
        campaigns=capture(shown_path(_absolute(CAMPAIGNS_ROOT))),
        work=capture(shown_path(_absolute(WORK_ROOT))),
        location=capture(shown_path(location)),
    )


def campaign_folder(path: str | os.PathLike[str]) -> Path:
    """The campaign-files folder of a folder below either anchor."""

    return pair(path)[0]


def work_folder(path: str | os.PathLike[str]) -> Path:
    """The work folder of a folder below either anchor."""

    return pair(path)[1]


def config_path(path: str | os.PathLike[str]) -> Path:
    """The campaign.json of a folder below either anchor."""

    return campaign_folder(path) / CAMPAIGN_FILE


def config_for(path: str | os.PathLike[str]) -> Path:
    """The campaign.json a value names: that file itself, either folder, or a shard of either."""

    location = _absolute(path)
    return config_path(location.parent if location.name == CAMPAIGN_FILE else location)


def campaign_id(path: str | os.PathLike[str]) -> str:
    """The ID of the campaign a folder below either anchor belongs to: its first part below the anchor."""

    folder = campaign_folder(path)
    return folder.parts[len(_absolute(CAMPAIGNS_ROOT).parts)]


def shard_of(path: str | os.PathLike[str]) -> int:
    """The shard number of a folder below either anchor: N inside ``shard-N``, and 0 for a campaign without shards."""

    folder = campaign_folder(path)
    parts = folder.parts[len(_absolute(CAMPAIGNS_ROOT).parts):]
    if len(parts) >= 2 and parts[1].startswith("shard-") and parts[1][len("shard-"):].isdigit():
        return int(parts[1][len("shard-"):])
    return 0


def pair_for(identifier: object) -> CampaignPair:
    """The two folders one campaign ID names; a value that is not a campaign ID refuses."""

    try:
        if not isinstance(identifier, str):
            raise ValueError("a campaign ID is text")
        parse_work_name(identifier)
    except ValueError as exc:
        raise display_exception(
            CampaignLayoutError,
            'campaign.validation.layout.identifier',
            value=capture(identifier, conversion='r'),
        ) from exc
    return CampaignPair(identifier, _absolute(CAMPAIGNS_ROOT) / identifier, _absolute(WORK_ROOT) / identifier)


def config_paths(identifier: str, shards: object = None) -> tuple[Path, ...]:
    """The campaign.json files of one campaign: one in its campaign-files folder, or one in each of its shards."""

    folder = pair_for(identifier).campaign_folder
    if type(shards) is int and shards > 0:
        return tuple(folder / f"shard-{index}" / CAMPAIGN_FILE for index in range(shards))
    return (folder / CAMPAIGN_FILE,)


def require_campaign_folder(path: str | os.PathLike[str]) -> Path:
    """Refuse a campaign-files location outside every allocated folder of the campaigns anchor."""

    return require_work_descendant(path, CAMPAIGNS_ROOT)


def require_work_folder(path: str | os.PathLike[str]) -> Path:
    """Refuse a work location outside every allocated folder of the work anchor."""

    return require_work_descendant(path, WORK_ROOT)


def allocate_campaign_pair(name: str, *, now: datetime | None = None) -> CampaignPair:
    """Claim one ``<yyyyMMddHHmm>_<name>`` in both anchors.

    Either anchor that does not exist yet is made first, as in a project data root no command has
    written to. The minute advances when either folder exists, and a half this call made is removed
    before it advances, so no collision leaves a folder behind.
    """

    subject = validate_subject(name)
    start = now or datetime.now(timezone.utc)
    if start.tzinfo is None or start.utcoffset() is None:
        raise display_exception(ValueError, 'campaign.validation.layout.timezone')
    campaigns, work = _absolute(CAMPAIGNS_ROOT), _absolute(WORK_ROOT)
    campaigns.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    for offset in range(MAX_COLLISION_MINUTES + 1):
        identifier = format_work_name(subject, start.astimezone(timezone.utc) + timedelta(minutes=offset))
        folder, work_side = campaigns / identifier, work / identifier
        try:
            folder.mkdir(exist_ok=False)
        except FileExistsError:
            continue
        try:
            work_side.mkdir(exist_ok=False)
        except FileExistsError:
            folder.rmdir()
            continue
        except BaseException:
            folder.rmdir()
            raise
        return CampaignPair(identifier, folder, work_side)
    raise display_exception(FileExistsError, 'campaign.validation.layout.exhausted')
