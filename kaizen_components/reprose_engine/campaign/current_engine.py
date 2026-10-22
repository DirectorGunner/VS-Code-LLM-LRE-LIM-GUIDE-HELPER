"""Continue an existing campaign with current engine authority and freshly adjudicated candidates."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter
from typing import Any, Mapping

from .. import campaign_authority, campaign_init, campaign_layout
from ..classification.catalog import active_catalog, load_catalog, using_catalog
from ..classification.snapshots import payload, relative_path
from ..conformance import identity
from ..database import campaign_adjustment, campaigns, records, tasks
from ..database.connection import decode, transaction
from . import configuration

PENDING = "current-engine-pending.json"


class EngineChanged(configuration.PipelineError):
    """Restart with the current engine before making another claim or accepting a candidate."""


def _engine_bytes() -> str:
    digest = sha256()
    root = Path(__file__).resolve().parents[1]
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.suffix in (".py", ".toml", ".txt", ".md") and "__pycache__" not in path.parts:
            digest.update(path.relative_to(root).as_posix().encode())
            digest.update(b"\0")
            digest.update(path.read_bytes())
            digest.update(b"\0")
    return digest.hexdigest()


_PROCESS_ENGINE = _engine_bytes()


def assert_current() -> None:
    if _engine_bytes() != _PROCESS_ENGINE:
        raise EngineChanged("Engine files changed during execution; restart this campaign with the current engine")


def _preserve_outputs(campaign: configuration.Campaign, rows: Any) -> None:
    for row in rows:
        result = decode(row["result"])
        if not isinstance(result, dict) or not result.get("working_path"):
            continue
        target = (campaign.root / result["working_path"]).resolve()
        if not target.is_relative_to(campaign.working_root.resolve()):
            raise configuration.PipelineError("Recorded working output escapes its campaign")
        if not target.is_file() or sha256(target.read_bytes()).hexdigest() != result.get("rendered_sha256"):
            raise configuration.PipelineError("Working output changed independently; preserve and reconcile the edit")
    from ..conformance import current_state
    from ..conformance.deployment import _staged
    from ..conformance.paths import artifacts
    folder = artifacts(campaign_layout.campaign_id(campaign.root))
    candidate = current_state._read(folder, "candidate")
    if candidate is not None:
        _staged(folder, candidate)


def _current(config: Path) -> configuration.Campaign:
    """Read current catalog files with this campaign's selected profile, independent of the session default."""

    raw = json.loads(config.read_bytes())
    catalog = active_catalog()
    profile = raw.get("content_profile", catalog.profile)
    if profile != catalog.profile:
        catalog = load_catalog(files=catalog.files, profile=profile)
    with using_catalog(catalog):
        return configuration.load_campaign_for_replay(config)


def _changed(campaign: configuration.Campaign) -> bool:
    catalog = campaign.content_catalog
    assert catalog is not None
    return (campaign.raw.get("engine_sha256") != _PROCESS_ENGINE
            or any(campaign.raw.get(name + "_sha256") != value for name, value in campaign.tool_hashes.items())
            or campaign.raw.get("content_catalog_sha256") != catalog.digest
            or (campaign.report_root / PENDING).exists())


def _prepare(campaign: configuration.Campaign) -> bytes:
    """Retain the current snapshot and return the configuration bytes to install within the transaction."""

    catalog = campaign.content_catalog
    assert catalog is not None
    snapshot = campaign.report_root / relative_path(catalog.digest)
    snapshot.parent.mkdir(parents=True, exist_ok=True)
    expected = campaign_init._canonical_json(payload(catalog))
    if snapshot.exists() and snapshot.read_bytes() != expected:
        raise configuration.PipelineError("Current catalog snapshot was independently edited")
    if not snapshot.exists():
        campaign_init._write_new(snapshot, expected)
    raw = dict(campaign.raw)
    for key in ("content_catalog_history", "content_baseline_sha256", "superseded_tool_hashes"):
        raw.pop(key, None)
    raw.update({name + "_sha256": value for name, value in campaign.tool_hashes.items()})
    raw.update(content_catalog_sha256=catalog.digest, content_profile=catalog.profile, engine_sha256=_PROCESS_ENGINE)
    return campaign_init._canonical_json(raw)


def adjust(root: Path, *, database: Path | None = None) -> dict[str, Any]:
    """Adjust all shards of one existing campaign together; retain markers until every current binding commits."""

    started = perf_counter()
    assert_current()
    identifier = campaign_layout.campaign_id(campaign_layout.config_for(root).parent)
    registered = campaigns.get(identifier, path=database)
    if registered is None:
        raise tasks.TaskRefused("The campaign is not registered", "unknown", {"campaign_id": identifier})
    configs = campaign_layout.config_paths(identifier, registered["shards"])
    with campaign_authority.lock(campaign_layout.pair_for(identifier).work_folder):
        members = [_current(config) for config in configs]
        if not any(_changed(member) for member in members):
            return {"adjusted": False, "seconds": round(perf_counter() - started, 6)}
        originals = {member.config_path: member.config_path.read_bytes() for member in members}
        replaced: list[Path] = []
        pending = [member.report_root / PENDING for member in members]
        try:
            with transaction(database) as connection:
                rows = campaign_adjustment.guarded_rows(connection, identifier)
                for member in members:
                    shard = campaign_layout.shard_of(member.root)
                    _preserve_outputs(member, [row for row in rows if row["shard"] == shard])
                values = [_prepare(member) for member in members]
                for marker in pending:
                    marker.write_text(json.dumps({"implementation": identity.current()}),
                                      encoding="utf-8", newline="\n")
                result = campaign_adjustment.invalidate(connection, identifier, rows, identity.current())
                for member, value in zip(members, values):
                    campaign_init._replace_file(member.config_path, value)
                    replaced.append(member.config_path)
                    configuration.load_campaign(member.config_path)
                assert_current()
                result.update(adjusted=True, shards=len(members), seconds=round(perf_counter() - started, 6))
                records.add_event(connection, identifier, "campaign-adjustment-measured", result)
        except BaseException as error:
            for config in reversed(replaced):
                try:
                    campaign_init._replace_file(config, originals[config])
                except BaseException as recovery:
                    error.add_note(f"Configuration rollback failed for {config}: {recovery}; pending markers retained")
            raise
        for marker in pending:
            marker.unlink()
    return result


def load(root: Path, *, database: Path | None = None) -> configuration.Campaign:
    adjust(root, database=database)
    return configuration.load_campaign(root)


def saved_patches(record: Any, packet: Mapping[str, Any]) -> list[dict[str, Any]] | None:
    """A full current-span candidate can skip author inference, but must still pass current checks and review."""

    if not isinstance(record.detail, Mapping) or not record.detail.get("current_engine"):
        return None
    patches = record.patches
    if not isinstance(patches, list) or any(not isinstance(item, dict) for item in patches):
        return None
    expected = [item["span_id"] for item in packet["spans"]]
    found = [item.get("span_id") for item in patches]
    if any(not isinstance(value, str) for value in found):
        return None
    if len(found) != len(expected) or set(found) != set(expected):
        return None
    return patches
