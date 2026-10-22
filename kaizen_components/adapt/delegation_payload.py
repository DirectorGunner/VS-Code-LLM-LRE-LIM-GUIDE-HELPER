"""Validate delegation inputs and assemble bounded progressive-disclosure bodies."""

from __future__ import annotations

import json
from typing import Any

from kaizen_components.configuration_settings import integer
from kaizen_components.denials import KaizenDenied
from kaizen_components.delegation_text import TEXT, message
from kaizen_components.hashing import character_count, validate_character_limit, validate_summary
from kaizen_components.planning_support import reject_unknown, require_all, required_text


_RESERVED = frozenset({
    "task_ids", "source_manifest", "design_specs", "metadata", "delegation", "request_id", "target_id",
})



def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def packet_input(payload: dict[str, Any], *, preparing: bool) -> dict[str, Any]:
    """Separate caller metadata from generated fields before resolving any records."""
    allowed = {"title", "summary", "body", "payload_json"}
    if preparing:
        allowed.add("task_ids")
    reject_unknown(payload, allowed)
    require_all(payload, "title", "summary", "body")
    fields: dict[str, Any] = {key: required_text(payload, key) for key in ("title", "summary", "body")}
    validate_summary(fields["summary"])
    validate_character_limit("title", fields["title"], limit=integer("record_text.delegation_title_character_limit"))
    metadata = payload.get("payload_json", {})
    if not isinstance(metadata, dict):
        raise KaizenDenied("DENIED_PAYLOAD_TYPE", {
            "field": "payload_json", "required_action": message("payload_object"),
        }, exit_code=2)
    collisions = sorted(_RESERVED.intersection(metadata))
    if collisions:
        raise KaizenDenied("DENIED_DELEGATION_RESERVED_FIELDS", {
            "fields": collisions,
            "required_action": message("reserved_fields"),
        }, exit_code=2)
    try:
        fields["metadata"] = json.loads(canonical(metadata))
    except (TypeError, ValueError) as error:
        raise KaizenDenied("DENIED_PAYLOAD_JSON_INVALID", {
            "required_action": message("finite_metadata"),
        }, exit_code=2) from error
    if preparing:
        from kaizen_components.delegation_review import validate_request_verification

        validate_request_verification(fields["metadata"])
    if "task_ids" in payload:
        selected = payload["task_ids"]
        if (not isinstance(selected, list) or not selected
                or any(not isinstance(item, str) or not item.strip() for item in selected)
                or len({item.strip() for item in selected}) != len(selected)):
            raise KaizenDenied("DENIED_DELEGATION_TASK_SELECTION", {
                "required_action": message("task_selection"),
            }, exit_code=2)
        fields["task_ids"] = [item.strip() for item in selected]
    return fields


def validate_body(body: str) -> None:
    """Apply the delegation bound without invoking generic record-body splitting."""
    limit = integer("delegation.body_character_limit")
    characters = character_count(body)
    if characters > limit:
        raise KaizenDenied("DENIED_DELEGATION_BODY_CHARACTER_LIMIT", {
            "characters": characters, "limit": limit,
            "required_action": message("body_limit"),
        }, exit_code=2)


def assemble_body(assignment: str, sources: dict[str, Any]) -> str:
    parts = [assignment]
    if sources["task_ids"]:
        parts.append(TEXT["task_selection"] + " " + ", ".join(sources["task_ids"]))
    if sources["target_kind"] == "program":
        parts.append(TEXT["members"])
        for member in sources["plans"]:
            spec = member["specification"]
            parts.append(
                f"{member['execution_order']}. {member['plan_id']} ({TEXT['revision']} "
                f"{member['plan_revision_id']}): [{TEXT['core']}](<{spec['core_path']}>) "
                f"/ [{TEXT['index']}](<{spec['index_path']}>) - {TEXT['member_condition']}."
            )
    else:
        for member in sources["plans"]:
            spec = member["specification"]
            parts.extend((TEXT["specification"], spec["core"]))
            if spec["sections"]:
                parts.append(TEXT["conditional"])
                parts.extend(
                    f"- [{section['key']}](<{section['path']}>) - {section['covers']}; {section['load_when']}"
                    for section in spec["sections"]
                )
    return "\n\n".join(parts)


def generated_payload(sources: dict[str, Any]) -> dict[str, Any]:
    """Retain source identities and routes without copying core, leaf, or Q&A prose."""
    manifest = {key: value for key, value in sources.items() if key != "task_ids"}
    manifest["plans"] = []
    specs = []
    for plan in sources["plans"]:
        spec = {key: value for key, value in plan["specification"].items() if key != "core"}
        manifest["plans"].append({**plan, "specification": spec})
        specs.append({"plan_id": plan["plan_id"], **spec["binding"],
                      **{key: value for key, value in spec.items() if key != "binding"}})
    return {"task_ids": sources["task_ids"], "source_manifest": manifest, "design_specs": specs}
