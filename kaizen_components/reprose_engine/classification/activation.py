"""Activate one reviewed comparison while retaining snapshots and completion authority."""
from __future__ import annotations

from kaizen_components.message_display import (
    capture as owned_capture, exception as display_exception, text as owned_text,
)

from hashlib import sha256
import json
from pathlib import Path

from .bounded_regex import ClassificationError
from .catalog import using_catalog
from .comparison import preview
from .snapshots import payload, relative_path
from .activation_guards import inactive_controllers
from .. import campaign_layout


def activate(config: Path, expected: str, *, baseline: Path | None = None, selected=None):
    """Activate the reviewed comparison while no controller of the campaign shard is live."""

    from .. import campaign_authority
    from ..campaign import configuration
    from ..controllers import launcher

    # A campaign-files folder or work folder outside every allocated folder of its anchor refuses
    # before any lock is created. The authority lock lives in the work folder.
    folder = campaign_layout.require_campaign_folder(config.parent)
    work = campaign_layout.require_work_folder(campaign_layout.work_folder(folder))
    # The authority lock serializes the configuration replacement with succession cleanup.
    with campaign_authority.lock(work):
        launcher.check_recovery(config)
        campaign = configuration.load_campaign_for_replay(config)
        with inactive_controllers(campaign):
            return _activate_settled(config, expected, campaign, baseline=baseline, selected=selected)


def _activate_settled(config, expected, campaign, *, baseline, selected):
    from .. import campaign_init
    from ..campaign import configuration

    result = preview(config, baseline=baseline, selected=selected)
    if not result["complete"]:
        raise display_exception(
            ClassificationError,
            'template.authority.activation.incomplete',
            errors=owned_capture(result['errors']),
        )
    if result["preview_sha256"] != expected:
        raise display_exception(
            ClassificationError,
            'template.authority.activation.changed',
            preview_flag=owned_capture(owned_text('flag.preview_templates')),
        )
    catalog = result["_catalog"]
    original = config.read_bytes()
    raw = json.loads(original)
    retained = list(raw.get("content_catalog_history", ()))
    if raw.get("content_catalog_sha256"):
        binding = {"catalog_sha256": raw["content_catalog_sha256"], "profile": raw["content_profile"],
                   "tool_hashes": {key: raw[f"{key}_sha256"] for key in ("parser", "verifier")}}
        if binding not in retained:
            retained.append(binding)
    snapshot = campaign.report_root / relative_path(catalog.digest)
    snapshot.parent.mkdir(parents=True, exist_ok=True)
    snapshot_bytes = campaign_init._canonical_json(payload(catalog))
    if snapshot.exists():
        if snapshot.read_bytes() != snapshot_bytes:
            raise display_exception(ClassificationError, 'template.authority.activation.snapshot_bytes')
    else:
        campaign_init._write_new(snapshot, snapshot_bytes)
    ownership = "".join(json.dumps(row, ensure_ascii=True, sort_keys=True) + "\n" for row in result["_ownership"]).encode()
    baseline_digest = sha256(ownership).hexdigest()
    destination = campaign.report_root / relative_path(baseline_digest).replace(".json", ".jsonl")
    if not destination.exists():
        campaign_init._write_new(destination, ownership)
    elif destination.read_bytes() != ownership:
        raise display_exception(ClassificationError, 'template.authority.activation.baseline_bytes')
    tools = result["authority"]["tool_hashes"]
    previous = {key: raw[f"{key}_sha256"] for key in tools}
    old = list(raw.get("superseded_tool_hashes", ()))
    if previous != tools and previous not in old:
        old.append(previous)
    raw.update(content_catalog_sha256=catalog.digest, content_profile=catalog.profile,
               content_catalog_history=retained, content_baseline_sha256=baseline_digest,
               superseded_tool_hashes=[item for item in old if item != tools])
    raw.update({f"{key}_sha256": digest for key, digest in tools.items()})
    campaign_init._replace_file(config, campaign_init._canonical_json(raw))
    try:
        with using_catalog(catalog):
            configuration.load_campaign(config)
    except Exception:
        campaign_init._replace_file(config, original)
        raise
    return {"status": "ACTIVATED", "campaign": str(config), "catalog_sha256": catalog.digest,
            "profile": catalog.profile, "baseline_sha256": baseline_digest,
            "preview_sha256": expected, "changed_files": result["changed_files"]}
