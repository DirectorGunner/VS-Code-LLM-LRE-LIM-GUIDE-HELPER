"""Read one delegation result and adjudicate its newest exactly bound review without effects."""

from __future__ import annotations

import json

from kaizen_components.json_text import json_text
from kaizen_components import db
from kaizen_components.verify.delegation_check_text import deny
from kaizen_components.verify.delegation_check_text import finding
from kaizen_components.verify.delegation_check_text import verdict
from kaizen_components.delegation_hashes import packet_hash
from kaizen_components.delegation_conversion import converted_originals
from kaizen_components.delegation_reads import _source_facts, packet_row
from kaizen_components.delegation_review import (
    assess_review, binding_matches, conclusion_findings, proof_artifact_findings, required_checks, review_shape,
)
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import utc_text_hash
from kaizen_components.planning_support import required_id
from kaizen_components.program_support import _manifest, _member_manifest_hash


_PROOF_COLUMNS = ("id", "created_at", "conclusion", "summary", "body", "evidence_locations_json",
                  "findings_json", "remedies_json", "content_hash", "artifact_ids_json")
_FINDING_LIMIT = 50


def _json(raw):
    value = json.loads(raw)
    json_text(value, allow_nan=False)
    return value


def _plan_sources(conn, manifest: dict) -> tuple[list[str], list[str], list[dict]]:
    plans, tasks, specs = [], [], []
    for plan in manifest["plans"]:
        row = conn.execute(
            "SELECT content_hash,design_spec_json,plan_type FROM plan_revision WHERE id=? AND plan_id=?",
            (plan["plan_revision_id"], plan["plan_id"]),
        ).fetchone()
        if row is None or row[0] != plan["plan_revision_hash"] or row[2] != plan["plan_type"]:
            raise ValueError
        spec = plan["specification"]
        if (not isinstance(spec, dict) or set(spec["binding"]) != {"artifact_id", "sha256"}
                or _json(row[1]) != spec["binding"]):
            raise ValueError
        if not isinstance(plan["tasks"], list):
            raise ValueError
        # The delegated tasks must still be tasks of the plan in the same order among themselves; a move of any
        # other task leaves the delegation valid.
        recorded = [task["task_id"] for task in plan["tasks"]]
        named = set(recorded)
        current = [row[0] for row in conn.execute(
            "SELECT id FROM tasks WHERE plan_id=? ORDER BY task_order", (plan["plan_id"],)).fetchall()]
        if [task_id for task_id in current if task_id in named] != recorded:
            raise ValueError
        tasks.extend(recorded)
        plans.append(plan["plan_id"])
        specs.append({"plan_id": plan["plan_id"], **spec["binding"],
                      **{key: value for key, value in spec.items() if key != "binding"}})
    if len(set(plans)) != len(plans) or len(set(tasks)) != len(tasks):
        raise ValueError
    return plans, tasks, specs


def _selection(conn, manifest: dict, plans: list[str], tasks: list[str], target_id: str) -> None:
    kind = manifest["target_kind"]
    if manifest["target_id"] != target_id or kind not in {"program", "plan", "research", "task"}:
        raise ValueError
    if kind == "program":
        program = manifest["program"]
        row = conn.execute("SELECT content_hash,member_manifest_hash FROM program_revision WHERE id=? AND program_id=?",
                           (program["program_revision_id"], target_id)).fetchone()
        members = _manifest(conn, program["program_revision_id"])
        expected = [{key: item[key] for key in ("plan_id", "plan_revision_id", "plan_revision_hash", "execution_order")}
                    for item in manifest["plans"]]
        if (program["program_id"] != target_id or row is None or row[0] != program["program_revision_hash"]
                or row[1] != program["member_manifest_hash"] or _member_manifest_hash(members) != row[1]
                or expected != members):
            raise ValueError
    elif len(plans) != 1 or (tasks != [target_id] if kind == "task" else plans != [target_id]):
        raise ValueError


def _source_binding(conn, request: dict, result: dict, payload: dict, context: dict) -> None:
    generated = payload["delegation"]
    manifest = generated["source_manifest"]
    if not isinstance(manifest, dict) or not isinstance(manifest["plans"], list) or not manifest["plans"]:
        raise ValueError
    plans, tasks, specs = _plan_sources(conn, manifest)
    if generated["task_ids"] != tasks or generated["design_specs"] != specs:
        raise ValueError
    _selection(conn, manifest, plans, tasks, request["target_id"])
    context["binding"] = {
        "kind": "delegation-review", "format": 1,
        "request_id": request["id"], "request_hash": request["content_hash"],
        "result_id": result["id"], "result_hash": result["content_hash"],
        "source_manifest_hash": utc_text_hash(manifest), "plan_ids": plans, "task_ids": tasks,
    }
    facts = _source_facts(conn, payload)
    if facts.get("source_integrity_ok") is not True:
        context["findings"].append(finding("DELEGATION_SOURCE_INTEGRITY"))


