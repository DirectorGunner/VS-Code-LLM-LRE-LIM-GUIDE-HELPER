"""Register, name, list, stage, approve and remove the campaigns of the campaign database.

A campaign's row holds its name, skill, shard count, stage and the owner's approval of its candidate. Its two
folders derive from its ID (``campaign_layout.pair_for``), so no row stores a path. Registering inserts the row
and one ready author task per manifest file in one transaction. Only campaign creation and the one-time
conversion register campaigns, and a controller cannot join a campaign without a row.

Listing unions the registered campaigns with the campaign-files folders discovery finds below the declared roots,
so a campaign folder without a row is still listed, marked unregistered. A registered campaign whose campaign.json
has since vanished stays listed and is marked missing, because silently dropping it would make deletion
indistinguishable from never having existed.

Each function runs one transaction, or runs inside the caller's when it takes a connection, and the statements it
runs are written in its body.
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from kaizen_components.message_display import Capture, Message, capture as owned_capture, text as owned_text

from ... import paths
from ...workspace_allocation import WorkContainmentError
from .. import campaign_layout, discovery_roots
from . import controllers, records, tasks, units
from .connection import DatabaseError, decode, encode, now, reading, transaction

STAGES = ("authoring", "conforming", "review", "deploying", "complete")


class CampaignRefused(DatabaseError):
    """A campaign operation was refused. ``reason`` names why and ``detail`` holds the facts behind it.

    Reasons: identifier, name, registered, unregistered, shard, subject, live, unfinished, stage and approval.
    """

    def __init__(self, message: str, reason: str, detail: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.reason = reason
        self.detail = dict(detail or {})


def _identifier(campaign_id: object) -> str:
    try:
        return campaign_layout.pair_for(campaign_id).campaign_id
    except campaign_layout.CampaignLayoutError as exc:
        raise CampaignRefused(f"{campaign_id!r} is not a campaign ID", "identifier",
                              {"campaign_id": campaign_id}) from exc


def _shown_time(stamp: float | None) -> str:
    if stamp is None:
        return ""
    return datetime.fromtimestamp(stamp, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _campaign(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "campaign_id": row["campaign_id"], "name": row["name"], "skill": row["skill"], "shards": row["shards"],
        "stage": row["stage"], "approval": decode(row["approval"]), "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _row(connection: sqlite3.Connection, campaign_id: str) -> sqlite3.Row:
    row = connection.execute("SELECT * FROM campaigns WHERE campaign_id = ?", (campaign_id,)).fetchone()
    if row is None:
        raise CampaignRefused(f"campaign {campaign_id} is not registered", "unregistered", {"campaign_id": campaign_id})
    return row


def register(
    campaign_id: str, name: str, skill: str, shards: int | None, files: Iterable[tuple[int, str, str | None]], *,
    created_at: float | None = None, path: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Register one campaign and one ready author task per manifest file, in one transaction.

    ``files`` lists (shard, path below the campaign root, sha256 of the source bytes) in manifest order within each
    shard, and each task's position is its place in that order. A campaign without shards puts every file in shard
    0. A registered ID, a shard outside the campaign, or a path listed twice in one shard refuses, and nothing is
    written.
    """

    identifier = _identifier(campaign_id)
    if not isinstance(name, str) or not name or not isinstance(skill, str):
        raise CampaignRefused(f"campaign {identifier} needs a name and a skill", "name", {"campaign_id": identifier})
    if shards is not None and (type(shards) is not int or shards < 1):
        raise CampaignRefused(f"campaign {identifier} has shard count {shards!r}", "shard", {"shards": shards})
    rows: list[tuple[int, str, int, str | None]] = []
    positions: dict[int, int] = {}
    seen: set[tuple[int, str]] = set()
    for shard, subject, digest in files:
        if type(shard) is not int or not 0 <= shard < (shards or 1):
            raise CampaignRefused(f"campaign {identifier} has no shard {shard!r}", "shard", {"shard": shard})
        if not isinstance(subject, str) or not subject:
            raise CampaignRefused(f"campaign {identifier} lists an empty file path", "subject", {"shard": shard})
        if (shard, subject) in seen:
            raise CampaignRefused(f"campaign {identifier} lists {subject} twice in shard {shard}", "subject",
                                  {"shard": shard, "subject": subject})
        seen.add((shard, subject))
        position = positions.get(shard, 0)
        positions[shard] = position + 1
        rows.append((shard, subject, position, digest))
    stamp = now() if created_at is None else float(created_at)
    with transaction(path) as connection:
        if connection.execute("SELECT 1 FROM campaigns WHERE campaign_id = ?", (identifier,)).fetchone():
            raise CampaignRefused(f"campaign {identifier} is already registered", "registered",
                                  {"campaign_id": identifier})
        connection.execute(
            "INSERT INTO campaigns (campaign_id, name, skill, shards, stage, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'authoring', ?, ?)",
            (identifier, name, skill, shards, stamp, stamp),
        )
        tasks.insert(connection, identifier, "author", rows)
        records.add_event(connection, identifier, "campaign-registered",
                          {"name": name, "skill": skill, "shards": shards, "tasks": len(rows)}, at=stamp)
    return {"campaign_id": identifier, "name": name, "skill": skill, "shards": shards, "stage": "authoring",
            "tasks": len(rows)}


