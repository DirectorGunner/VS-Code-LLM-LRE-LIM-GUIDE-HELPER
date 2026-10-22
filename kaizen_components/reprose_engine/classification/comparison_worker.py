"""Isolated deterministic parsing workers for complete campaign comparisons."""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from kaizen_components.paths import shown_error
from .catalog import load_catalog, using_catalog

_CAMPAIGN = None
_CATALOG = None


def initialize(config, files, profile):
    from ..campaign.configuration import load_campaign_for_replay

    global _CAMPAIGN, _CATALOG
    _CATALOG = load_catalog(files=files, profile=profile)
    with using_catalog(_CATALOG):
        _CAMPAIGN = load_campaign_for_replay(Path(config))


def classify(rel, campaign=None, catalog=None):
    from .authoring_units import authoring_units
    from ..campaign import submission, span_selection
    from ..markdown.document_api import parse_document
    from ..verification.mojibake_repair import repair_bytes
    from .ownership import source_view

    campaign = campaign or _CAMPAIGN
    catalog = catalog or _CATALOG
    assert campaign is not None and catalog is not None  # passed in, or loaded by the worker initializer
    try:
        raw = submission._source_path(campaign, rel).read_bytes()
        repaired, _ = repair_bytes(raw)
        with using_catalog(catalog), source_view(
            functional_path_patterns=span_selection._verification_policy(campaign).get("functional_path_patterns", ())
        ):
            document = parse_document(repaired, rel, catalog=catalog)
            required = span_selection._required_narrative_spans(document)
            units = authoring_units(document)
        return {"rel": rel, "source_sha256": sha256(raw).hexdigest(),
                "prose": [[span.start, span.end] for span in document.prose_spans],
                "required": [[span.start, span.end] for span in required],
                "authoring": [{"policy_id": unit["policy_id"], "presentation": unit["presentation"],
                               "parts": [[part["kind"], part["start"], part["end"], part.get("allow_unchanged", False)]
                                         for part in unit["parts"]]} for unit in units],
                "text": document.text}
    except (ValueError, OSError, submission.PipelineError) as exc:
        return {"rel": rel, "problem": shown_error(exc)}
