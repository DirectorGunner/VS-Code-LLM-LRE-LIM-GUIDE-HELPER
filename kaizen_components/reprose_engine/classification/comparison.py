"""Compare complete source ownership without changing campaign or provider state."""
from __future__ import annotations

from kaizen_components.paths import shown_error, shown_path
from kaizen_components.message_display import (
    capture as owned_capture, exception as display_exception, text as owned_text,
)

import gzip
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path

from .catalog import load_catalog, using_catalog
from .bounded_regex import ClassificationError
from .fixtures import validate_fixtures
from .snapshots import read_campaign_catalog
from . import comparison_worker


def _classified(campaign, catalog, rels):
    if len(rels) < 32:
        yield from (comparison_worker.classify(rel, campaign, catalog) for rel in rels)
        return
    with ProcessPoolExecutor(max_workers=min(8, os.cpu_count() or 1),
                             initializer=comparison_worker.initialize,
                             initargs=(str(campaign.config_path), dict(catalog.files), catalog.profile)) as pool:
        yield from pool.map(comparison_worker.classify, rels, chunksize=8)


def load_baseline(path: Path):
    opener = gzip.open if path.suffix == ".gz" else open
    records = {}
    with opener(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            if row["rel"] in records:
                raise display_exception(ClassificationError, 'template.authority.baseline.duplicate')
            records[row["rel"]] = row
    return records


def baseline_path(campaign):
    digest = campaign.raw.get("content_baseline_sha256")
    if not digest:
        return None
    from ..campaign.configuration import _required_hash, _plain_file

    _required_hash(digest, label="content_baseline_sha256")
    path = _plain_file(campaign.report_root / "content_templates" / f"{digest}.jsonl", label=owned_text('template.authority.label.baseline'))
    if sha256(path.read_bytes()).hexdigest() != digest:
        raise display_exception(ClassificationError, 'template.authority.baseline.hash')
    return path


def _difference(left, right):
    result = []
    for start, end in left:
        cursor = start
        for other_start, other_end in right:
            if other_end <= cursor:
                continue
            if other_start >= end:
                break
            if other_start > cursor:
                result.append([cursor, min(other_start, end)])
            cursor = max(cursor, other_end)
        if cursor < end:
            result.append([cursor, end])
    return result


def preview(config_path: Path, *, baseline: Path | None = None, selected=None):
    from .. import tool_identity
    from ..campaign import configuration, submission
    from ..markdown.document_api import parse_document
    from ..verification.mojibake_repair import repair_bytes

    campaign = configuration.load_campaign_for_replay(config_path)
    catalog = selected or load_catalog()
    config_digest = sha256(config_path.read_bytes()).hexdigest()
    with using_catalog(catalog):
        starting_tools = tool_identity.engine_tool_hashes(fresh=True)
    validation = validate_fixtures(catalog)
    if validation["failures"]:
        raise display_exception(
            ClassificationError,
            'template.authority.comparison.fixtures',
            failures=owned_capture(validation['failures']),
        )
    saved_path = baseline or baseline_path(campaign)
    saved = load_baseline(saved_path) if saved_path else None
    pinned = read_campaign_catalog(campaign.root, campaign.raw) if campaign.raw.get("content_catalog_sha256") else None
    changes, assignment_changes, errors, captured = [], [], [], []
    rels = list(configuration._manifest_rels(campaign))
    if saved is not None and set(saved) != set(rels):
        raise display_exception(ClassificationError, 'template.authority.baseline.coverage')
    for classified in _classified(campaign, catalog, rels):
        rel = classified["rel"]
        try:
            if "problem" in classified:
                raise ClassificationError(classified["problem"])
            source_hash, source_text = classified["source_sha256"], classified.pop("text")
            ranges = classified["prose"]
            row = classified
            captured.append(row)
            if saved is not None:
                previous = saved[rel]
                if previous.get("source_sha256") != source_hash or "prose" not in previous:
                    raise display_exception(ClassificationError, 'template.authority.baseline.identity')
                before = previous["prose"]
            elif pinned is not None:
                with using_catalog(pinned):
                    old_tools = tool_identity.engine_tool_hashes()
                if any(old_tools[key] != campaign.raw.get(f"{key}_sha256") for key in old_tools):
                    raise display_exception(ClassificationError, 'template.authority.baseline.engine_changed')
                repaired, _ = repair_bytes(submission._source_path(campaign, rel).read_bytes())
                before = [[span.start, span.end] for span in parse_document(repaired, rel, catalog=pinned).prose_spans]
                previous = comparison_worker.classify(rel, campaign, pinned)
            else:
                raise display_exception(ClassificationError, 'template.authority.baseline.migration')
            removed, reopened = _difference(before, ranges), _difference(ranges, before)
            old_required = previous.get("required")
            if old_required is None:
                raise display_exception(ClassificationError, 'template.authority.baseline.assignments')
            if old_required != row["required"] or previous.get("authoring", []) != row["authoring"]:
                assignment_changes.append({"rel": rel, "previous_parts": len(old_required),
                                           "current_parts": len(row["required"]), "current_units": len(row["authoring"]),
                                           "added": _difference(row["required"], old_required),
                                           "removed": _difference(old_required, row["required"]),
                                           "grouping_changed": previous.get("authoring", []) != row["authoring"]})
            if removed or reopened:
                changes.append({"rel": rel, "protected": [{"start": start, "end": end,
                                 "line": source_text.count("\n", 0, start) + 1,
                                 "text": source_text[start:end]} for start, end in removed],
                                "reopened": [{"start": start, "end": end, "text": source_text[start:end]}
                                             for start, end in reopened]})
        except (ValueError, OSError) as exc:
            errors.append({"rel": rel, "problem": shown_error(exc)})
    with using_catalog(catalog):
        tools = tool_identity.engine_tool_hashes(fresh=True)
    if tools != starting_tools or sha256(config_path.read_bytes()).hexdigest() != config_digest:
        errors.append({"problem": "engine or campaign changed during comparison; repeat the preview"})
    authority = {"campaign_sha256": config_digest,
                 "source_manifest_sha256": campaign.raw["source_manifest_sha256"],
                 "catalog_sha256": catalog.digest, "tool_hashes": tools,
                 "baseline_sha256": sha256(saved_path.read_bytes()).hexdigest() if saved_path else None,
                 "source_hashes": [[row["rel"], row["source_sha256"]] for row in captured]}
    digest = sha256(json.dumps(authority, sort_keys=True).encode()).hexdigest()
    return {"status": "PREVIEW", "campaign": shown_path(config_path), "profile": catalog.profile,
            "catalog_sha256": catalog.digest, "preview_sha256": digest,
            "complete": not errors, "files": len(rels), "changed_files": len(changes),
            "changes": changes, "errors": errors, "authority": authority,
            "assignment_changed_files": len(assignment_changes), "assignment_changes": assignment_changes,
            "_ownership": captured, "_catalog": catalog}
