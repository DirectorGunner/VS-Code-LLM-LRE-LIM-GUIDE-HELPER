"""Scan a manifest for files the packet preflight refuses, without spending a model call.

A file the parser exposes as functional syntax raises at packet time and can never be
authored until the parser is fixed. Scanning the whole manifest up front reports every such
file at once, with the span the refusal names, so a parser change is judged against the
population rather than discovered one lane at a time.
"""

from __future__ import annotations

import time
from typing import Any

from kaizen_components.paths import shown_error
from kaizen_components.language_text import word
from . import configuration
from . import submission
from .configuration import Campaign
from .configuration import PipelineError

SCHEMA_VERSION = 1


def scan_manifest(campaign: Campaign, *, limit: int | None = None) -> dict[str, Any]:
    """Prepare every manifest rel read-only and collect the refusals."""

    rels = configuration._manifest_rels(campaign)
    if limit is not None:
        rels = rels[: max(int(limit), 0)]
    started = time.perf_counter()
    refused: list[dict[str, str]] = []
    spans_total = 0
    scanned = 0
    for rel in rels:
        scanned += 1
        try:
            prepared = submission._prepare_source(campaign, rel)
        except PipelineError as exc:
            refused.append({"rel": rel, "error": shown_error(exc)})
            continue
        except OSError as exc:
            refused.append({"rel": rel, "error": word('runtime.reprose_engine.campaign.answer.unreadable_source', error=exc)})
            continue
        spans_total += len(prepared.required_spans)
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": "reprose-preflight-scan",
        "scanned": scanned,
        "spans_total": spans_total,
        "refused_count": len(refused),
        "refused": refused,
        "seconds": round(time.perf_counter() - started, 3),
    }
