"""The one helper that builds reprose campaigns for tests: both campaign anchors point inside the test's own folder, and
so does the campaign database derived from them."""

from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from kaizen_components.reprose_engine import campaign_init, campaign_layout
from kaizen_components.reprose_engine.database import campaigns as campaign_rows

NAME = "fixture_campaign_run"


def anchors(base: str | os.PathLike[str]) -> tuple[Path, Path]:
    """The campaigns anchor and the work anchor inside base."""

    folder = Path(base)
    return folder / "generation" / "reprose" / "campaigns", folder / "work"


def anchor_campaigns(case: unittest.TestCase, base: str | os.PathLike[str]) -> tuple[Path, Path]:
    """Point both anchors inside base until the test ends, and return them; the campaign database follows them to
    base/db/reprose.db."""

    campaigns, work = anchors(base)
    for name, value in (("CAMPAIGNS_ROOT", campaigns), ("WORK_ROOT", work)):
        patcher = patch.object(campaign_layout, name, value)
        patcher.start()
        case.addCleanup(patcher.stop)
    return campaigns, work


def child_anchors(base: str | os.PathLike[str]) -> str:
    """Source for a child process's sitecustomize that points its anchors at the same folders inside base, so the
    child opens the same campaign database."""

    campaigns, work = anchors(base)
    return ("\nfrom pathlib import Path as _AnchorPath\n"
            "from kaizen_components.reprose_engine import campaign_layout as _campaign_layout\n"
            f"_campaign_layout.CAMPAIGNS_ROOT = _AnchorPath({os.fspath(campaigns)!r})\n"
            f"_campaign_layout.WORK_ROOT = _AnchorPath({os.fspath(work)!r})\n")


def allocate(case: unittest.TestCase, base: str | os.PathLike[str], name: str = NAME) -> campaign_layout.CampaignPair:
    """Anchor both folders inside base, create the work anchor, and allocate one campaign pair there; nothing is
    registered."""

    _, work = anchor_campaigns(case, base)
    work.mkdir(parents=True, exist_ok=True)
    return campaign_layout.allocate_campaign_pair(name)


def initialize(case: unittest.TestCase, base: str | os.PathLike[str], source: str | os.PathLike[str],
               skill: str = "fixture", *, name: str = NAME, **options) -> tuple[campaign_layout.CampaignPair, dict]:
    """Allocate a campaign pair inside base, initialize it over source and register it with one ready author task per
    manifest file, as campaign creation does; return the pair and the initialize answer."""

    pair = allocate(case, base, name)
    answer = campaign_init.initialize(Path(source), skill, pair.campaign_folder, pair.work_folder, **options)
    campaign_rows.register(pair.campaign_id, name, skill, None, campaign_init._author_files(answer))
    return pair, answer
