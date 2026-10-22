"""Durable import receipts and recovery of provably operation-owned specification files."""

from ..db import now
from .references import bindings
from .storage import clean_staging, managed_path, owns, portable, remove_owned, verify_files
from .text import deny
from .validation import canonical, decode, digest, sha


OPERATION = "design_spec/import"


def create_journal(conn, request_id: str, bundle_hash: str, files: dict[str, bytes]) -> dict:
    facts = {"sha256": bundle_hash, "files": {name: digest(data) for name, data in files.items()},
             "staging": f".imports/{request_id}", "target": bundle_hash}
    encoded = canonical(facts)
    stamped = now()
    conn.execute(
        "INSERT INTO operation_receipt (request_id,operation,action,payload_hash,state,"
        "input_sha256,expected_output_sha256,reconciliation_facts,created_at,updated_at) "
        "VALUES (?,?,'import',?,'prepared',?,?,?,?,?)",
        (request_id, OPERATION, digest(encoded.encode("utf-8")), bundle_hash, bundle_hash, encoded, stamped, stamped))
    return facts


def receipt(conn, request_id: str) -> tuple[str, dict]:
    row = conn.execute("SELECT state,payload_hash,reconciliation_facts FROM operation_receipt "
                       "WHERE request_id=? AND operation=?", (request_id, OPERATION)).fetchone()
    if row is None or digest(row[2].encode("utf-8")) != row[1]:
        deny("recovery", request_id=request_id)
    facts = decode(row[2].encode("utf-8"))
    sha(facts["sha256"])
    if facts["staging"] != f".imports/{request_id}" or facts["target"] != facts["sha256"]:
        deny("recovery", request_id=request_id)
    return row[0], facts


def finish(conn, request_id: str, state: str, binding=None) -> None:
    encoded = canonical(binding) if binding is not None else None
    conn.execute("UPDATE operation_receipt SET state=?,result_id=?,result_hash=?,result_json=?,"
                 "output_sha256=?,updated_at=? WHERE request_id=? AND operation=? AND state='prepared'",
                 (state, binding["artifact_id"] if binding else None,
                  binding["sha256"] if binding else None, encoded,
                  binding["sha256"] if binding else None, now(), request_id, OPERATION))


def recover_one(conn, request_id: str) -> dict:
    """Recover only this receipt's known files while the caller holds the writer transaction."""
    state, facts = receipt(conn, request_id)
    target = managed_path(facts["target"])
    bundle_hash = facts["sha256"]
    referenced = any(binding["sha256"] == bundle_hash for binding in bindings(conn))
    if state == "completed" or referenced:
        verify_files(target, facts["files"])
        clean_staging(request_id, bundle_hash)
        if state == "prepared":
            row = conn.execute("SELECT id FROM artifacts WHERE path=? AND sha256=?",
                               (portable(target / "MANIFEST.json"), bundle_hash)).fetchone()
            if row is None:
                deny("recovery", request_id=request_id)
            finish(conn, request_id, "completed", {"artifact_id": row[0], "sha256": bundle_hash})
        return {"request_id": request_id, "preserved": True}
    clean_staging(request_id, bundle_hash)
    if target.exists():
        if owns(target, request_id, bundle_hash):
            remove_owned(target, request_id, bundle_hash)
        else:
            # A complete bundle from another import is reused content, never ours to delete.
            verify_files(target, facts["files"])
            try:
                owner = decode((target / ".owner.json").read_bytes())
                _state, owner_facts = receipt(conn, owner["request_id"])
            except (OSError, KeyError, TypeError):
                deny("recovery", request_id=request_id, path=target)
            if owner_facts["sha256"] != bundle_hash:
                deny("recovery", request_id=request_id, path=target)
    if state == "prepared":
        finish(conn, request_id, "failed")
    return {"request_id": request_id, "cleaned": True}


def recover_imports(conn) -> dict:
    rows = conn.execute("SELECT request_id FROM operation_receipt WHERE operation=? "
                        "AND state='prepared' ORDER BY created_at,request_id", (OPERATION,)).fetchall()
    results = [recover_one(conn, row[0]) for row in rows]
    return {"design_spec_imports": results} if results else {}


def assert_receipts_unreferenced(conn, request_ids) -> None:
    """Retain intent and ownership evidence while a known import can depend on it."""
    protected = []
    for request_id in request_ids:
        row = conn.execute("SELECT 1 FROM operation_receipt WHERE request_id=? AND operation=?",
                           (request_id, OPERATION)).fetchone()
        if row is None:
            continue
        state, facts = receipt(conn, request_id)
        target = managed_path(facts["target"])
        if state == "prepared" or (target.exists() and owns(target, request_id, facts["sha256"])):
            protected.append(request_id)
    if protected:
        deny("referenced", operation_receipt_ids=sorted(protected))
