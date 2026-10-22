"""Assemble independent review inputs, retain bound evidence and route unit failures."""

from __future__ import annotations

from hashlib import sha256
from typing import Any, Mapping, Sequence

from ..classification.authoring_units import authoring_units
from ..classification.catalog import Catalog, using_catalog
from . import fidelity_contract as contract


def _require_identity(identity: Mapping[str, Any]) -> None:
    if not all(isinstance(identity.get(key), str) and identity[key].strip()
               for key in ("provider", "model", "effort")):
        raise contract.FidelityUnavailable("fidelity reviewer identity or settings are missing")


def _require_call_id(value: Any) -> None:
    if not isinstance(value, str) or not value.strip():
        raise contract.FidelityUnavailable("fidelity call identity is missing")


def review_items(document: Any, patches: Sequence[Mapping[str, Any]], catalog: Catalog) -> list[dict[str, Any]]:
    replacements = {patch["span_id"]: patch["replacement_text"] for patch in patches}
    result: list[dict[str, Any]] = []
    for unit in authoring_units(document, catalog=catalog):
        parts = unit["parts"]
        start, end = parts[0]["start"], parts[-1]["end"]
        source = "".join(part["text"] for part in parts)
        if source != document.text[start:end]:
            raise contract.FidelityUnavailable("fidelity unit does not match its source offsets")
        candidate = "".join(replacements.get(part.get("span_id"), part["text"]) for part in parts)
        # Adjacent source context is explicitly bounded and labelled when clipped. The reviewed unit is never clipped.
        result.append({
            "unit_id": unit["unit_id"], "source": source, "candidate": candidate,
            "heading": unit["heading"], "container": unit["container"],
            "before": document.text[max(0, start - 1600):start], "after": document.text[end:end + 1600],
            "context_clipped": start > 1600 or end + 1600 < len(document.text),
            "span_ids": [part["span_id"] for part in parts if part["kind"] == "editable"],
        })
    owned = {span for item in result for span in item["span_ids"]}
    if set(replacements) - owned:
        raise contract.FidelityUnavailable("a changed span has no whole-unit fidelity review owner")
    return result


def _batches(items: list[dict[str, Any]], catalog: Catalog) -> list[list[dict[str, Any]]]:
    batches: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    for item in items:
        proposed = [*current, item]
        try:
            contract.prompt({"items": proposed}, catalog)
            fits = len(proposed) <= contract.MAX_BATCH_UNITS
        except contract.FidelityUnavailable:
            fits = False
        if not fits:
            if current:
                batches.append(current)
            contract.prompt({"items": [item]}, catalog)
            current = [item]
        else:
            current = proposed
    return [*batches, *([current] if current else [])]


