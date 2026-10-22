"""The supervisor's policy facts and the application of its decisions.

The facts: which finding codes recur over a review's batch and over the recent window, which files repeat their
previous rejection, what a completed file costs in runner calls and dollars, which guidance addenda the campaign's
catalog offers and which are in force, and the codes the runner's own local checks refused before each answer it
gave, which show what the model keeps getting wrong before the verifier sees it. The applications: the policy event
every later packet reads, the hold that keeps a dropped addendum in force until enough clean files have passed, the
retirement of files whose further attempts are pointless, and the quiet batch that needs no call.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Iterable, Mapping

from kaizen_components.paths import shown_error
from ..database import records, tasks
from ..database.connection import DatabaseError

# The event kind that carries the campaign's active guidance; the newest one is the policy in force.
POLICY_EVENT = "supervisor-policy"
# The most codes one file's facts list, and the longest file path they show.
MAX_CODES = 20
MAX_REL_CHARS = 512
# The outcomes a decision may retire a file for: a verdict on the file, never an environment failure.
RETIRABLE_OUTCOMES = frozenset({"rejected", "flagged", "claim-failed"})


def finding_code(item: Any) -> str | None:
    """The code of a rendered finding, ``span:CODE:message``, or None for anything else."""

    if not isinstance(item, str):
        return None
    parts = item.split(":", 2)
    return parts[1] if len(parts) >= 2 and parts[1] else None


def _distinct_codes(items: Any) -> list[str]:
    codes: list[str] = []
    for item in items if isinstance(items, list) else ():
        code = finding_code(item)
        if code is not None and code not in codes:
            codes.append(code)
    return codes


def codes_of(result: Mapping[str, Any]) -> list[str]:
    """The distinct finding codes of one result, in order of first appearance."""

    return _distinct_codes(result.get("findings"))


def review_codes_of(result: Mapping[str, Any]) -> list[str]:
    """The distinct codes of one result's review findings, the meaning differences the verifier recorded against a
    completed file, in order of first appearance."""

    return _distinct_codes(result.get("review"))


def _runner_facts(result: Mapping[str, Any]) -> Mapping[str, Any]:
    runner = result.get("runner")
    return runner if isinstance(runner, Mapping) else {}


def inner_counts_of(result: Mapping[str, Any]) -> dict[str, int]:
    """The codes the runner's local checks refused within one result's claim, each with its count, from the
    result's runner facts."""

    codes = _runner_facts(result).get("inner_codes")
    if not isinstance(codes, Mapping):
        return {}
    return {str(code): count for code, count in codes.items() if type(count) is int and count > 0}


def inner_codes_of(result: Mapping[str, Any]) -> list[str]:
    """The distinct codes the runner's local checks refused within one result's claim, the most counted first."""

    counted = inner_counts_of(result)
    return sorted(counted, key=lambda code: (-counted[code], code))


def repair_rounds_of(result: Mapping[str, Any]) -> int:
    """The repair rounds the runner made within one result's claim, from its runner facts, or 0."""

    rounds = _runner_facts(result).get("repair_rounds")
    return rounds if type(rounds) is int and rounds >= 0 else 0


