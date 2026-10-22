"""Gracefully drain every controller of one campaign shard through stop requests on their database rows, with the
process-table, identity and tree helpers the identity-safe stop builds on."""

from __future__ import annotations

from kaizen_components.paths import shown_error, shown_path
from kaizen_components.message_display import capture as owned_capture, text as owned_text
from . import launcher_diagnostics as _diagnostics

import os
from pathlib import Path
from typing import Any, Callable

from ... import process_identity
from .. import campaign_layout
from ..database import controllers, records
from ..database.connection import DatabaseError
from . import cleanup_failures, harness_identity, stop_quiescence


ProcessTable = dict[int, tuple[int, str]]
Identity = dict[str, Any]

ABSENCE_PROBES, ABSENCE_PROBE_SLEEP = 4, 0.05
# The event a stop records with the identities it is about to terminate, so an interrupted stop finds them again.
STOP_TARGETS_EVENT = "stop-targets"
# The stop reason a controller row ends with once a stop has proven its process tree absent.
TERMINATED = "terminated"


def _normal_identity(value: Any, *, pid: int | None = None) -> Identity | None:
    if not isinstance(value, dict) or value.get("state") != "ok":
        return None
    raw_pid = value.get("pid")
    created = value.get("creation_time_100ns")
    image = value.get("image_path")
    if (
        not isinstance(raw_pid, int)
        or isinstance(raw_pid, bool)
        or raw_pid < 1
        or (pid is not None and raw_pid != pid)
        or not isinstance(created, int)
        or isinstance(created, bool)
        or created < 1
        or not isinstance(image, str)
        or not image
    ):
        return None
    return {"state": "ok", "pid": raw_pid, "creation_time_100ns": created, "image_path": image}


def _recorded_root_identity(controller: dict[str, Any]) -> tuple[Identity | None, str]:
    """The process identity a controller row recorded when it joined, when it names a Python process."""

    identity = _normal_identity(controller.get("process_identity"), pid=controller.get("pid"))
    if identity is None:
        return None, "controller has no usable recorded process identity"
    if harness_identity._stem(identity["image_path"]) not in {"python", "pythonw"}:
        return None, f"recorded process is not Python: {identity['image_path']}"
    return identity, ""


def _stored_targets(
    controller: dict[str, Any], root_identity: Identity, *, database: Path | None,
) -> tuple[list[Identity], str]:
    """The identities an earlier stop of this controller row persisted before terminating, the root first.

    Targets recorded for an earlier row under the same ID do not count, since a process reusing the ID joined anew.
    """

    recorded = records.recent_events(
        controller["campaign_id"], kinds=(STOP_TARGETS_EVENT,), controller_id=controller["controller_id"],
        limit=1, path=database,
    )
    detail = recorded[0]["detail"] if recorded else None
    if not isinstance(detail, dict) or detail.get("started_at") != controller["started_at"]:
        return [], ""
    value = detail.get("targets")
    if not isinstance(value, list) or not value:
        return [], "recorded stop targets are malformed"
    targets: list[Identity] = []
    pids: set[int] = set()
    for item in value:
        target = _normal_identity(item)
        if target is None or target["pid"] in pids:
            return [], "recorded stop targets are malformed"
        pids.add(target["pid"])
        targets.append(target)
    root_index = next(
        (index for index, target in enumerate(targets)
         if process_identity.same_identity(target, root_identity)), None,
    )
    if root_index is None:
        return [], "recorded stop targets omit the controller process"
    return [targets[root_index], *targets[:root_index], *targets[root_index + 1 :]], ""


def _same_target(left: Identity, right: Identity) -> bool:
    return process_identity.same_identity(left, right)


def _persist_targets(controller: dict[str, Any], targets: list[Identity], *, database: Path | None) -> None:
    """Record the identities this stop is about to terminate, bound to the controller row it read."""

    records.event(
        controller["campaign_id"], STOP_TARGETS_EVENT,
        {"started_at": controller["started_at"], "targets": targets},
        controller_id=controller["controller_id"], path=database,
    )


def _rows(campaign_root: Path, database: Path | None) -> list[dict[str, Any]]:
    """The controller rows of one campaign shard that have not ended, live or stale, in controller ID order."""

    campaign_id = campaign_layout.campaign_id(campaign_root)
    shard = campaign_layout.shard_of(campaign_root)
    return sorted(
        (row for row in controllers.listing(campaign_id, path=database)
         if row["shard"] == shard and row["state"] != "ended"),
        key=lambda row: row["controller_id"],
    )


