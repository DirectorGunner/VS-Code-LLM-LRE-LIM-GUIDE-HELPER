"""Validate the completion records of a campaign's finished author tasks, and project the campaign's status.

A finished author task's row in the campaign database holds its completion record and its accepted patches. A
record counts as a completion only while every check holds: its kind is the engine's or a shape the campaign
declares, its policy and tool pins are the campaign's current or superseded ones, its content catalog binding is
one the campaign recorded, its source and mojibake record match the source copy, and the working file it names
holds exactly the rendered bytes it pins. ``audit_completions`` sorts every record into valid and invalid, so one
damaged file never hides the others, and ``load_completion_catalog`` is the strict form that refuses on the first
invalid record.
"""

from __future__ import annotations

import json
import re
from hashlib import sha256
from pathlib import Path
from pathlib import PurePosixPath
from typing import Any
from typing import Iterable
from typing import Mapping
from kaizen_components.paths import shown_error
from kaizen_components.language_text import word
from .. import campaign_layout
from ..database import campaigns as campaign_rows
from ..database import tasks
from .configuration import AcceptedCompletion, Campaign, ENGINE_COMPLETION_KIND, PipelineError, SCHEMA_VERSION, _is_within, _manifest_rel_set, _manifest_rels, _normalise_rel, _plain_file, _required_hash
from .span_selection import _verification_policy
from ..verification.mojibake_repair import repair_bytes
from .submission import _source_path
from ..classification.catalog import active_catalog, using_catalog
from ..classification.authoring_units import authoring_units
from ..classification.ownership import source_view
from ..verification import fidelity_contract, fidelity_review


_COMPLETION_KEYS = {
    "schema_version",
    "kind",
    "state",
    "rel",
    "source_sha256",
    "mojibake_repaired",
    "policy_sha256",
    "patch_file_sha256",
    "patches_sha256",
    "review_sha256",
    "rendered_sha256",
    "rendered_bytes",
    "working_path",
    "tool_hashes",
}


_UNBOUND_POLICY_KEYS = _COMPLETION_KEYS - {"policy_sha256"}
_CONTENT_KEYS = {"content_catalog_sha256", "content_profile"}
# The verifier's review findings, rendered, present when the accepted file carries any.
_REVIEW_KEYS = {"review", "fidelity"}


def campaign_scope(campaign: Campaign) -> tuple[str, int]:
    """The campaign ID and shard number a loaded campaign's tasks carry in the campaign database."""

    return campaign_layout.campaign_id(campaign.root), campaign_layout.shard_of(campaign.root)


def _completion_shape(campaign: Campaign, value: Mapping[str, Any], label: str) -> AcceptedCompletion:
    """Return the declared shape governing this record, refusing an undeclared kind."""

    kind = value.get("kind")
    if kind == ENGINE_COMPLETION_KIND:
        return AcceptedCompletion(
            kind=ENGINE_COMPLETION_KIND,
            working_root=campaign.working_root,
            binds_policy=True,
            binds_tool_hashes=True,
        )
    shape = campaign.accepted_completions.get(kind) if isinstance(kind, str) else None
    if shape is None:
        raise PipelineError(f"{label} version, kind, or state is invalid")
    return shape


