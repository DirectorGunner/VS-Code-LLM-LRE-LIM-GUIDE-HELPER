"""Prepared structured intake, immutable external effect and atomic catalog finalization."""

import json
from typing import Any

from kaizen_components.json_text import json_text
from kaizen_components import intake_records as api, intake_store as storage
import kaizen_components.db as db
from kaizen_components.manage.content_store_records import _row
from kaizen_components.manage.content_store_records import _store_hash
from kaizen_components.db import new_id, now, write_tx
from kaizen_components.hashing import utc_text_hash
from kaizen_components.intake_io import object_path
from kaizen_components.intake_source_parser import load_package
from kaizen_components.intake_store_reads import verify_assets
from kaizen_components.planning_support import creator_provenance, replay_receipt, request_identity, required_id, reject_unknown
from kaizen_components.savmi.catalogue import word


def _verified_candidate(conn: Any, verification_id: str, staged: dict, target: str) -> None:
    row = conn.execute(
        "SELECT id,conclusion,summary,body,evidence_locations_json,findings_json,remedies_json,"
        "content_hash FROM verification_events WHERE id=?", (verification_id,)).fetchone()
    if row is not None:
        try:
            evidence, findings, remedies = (json.loads(row[index]) for index in (4, 5, 6))
        except (TypeError, ValueError):
            api._deny("DENIED_VERIFICATION_RECORD_CORRUPT", verification_id=verification_id)
        record: dict[str, Any] = dict(zip(("id", "conclusion", "summary", "body"), row[:4]))
        record.update(evidence=evidence, findings=findings, remedies=remedies)
        required = {"kind": "source-conformance", "candidate_id": staged["id"],
                    "object_sha256": staged["object_sha256"], "to_store_id": target,
                    "object_key": staged["object_key"]}
        if row[1] == "VERIFIED_ACCEPTABLE" and findings == [] and isinstance(evidence, list) \
                and required in evidence and utc_text_hash(record) == row[7]:
            return
    api._deny("DENIED_ADMIT_WITHOUT_VERIFY_RECEIPT", verification_id=verification_id,
              required_action=word("intake.verify"))


def _assets(package: dict) -> None:
    findings = verify_assets(package)
    if findings:
        api._deny("DENIED_SOURCE_HASH_DRIFT", findings=findings, required_action=word("intake.assets"))


def _receipt(conn: Any, request_id: str, action: str, digest: str) -> tuple[str, dict] | None:
    row = conn.execute(
        "SELECT operation,action,payload_hash,state,reconciliation_facts,result_hash "
        "FROM operation_receipt WHERE request_id=?", (request_id,)).fetchone()
    if row is None:
        return None
    if tuple(row[:3]) != ("intake", action, digest):
        api._deny("DENIED_REQUEST_ID_CONFLICT", request_id=request_id, required_action=word("intake.request"))
    if row[3] == "completed":
        replayed = replay_receipt(conn, request_id, "intake", action, digest)
        assert replayed is not None
        return "completed", replayed
    if row[3] != "prepared":
        api._deny("DENIED_CONTENT_RECEIPT_TERMINAL", request_id=request_id, state=row[3])
    try:
        intent = json.loads(row[4])
    except (TypeError, ValueError):
        api._deny("DENIED_INTAKE_INTENT_CORRUPT", request_id=request_id)
    if utc_text_hash(intent) != row[5]:
        api._deny("DENIED_INTAKE_INTENT_CORRUPT", request_id=request_id)
    return "prepared", intent


def _admission(conn: Any, payload: dict, store_id: str) -> tuple[dict, dict]:
    _, binding, package = api._package(conn, {**payload, "store_id": payload["from_store_id"]}, "ingest")
    _verified_candidate(conn, payload["verification_id"], binding, store_id)
    _assets(package)
    return binding, package


def _catalog_head(conn: Any, store_id: str, digest: str) -> None:
    head = _row(conn, store_id)
    updated = {**head, "current_generation": head["current_generation"] + 1,
               "current_digest": digest, "updated_at": now()}
    conn.execute("UPDATE content_store SET current_generation=?,current_digest=?,updated_at=?,content_hash=? WHERE id=?",
                 (updated["current_generation"], digest, updated["updated_at"], _store_hash(updated), store_id))


