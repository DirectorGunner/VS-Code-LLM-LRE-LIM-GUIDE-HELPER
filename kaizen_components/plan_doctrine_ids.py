"""The rules and definitions a plan or research record follows: admission, lookup, and display of doctrine_ids."""

from __future__ import annotations

import json
from typing import Any

from kaizen_components.json_text import json_text
from kaizen_components.denials import KaizenDenied
from kaizen_components.language_text import command, flag, word


def requested_ids(payload: dict[str, Any], *, required: bool) -> list[str] | None:
    """The ids a payload names, each once in the order named. A revision that omits the field answers None,
    which keeps the stored list; a creation that omits it, and an empty list anywhere, is refused."""

    if "doctrine_ids" not in payload and not required:
        return None
    raw = payload.get("doctrine_ids")
    if raw is None or raw == []:
        raise KaizenDenied(
            "DENIED_REQUIRED_FIELDS",
            {"fields": ["doctrine_ids"],
             "required_action": word("runtime.scope.plan.doctrine_ids_required",
                                     command_manage_rules_search=command("manage", "rules", "search"),
                                     command_manage_definitions_search=command("manage", "definitions", "search"))},
            exit_code=2,
        )
    if not isinstance(raw, list) or not all(isinstance(item, str) and item.strip() for item in raw):
        raise KaizenDenied(
            "DENIED_FIELD_VALUE",
            {"field": "doctrine_ids", "expected": word('runtime.core.answer.array_nonblank_ids'),
             "required_action": word("runtime.scope.plan.doctrine_ids_shape", flag_permids=flag("--permids"))},
            exit_code=2,
        )
    return list(dict.fromkeys(item.strip() for item in raw))


def flag_ids(value: str, *, has_file: bool) -> dict[str, Any]:
    """The payload of the flag form: the comma-separated list alone, refused beside a JSON file."""

    if has_file:
        raise KaizenDenied(
            "DENIED_PAYLOAD_CHANNEL_CONFLICT",
            {"required_action": word("runtime.scope.plan.doctrine_ids_channel",
                                     flag_doctrine_ids=flag("--doctrine_ids"), flag_input_json=flag("--input_json"))},
            exit_code=2,
        )
    return {"doctrine_ids": [item.strip() for item in str(value).split(",") if item.strip()]}


def stored_pairs(conn: Any, ids: list[str], *, permids: bool = False) -> str:
    """The stored value for the named ids: each display id paired with the permanent id of its published rule
    or definition, as both stand now. An id that matches no published item is refused."""

    match = "e.id=?" if permids else "json_extract(r.placement_json,'$.display_id')=?"
    pairs = []
    for item in ids:
        row = conn.execute(
            "SELECT json_extract(r.placement_json,'$.display_id'),e.id FROM doctrine_entity e "
            f"JOIN doctrine_revision r ON r.id=e.published_revision_id WHERE {match}", (item,),
        ).fetchone()
        if row is None:
            raise KaizenDenied(
                "DENIED_RECORD_NOT_FOUND",
                {"id": item, "table": "doctrine_entity", "field": "doctrine_ids",
                 "required_action": word("runtime.scope.plan.doctrine_id_unknown", id=item,
                                         command_manage_rules_search=command("manage", "rules", "search"),
                                         command_manage_definitions_search=command("manage", "definitions", "search"))},
                exit_code=1,
            )
        pairs.append({"display_id": row[0], "entity_id": row[1]})
    return json_text(pairs, separators=(",", ":"))


def shown_ids(stored: str | None, *, permids: bool = False) -> list[str]:
    """The stored ids as stored: display ids, or permanent ids with permids; an empty list when none is recorded."""

    key = "entity_id" if permids else "display_id"
    return [pair[key] for pair in json.loads(stored)] if stored else []


__all__ = ["flag_ids", "requested_ids", "shown_ids", "stored_pairs"]