def request_shutdown(campaign_root: Path, *, database: Path | None = None) -> dict[str, Any]:
    """Ask every controller of one campaign shard that has not ended to stop claiming.

    Each worker finishes its current file and claims nothing more, and each controller ends once its workers are
    idle. A row whose heartbeat is stale is asked too, so a controller that is alive but slow to beat still drains.
    """

    root = Path(campaign_root).resolve(strict=True)
    requested: list[str] = []
    for row in _rows(root, database):
        requested += controllers.request_stop(controller_id=row["controller_id"], reason="shutdown", path=database)
    live = {row["controller_id"] for row in controllers.live(campaign_id=campaign_layout.campaign_id(root),
                                                             path=database)}
    return {
        "campaign_root": shown_path(root),
        "live_controllers": sum(1 for controller_id in requested if controller_id in live),
        "stop_requested": requested,
    }


def _read_table() -> ProcessTable:
    if os.name != "nt":
        raise _diagnostics.construct(OSError, owned_text('recovery.table.platform'))
    return harness_identity._process_table()


def _validated_table(read: Callable[[], ProcessTable]) -> ProcessTable:
    try:
        value = read()
    except Exception as exc:  # noqa: BLE001 - emergency control must fail closed
        raise _diagnostics.construct(OSError, owned_text('recovery.table.unavailable', error=owned_capture(exc))) from exc
    if not isinstance(value, dict):
        raise _diagnostics.construct(OSError, owned_text('recovery.table.missing'))
    if not value:
        raise _diagnostics.construct(OSError, owned_text('recovery.table.empty'))
    table: ProcessTable = {}
    for raw_pid, entry in value.items():
        # Toolhelp includes the idle sentinel, which is not a terminable PID.
        if (type(raw_pid) is int and raw_pid == 0 and isinstance(entry, tuple)
                and len(entry) == 2 and type(entry[0]) is int
                and entry == (0, "[System Process]")):
            continue
        if (
            not isinstance(raw_pid, int)
            or isinstance(raw_pid, bool)
            or raw_pid < 1
            or not isinstance(entry, tuple)
            or len(entry) != 2
            or not isinstance(entry[0], int)
            or isinstance(entry[0], bool)
            or not isinstance(entry[1], str)
            or not entry[1]
        ):
            raise _diagnostics.construct(OSError, owned_text('recovery.table.entries'))
        table[raw_pid] = (entry[0], entry[1])
    if not table:
        raise _diagnostics.construct(OSError, owned_text('recovery.table.rows'))
    return table


def _capture(capture: Callable[[int], Identity], pid: int, *, _display=None) -> Identity:
    try:
        value = capture(pid)
    except Exception as exc:  # noqa: BLE001 - uncertainty is a typed unavailable capture
        return {"state": "unavailable", "reason": _diagnostics.append(_display, owned_text('rollback.capture.failed', error=owned_capture(exc)))}
    return value if isinstance(value, dict) else {
        "state": "unavailable",
        "reason": _diagnostics.append(_display, owned_text('rollback.capture.missing')),
    }


def _identity_absent(
    table: ProcessTable, expected: Identity, capture: Callable[[int], Identity], *, _display=None
) -> tuple[bool | None, str]:
    pid = expected["pid"]
    if pid not in table:
        return True, ""
    current_display = []
    current_raw = _capture(capture, pid, _display=current_display)
    if current_raw.get("state") != "ok":
        if current_raw.get("reason") == process_identity.REASON_EXITED:
            return True, ""
        reason = _diagnostics.at(current_raw.get("reason") or owned_text('rollback.capture.unavailable'), current_display, conversion='s')
        return None, _diagnostics.append(_display, reason)
    current = _normal_identity(current_raw, pid=pid)
    if current is None:
        return None, _diagnostics.append(_display, owned_text('rollback.capture.malformed'))
    return not _same_target(current, expected), ""


def _prove_absence(
    read: Callable[[], ProcessTable],
    capture: Callable[[int], Identity],
    targets: list[Identity],
    root_pid: int,
    pause: Callable[[float], None],
    *, _display=None,
) -> tuple[bool, str]:
    planned_pids = {target["pid"] for target in targets}
    survivors: list[int] = []
    unplanned: list[int] = []
    for attempt in range(ABSENCE_PROBES):
        try:
            table = _validated_table(read)
        except OSError as exc:
            return False, _diagnostics.append(_display, owned_capture(exc, conversion='s'))
        undecidable: list[str] = []
        undecidable_display = []
        survivors = []
        for target in targets:
            detail_display = []
            absent, detail = _identity_absent(table, target, capture, _display=detail_display)
            if absent is None:
                undecidable.append(_diagnostics.append(undecidable_display, owned_text('rollback.pid.detail', pid=owned_capture(target['pid']), detail=_diagnostics.at(detail, detail_display))))
            elif not absent:
                survivors.append(target["pid"])
        unplanned = [
            pid
            for pid in stop_quiescence.descendant_pids(table, root_pid)
            if pid not in planned_pids
        ]
        if not undecidable and not survivors and not unplanned:
            return True, ""
        if undecidable:
            joined = _diagnostics.joined_values(undecidable, undecidable_display)
            return False, _diagnostics.append(_display, owned_text('rollback.absence.identity', details=joined))
        if attempt + 1 < ABSENCE_PROBES:
            pause(ABSENCE_PROBE_SLEEP)
    parts = []
    parts_display = []
    if survivors:
        parts.append(_diagnostics.append(parts_display, owned_text('rollback.absence.survivors', pids=owned_capture(', '.join(str(pid) for pid in survivors)))))
    if unplanned:
        parts.append(_diagnostics.append(parts_display, owned_text('rollback.absence.descendants', pids=owned_capture(', '.join(str(pid) for pid in unplanned)))))
    joined = _diagnostics.joined_values(parts, parts_display)
    return False, _diagnostics.append(_display, joined if joined.canonical else owned_capture(owned_text('rollback.absence.unproven')))