def run_intake(payload: dict, action: str) -> dict:
    package = None
    if action == "stage":
        reject_unknown(payload, {"store_id", "source_id", "path", "frame_manifest_path", "object_key", "request_id"})
        store_id = required_id(payload, "store_id")
        required_id(payload, "source_id")
        package = load_package(required_id(payload, "path"), payload.get("frame_manifest_path"))
        key = payload.get("object_key") or package["source_key"]
        identity = {**payload, "package_sha256": package["package_sha256"]}
    elif action == "admit":
        reject_unknown(payload, {"from_store_id", "to_store_id", "object_key", "generation", "verification_id", "request_id"})
        store_id = required_id(payload, "to_store_id")
        api._resolve_staged({**payload, "store_id": required_id(payload, "from_store_id")})
        required_id(payload, "verification_id")
        key, identity = payload["object_key"], payload
    else:
        api._deny("DENIED_FIELD_VALUE", field="action")
    object_path(key)
    request_id, digest = request_identity(identity, "intake", action, target=store_id)
    role = "ingest" if action == "stage" else "digest"

    def prepare(conn: Any, _attempt: int):
        prior = _receipt(conn, request_id, action, digest)
        if prior is not None:
            return prior
        store = api._store(conn, store_id, role)
        busy = conn.execute("SELECT request_id FROM operation_receipt WHERE content_store_id=? AND state='prepared'",
                            (store_id,)).fetchone()
        if busy:
            api._deny("DENIED_CONTENT_OBJECT_BUSY", request_id=busy[0], required_action=word("intake.busy"))
        maximum = conn.execute("SELECT COALESCE(MAX(generation),0) FROM content_store_object "
                               "WHERE content_store_id=? AND object_key=?", (store_id, key)).fetchone()[0]
        if object_path(store["location"]).exists():
            index = storage.package_index(store["location"], role)
            maximum = max([maximum, *(item["generation"] for item in index if item["object_key"] == key)])
        lineage = None
        if action == "stage":
            assert package is not None
            assessed = conn.execute("SELECT url_or_repository FROM source_locks WHERE id=? OR source_id=?",
                                    (payload["source_id"], payload["source_id"])).fetchall()
            if not any(row[0] in {package["video_url"], package["transcript_path"]} for row in assessed):
                api._deny("DENIED_SOURCE_UNASSESSED", source_id=payload["source_id"],
                          required_action=word("intake.assessment"))
            selected = package
            _assets(selected)
        else:
            binding, selected = _admission(conn, payload, store_id)
            lineage = {"from_store_id": payload["from_store_id"], "candidate_id": binding["id"],
                       "verification_id": payload["verification_id"]}
        intent = {"id": new_id("cso"), "created_at": now(), "store_id": store_id,
                  "location": store["location"], "object_key": key, "generation": maximum + 1,
                  "object_sha256": selected["package_sha256"], "action": action, "input": payload,
                  "lineage": lineage, "provenance": creator_provenance().as_dict()}
        conn.execute(
            "INSERT INTO operation_receipt(request_id,operation,action,payload_hash,state,content_store_id,"
            "object_key,input_sha256,expected_output_sha256,reconciliation_facts,result_hash,created_at,updated_at) "
            "VALUES(?,?,?,?,'prepared',?,?,?,?,?,?,?,?)",
            (request_id, "intake", action, digest, store_id, key, intent["object_sha256"],
             intent["object_sha256"], json_text(intent, sort_keys=True), utc_text_hash(intent),
             intent["created_at"], intent["created_at"]))
        return "prepared", intent

    state, intent = write_tx(prepare)
    if state == "completed":
        return intent
    if action == "admit":
        _, package = db.read_retry(lambda conn: _admission(conn, payload, store_id))
    assert package is not None
    if package["package_sha256"] != intent["object_sha256"]:
        api._deny("DENIED_SOURCE_HASH_DRIFT", required_action=word("intake.assets"))
    _assets(package)
    storage.put_package(intent["location"], role, key, intent["generation"], package, lineage=intent["lineage"])

    def finalize(conn: Any, _attempt: int):
        found = _receipt(conn, request_id, action, digest)
        assert found is not None
        current_state, current = found
        if current_state == "completed":
            return current
        store = api._store(conn, store_id, role)
        if store["location"] != intent["location"]:
            api._deny("DENIED_CONTENT_STORE_CHANGED", store_id=store_id)
        stored = storage.read_package(intent["location"], role, key, intent["generation"])
        if stored != package:
            api._deny("DENIED_CONTENT_READBACK_MISMATCH", request_id=request_id)
        _assets(stored)
        if action == "admit":
            _admission(conn, payload, store_id)
        store_digest = storage.store_digest(intent["location"], role)
        provenance = intent["provenance"]
        content_hash = utc_text_hash({**intent, "store_digest_sha256": store_digest})
        conn.execute(
            "INSERT INTO content_store_object(id,content_store_id,object_key,generation,object_sha256,"
            "store_digest_sha256,receipt_id,created_at,content_hash,model_execution_id,machine_id_hash,creator_kind) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (intent["id"], store_id, key, intent["generation"], intent["object_sha256"], store_digest,
             request_id, intent["created_at"], content_hash, provenance["model_execution_id"],
             provenance["machine_id_hash"], provenance["creator_kind"]))
        _catalog_head(conn, store_id, store_digest)
        result = {"status": "OK", "id": intent["id"], "store_id": store_id, "object_key": key,
                  "generation": intent["generation"], "object_sha256": intent["object_sha256"],
                  "request_id": request_id, "replayed": False}
        result.update({"source_id": payload["source_id"]} if action == "stage"
                      else {"verification_id": payload["verification_id"]})
        conn.execute("UPDATE operation_receipt SET state='completed',result_id=?,result_hash=?,result_json=?,updated_at=? "
                     "WHERE request_id=? AND state='prepared'",
                     (intent["id"], content_hash, json_text(result, sort_keys=True), now(), request_id))
        return result

    return write_tx(finalize)
