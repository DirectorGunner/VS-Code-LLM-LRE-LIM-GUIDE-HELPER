"""The advisory judge: the prompt it sends, the answer it accepts, and the one call that runs it.

The judge asks a configured text backend whether a candidate meets a rubric and how urgent acting
on it is: one yes or no plus one priority level, never a number and never a stored score. The
answer is parsed tolerantly, so anything outside the closed vocabularies reads as an absent verdict
rather than an invented one.

It is ADVISORY ONLY. It is not the final acceptance authority unless a deterministic verifier
confirms, and the caller, not the model, enforces that.
"""

from __future__ import annotations

import json
import time
from typing import Any

from .schemas.registry import EVAL_VERDICTS
from .schemas.registry_vocabulary import KAIZEN_ENUMS


_JUDGE_SYSTEM = (
    "You are a strict evaluation judge. Decide whether the CANDIDATE meets the RUBRIC, and how "
    "urgent acting on it is. "
    'Respond with ONLY a JSON object: {"verdict": "yes"|"no", "priority": '
    '"low"|"normal"|"high"|"critical", "reason": "<one sentence>"}. '
    "Output no prose outside the JSON."
)


def build_judge_prompt(rubric: str, candidate: str) -> str:
    """The exact prompt the judge sends: the closed answer shape, then the rubric and candidate."""
    return f"{_JUDGE_SYSTEM}\n\nRUBRIC:\n{rubric}\n\nCANDIDATE:\n{candidate}\n\nJSON:"


def parse_verdict(text: str) -> dict[str, Any]:
    """Tolerant parse of the judge's JSON answer; never raises.

    Anything outside the closed vocabularies becomes None, so an unreadable answer is an absent
    verdict rather than an invented one.
    """
    raw = text or ""
    def reject_constant(value: str) -> None:
        raise ValueError(f"non-finite JSON constant: {value}")

    decoder = json.JSONDecoder(parse_constant=reject_constant)
    data: dict[str, Any] | None = None
    for index, char in enumerate(raw):
        if char != "{":
            continue
        try:
            candidate, _end = decoder.raw_decode(raw[index:])
        except (TypeError, ValueError):
            continue
        if isinstance(candidate, dict):
            data = candidate
            break
    if data is None:
        return {"verdict": None, "priority": None, "reason": ""}
    verdict = str(data.get("verdict", "")).lower().strip()
    priority = str(data.get("priority", "")).lower().strip()
    return {
        "verdict": verdict if verdict in EVAL_VERDICTS else None,
        "priority": priority if priority in KAIZEN_ENUMS["priority"] else None,
        "reason": str(data.get("reason", ""))[:200],
    }


def judge_candidate(backend: Any, rubric: str, candidate: str) -> dict[str, Any]:
    """Run one judge call (deterministic); returns the parsed verdict + raw text + usage + latency."""
    prompt = build_judge_prompt(rubric, candidate)
    started = time.monotonic()
    result = backend.chat(prompt, temperature=0, max_tokens=512)
    latency_ms = int((time.monotonic() - started) * 1000)
    raw_usage = result.get("usage")
    usage = raw_usage if isinstance(raw_usage, dict) else {}
    return {
        "verdict": parse_verdict(result.get("text", "")),
        "raw_text": result.get("text", ""),
        "usage": usage,
        "latency_ms": latency_ms,
        "model": result.get("model", backend.model),
    }