def statistics(
    batch: Iterable[Mapping[str, Any]], recent: Iterable[Mapping[str, Any]], previous: Mapping[str, list[str]],
) -> dict[str, Any]:
    """Finding codes, review codes and the runner's inner codes counted over the batch and over the recent window,
    and per file of the batch its outcome, its codes, its review codes, its inner codes and repair rounds, and
    whether its rejection repeats the codes of its previous one, which ``previous`` holds by file."""

    batch_codes: Counter[str] = Counter()
    batch_review: Counter[str] = Counter()
    batch_inner: Counter[str] = Counter()
    files: list[dict[str, Any]] = []
    for result in batch:
        codes = codes_of(result)
        review = review_codes_of(result)
        batch_codes.update(codes)
        batch_review.update(review)
        batch_inner.update(inner_counts_of(result))
        rel = str(result.get("rel"))[:MAX_REL_CHARS]
        before = previous.get(rel)
        files.append({
            "rel": rel, "outcome": result.get("outcome"), "codes": codes[:MAX_CODES], "review": review[:MAX_CODES],
            "inner_codes": inner_codes_of(result)[:MAX_CODES], "repair_rounds": repair_rounds_of(result),
            "repeated_rejection": bool(codes) and before is not None and sorted(before) == sorted(codes),
        })
    recent_codes: Counter[str] = Counter()
    recent_review: Counter[str] = Counter()
    recent_inner: Counter[str] = Counter()
    for row in recent:
        recent_codes.update(codes_of(row))
        recent_review.update(review_codes_of(row))
        recent_inner.update(inner_counts_of(row))
    return {
        "batch_codes": dict(sorted(batch_codes.items())),
        "recent_codes": dict(sorted(recent_codes.items())),
        "batch_review_codes": dict(sorted(batch_review.items())),
        "recent_review_codes": dict(sorted(recent_review.items())),
        "batch_inner_codes": dict(sorted(batch_inner.items())),
        "recent_inner_codes": dict(sorted(recent_inner.items())),
        "files": files,
    }


def remember(batch: Iterable[Mapping[str, Any]], previous: dict[str, list[str]]) -> None:
    """Keep each rejected file's latest codes for the next review's repetition check, and forget a completed file."""

    for result in batch:
        rel = str(result.get("rel"))
        if result.get("outcome") == "completed":
            previous.pop(rel, None)
            continue
        codes = codes_of(result)
        if codes:
            previous[rel] = codes


def quiet(batch: Iterable[Mapping[str, Any]]) -> bool:
    """Whether a batch holds completed results alone, none with a review finding, which no supervisor needs to
    judge."""

    rows = list(batch)
    return bool(rows) and all(row.get("outcome") == "completed" and not review_codes_of(row) for row in rows)


def retirable(batch: Iterable[Mapping[str, Any]]) -> list[str]:
    """The files of a batch a decision may retire: those a verdict refused, never an environment failure."""

    return sorted({str(row.get("rel")) for row in batch if row.get("outcome") in RETIRABLE_OUTCOMES})


def guidance_available(catalog: Any) -> list[dict[str, Any]]:
    """The addenda the campaign's catalog offers: each name, what it teaches, the finding codes it answers, the
    content profiles whose campaigns carry it from admission and the clean files it is held for before a drop."""

    entries = getattr(catalog, "guidance", None) or {}
    return [{"name": name, "description": entry["description"], "findings": list(entry["findings"]),
             "at_admission_for": list(entry.get("at_admission_for") or []), "hold_files": hold_of(entry)}
            for name, entry in entries.items()]


def admission_guidance(catalog: Any, profile: Any) -> list[str]:
    """The addenda the campaign's templates carry from admission for its content profile, in the catalog's order:
    each whose at_admission_for names the profile."""

    entries = getattr(catalog, "guidance", None) or {}
    return [name for name, entry in entries.items() if profile in (entry.get("at_admission_for") or [])]


def hold_of(entry: Mapping[str, Any]) -> int:
    """The addendum's hold: the completed files without any of its codes a review must have counted since it was
    named before a decision may drop it, as its catalog entry declares, or 0."""

    hold = entry.get("hold_files")
    return hold if type(hold) is int and hold >= 0 else 0


def _codes_seen(result: Mapping[str, Any]) -> set[str]:
    return set(codes_of(result)) | set(review_codes_of(result)) | set(inner_counts_of(result))


def count_clean(
    batch: Iterable[Mapping[str, Any]], catalog: Any, active: Iterable[str], clean: dict[str, int],
) -> None:
    """Advance each active addendum's count of clean files in ``clean``: a completed result carrying none of the
    addendum's codes, as a verdict finding, a review finding or a code the runner's local checks refused, adds one;
    a result carrying one of its codes sets the count back to zero; any other result leaves it."""

    entries = getattr(catalog, "guidance", None) or {}
    names = [name for name in active if name in entries]
    for result in batch:
        seen = _codes_seen(result)
        for name in names:
            if seen & set(entries[name]["findings"]):
                clean[name] = 0
            elif result.get("outcome") == "completed":
                clean[name] = clean.get(name, 0) + 1


