"""Author and bank complete template-selected units through either provider transport."""
from hashlib import sha256
import json

from .authoring_contract import attach_repair_context, count_refusal, prompt_text, repair_defects, repair_text
from .file_assessment import FileAssessment
from .unit_requests import decode_response, expand_defects, validate_response


def solve_by_unit(session, packet, task_id, report, bank_type, reconcile):
    spans = packet["spans"]
    span_ids = [span["span_id"] for span in spans]
    identity = {key: packet.get(key) for key in (
        "content_catalog_sha256", "parser_sha256", "verifier_sha256", "spans", "authoring_units",
    )}
    bank = bank_type(session.campaign_root, packet["rel"], packet["source_sha256"], span_ids,
                     content_identity=sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest())
    complaints, document_findings, disposition = reconcile(bank, packet, spans)
    authority = FileAssessment(session.campaign_root, packet)
    if document_findings:
        # A source-wide finding has no narrower repair scope.
        patches, totals = session._solve_by_file(packet, task_id, report)
        if not authority.check(patches):
            bank.accept_group(patches)
        return patches, {**totals, "authoring_mode": "span", "bank_disposition": disposition}
    groups = []
    for unit in packet["authoring_units"]:
        ids = [part["span_id"] for part in unit["parts"] if part["kind"] == "editable"]
        selected = [span for span in spans if span["span_id"] in ids]
        assessment = authority.for_spans(ids)
        cached = [{"span_id": key, "replacement_text": bank.accepted[key]} for key in ids if key in bank.accepted]
        if cached and (len(cached) != len(ids) or any(key in complaints for key in ids) or assessment.check(cached)):
            bank.evict(ids)
        groups.append((unit, ids, selected, assessment))
    reused = len(bank.accepted)
    report(reused)
    pending, calls, repairs, unresolved = {}, [], 0, 0
    # The codes the local checks refuse before each answer is given, reported as inner_codes.
    inner: dict[str, int] = {}
    for index, (unit, ids, selected, assessment) in enumerate(groups):
        if all(key in bank.accepted for key in ids):
            continue
        one = {**packet, "spans": selected, "authoring_units": [unit]}
        rows = expand_defects(one, repair_defects(one, selected, complaints))
        prompt = repair_text(one, rows, session.preamble) if rows else prompt_text(one, session.preamble)
        patches, measurement = session._call(prompt, task_id, f"unit{index}")
        patches = decode_response(patches, one)
        calls.append(measurement)
        validate_response(patches, selected, complete=True)
        found = assessment.check(patches)
        count_refusal(found, inner)
        rounds = 0
        while found and rounds < session.args.max_repairs:
            rounds += 1
            repairs += 1
            found = attach_repair_context(one, found, complaints, [])
            patches, measurement = session._call(repair_text(one, found, session.preamble), task_id, f"unit{index}r{rounds}")
            patches = decode_response(patches, one)
            calls.append(measurement)
            validate_response(patches, selected, complete=True)
            found = assessment.check(patches)
            count_refusal(found, inner)
        if found:
            pending.update({patch["span_id"]: patch["replacement_text"] for patch in patches})
            unresolved += len(ids)
        else:
            bank.accept_group(patches)
        report(len(bank.accepted))
    ordered = [{"span_id": key, "replacement_text": bank.accepted.get(key, pending.get(key, ""))} for key in span_ids]
    totals = {"rel": packet["rel"], "task_id": task_id, "authoring_mode": "span",
              "spans": len(spans), "authoring_units": len(groups), "spans_authored": len(spans) - reused,
              "spans_reused_from_bank": reused, "spans_evicted": bank.evicted, "bank_rejections": bank.rejections,
              "bank_disposition": disposition, "calls": len(calls), "repair_rounds": repairs,
              "inner_codes": dict(sorted(inner.items())), "unresolved_spans": unresolved,
              "seconds": round(sum(float(row.get("seconds") or 0) for row in calls), 3),
              "rate_at_api_pricing_usd": round(sum(float(row.get("rate_at_api_pricing_usd") or 0) for row in calls), 6)}
    for key in ("input_tokens", "output_tokens", "cache_creation_tokens", "cache_read_tokens"):
        totals[key] = sum(int(row.get(key) or 0) for row in calls)
    return ordered, totals
