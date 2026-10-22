"""Converted delegation packets and the receipt that holds their original rows, for the delegation tests.

A control database created today has the current packet shape and no conversion receipt. The databases the delegation
packet conversion ran on hold its result instead: every packet in the current shape and one completed receipt that
carries the original rows. convert writes that result directly, through the conversion module's own row mapping and
fingerprint, so the receipt it writes validates as a converted database's receipt does.
"""

from kaizen_components import delegation_conversion as conversion
from kaizen_components.hashing import utc_text_hash
from kaizen_components.json_text import json_text


STAMP = "2026-09-20T00:00:00+00:00"


def original_hash(row):
    """The content hash an original packet row carried before the conversion."""
    return utc_text_hash({field: row[field] for field in conversion._CONTENT_FIELDS})


def original_rows():
    """Three original rows in id order: a request and an ingest naming a missing task, then a request naming none."""
    rows = []
    for index, kind in enumerate(("request", "ingest", "request")):
        row = dict(id=f"sp_{index}", created_at=STAMP, task_id=None if index == 2 else "t_missing",
                   packet_type=kind, status="recorded", title=f"Packet {index}", summary="Stored evidence.",
                   body="Exact original body.\r\nSecond line: café.", payload_json='{ "custom": "é" }')
        row["content_hash"] = original_hash(row)
        rows.append(row)
    return rows


def convert(fixture, rows=None, stamp=STAMP):
    """Write the converted packets of the original rows and the completed receipt holding them; return the originals."""
    original = original_rows() if rows is None else rows
    converted = [conversion._converted(row) for row in original]
    for row in converted:
        fixture.execute(f"INSERT INTO subagent_packets ({','.join(row)}) VALUES ({','.join('?' for _ in row)})",
                        tuple(row.values()))
    evidence = {
        "before_rows": original, "before_sha256": conversion._fingerprint(original),
        "after_sha256": conversion._fingerprint(converted),
        "converted": [{"id": row["id"], "content_hash": row["content_hash"]} for row in converted],
    }
    fixture.execute(
        "INSERT INTO operation_receipt (request_id,operation,action,state,payload_hash,result_hash,"
        "reconciliation_facts,created_at,updated_at) VALUES (?,?,?,'completed',?,?,?,?,?)",
        (conversion.RECEIPT_ID, conversion._OPERATION, "reconcile", evidence["before_sha256"], utc_text_hash(evidence),
         json_text(evidence, sort_keys=True, separators=(",", ":")), stamp, stamp),
    )
    fixture.db.commit()
    return original