def held_addenda(named: Iterable[str], active: Iterable[str], catalog: Any, clean: Mapping[str, int]) -> list[str]:
    """The active addenda a decision drops that stay in force: each whose clean files since it was named are fewer
    than its hold, in the active list's order."""

    entries = getattr(catalog, "guidance", None) or {}
    chosen = set(named)
    return [name for name in active if name not in chosen and clean.get(name, 0) < hold_of(entries.get(name) or {})]


def hold_facts(active: Iterable[str], catalog: Any, clean: Mapping[str, int]) -> dict[str, dict[str, int]]:
    """Each active addendum's clean files since it was named and the hold they must reach before a decision may drop
    it."""

    entries = getattr(catalog, "guidance", None) or {}
    return {name: {"clean_files": clean.get(name, 0), "hold_files": hold_of(entries.get(name) or {})}
            for name in active}


def active_guidance(campaign_id: str | None, catalog: Any, database: Any) -> list[str]:
    """The guidance in force: the newest policy event's list, keeping the names the catalog offers, in its order;
    none for a controller whose campaign is unknown."""

    if campaign_id is None:
        return []
    try:
        rows = records.recent_events(campaign_id, kinds=(POLICY_EVENT,), limit=1, path=database)
    except DatabaseError:
        return []
    if not rows:
        return []
    detail = rows[0].get("detail")
    named = detail.get("guidance") if isinstance(detail, dict) else None
    if not isinstance(named, list):
        return []
    offered = getattr(catalog, "guidance", None) or {}
    return [name for name in offered if name in named]


def cost_facts(campaign_id: str | None, database: Any) -> dict[str, Any]:
    """The runner's calls and cost so far, and both per completed file, or why they are unavailable. The USD facts
    are null when no runner call reported a cost: a Codex call records tokens and no cost, and a run on Codex
    runners is never read as free."""

    if campaign_id is None:
        return {"available": False, "error": "campaign id unknown"}
    try:
        runner = records.usage_totals(campaign_id, path=database)["runner"]
        counted = tasks.counts(campaign_id, path=database)
    except DatabaseError as exc:
        return {"available": False, "error": f"{type(exc).__name__}: {shown_error(exc)}"[:400]}
    completed = sum(kinds.get("author", {}).get("done", 0) for kinds in counted["by_shard"].values())
    calls, cost, reported = int(runner["calls"]), float(runner["cost"]), int(runner.get("cost_calls", 0))
    return {
        "available": True, "runner_calls": calls, "runner_calls_with_cost": reported,
        "runner_cost_usd": round(cost, 4) if reported else None, "completed_files": completed,
        "calls_per_completed_file": round(calls / completed, 2) if completed else None,
        "cost_per_completed_file_usd": round(cost / completed, 4) if completed and reported else None,
    }


def retire_files(
    campaign_id: str | None, rels: Iterable[str], *, reason: str, controller_id: str, call_id: str | None,
    database: Any,
) -> list[str]:
    """Set each named file's author task aside for good, and return the files whose task the database changed; a
    file the campaign does not hold, or whose task is claimed or done, is left as it is, and an unknown campaign
    retires nothing."""

    retired: list[str] = []
    if campaign_id is None:
        return retired
    for rel in rels:
        try:
            task = tasks.retire(campaign_id, rel, {
                "reason": str(reason)[:400], "controller_id": controller_id, "call_id": call_id,
            }, path=database)
        except (tasks.TaskRefused, DatabaseError):
            continue
        if task is not None:
            retired.append(rel)
    return retired


__all__ = (
    "POLICY_EVENT",
    "active_guidance",
    "admission_guidance",
    "codes_of",
    "review_codes_of",
    "cost_facts",
    "finding_code",
    "guidance_available",
    "quiet",
    "remember",
    "retirable",
    "retire_files",
    "statistics",
)
