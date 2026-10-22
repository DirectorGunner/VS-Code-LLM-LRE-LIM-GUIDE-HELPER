"""Bounded skill_context implementation functions."""

from __future__ import annotations

from typing import Any

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word, flag as language_flag

from ..skill_context_support import (
    KaizenDenied,
    new_id,
    now,
    utc_text_hash,
    write_tx,
)
from ..paths import DATA_ROOT
from ..skill_management.links import link_parity
from .planning import (
    _plan,
    _read_current_rows,
    _require_context_tables,
    _verify_current_integrity,
)
def context_sync(args: Any) -> dict[str, Any]:
    """Build a read-only plan, or atomically apply that exact recomputed plan."""
    action = str(getattr(args, "action", None) or "plan").strip().lower()
    if action not in {"plan", "apply"}:
        raise KaizenDenied(
            "DENIED_SKILL_CONTEXT_ACTION_INVALID",
            {"action": action, "allowed": ["plan", "apply"], "required_action": word('runtime.manage.adapters.skills.sync_action',
                field_action=word('field.action'), value_plan=word('choice.plan_action.plan'),
                value_apply=word('choice.plan_action.apply'), flag_input_json=language_flag('--input_json'))},
            exit_code=2,
        )
    plan, _root = _plan(args)
    public_plan = {key: value for key, value in plan.items() if key != "records"}
    parity = link_parity(DATA_ROOT, plan["hosts"])
    if action == "plan":
        return {"status": "OK", "action": "plan", **public_plan, "link_parity": parity, "writes": 0}

    confirmed = str(getattr(args, "confirm_plan", None) or "").strip().lower()
    if not confirmed:
        raise KaizenDenied(
            "DENIED_SKILL_CONTEXT_CONFIRM_REQUIRED",
            {
                "plan_sha256": plan["plan_sha256"],
                "required_action": word('runtime.manage.adapters.skills.sync_confirm',
                    value_apply=word('choice.plan_action.apply'), field_confirm_plan=word('field.confirm_plan'),
                    flag_input_json=language_flag('--input_json')),
            },
            exit_code=2,
        )
    if confirmed != plan["plan_sha256"]:
        raise KaizenDenied(
            "DENIED_SKILL_CONTEXT_PLAN_MISMATCH",
            {
                "confirmed_plan_sha256": confirmed,
                "observed_plan_sha256": plan["plan_sha256"],
                "required_action": word('runtime.manage.adapters.skills.sync_mismatch'),
            },
            exit_code=2,
        )

    _require_context_tables()

    sync_id = new_id("sks")
    created = now()
    records = plan["records"]

    def persist(conn: Any, _attempt: int) -> dict[str, Any]:
        current_sync, current_contexts, current_surfaces = _read_current_rows(conn)
        current_integrity_ok = True
        try:
            _verify_current_integrity(current_sync, current_contexts, current_surfaces)
        except KaizenDenied as error:
            if error.code != "DENIED_SKILL_CONTEXT_INTEGRITY":
                raise
            current_integrity_ok = False
        if (
            current_integrity_ok
            and current_sync
            and current_sync[4] == plan["plan_sha256"]
            and current_sync[5] == plan["inventory_hash"]
        ):
            return {
                "sync_id": current_sync[0],
                "no_op": True,
                "changes": {"added": 0, "updated": 0, "retired": 0},
            }
        old_rows = {row[1]: row[-1] for row in current_contexts}
        conn.execute("UPDATE skill_context_syncs SET is_current = 0 WHERE is_current = 1")
        sync_hash = utc_text_hash(
            {
                "status": "complete",
                "plan_hash": plan["plan_sha256"],
                "inventory_hash": plan["inventory_hash"],
                "skill_count": plan["skill_count"],
                "surface_count": plan["surface_count"],
                "hosts": plan["hosts"],
            }
        )
        conn.execute(
            "INSERT INTO skill_context_syncs "
            "(id, created_at, completed_at, status, plan_hash, inventory_hash, skill_count, surface_count, "
            "hosts_json, is_current, summary, content_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                sync_id,
                created,
                created,
                "complete",
                plan["plan_sha256"],
                plan["inventory_hash"],
                plan["skill_count"],
                plan["surface_count"],
                json_text(plan["hosts"], separators=(",", ":")),
                1,
                "Validated skill context snapshot applied.",
                sync_hash,
            ),
        )
        current_hashes: dict[str, str] = {}
        for record in records:
            context_id = new_id("skc")
            current_hashes[record["name"]] = record["content_hash"]
            conn.execute(
                "INSERT INTO skill_contexts "
                "(id, sync_id, skill_name, description, skill_md_relpath, skill_sha256, "
                "package_sha256, validation_status, validation_errors_json, publication_status, "
                "publication_reason, content_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    context_id,
                    sync_id,
                    record["name"],
                    record["description"],
                    record["skill_md_relpath"],
                    record["skill_sha256"],
                    record["package_sha256"],
                    record["validation_status"],
                    json_text(record["validation_errors"], separators=(",", ":")),
                    record["publication_status"],
                    record["publication_reason"],
                    record["content_hash"],
                ),
            )
            for surface in record["surfaces"]:
                conn.execute(
                    "INSERT INTO skill_context_surfaces "
                    "(id, context_id, host, surface_relpath, path_kind, validation_status, "
                    "content_hash) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        new_id("sksf"),
                        context_id,
                        surface["host"],
                        surface["surface_relpath"],
                        surface["path_kind"],
                        surface["validation_status"],
                        surface["content_hash"],
                    ),
                )

        changes = {
            "added": sorted(set(current_hashes) - set(old_rows), key=str.casefold),
            "updated": sorted(
                (name for name in set(current_hashes) & set(old_rows) if current_hashes[name] != old_rows[name]),
                key=str.casefold,
            ),
            "retired": sorted(set(old_rows) - set(current_hashes), key=str.casefold),
        }
        events = [(kind, name, {}) for kind, names in changes.items() for name in names]
        events.append(("snapshot_applied", None, {key: len(value) for key, value in changes.items()}))
        for event_type, skill_name, payload in events:
            payload_text = json_text(payload, sort_keys=True, separators=(",", ":"))
            summary = f"Skill context {event_type.replace('_', ' ')}."
            conn.execute(
                "INSERT INTO skill_context_events "
                "(id, sync_id, created_at, event_type, skill_name, summary, payload_json, content_hash) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    new_id("ske"),
                    sync_id,
                    created,
                    event_type,
                    skill_name,
                    summary,
                    payload_text,
                    utc_text_hash(
                        {"sync_id": sync_id, "event_type": event_type, "skill_name": skill_name, "payload": payload}
                    ),
                ),
            )
        return {
            "sync_id": sync_id,
            "no_op": False,
            "changes": {key: len(value) for key, value in changes.items()},
        }

    outcome = write_tx(persist)
    return {
        "status": "OK",
        "action": "apply",
        "sync_id": outcome["sync_id"],
        "plan_sha256": plan["plan_sha256"],
        "inventory_hash": plan["inventory_hash"],
        "skill_count": plan["skill_count"],
        "surface_count": plan["surface_count"],
        "link_parity": parity,
        "no_op": outcome["no_op"],
        "changes": outcome["changes"],
    }


