"""Prepare individual unpublished machine rules from verified preserved instructions."""

from kaizen_components import message_display as display

from ..db import now, write_tx
from .authored_hashes import envelope_sha256
from .item_drafts import prepare_draft_write
from .item_metadata import validate_assignments
from .machine_identity import machine_id_hash
from .machine_rule_sources import DEFAULT_MACHINE_RULE_FILE, MACHINE_RULE_NAMESPACE
from .source_archives import archive_denial, read_archive, save_archive


def _candidates(row):
    if row["status"] != "active":
        return [], {"disposition": "preserved_inactive"}
    if row["trigger"] == "protected-path":
        values = []
        for index, path in enumerate(row["body"].splitlines(), 1):
            if not path.strip():
                continue
            values.append({"source_line": index, "body": "Do not write files under " + path.strip() + ".",
                           "metadata": {"categories": ["all"], "protection": {"kind": "protected-path", "prefixes": [path]}}})
        return values, {} if values else {"disposition": "preserved_empty_restriction", "review_required": True}
    if row["trigger"] == "session-start" and row["body"].strip():
        return [{"body": row["body"], "metadata": {"categories": ["all"]}}], {}
    return [], {"disposition": "preserved_unsupported_instruction", "trigger": row["trigger"], "review_required": True}


def prepare_instruction_candidates(*, archive_id, request_id):
    if not isinstance(request_id, str) or not request_id.strip():
        archive_denial(display.text('core.manage.machine_messages.request'))

    def operation(conn, attempt):
        source = read_archive(conn, archive_id)
        if source["kind"] != "operating_instructions":
            archive_denial(display.text('core.manage.machine_messages.candidate.source'))
        previous = conn.execute("SELECT id FROM doctrine_source_archive WHERE kind='instruction_candidates' "
                                "AND json_extract(payload_json,'$.source_archive_id')=?", (archive_id,)).fetchone()
        if previous:
            saved = read_archive(conn, previous[0])
            return {"status": "OK", "conversion": saved["payload"], "archive_id": saved["id"], "replayed": True}
        rows = source["payload"]["tables"]["private_policy"]["rows"]
        current_machine = machine_id_hash() if rows else None
        document = {"schema_version": 2, "document_id": "machine_rules", "kind": "rules", "title": "Machine rules",
            "coverage": "Instructions specific to this machine", "load_when": "Load for Kaizen-driven local-model sessions",
            "edit_ownership": "model", "scope": "machine", "targets": ["all"], "machine_id": current_machine}
        dispositions, identities = [], []
        position = 0
        for row in rows:
            values, finding = _candidates(row)
            entry = {"source_id": row["id"], "source_revision_id": row["current_revision_id"],
                     "source_sha256": envelope_sha256(row), **finding}
            if values:
                entry.update(disposition="individual_drafts", revisions=[], owner_review="required")
                if row["scope"] != "machine":
                    entry["scope_review"] = "project instruction proposed for machine-local use"
                elif row["target_machine_id_hash"] != current_machine:
                    entry["identity_review"] = "source machine differs; user disposition is required"
                for index, candidate in enumerate(values, 1):
                    position += 1
                    payload = {"request_id": request_id + "/" + row["id"] + "/" + str(index),
                        "body": candidate["body"], "metadata": candidate["metadata"],
                        "placement": {"document_id": "machine_rules", "display_id": f"M-{position:03}", "order": position}}
                    result = prepare_draft_write(payload, kind="rule", namespace_id=MACHINE_RULE_NAMESPACE,
                                                 audience="machine")(conn, attempt)["revision"]
                    entry["revisions"].append({"entity_id": result["entity_id"], "revision_id": result["id"],
                                               "revision_sha256": result["revision_sha256"],
                                               "source_line": candidate.get("source_line")})
                    identities.append(result["id"])
            dispositions.append(entry)
        validate_assignments(conn, MACHINE_RULE_NAMESPACE, "machine", r"[A-Za-z][A-Za-z0-9_-]*")
        payload = {"source_archive_id": archive_id, "source_sha256": source["payload_sha256"],
                   "dispositions": dispositions, "revision_ids": identities,
                   "retained_mirrors": list(source["payload"]["mirrors"]),
                   "retained_revision_history": True, "published": False}
        if identities:
            payload["destination"] = {"path": DEFAULT_MACHINE_RULE_FILE, "metadata": document}
        saved = save_archive(conn, request_id=request_id, kind="instruction_candidates", payload=payload, created_at=now())
        return {"status": "OK", "conversion": saved["payload"], "archive_id": saved["id"], "replayed": False}

    return write_tx(operation)
