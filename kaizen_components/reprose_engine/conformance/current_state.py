"""Bring an existing campaign's conformance work under the executing engine's checks."""

from __future__ import annotations

from time import perf_counter
from typing import Any

from . import identity
from .contracts import Failure, SHAPES, load_json, require, sealed
from .paths import artifacts, within, write_json

ARTIFACTS = ("inventory", "audit", "engine", "proposal", "candidate", "verification", "review")


def _read(folder: Any, kind: str) -> Any:
    file = within(folder, kind + ".json")
    return sealed(load_json(file), kind) if file.is_file() else None


def adjust(campaign_id: str, *, resume: bool = False, path: Any = None) -> dict[str, Any]:
    """Queue a current audit on engine changes, or an explicitly resumed rejected candidate."""

    from ..database import campaigns, conformance_state, tasks
    from .deployment import _staged

    row = campaigns.get(campaign_id, path=path)
    require(row is not None, "campaign", "The campaign is not registered")
    assert row is not None
    folder = artifacts(campaign_id)
    held = {kind: _read(folder, kind) for kind in ARTIFACTS}
    if held["inventory"] is None:
        return {}
    now = identity.current()
    changed = any(value is not None and value["implementation"] != now for value in held.values())
    rejected = row["stage"] == "review" and (
        held["review"] is None or held["review"]["condition"] != "verified"
        or held["verification"] is None
        or held["verification"]["condition"] not in ("verified", "review_required")
    )
    if not changed and not (resume and rejected):
        return {}
    if held["candidate"] is not None:
        _staged(folder, held["candidate"])
    try:
        return conformance_state.queue_refresh(campaign_id, now, path=path)
    except tasks.TaskRefused as exc:
        raise Failure(exc.reason, str(exc)) from exc


def _clear_batches(folder: Any) -> None:
    """Remove only owned derived batch JSON; source, candidate, evidence and native usage stay intact."""

    for kind in ("decompose", "repair", "review"):
        root = within(folder, kind)
        if not root.is_dir():
            continue
        for candidate in root.glob("round-*/*.json"):
            file = within(folder, candidate.relative_to(folder).as_posix())
            require(file.is_file(), "artifact", "A derived batch is not a regular file")
            file.unlink()


def _same_inventory(left: Any, right: Any) -> bool:
    return left is not None and all(left[key] == right[key] for key in SHAPES["inventory"])


def _same_operations(left: Any, right: Any) -> bool:
    return left is not None and all(left[key] == right[key]
                                    for key in ("removals", "retirements", "repairs", "findings"))


def prepare(step: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """Rebuild current facts, revalidate compatible placement, and require current model review."""

    from . import pipeline, proposal, render, review_rounds, verify
    from .deployment import _staged

    started = perf_counter()
    folder = step.folder
    old_inventory, old_engine = _read(folder, "inventory"), _read(folder, "engine")
    old_proposal, old_candidate = _read(folder, "proposal"), _read(folder, "candidate")
    if old_candidate is not None:
        _staged(folder, old_candidate)
    result, fallback = pipeline._audit(step)
    current_inventory, current_engine = _read(folder, "inventory"), _read(folder, "engine")
    _clear_batches(folder)
    reused = False
    checked_proposal = candidate = verification = files = None
    if old_proposal is not None and _same_inventory(old_inventory, current_inventory) \
            and _same_operations(old_engine, current_engine):
        value = {key: old_proposal[key] for key in SHAPES["proposal"] if key != "inventory_digest"}
        value["round"] = 1
        try:
            checked_proposal, found = proposal.validate(
                current_inventory, value, review_rounds.cited(pipeline._known(step), value))
            if not found:
                candidate, files = render.build(current_inventory, checked_proposal)
                verification = verify.verify(current_inventory, checked_proposal, candidate, files)
                reused = not verification["findings"]
        except Failure:
            reused = False
    for kind in ("proposal", "candidate", "verification", "review"):
        within(folder, kind + ".json").unlink(missing_ok=True)
    if reused:
        assert checked_proposal is not None and candidate is not None and verification is not None
        assert files is not None
        pipeline._write_staged(folder, files)
        write_json(folder / "proposal.json", checked_proposal)
        write_json(folder / "candidate.json", candidate)
        write_json(folder / "verification.json", verification)
        follow = pipeline._review_round(step, current_inventory, checked_proposal, candidate, verification, 1, {})
    else:
        follow = fallback
    result.update(placement_reused=reused, seconds=round(perf_counter() - started, 6),
                  current_engine=identity.current())
    return result, follow