def rename(campaign_id: str, name: str, *, path: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    """Rename one registered campaign. Its ID, folders and files keep their bytes."""

    identifier = _identifier(campaign_id)
    if not isinstance(name, str) or not name:
        raise CampaignRefused(f"campaign {identifier} needs a name", "name", {"campaign_id": identifier})
    with transaction(path) as connection:
        previous = _row(connection, identifier)["name"]
        connection.execute("UPDATE campaigns SET name = ?, updated_at = ? WHERE campaign_id = ?",
                           (name, now(), identifier))
        records.add_event(connection, identifier, "campaign-renamed", {"name": name, "previous_name": previous})
    return {"campaign_id": identifier, "name": name, "previous_name": previous}


def _refuse_live(connection: sqlite3.Connection, identifier: str, stale_seconds: float | None, action: str) -> None:
    live = controllers.live_rows(connection, campaign_id=identifier, stale_seconds=stale_seconds)
    if live:
        names = [row["controller_id"] for row in live]
        raise CampaignRefused(f"campaign {identifier} cannot be {action} while {len(names)} controller(s) are live: "
                              f"{', '.join(names)}", "live", {"campaign_id": identifier, "controllers": names})


def delete(
    campaign_id: str, *, stale_seconds: float | None = None, path: str | os.PathLike[str] | None = None
) -> dict[str, Any]:
    """Delete one campaign's row and every row that belongs to it. Refused while one of its controllers is live."""

    identifier = _identifier(campaign_id)
    with transaction(path) as connection:
        row = _row(connection, identifier)
        _refuse_live(connection, identifier, stale_seconds, "deleted")
        removed = connection.execute("SELECT count(*) FROM tasks WHERE campaign_id = ?", (identifier,)).fetchone()[0]
        connection.execute("DELETE FROM campaigns WHERE campaign_id = ?", (identifier,))
    return {"campaign_id": identifier, "name": row["name"], "tasks_removed": removed}


def purge(
    campaign_id: str, *, stale_seconds: float | None = None, path: str | os.PathLike[str] | None = None
) -> dict[str, Any]:
    """Delete one finished campaign's rows. Refused while one of its controllers is live, or while any of its tasks
    is neither done nor skipped. Nothing is purged automatically."""

    identifier = _identifier(campaign_id)
    with transaction(path) as connection:
        row = _row(connection, identifier)
        _refuse_live(connection, identifier, stale_seconds, "purged")
        unfinished = dict(connection.execute(
            "SELECT state, count(*) FROM tasks WHERE campaign_id = ? AND state NOT IN ('done', 'skipped') "
            "GROUP BY state", (identifier,)).fetchall())
        if unfinished:
            raise CampaignRefused(
                f"campaign {identifier} has {sum(unfinished.values())} unfinished task(s) and cannot be purged",
                "unfinished", {"campaign_id": identifier, "unfinished": unfinished},
            )
        removed = connection.execute("SELECT count(*) FROM tasks WHERE campaign_id = ?", (identifier,)).fetchone()[0]
        connection.execute("DELETE FROM campaigns WHERE campaign_id = ?", (identifier,))
    return {"campaign_id": identifier, "name": row["name"], "tasks_removed": removed}


def get(campaign_id: str, *, path: str | os.PathLike[str] | None = None) -> dict[str, Any] | None:
    """One registered campaign's row, or None."""

    with reading(path) as connection:
        row = connection.execute("SELECT * FROM campaigns WHERE campaign_id = ?", (campaign_id,)).fetchone()
    return None if row is None else _campaign(row)


def registered(*, path: str | os.PathLike[str] | None = None) -> dict[str, dict[str, Any]]:
    """Every registered campaign's row, keyed by ID."""

    with reading(path) as connection:
        rows = connection.execute("SELECT * FROM campaigns ORDER BY campaign_id").fetchall()
    return {row["campaign_id"]: _campaign(row) for row in rows}


def name_of(campaign_id: str, *, path: str | os.PathLike[str] | None = None) -> str:
    """The registered name of one campaign, or an empty string when no row names it."""

    row = get(campaign_id, path=path)
    return "" if row is None else str(row["name"])


def set_stage(connection: sqlite3.Connection, campaign_id: str, stage: str) -> None:
    """Move one campaign to a stage inside the caller's transaction, recording the change as an event."""

    if stage not in STAGES:
        raise CampaignRefused(f"{stage!r} is not a campaign stage", "stage", {"stage": stage})
    previous = _row(connection, campaign_id)["stage"]
    if previous == stage:
        return
    connection.execute("UPDATE campaigns SET stage = ?, updated_at = ? WHERE campaign_id = ?",
                       (stage, now(), campaign_id))
    records.add_event(connection, campaign_id, "stage-changed", {"stage": stage, "previous_stage": previous})


def record_approval(
    connection: sqlite3.Connection, campaign_id: str, approval: dict[str, Any] | None
) -> dict[str, Any]:
    """Record, or with None clear, the owner's approval of one campaign's candidate inside the caller's transaction,
    recording it as an event, so the deploy tasks it approves and the stage change commit with it. Returns the
    campaign's row after the change."""

    identifier = _identifier(campaign_id)
    if approval is not None and not isinstance(approval, dict):
        raise CampaignRefused(f"campaign {identifier} approval must be an object", "approval",
                              {"campaign_id": identifier})
    _row(connection, identifier)
    connection.execute("UPDATE campaigns SET approval = ?, updated_at = ? WHERE campaign_id = ?",
                       (encode(approval), now(), identifier))
    records.add_event(connection, identifier, "approval-recorded" if approval is not None else "approval-cleared",
                      approval)
    return _campaign(_row(connection, identifier))


def approve(
    campaign_id: str, approval: dict[str, Any] | None, *, path: str | os.PathLike[str] | None = None
) -> dict[str, Any]:
    """Record, or with None clear, the owner's approval of one campaign's candidate in its own transaction."""

    with transaction(path) as connection:
        return record_approval(connection, campaign_id, approval)


def _declared_skill(marker: Path) -> str:
    try:
        raw = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        return ""
    return str(raw.get("skill") or "") if isinstance(raw, dict) else ""


def _permission_warning(path: Path, operation: str, error: PermissionError) -> Message:
    path_value = owned_capture(path).canonical
    operation_value = owned_capture(operation).canonical
    error_value = owned_capture(error)
    operation_message = None
    if operation_value == "inspect entry":
        operation_message = owned_text('discovery.operation.inspect_entry')
    elif operation_value == "open directory":
        operation_message = owned_text('discovery.operation.open_directory')
    clean = lambda value: "".join(char if char.isprintable() else "?" for char in value)
    return owned_text(
        'discovery.warning.excluded', path=Capture(clean(path_value)),
        operation=Capture(clean(operation_value), operation_message),
        error=Capture(clean(error_value.canonical), error_value.message),
    )


def _discovered(warnings: list[str] | None, warning_messages: dict[int, Message] | None) -> dict[str, str]:
    """The ID and declared skill of every campaign-files folder a declared discovery root reaches."""

    found: dict[str, str] = {}
    declared = discovery_roots.load()

    def denied(path: Path, operation: str, error: PermissionError) -> None:
        assert warnings is not None  # discovery is handed this callback only with a warnings list
        message = _permission_warning(path, operation, error)
        warnings.append(message.canonical)
        if warning_messages is not None:
            warning_messages[len(warnings) - 1] = message

    for root in declared.campaign_roots:
        for marker in discovery_roots.marker_paths(
            root, discovery_roots.CAMPAIGN_MARKER,
            **({"on_permission_denied": denied} if warnings is not None else {}),
        ):
            try:
                folder = campaign_layout.require_campaign_folder(marker.parent)
            except WorkContainmentError:
                continue
            found.setdefault(campaign_layout.campaign_id(folder), _declared_skill(marker))
    return found


def known(
    *, path: str | os.PathLike[str] | None = None, warnings: list[str] | None = None,
    warning_messages: dict[int, Message] | None = None,
) -> list[dict[str, Any]]:
    """Every known campaign, sorted by ID: each registered one and each other one discovery finds.

    Each entry holds the ID, the name, the skill, both folders in their stored form, when the campaign was created,
    whether it is registered, whether a registered campaign's campaign.json is missing, its stage, and its task
    counts by state.
    """

    with reading(path) as connection:
        rows = {row["campaign_id"]: row for row in connection.execute("SELECT * FROM campaigns")}
        counts: dict[str, dict[str, int]] = {}
        for identifier, state, count in connection.execute(
                "SELECT campaign_id, state, count(*) FROM tasks GROUP BY campaign_id, state"):
            counts.setdefault(identifier, {})[state] = count
        judged: dict[str, dict[str, int]] = {}
        for identifier, state, count in connection.execute(
                "SELECT campaign_id, state, count(*) FROM units GROUP BY campaign_id, state"):
            judged.setdefault(identifier, {})[state] = count
        in_pass_two: dict[str, int] = {}
        for identifier, count in connection.execute(
                "SELECT campaign_id, count(*) FROM tasks WHERE kind = 'author' AND json_extract(detail, '$.pass') = ? "
                "GROUP BY campaign_id", (units.PASS_TWO,)):
            in_pass_two[identifier] = count
    found = _discovered(warnings, warning_messages)
    entries: list[dict[str, Any]] = []
    for identifier in sorted(set(rows) | set(found)):
        try:
            pair = campaign_layout.pair_for(identifier)
        except campaign_layout.CampaignLayoutError:
            continue
        row = rows.get(identifier)
        entry: dict[str, Any] = {
            "id": identifier, "name": "", "skill": found.get(identifier, ""),
            "campaign_folder": paths.stored_path(pair.campaign_folder),
            "work_folder": paths.stored_path(pair.work_folder),
            "created": "", "registered": row is not None, "missing": False, "stage": "",
            "tasks": {state: 0 for state in tasks.STATES},
            "units": {state: 0 for state in units.STATES}, "pass_two_files": 0,
        }
        if row is not None:
            entry.update(
                name=str(row["name"]), skill=str(row["skill"]), created=_shown_time(row["created_at"]),
                missing=not all(config.is_file() for config in campaign_layout.config_paths(identifier, row["shards"])),
                stage=str(row["stage"]),
                tasks={state: counts.get(identifier, {}).get(state, 0) for state in tasks.STATES},
                units={state: judged.get(identifier, {}).get(state, 0) for state in units.STATES},
                pass_two_files=in_pass_two.get(identifier, 0),
            )
        entries.append(entry)
    return entries


def search(
    terms: Iterable[str], *, path: str | os.PathLike[str] | None = None, warnings: list[str] | None = None,
    warning_messages: dict[int, Message] | None = None,
) -> list[dict[str, Any]]:
    """The known campaigns every term matches, case-insensitively, in the ID, the name or the skill."""

    folded = [term.casefold() for term in terms if term]
    return [
        entry for entry in known(path=path, warnings=warnings, warning_messages=warning_messages)
        if all(term in " ".join((entry["id"], entry["name"], entry["skill"])).casefold() for term in folded)
    ]


__all__ = (
    "STAGES",
    "CampaignRefused",
    "approve",
    "delete",
    "get",
    "known",
    "name_of",
    "purge",
    "register",
    "registered",
    "rename",
    "search",
    "set_stage",
)