def result_context(conn, anchor: str) -> dict:
    """Collect identities and source checks on an existing transaction, never current replacement sources."""
    result = packet_row(conn, anchor)
    if result["packet_type"] != "ingest":
        deny("DENIED_DELEGATION_RESULT_REQUIRED", id=anchor)
    context = {"result_id": anchor, "required_checks": [], "findings": []}
    problems = context["findings"]
    if packet_hash(result) != result["content_hash"]:
        problems.append(finding("DELEGATION_PACKET_INTEGRITY", packet_id=anchor))
        return context
    try:
        originals = converted_originals(conn)
    except KaizenDenied:
        problems.append(finding("DELEGATION_SOURCE_INTEGRITY"))
        return context
    if anchor in originals:
        problems.append(finding("DELEGATION_SOURCES_UNVERIFIED"))
        return context
    request_id = result["request_id"]
    if not request_id:
        problems.append(finding("DELEGATION_REQUEST_LINK"))
        return context
    context["request_id"] = request_id
    try:
        request = packet_row(conn, request_id)
    except KaizenDenied:
        problems.append(finding("DELEGATION_REQUEST_LINK", request_id=request_id))
        return context
    if (request["packet_type"] != "request" or request["request_id"] is not None
            or request["target_id"] != result["target_id"]):
        problems.append(finding("DELEGATION_REQUEST_LINK", request_id=request_id))
        return context
    if packet_hash(request) != request["content_hash"]:
        problems.append(finding("DELEGATION_PACKET_INTEGRITY", packet_id=request_id))
        return context
    if request_id in originals:
        problems.append(finding("DELEGATION_SOURCES_UNVERIFIED"))
        return context
    try:
        payload, result_payload = _json(request["payload_json"]), _json(result["payload_json"])
        if (not isinstance(payload, dict) or not isinstance(result_payload, dict)
                or not isinstance(payload.get("metadata"), dict)
                or not isinstance(payload.get("delegation"), dict)
                or not isinstance(result_delegation := result_payload.get("delegation"), dict)
                or utc_text_hash(payload["delegation"]) != utc_text_hash(result_delegation)):
            raise ValueError
        _source_binding(conn, request, result, payload, context)
    except (KaizenDenied, TypeError, ValueError, KeyError):
        context.pop("binding", None)
        problems.append(finding("DELEGATION_SOURCE_INTEGRITY"))
        return context
    try:
        context["required_checks"] = required_checks(payload["metadata"])
    except KaizenDenied:
        problems.append(finding("DELEGATION_CHECKLIST_INVALID"))
        return context
    if not context["required_checks"]:
        problems.append(finding("DELEGATION_CHECKLIST_MISSING"))
    return context


def _names_result(value, result_id: str) -> bool:
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            if item.get("kind") == "delegation-review" and item.get("result_id") == result_id:
                return True
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)
        elif isinstance(item, str):
            try:
                pending.append(_json(item))
            except (TypeError, ValueError):
                continue
    return False


def _select_proof(conn, result_id: str, verification_id: str | None):
    sql = "SELECT " + ",".join(_PROOF_COLUMNS) + " FROM verification_events"
    if verification_id is not None:
        row = conn.execute(sql + " WHERE id=?", (verification_id,)).fetchone()
        return dict(zip(_PROOF_COLUMNS, row, strict=True)) if row else None
    for row in conn.execute(sql + " ORDER BY created_at DESC,id DESC"):
        proof = dict(zip(_PROOF_COLUMNS, row, strict=True))
        try:
            evidence = _json(proof["evidence_locations_json"])
        except (TypeError, ValueError):
            raw = proof["evidence_locations_json"]
            if isinstance(raw, str) and "delegation-review" in raw and result_id in raw:
                return proof
            continue
        if _names_result(evidence, result_id):
            return proof
    return None


def _proof_findings(conn, proof: dict, context: dict) -> list[dict]:
    try:
        evidence, findings, remedies = (_json(proof[key]) for key in
                                       ("evidence_locations_json", "findings_json", "remedies_json"))
        artifact_ids = _json(proof["artifact_ids_json"] or "[]")
        hashed = {key: proof[key] for key in ("id", "conclusion", "summary", "body")}
        hashed.update(evidence=evidence, findings=findings, remedies=remedies)
        if (any(not isinstance(value, list) for value in (evidence, findings, remedies))
                or utc_text_hash(hashed) != proof["content_hash"]):
            raise ValueError
    except (TypeError, ValueError):
        return [finding("DELEGATION_PROOF_INTEGRITY")]
    selected = [item for item in evidence if isinstance(item, dict) and item.get("kind") == "delegation-review"
                and item.get("result_id") == context["result_id"]]
    if len(selected) != 1:
        return [finding("DELEGATION_REVIEW_BINDING")]
    review = selected[0]
    try:
        review_shape(review)
    except KaizenDenied:
        return [finding("DELEGATION_REVIEW_INVALID")]
    if not binding_matches(review, context["binding"]):
        return [finding("DELEGATION_REVIEW_BINDING")]
    return (proof_artifact_findings(conn, evidence, artifact_ids)
            + assess_review(conn, review, context["required_checks"])
            + conclusion_findings(proof["conclusion"], findings))


def check_delegation(anchor: str, verification_id: str | None = None) -> dict:
    """Return a bounded advisory assessment; no record write, worker launch, or check execution occurs."""
    anchor = required_id({"id": anchor}, "id")
    if verification_id is not None:
        verification_id = required_id({"verification_id": verification_id}, "verification_id")

    def operation(conn):
        conn.execute("BEGIN")
        try:
            context = result_context(conn, anchor)
            if "binding" in context:
                proof = _select_proof(conn, anchor, verification_id)
                if proof is None:
                    context["findings"].append(finding("DELEGATION_PROOF_MISSING"))
                else:
                    context["verification_id"] = proof["id"]
                    context["findings"].extend(_proof_findings(conn, proof, context))
            problems = context["findings"]
            return {"status": "OK", **context, "verdict": verdict(problems),
                    "finding_count": len(problems), "findings": problems[:_FINDING_LIMIT]}
        finally:
            conn.execute("ROLLBACK")

    return db.read_retry(operation)
