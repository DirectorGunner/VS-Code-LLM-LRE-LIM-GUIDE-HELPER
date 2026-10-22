"""Corpus preparation and deterministic accounting for fidelity regression tests."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import random
import time
from typing import Any

from kaizen_components.reprose_engine.classification.catalog import load_catalog, using_catalog
from kaizen_components.reprose_engine.verification import fidelity_contract as contract

REPO = Path(__file__).resolve().parents[2]
CORPUS = Path(__file__).with_name("fixtures") / "fidelity_corpus.json"
MODEL, EFFORT = "gpt-6-sol", "low"
SEED = 20261021


def write(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def load_cases(path: Path = CORPUS) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data["schema_version"] != 1 or data["design"] != "purposive-contrastive-regression":
        raise ValueError("unexpected corpus contract")
    cases = data["cases"]
    ids = [row["id"] for row in cases]
    if len(set(ids)) != len(ids) or set(row["partition"] for row in cases) != {"calibration", "held-out"}:
        raise ValueError("corpus IDs or partitions are invalid")
    for row in cases:
        if type(row["expected_accept"]) is not bool or not all(row[key] for key in ("source", "candidate", "reason")):
            raise ValueError("corpus case is incomplete")
    return cases


def _context_text(case: dict[str, Any], field: str) -> str:
    """Reassemble serialized context fragments without changing their characters."""
    value = case.get(field, "")
    return "".join(value) if isinstance(value, list) else value


def item_for(case: dict[str, Any]) -> dict[str, Any]:
    return {"unit_id": "case-" + contract.digest(case["id"])[:16],
            "source": case["source"], "candidate": case["candidate"],
            "heading": case.get("heading", case["family"]),
            "container": case.get("container", "cell" if case["family"] == "mixed-table" else "paragraph"),
            "before": _context_text(case, "before"), "after": _context_text(case, "after"),
            "context_clipped": case.get("context_clipped", False)}


def attempt_metrics(calls: list[dict[str, Any]]) -> dict[str, int]:
    """Account every retained native attempt, including unsuccessful protocol corrections."""
    return {"native_calls": len(calls), "native_failed_calls": sum(row["outcome"] == "failed" for row in calls),
            "retries": sum((row.get("detail") or {}).get("protocol_attempt") == 2 for row in calls)}


def batches(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for case in cases:
        groups.setdefault(case.get("batch_group", "selected"), []).append(case)
    result = []
    for ordered in groups.values():
        random.Random(SEED).shuffle(ordered)
        result.extend({"items": [item_for(row) for row in ordered[start:start + contract.MAX_BATCH_UNITS]]}
                      for start in range(0, len(ordered), contract.MAX_BATCH_UNITS))
    return result


def metrics(cases: list[dict[str, Any]], verdicts: list[dict[str, Any]]) -> dict[str, Any]:
    by_id = {row["unit_id"]: row for row in verdicts}
    if len(by_id) != len(verdicts) or set(by_id) - {item_for(row)["unit_id"] for row in cases}:
        raise ValueError("evaluation verdict IDs are duplicated or unrequested")
    counts: Counter[str] = Counter()
    families: dict[str, Counter[str]] = {}
    outcomes = []
    for case in cases:
        family = families.setdefault(case["family"], Counter())
        family["selected"] += 1
        row = by_id.get(item_for(case)["unit_id"])
        if row is None:
            counts["unobserved"] += 1
            family["unobserved"] += 1
            continue
        accepted = row["status"] == "faithful" and row["readable"]
        outcome = ("correct" if accepted == case["expected_accept"]
                   else "false_accept" if accepted else "false_reject")
        for group in (counts, family):
            group["observed"] += 1
            group[outcome] += 1
            group[row["status"]] += 1
            group["unreadable"] += not row["readable"]
        outcomes.append({"case_id": case["id"], "family": case["family"], "expected_accept": case["expected_accept"],
                         "actual_accept": accepted, "outcome": outcome, "verdict": row, "gold_reason": case["reason"]})
    return {"design": "purposive-contrastive-regression", "selected": len(cases),
            **{key: counts[key] for key in ("observed", "unobserved", "correct", "false_accept", "false_reject",
                                           "faithful", "changed", "uncertain", "unreadable")},
            "families": {key: dict(value) for key, value in sorted(families.items())}, "outcomes": outcomes}


def evaluate(cases: list[dict[str, Any]], caller: Any, catalog: Any, output: Path) -> dict[str, Any]:
    began = time.monotonic()
    verdicts: list[dict[str, Any]] = []
    error = None
    attempted = 0
    result = {**metrics(cases, verdicts), "attempted_calls": 0, "state": "running"}
    write(output / "results.json", result)
    for request in batches(cases):
        attempted += 1
        write(output / "results.json", {**result, "attempted_calls": attempted, "state": "running"})
        try:
            with using_catalog(catalog):
                value = caller.call("fidelity", request)
            verdicts.extend(contract.answer(value, request))
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        finally:
            result = {**metrics(cases, verdicts), "attempted_calls": attempted,
                      "state": "failed" if error else "running",
                      "elapsed_seconds": round(time.monotonic() - began, 3), "error": error,
                      "unrecorded_call": getattr(caller, "unrecorded_call", None)}
            write(output / "results.json", result)
        if error is not None:
            break
    result["state"] = "failed" if error else "completed"
    write(output / "results.json", result)
    return result


def freeze(output: Path, partition: str, corpus_path: Path = CORPUS, *, effort: str = EFFORT) -> None:
    if output.exists():
        raise ValueError("a frozen evaluation folder is retained, never overwritten")
    if effort not in {"low", "medium"}:
        raise ValueError("evaluation effort must be a verified supported setting")
    corpus_path = corpus_path.resolve(strict=True)
    corpus_rel = corpus_path.relative_to(REPO.resolve()).as_posix()
    cases = load_cases(corpus_path)
    selected = [row for row in cases if row["partition"] == partition]
    catalog = load_catalog()
    requests = batches(selected)
    for request in requests:
        contract.prompt(request, catalog)
    manifest = {"schema_version": 1, "partition": partition, "selected": len(selected),
                "corpus_path": corpus_rel, "corpus_sha256": sha256(corpus_path.read_bytes()).hexdigest(),
                "catalog_sha256": catalog.digest,
                "instructions_sha256": contract.digest(contract.instructions(catalog)),
                "evaluator_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
                "requests_sha256": contract.digest(requests), "model": MODEL, "effort": effort,
                "seed": SEED, "max_calls": len(requests), "logical_requests": len(requests),
                "max_native_calls": 2 * len(requests), "wall_seconds": 600,
                "frozen_at": datetime.now(timezone.utc).isoformat()}
    output.mkdir(parents=True)
    (output / "corpus.json").write_bytes(corpus_path.read_bytes())
    write(output / "requests.json", requests)
    write(output / "manifest.json", manifest)
    print(json.dumps(manifest))
