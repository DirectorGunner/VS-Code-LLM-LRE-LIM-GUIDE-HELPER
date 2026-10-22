"""Place a clearly associated example before its explanation under document-type template rules."""

from __future__ import annotations

from time import perf_counter
from typing import Any

from . import proposal, templates
from .inventory import source_bytes


def _role(source: Any, unit: Any) -> str:
    headings = [item["text"] for item in unit["ancestry"]]
    headings += [source["blocks"][i]["text"] for i in unit["blocks"]
                 if source["blocks"][i]["kind"] == "heading"]
    context = " ".join([source["path"], *headings])
    if templates.pattern("common.example_order.reference").search(context):
        return "reference"
    if templates.pattern("common.example_order.guide").search(context):
        return "guide"
    return "unknown"


def _explanation(text: str) -> str | None:
    if len(text) > templates.number("common.example_order.prose_limit"):
        return None
    if not templates.pattern("common.example_order.introduction").fullmatch(text):
        return None
    if templates.pattern("common.example_order.prerequisite").search(text):
        return None
    directions = list(templates.pattern("common.example_order.forward").finditer(text))
    if len(directions) > 1:
        return None
    if directions:
        found = directions[0]
        replacement = templates.mapping("common.example_order.backward").get(found.group(0).casefold())
        if replacement is None:
            return None
        if found.group(0)[0].isupper():
            replacement = replacement[0].upper() + replacement[1:]
        text = text[:found.start()] + replacement + text[found.end():]
    return text.rstrip()[:-1].rstrip().rstrip(".") + "."


def _pair(source: Any, unit: Any) -> tuple[Any, Any] | None:
    members = [source["blocks"][i] for i in unit["blocks"]]
    pairs = [(left, right) for left, right in zip(members, members[1:])
             if left["kind"] == "paragraph" and right["kind"] == "fence"]
    if len(pairs) != 1 or pairs[0][1] is not members[-1]:
        return None
    before, code = pairs[0]
    classified = next((item for item in unit["code"] if item["start"] == code["start"]), None)
    if classified is None or not classified["closed"] or classified["class"] not in ("complete", "fragment"):
        return None
    return before, code


def operations(inventory: Any, blocked: set[str]) -> tuple[list[Any], list[Any], dict[str, Any]]:
    """Return current findings, content repairs and measured coverage; generated/README/license roles stay exact."""

    started = perf_counter()
    findings: list[Any] = []
    repairs: list[Any] = []
    metrics: dict[str, Any] = {"units": 0, "eligible": 0, "changed": 0, "blocked": 0,
                               "guide": 0, "reference": 0, "unknown": 0}
    for source in inventory["sources"]:
        if source["role"] != "markdown":
            continue
        raw = source_bytes(source)
        for unit in source["units"]:
            metrics["units"] += 1
            role = _role(source, unit)
            metrics[role] += 1
            pair = _pair(source, unit)
            if role != "guide" or pair is None:
                continue
            metrics["eligible"] += 1
            if unit["id"] in blocked:
                metrics["blocked"] += 1
                continue
            paragraph, code = pair
            introduction = raw[paragraph["start"]:paragraph["end"]].decode("utf-8").strip()
            explanation = _explanation(introduction)
            if explanation is None or raw[paragraph["end"]:code["start"]].strip():
                metrics["blocked"] += 1
                continue
            fence = raw[code["start"]:code["end"]].decode("utf-8")
            before = raw[paragraph["start"]:code["end"]].decode("utf-8")
            separator = "\n" if fence.endswith("\n") else "\n\n"
            after = fence + separator + explanation + ("\n" if before.endswith("\n") else "")
            identifier = f"example-order-{len(findings) + 1}"
            reason = "Place the associated example before its explanation and update its directional reference."
            findings.append({"id": identifier, "code": "example_order", "path": source["path"],
                             "offset": paragraph["start"], "line": paragraph["line"] + 1,
                             "unit": unit["id"], "detail": reason})
            repairs.append({"unit": unit["id"], "kind": "content", "before": before, "after": after,
                            "parts": None, "reason": reason, "evidence": [identifier],
                            "at": proposal.position(raw, unit, paragraph["start"])})
            metrics["changed"] += 1
    metrics["seconds"] = round(perf_counter() - started, 6)
    return findings, repairs, metrics
