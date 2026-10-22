"""Commit-before-work admission and recovery of kernel-owned Windows launch jobs."""

from __future__ import annotations

from kaizen_components.message_display import capture as owned_capture, text as owned_text
from . import launcher_diagnostics as _diagnostics

import json
from pathlib import Path
import time
from typing import Any, Callable

from .launcher_process import _identity_valid, _same_identity

LAUNCH_CONTRACT = "complete-before-work/v1"
JOB_CONTRACT = "windows-owned-job-list/v1"


def wait_for_commit(path: Path, identifier: str, index: int, token: str) -> None:
    """A bound child cannot enter campaign work until every sibling is activated."""
    from .launcher_binding import MAX_JOURNAL_BYTES, read_journal

    deadline = time.monotonic() + 300.0
    while True:
        raw = read_journal(path)
        if len(raw) > MAX_JOURNAL_BYTES:
            raise _diagnostics.construct(ValueError, owned_text('recovery.transaction.journal_bound'))
        record = json.loads(raw)
        if record.get("launch_contract") is None:
            return
        problem_display = []
        problem = _diagnostics.relay(problem_display, contract_problem, path.parent, record)
        if problem:
            raise _diagnostics.failure(ValueError, problem, problem_display)
        rows = record["controllers"]
        if record.get("launch_id") != identifier or not any(
            row["index"] == index and row["launch_token"] == token for row in rows
        ):
            raise _diagnostics.construct(ValueError, owned_text('recovery.transaction.commit_binding'))
        if record.get("launch_complete_at"):
            return
        creator = record["creator"]
        from .launcher_job import observe_owner

        observed = observe_owner(creator)
        if not _identity_valid(observed, creator["pid"], windows=True) or not _same_identity(
            creator, observed, windows=True
        ):
            raise _diagnostics.construct(ValueError, owned_text('recovery.transaction.creator_ended'))
        if time.monotonic() >= deadline:
            raise _diagnostics.construct(ValueError, owned_text('recovery.transaction.commit_timeout'))
        time.sleep(0.05)


def contract_problem(directory: Path, record: dict, *, _display=None) -> str | None:
    from . import launcher_job

    if record.get("launch_contract") != LAUNCH_CONTRACT or record.get("platform") != "windows":
        return _diagnostics.record(owned_text('recovery.transaction.contract'), _display)
    rows = record.get("controllers")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 64:
        return _diagnostics.record(owned_text('recovery.transaction.inventory'), _display)
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict) or row.get("index") != index:
            return _diagnostics.record(owned_text('recovery.transaction.index'), _display)
        try:
            name = launcher_job.make_name(record["launch_id"], index, row.get("launch_token"))
        except (KeyError, TypeError, ValueError):
            return _diagnostics.record(owned_text('recovery.transaction.token'), _display)
        expected = directory / f"controller-{record['launch_id']}-{index}.log"
        if (row.get("job_contract") != JOB_CONTRACT or row.get("job_name") != name
                or not isinstance(row.get("log_path"), str)
                or Path(row["log_path"]).resolve(strict=False) != expected.resolve(strict=False)):
            return _diagnostics.record(owned_text('recovery.transaction.binding'), _display)
        if "launch_complete_at" in record and (
            row.get("activated") is not True
            or not _identity_valid(row.get("birth_identity"), row.get("pid"), windows=True)
        ):
            return _diagnostics.record(owned_text('recovery.transaction.identities'), _display)
    return None


def _creator_absence(record: dict, capture: Callable, *, _display=None) -> tuple[dict | None, str | None]:
    creator = record["creator"]
    current = capture(creator["pid"])
    if isinstance(current, dict) and current.get("state") == "unavailable" and current.get("reason") == "exited":
        return current, None
    if _identity_valid(current, creator["pid"], windows=True):
        if not _same_identity(creator, current, windows=True):
            return current, None
        return None, _diagnostics.record(owned_text('recovery.transaction.active'), _display)
    return None, _diagnostics.record(owned_text('recovery.transaction.creator'), _display)


def reconcile(directory: Path, record: dict, *, capture_identity: Callable,
              apply: bool, observe_owner: Callable | None = None, _display=None) -> tuple[dict | None, str | None]:
    """Only uncommitted work can be cancelled; committed live work remains owned."""
    from . import launcher_job

    problem = _diagnostics.relay(_display, contract_problem, directory, record)
    if problem:
        return None, problem
    incomplete = "launch_complete_at" not in record
    creator = None
    if incomplete:
        capture = capture_identity if observe_owner is None else lambda pid: observe_owner(record["creator"])
        creator, problem = _diagnostics.relay(_display, _creator_absence, record, capture)
        if problem:
            return None, problem
    observations = []
    for row in record["controllers"]:
        observed = launcher_job.inspect_name(row["job_name"])
        if observed.get("state") == "unavailable":
            return None, _diagnostics.record(owned_text('recovery.transaction.query', index=owned_capture(row['index']), observed=owned_capture(observed)), _display)
        if observed.get("state") == "active":
            if type(count := observed.get("active_processes")) is not int or count < 1:
                return None, _diagnostics.record(owned_text('recovery.transaction.count'), _display)
            if incomplete and apply:
                observed = launcher_job.terminate_and_wait(row["job_name"])
                if observed.get("state") != "empty":
                    return None, _diagnostics.record(owned_text('recovery.transaction.cleanup', index=owned_capture(row['index']), observed=owned_capture(observed)), _display)
            elif incomplete:
                observed = {**observed, "preview_action": "terminate-uncommitted-job"}
        if observed.get("state") not in {"empty", "active"}:
            return None, _diagnostics.record(owned_text('recovery.transaction.observation'), _display)
        observations.append({"index": row["index"], "job_name": row["job_name"], "observation": observed})
    if not incomplete and any(item["observation"]["state"] == "active" for item in observations):
        # Keep the journal readable for siblings that have not captured binding yet.
        return {"active_launch": True, "controllers": observations}, None
    return {"controllers": observations, "creator_observation": creator}, None


def proof_problem(directory: Path, record: dict, proof: dict, *, _display=None) -> str | None:
    problem = _diagnostics.relay(_display, contract_problem, directory, record)
    if problem:
        return problem
    observations = proof.get("controllers")
    if not isinstance(observations, list) or len(observations) != len(record["controllers"]):
        return _diagnostics.record(owned_text('recovery.transaction.proof_inventory'), _display)
    if "launch_complete_at" not in record:
        current = proof.get("creator_observation")
        identity = record["creator"]
        if not (isinstance(current, dict) and (
            (current.get("state") == "unavailable" and current.get("reason") == "exited")
            or (_identity_valid(current, identity["pid"], windows=True)
                and not _same_identity(identity, current, windows=True))
        )):
            return _diagnostics.record(owned_text('recovery.transaction.proof_creator'), _display)
    for row, saved in zip(record["controllers"], observations):
        if not isinstance(saved, dict):
            return _diagnostics.record(owned_text('recovery.transaction.proof'), _display)
        observed = saved.get("observation")
        if (saved.get("index") != row["index"] or saved.get("job_name") != row["job_name"]
                or not isinstance(observed, dict) or observed.get("state") != "empty"
                or observed.get("active_processes") != 0
                or observed.get("reason") not in {"job_absent_after_last_owner", "job_empty"}
                or "preview_action" in observed):
            return _diagnostics.record(owned_text('recovery.transaction.proof_empty'), _display)
    return None
