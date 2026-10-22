"""Resolve the one campaign root every coordination path hangs from.

A campaign holds launch records, advisory locks, provider call archives, working copies and reports, and it
lives outside the engine: nothing here may derive a writable directory from ``__file__``, which would put
a campaign's state in the source tree. The root is declared, never inferred. An explicit binding
wins, ``REPROSE_CAMPAIGN_ROOT`` answers otherwise, and an undeclared root refuses, because a
campaign is allocated work whose directory only its allocator can name. A declared root that is not
an absolute path at or beneath an allocated work folder refuses. Resolution never creates a
directory; a caller that writes creates what it needs.
"""

from __future__ import annotations

from kaizen_components.message_display import capture, exception as display_exception

import os
from pathlib import Path

from ..workspace_allocation import WorkContainmentError
from . import campaign_layout

ENVIRONMENT_KEY = "REPROSE_CAMPAIGN_ROOT"


class CampaignRootError(RuntimeError):
    """No campaign root was declared, or the declared root lies outside allocated work."""


_bound: Path | None = None


def _allocated(root: Path | str) -> Path:
    try:
        return campaign_layout.require_work_folder(root).resolve()
    except WorkContainmentError as error:
        raise display_exception(CampaignRootError, 'campaign.helper.root.refused', error=capture(error)) from error


def bind(root: Path | str) -> Path:
    """Point every derived coordination path at one allocated campaign root and return it resolved."""

    global _bound
    _bound = _allocated(root)
    return _bound


def unbind() -> None:
    """Drop an explicit binding so resolution falls back to the environment, then to refusal."""

    global _bound
    _bound = None


def declared_root() -> Path | None:
    """Return the declared campaign root, or None when nothing has declared one.

    A read-only surface can present an empty view instead of refusing, so it asks this rather
    than ``campaign_root``. Nothing that writes may use it. A declared root outside allocated work
    still refuses with ``CampaignRootError``.
    """

    if _bound is not None:
        return _bound
    declared = os.environ.get(ENVIRONMENT_KEY)
    return _allocated(declared) if declared else None


def campaign_root() -> Path:
    """Return the declared campaign root without creating it, or refuse when none is declared."""

    root = declared_root()
    if root is not None:
        return root
    raise display_exception(CampaignRootError, 'campaign.helper.root.undeclared', variable=capture(ENVIRONMENT_KEY))


def configuration_path() -> Path:
    """Return the campaign configuration of this root's campaign, in the campaign-files folder its work folder pairs with."""

    return campaign_layout.config_path(campaign_root())