def _finish(report: dict[str, Any], controller: dict[str, Any], database: Path | None) -> None:
    """End a controller whose process tree is proven absent, returning whatever its workers held to ready.

    The end names the row this stop read, so a row that a process reusing the ID has joined since is left alone.
    """

    try:
        ended = controllers.end(
            controller["controller_id"], TERMINATED, environment=True,
            detail={"terminated": report["terminated"], "descendants": report["descendants"]},
            started_at=controller["started_at"], path=database,
        )
    except DatabaseError as exc:
        report["end_problem"] = f"{type(exc).__name__}: {shown_error(exc)}"
        report["ownership_retained"] = "the controller row could not be ended"
        return
    report["ended"] = ended is not None
    if ended is None:
        report["end_skipped"] = "the row had ended, or a process reusing the ID had joined, before this stop ended it"


def _stop_tree(
    controller: dict[str, Any],
    expected: Identity,
    tree: stop_quiescence.QuiescedTree,
    report: dict[str, Any],
    read: Callable[[], ProcessTable],
    capture: Callable[[int], Identity],
    pause: Callable[[float], None],
    database: Path | None,
) -> bool:
    targets = tree.targets
    if tree.has_live_targets:
        try:
            _persist_targets(controller, targets, database=database)
        except BaseException as exc:  # noqa: BLE001 - suspended targets must be released
            persist_error: BaseException | None = exc
        else:
            persist_error = None
        if persist_error is not None:
            try:
                cleanup = tree.abort()
            except BaseException as cleanup_error:  # noqa: BLE001 - keep first interrupt
                cleanup_failures.reraise_with_cleanup(
                    persist_error,
                    cleanup_error,
                    primary_label="stop-target persistence failed first",
                    cleanup_label="stop target release failed",
                )
            if getattr(persist_error, "cleanup_unproven", False) or not isinstance(persist_error, Exception):
                if cleanup:
                    persist_error.add_note("stop target resume failures: " + "; ".join(cleanup))
                raise persist_error.with_traceback(persist_error.__traceback__)
            report["skipped"] = (
                "could not persist identity-pinned stop targets: "
                f"{type(persist_error).__name__}: {shown_error(persist_error)}"
            )
            if cleanup:
                report["resume_failures"] = cleanup
            return True
    pid = expected["pid"]
    report["pid"] = pid
    report["targets"] = len(targets)
    failures: list[str] = []
    absent = False
    proof = "process absence was not proven"
    operation_error: BaseException | None = None
    cleanup_error: BaseException | None = None
    cleanup: list[str] = []
    try:
        try:
            for target, outcome in tree.terminate_all():
                if outcome["outcome"] == "terminated":
                    if _same_target(target, expected):
                        report["terminated"] = True
                    else:
                        report["descendants"] += 1
                elif outcome["outcome"] == "failed":
                    failures.append(f"{target['pid']}: {outcome['detail']}")
            absent, proof = _prove_absence(read, capture, targets, pid, pause)
        except BaseException as exc:
            operation_error = exc
    finally:
        try:
            cleanup = tree.release(resume_survivors=bool(operation_error or failures or not absent))
        except BaseException as exc:  # noqa: BLE001 - preserve the operation failure
            cleanup_error = exc
    if operation_error is not None:
        if cleanup:
            operation_error.add_note("stop target resume failures: " + "; ".join(cleanup))
        if cleanup_error is not None:
            cleanup_failures.reraise_with_cleanup(
                operation_error,
                cleanup_error,
                primary_label="stop operation failed first",
                cleanup_label="stop target release failed",
            )
        raise operation_error.with_traceback(operation_error.__traceback__)
    if cleanup_error is not None:
        raise cleanup_error.with_traceback(cleanup_error.__traceback__)
    report["absence_proven"] = absent and not cleanup
    if cleanup:
        report["resume_failures"] = cleanup
    if failures:
        report["termination_failures"] = failures
    if not absent:
        report["ownership_retained"] = (
            ("termination failed; " if failures else "") + proof
        )
    elif cleanup:
        report["ownership_retained"] = "quiesced process could not be resumed"
    else:
        _finish(report, controller, database)
    return not proof.startswith("process table unavailable")


__all__ = ("STOP_TARGETS_EVENT", "TERMINATED", "request_shutdown")