def _record_bytes(value: Mapping[str, Any]) -> bytes:
    return json.dumps(value, allow_nan=False, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def _completion_evidence(campaign: Campaign, task: tasks.Task, *, require_fidelity: bool = True) -> dict[str, Any]:
    """Check one finished task's completion record against the campaign and its files, and return its evidence."""

    label = f"completion record of {task.subject}"
    value = task.result
    if not isinstance(value, Mapping):
        raise PipelineError(f"{label} is absent")
    shape = _completion_shape(campaign, value, label)
    base_keys = _COMPLETION_KEYS if shape.binds_policy else _UNBOUND_POLICY_KEYS
    if set(value) - _REVIEW_KEYS not in (base_keys, base_keys | _CONTENT_KEYS):
        raise PipelineError(f"{label} has an invalid schema")
    if "review" in value and (
        not isinstance(value["review"], list) or not value["review"]
        or any(type(item) is not str or not item for item in value["review"])
    ):
        raise PipelineError(f"{label} review is invalid")
    _verification_policy(campaign)
    if value["schema_version"] != SCHEMA_VERSION or value["state"] != "completed":
        raise PipelineError(f"{label} version, kind, or state is invalid")
    canonical = _normalise_rel(value["rel"], campaign.skill)
    if canonical != _normalise_rel(task.subject, campaign.skill):
        raise PipelineError(f"{label} names another file: {canonical}")
    if canonical not in _manifest_rel_set(campaign):
        raise PipelineError(f"{label} names a file absent from the manifest")
    digest_fields = [
        "source_sha256",
        "patch_file_sha256",
        "patches_sha256",
        "rendered_sha256",
    ]
    if shape.binds_policy:
        digest_fields.append("policy_sha256")
    for field in digest_fields:
        item = value[field]
        if not isinstance(item, str) or re.fullmatch(r"[0-9a-f]{64}", item) is None:
            raise PipelineError(f"{label} {field} is invalid")
    if shape.binds_policy and value["policy_sha256"] != _required_hash(
        campaign.raw.get("policy_sha256"), label="policy_sha256"
    ):
        raise PipelineError(f"{label} policy hash drifted")
    review_sha256 = value["review_sha256"]
    if review_sha256 is not None and (
        not isinstance(review_sha256, str)
        or re.fullmatch(r"[0-9a-f]{64}", review_sha256) is None
    ):
        raise PipelineError(f"{label} review_sha256 is invalid")
    tool_hashes = value["tool_hashes"]
    if not isinstance(tool_hashes, Mapping) or not all(
        isinstance(name, str)
        and name
        and isinstance(digest, str)
        and re.fullmatch(r"[0-9a-f]{64}", digest) is not None
        for name, digest in tool_hashes.items()
    ):
        raise PipelineError(f"{label} tool hashes are invalid")
    if shape.binds_tool_hashes:
        # A record names the engine that produced it. The campaign accepts its current pins and
        # every superseded set it records, so an engine edit re-pins the campaign without
        # disowning the completions integrated before the edit.
        recorded = dict(tool_hashes)
        if recorded != dict(campaign.tool_hashes) and all(
            recorded != dict(former) for former in campaign.superseded_tool_hashes
        ):
            raise PipelineError(f"{label} tool hashes drifted")
    receipt_catalog = campaign.content_catalog or active_catalog()
    if _CONTENT_KEYS <= value.keys():
        from ..classification.snapshots import read_campaign_catalog

        binding = {"content_catalog_sha256": value["content_catalog_sha256"],
                   "content_profile": value["content_profile"],
                   "report_root": campaign.raw.get("report_root", "working/reports")}
        receipt_catalog = read_campaign_catalog(campaign.root, binding)
        # The current catalog was recorded with the pins the configuration holds. A replay load reports the running
        # engine's hashes as the campaign's when they drifted, and no completion was ever made with those.
        configured = {name: campaign.raw.get(f"{name}_sha256") for name in campaign.tool_hashes}
        identities = [*campaign.raw.get("content_catalog_history", ()), {
            "catalog_sha256": campaign.raw.get("content_catalog_sha256"),
            "profile": campaign.raw.get("content_profile"), "tool_hashes": configured,
        }]
        if not any(item.get("catalog_sha256") == value["content_catalog_sha256"]
                   and item.get("profile") == value["content_profile"]
                   and item.get("tool_hashes") == dict(tool_hashes) for item in identities):
            raise PipelineError("completion catalog and tool identities are not a recorded campaign binding")

    source_raw, repaired = repair_bytes(_source_path(campaign, canonical).read_bytes())
    if sha256(source_raw).hexdigest() != value["source_sha256"]:
        raise PipelineError(f"{label} source binding drifted")
    recorded_repair = value["mojibake_repaired"]
    if repaired != (recorded_repair is not None) or (
        recorded_repair is not None
        and (not isinstance(recorded_repair, str) or re.fullmatch(r"[0-9a-f]{64}", recorded_repair) is None)
    ):
        raise PipelineError(f"{label} mojibake record drifted")
    relative_parts = PurePosixPath(canonical).parts[1:]
    target = shape.working_root.joinpath(*relative_parts).resolve(strict=False)
    if not _is_within(target, shape.working_root):
        raise PipelineError(f"completion working path escapes root: {target}")
    if not isinstance(value["working_path"], str) or not value["working_path"]:
        raise PipelineError(f"{label} working_path is invalid")
    # A record's working path is relative to the campaign root. It may name a declared former home of this shape's
    # documents: the bytes are still read from the current root and bound by the rendered digest, so accepting the
    # former spelling moves nothing but the comparison.
    stored_target = (campaign.root / value["working_path"]).resolve(strict=False)
    if stored_target != target and all(
        stored_target != former.joinpath(*relative_parts).resolve(strict=False)
        for former in shape.superseded_working_roots
    ):
        raise PipelineError(f"{label} working path is not canonical")
    rendered = _plain_file(target, label=word('runtime.reprose_engine.campaign.answer.completed_document')).read_bytes()
    if (
        type(value["rendered_bytes"]) is not int
        or value["rendered_bytes"] != len(rendered)
        or value["rendered_sha256"] != sha256(rendered).hexdigest()
    ):
        raise PipelineError(f"{label} rendered binding drifted")
    fidelity_status = "source-identical" if rendered == source_raw else "unreviewed"
    if "fidelity" in value or (require_fidelity and rendered != source_raw
                               and fidelity_contract.INSTRUCTIONS in receipt_catalog.files):
        from ..markdown.document_api import parse_document

        try:
            with using_catalog(receipt_catalog), source_view(
                functional_path_patterns=_verification_policy(campaign).get("functional_path_patterns", ()),
            ):
                document = parse_document(source_raw, canonical)
                if "fidelity" in value or authoring_units(document, catalog=receipt_catalog):
                    fidelity_review.validate_receipt(
                        value.get("fidelity"), document, task.patches, rendered, receipt_catalog,
                    )
                    fidelity_status = "reviewed"
                else:
                    fidelity_status = "no-narrative-units"
        except fidelity_contract.FidelityUnavailable as exc:
            raise PipelineError(f"{label}: {exc}") from exc
    return {
        "rel": canonical,
        "task_id": task.task_id,
        "rendered_path": str(target),
        "sha256": sha256(_record_bytes(value)).hexdigest(),
        "record": dict(value),
        "patches": task.patches,
        "fidelity_status": fidelity_status,
    }


def _finished_tasks(
    campaign: Campaign, rels: Iterable[str] | None, database: Path | None
) -> list[tasks.Task]:
    campaign_id, shard = campaign_scope(campaign)
    finished = tasks.listing(campaign_id, shard=shard, kinds=("author",), states=("done",), path=database)
    if rels is None:
        return finished
    wanted = {_normalise_rel(rel, campaign.skill) for rel in rels}
    return [task for task in finished if _normalise_rel(task.subject, campaign.skill) in wanted]


def audit_completions(
    campaign: Campaign, rels: Iterable[str] | None = None, *, database: Path | None = None
) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    """Sort every finished author task of this campaign shard, or of the given files, into valid evidence and the
    reason each invalid record failed, keyed by file."""

    valid: dict[str, dict[str, Any]] = {}
    invalid: dict[str, str] = {}
    for task in _finished_tasks(campaign, None if rels is None else tuple(rels), database):
        try:
            evidence = _completion_evidence(campaign, task)
        except (OSError, PipelineError) as exc:
            invalid[task.subject] = shown_error(exc)
            continue
        valid[evidence["rel"]] = evidence
    return valid, invalid


def load_completion_catalog(
    campaign: Campaign,
    rels: Iterable[str] | None = None,
    *,
    database: Path | None = None,
    require_fidelity: bool = True,
) -> dict[str, dict[str, Any]]:
    """Every valid completion of this campaign shard, or of the given files, refusing on the first invalid record."""

    catalog: dict[str, dict[str, Any]] = {}
    for task in _finished_tasks(campaign, None if rels is None else tuple(rels), database):
        evidence = _completion_evidence(campaign, task, require_fidelity=require_fidelity)
        catalog[evidence["rel"]] = evidence
    return catalog


def _catalog_digest(catalog: Mapping[str, Mapping[str, Any]]) -> str:
    raw = json.dumps(
        catalog,
        allow_nan=False,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return sha256(raw).hexdigest()


def load_completion_catalog_snapshot(
    campaign: Campaign, rels: Iterable[str] | None = None, *, database: Path | None = None
) -> tuple[dict[str, dict[str, Any]], str]:
    """Read authenticated diagnostic evidence, retaining its semantic status, with a stability digest."""

    catalog = load_completion_catalog(
        campaign, None if rels is None else tuple(rels), database=database, require_fidelity=False,
    )
    return catalog, _catalog_digest(catalog)


def validate_completion_catalog_snapshot(
    campaign: Campaign,
    expected_digest: str,
    rels: Iterable[str] | None = None,
    *,
    database: Path | None = None,
) -> None:
    """Fail when a catalog snapshot changed during a read-only replay."""

    try:
        current = load_completion_catalog(
            campaign, None if rels is None else tuple(rels), database=database, require_fidelity=False,
        )
    except (OSError, PipelineError) as exc:
        raise PipelineError(
            f"completion evidence changed during read-only replay: {shown_error(exc)}"
        ) from exc
    if _catalog_digest(current) != expected_digest:
        raise PipelineError("completion evidence changed during read-only replay")


def status_campaign(campaign: Campaign, *, database: Path | None = None) -> dict[str, Any]:
    """This campaign shard's standing from the campaign database: its author task counts by state, the files set
    aside, and the campaign's stage."""

    campaign_id, shard = campaign_scope(campaign)
    row = campaign_rows.get(campaign_id, path=database)
    counts = tasks.counts(campaign_id, path=database)["by_shard"].get(shard, {}).get(
        "author", {state: 0 for state in tasks.STATES})
    set_aside = tasks.listing(campaign_id, shard=shard, kinds=("author",), states=("set_aside",), path=database)
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": "reprose-lean-status",
        "skill": campaign.skill,
        "campaign_id": campaign_id,
        "shard": shard,
        "registered": row is not None,
        "stage": None if row is None else row["stage"],
        "completed_count": counts.get("done", 0),
        "manifest_count": len(_manifest_rels(campaign)),
        "tasks": {state: counts.get(state, 0) for state in tasks.STATES},
        "set_aside": [task.subject for task in set_aside],
    }
