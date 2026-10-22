"""Bind authored research statements to exact source units and research membership."""
from __future__ import annotations

from kaizen_components import intake_records as intake
from kaizen_components.intake_store_reads import verify_assets
from kaizen_components.planning_support import reject_unknown, required_id, required_text
from kaizen_components.savmi.catalogue import word

_FIELDS = {"store_id", "object_key", "generation", "research_revision_id", "statement",
           "relation", "rationale", "unit_keys", "task_id", "question_id"}


def _shape(payload: dict) -> None:
    reject_unknown(payload, _FIELDS)
    for key in ("research_revision_id", "statement", "rationale"):
        required_text(payload, key)
    keys = payload.get("unit_keys")
    if (not isinstance(payload.get("relation"), str) or payload["relation"] not in {"support", "contradiction", "context"}
            or not isinstance(keys, list) or not 1 <= len(keys) <= 100
            or any(not isinstance(key, str) or not key for key in keys) or len(set(keys)) != len(keys)):
        intake._deny("DENIED_INTAKE_SELECTION", required_action=word("intake.selection"))
    for key in ("task_id", "question_id"):
        if key in payload:
            required_id(payload, key)


def bind_selection(conn, source: dict, payload: dict) -> dict:
    """Revalidate source assets and ownership within the receipt's control transaction."""
    _shape(payload)
    if source["id"] != payload["research_revision_id"]:
        intake._deny("DENIED_INTAKE_OWNERSHIP", required_action=word("intake.ownership"))
    _, binding, package = intake._package(conn, payload)
    findings = verify_assets(package)
    if findings:
        intake._deny("DENIED_SOURCE_HASH_DRIFT", findings=findings, required_action=word("intake.assets"))
    units = {unit["unit_key"]: unit for unit in package["units"]}
    if any(key not in units for key in payload["unit_keys"]):
        intake._deny("DENIED_INTAKE_SELECTION", required_action=word("intake.selection"))
    selection = {"kind": "source-selection", "store_id": binding["content_store_id"],
                 "candidate_id": binding["id"], "object_key": binding["object_key"],
                 "generation": binding["generation"], "object_sha256": binding["object_sha256"],
                 "statement": payload["statement"], "relation": payload["relation"],
                 "rationale": payload["rationale"], "units": [
                     {key: units[name][key] for key in ("unit_key", "unit_hash", "source_pointer", "asset_sha256")}
                     for name in payload["unit_keys"]]}
    if "task_id" in payload:
        row = conn.execute(
            "SELECT current_revision_id,content_hash FROM tasks WHERE id=? AND plan_id=?",
            (payload["task_id"], source["plan_id"])).fetchone()
        if row is None:
            intake._deny("DENIED_INTAKE_OWNERSHIP", task_id=payload["task_id"], required_action=word("intake.ownership"))
        selection.update(task_id=payload["task_id"], task_revision_id=row[0], task_revision_hash=row[1])
    if "question_id" in payload:
        columns = ("content_hash", "asked_at_revision_id", "asked_at_revision_content_hash",
                   "answered_at_revision_id", "answered_at_revision_content_hash")
        row = conn.execute("SELECT " + ",".join(columns) + " FROM plan_qa WHERE id=? AND record_id=?",
                           (payload["question_id"], source["plan_id"])).fetchone()
        if row is None:
            intake._deny("DENIED_INTAKE_OWNERSHIP", question_id=payload["question_id"], required_action=word("intake.ownership"))
        selection["question"] = {"id": payload["question_id"], **dict(zip(columns, row, strict=True))}
    return selection