def review(document: Any, patches: Sequence[Mapping[str, Any]], rendered: bytes, catalog: Catalog,
           caller: Any, *, task_id: int | str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    items = review_items(document, patches, catalog)
    if items and caller is None:
        raise contract.FidelityUnavailable("independent fidelity reviewer is unavailable")
    selected = getattr(caller, "selected", None)
    identity = {
        "catalog_sha256": catalog.digest, "instructions_sha256": contract.digest(contract.instructions(catalog)),
        "contract_sha256": contract.digest(contract.SCHEMA), "provider": getattr(caller, "provider", None),
        "model": getattr(caller, "review_model", getattr(selected, "controller_model", None)),
        "effort": getattr(caller, "review_effort", getattr(selected, "controller_effort", None)),
    }
    if items:
        _require_identity(identity)
    cache = getattr(caller, "fidelity_cache", {})
    found: dict[str, dict[str, Any]] = {}
    pending: list[dict[str, Any]] = []
    for item in items:
        key = contract.digest({"identity": identity, "item": item})
        cached = cache.get(key)
        if cached is not None:
            _require_call_id(cached.get("call_id"))
            if cached.get("item") != item or cached.get("unit_sha256") != key:
                raise contract.FidelityUnavailable("cached fidelity evidence has a stale unit binding")
            rows = contract.answer({"verdicts": [cached["verdict"]]}, {"items": [item]})
            if rows[0]["status"] == "faithful" and rows[0]["readable"]:
                found[item["unit_id"]] = {**cached, "reused": True}
                continue
        pending.append(item)
    try:
        for batch in _batches(pending, catalog):
            request = {"items": batch}
            with using_catalog(catalog):
                value = caller.call("fidelity", request, task_id=task_id)
            rows = contract.answer(value, request)
            call_id = getattr(caller, "last_call_id", None)
            _require_call_id(call_id)
            for item, row in zip(batch, rows, strict=True):
                key = contract.digest({"identity": identity, "item": item})
                record = {"item": item, "verdict": row, "unit_sha256": key,
                          "call_id": call_id, "reused": False}
                found[item["unit_id"]] = record
                if row["status"] == "faithful" and row["readable"]:
                    cache[key] = record
    except Exception as exc:
        raise contract.FidelityUnavailable(f"independent fidelity review failed: {exc}") from exc
    evidence = [found[item["unit_id"]] for item in items]
    findings = []
    for record in evidence:
        item, row = record["item"], record["verdict"]
        if row["status"] != "faithful" or not row["readable"]:
            code = "FIDELITY_" + row["status"].upper() if row["status"] != "faithful" else "FIDELITY_READABILITY"
            for span_id in item["span_ids"]:
                findings.append({"span_id": span_id, "code": code, "detail": row["reason"],
                                 "source_quote": row["source_quote"], "candidate_quote": row["candidate_quote"]})
    receipt = {
        "schema_version": 1, "status": "needs-repair" if findings else "approved", "identity": identity,
        "source_sha256": sha256(document.raw).hexdigest(), "rendered_sha256": sha256(rendered).hexdigest(),
        "units": evidence,
    }
    return {**receipt, "sha256": contract.digest(receipt)}, findings


def validate_receipt(receipt: Any, document: Any, patches: Sequence[Mapping[str, Any]], rendered: bytes,
                     catalog: Catalog) -> None:
    """Rebuild exact review coverage when a completed file is consumed."""
    try:
        body = {key: value for key, value in receipt.items() if key != "sha256"}
        if receipt["sha256"] != contract.digest(body) or receipt["status"] != "approved":
            raise ValueError("unapproved or damaged fidelity evidence")
        if receipt["schema_version"] != 1 or receipt["identity"]["catalog_sha256"] != catalog.digest:
            raise ValueError("fidelity catalog or schema drifted")
        if receipt["identity"]["instructions_sha256"] != contract.digest(contract.instructions(catalog)):
            raise ValueError("fidelity instructions drifted")
        if receipt["identity"]["contract_sha256"] != contract.digest(contract.SCHEMA):
            raise ValueError("fidelity response contract drifted")
        if (receipt["source_sha256"] != sha256(document.raw).hexdigest()
                or receipt["rendered_sha256"] != sha256(rendered).hexdigest()):
            raise ValueError("fidelity source or candidate drifted")
        expected = review_items(document, patches, catalog)
        if expected:
            _require_identity(receipt["identity"])
        if [row["item"] for row in receipt["units"]] != expected:
            raise ValueError("fidelity review coverage does not match the complete source/candidate units")
        for row, item in zip(receipt["units"], expected, strict=True):
            _require_call_id(row.get("call_id"))
            if row["unit_sha256"] != contract.digest({"identity": receipt["identity"], "item": item}):
                raise ValueError("fidelity unit identity drifted")
            verdict = contract.answer({"verdicts": [row["verdict"]]}, {"items": [item]})[0]
            if verdict["status"] != "faithful" or not verdict["readable"]:
                raise ValueError("fidelity unit lacks approval")
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise contract.FidelityUnavailable(f"invalid fidelity completion: {exc}") from exc
