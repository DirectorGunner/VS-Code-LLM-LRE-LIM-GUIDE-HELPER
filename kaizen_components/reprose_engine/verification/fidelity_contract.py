"""Strict, catalog-bound contract for independent source/candidate review."""

from __future__ import annotations

from hashlib import sha256
import json
from typing import Any, Mapping

from ..classification.catalog import Catalog, active_catalog
from ..classification.schema import validate

INSTRUCTIONS = "common/fidelity_review.md"
MAX_REQUEST_BYTES = 96 * 1024
MAX_BATCH_UNITS = 12


class FidelityUnavailable(ValueError):
    """No trustworthy review was obtained; the scheduler must preserve work and stop."""


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def digest(value: Any) -> str:
    return sha256(canonical(value).encode("utf-8")).hexdigest()


def _object(properties: dict[str, Any]) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


TEXT = {"type": "string", "minLength": 1, "maxLength": 1600}
VERDICT = _object({
    "unit_id": TEXT, "status": {"type": "string", "enum": ["faithful", "changed", "uncertain"]},
    "readable": {"type": "boolean"}, "reason": TEXT, "source_quote": TEXT, "candidate_quote": TEXT,
})
SCHEMA = _object({"verdicts": {"type": "array", "minItems": 1, "maxItems": MAX_BATCH_UNITS, "items": VERDICT}})


def instructions(catalog: Catalog | None = None) -> str:
    value = (catalog or active_catalog()).files.get(INSTRUCTIONS)
    if not isinstance(value, str) or not value.strip():
        raise FidelityUnavailable("fidelity review instructions are missing from the pinned catalog")
    return value


def prompt(request: Mapping[str, Any], catalog: Catalog | None = None) -> str:
    text = instructions(catalog) + "\n\n" + canonical(request)
    if len(text.encode("utf-8")) > MAX_REQUEST_BYTES:
        raise FidelityUnavailable("fidelity request exceeds its byte bound; no unit was truncated")
    return text


def answer(value: Any, request: Mapping[str, Any]) -> list[dict[str, Any]]:
    try:
        validate(value, SCHEMA, location="fidelity")
    except ValueError as exc:
        raise FidelityUnavailable(str(exc)) from exc
    rows: list[dict[str, Any]] = value["verdicts"]
    items = request["items"]
    if [row["unit_id"] for row in rows] != [item["unit_id"] for item in items]:
        raise FidelityUnavailable("fidelity response has missing, duplicate, reordered or unexpected unit IDs")
    for item, row in zip(items, rows, strict=True):
        for field in ("source", "candidate"):
            quote = row[field + "_quote"]
            if not quote.strip() or quote not in item[field]:
                raise FidelityUnavailable(f"fidelity {field} evidence is not an exact unit quotation")
        if not row["reason"].strip():
            raise FidelityUnavailable("fidelity reason is empty")
    return rows
