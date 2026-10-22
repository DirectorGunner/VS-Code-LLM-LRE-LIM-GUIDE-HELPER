"""Retain and authenticate the exact catalog used by a campaign revision."""
from __future__ import annotations

from kaizen_components.message_display import (
    capture as owned_capture, exception as display_exception, text as owned_text,
)

import json
from pathlib import Path

from .bounded_regex import ClassificationError
from .catalog import active_catalog, load_catalog


def payload(catalog):
    return {"schema_version": 1, "catalog_sha256": catalog.digest,
            "profile": catalog.profile, "files": dict(catalog.files)}


def relative_path(digest: str) -> str:
    return f"content_templates/{digest}.json"


def retained_catalog(config: Path, digest: str):
    """Read a retained catalog from the report root of the work folder that pairs with config's folder."""
    from .. import campaign_layout
    from ..campaign.configuration import _required_hash, _plain_file

    _required_hash(digest, label="catalog_sha256")
    raw = json.loads(config.read_text(encoding="utf-8"))
    work = campaign_layout.work_folder(config.parent)
    snapshot = _plain_file(work / raw.get("report_root", "working/reports") / relative_path(digest),
                           label=owned_text('template.authority.label.retained'))
    if not snapshot.resolve().is_relative_to(work.resolve()):
        raise display_exception(ClassificationError, 'template.authority.retained.escape')
    data = json.loads(snapshot.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("profile"), str):
        raise display_exception(ClassificationError, 'template.authority.retained.profile')
    return read_campaign_catalog(work, {**raw, "content_catalog_sha256": digest,
                                        "content_profile": data["profile"]})


def read_campaign_catalog(root: Path, raw, *, current: bool = False):
    if current or "content_catalog_sha256" not in raw:
        return active_catalog()
    from ..campaign.configuration import _plain_file, _required_hash

    digest = _required_hash(raw["content_catalog_sha256"], label="content_catalog_sha256")
    report = raw.get("report_root", "working/reports")
    path = _plain_file(root / report / relative_path(digest), label=owned_text('template.authority.label.snapshot'))
    if not path.resolve().is_relative_to(root.resolve()):
        raise display_exception(ClassificationError, 'template.authority.snapshot.escape')
    data = json.loads(path.read_text(encoding="utf-8"))
    if set(data) != {"schema_version", "catalog_sha256", "profile", "files"} or data["schema_version"] != 1:
        raise display_exception(ClassificationError, 'template.authority.snapshot.shape')
    catalog = load_catalog(files=data["files"], profile=data["profile"])
    if catalog.digest != digest or data["catalog_sha256"] != digest or raw.get("content_profile") != catalog.profile:
        raise display_exception(ClassificationError, 'template.authority.snapshot.identity')
    return catalog
