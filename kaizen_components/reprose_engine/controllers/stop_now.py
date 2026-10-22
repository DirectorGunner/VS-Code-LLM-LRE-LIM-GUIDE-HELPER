"""Identity-safely stop every controller of one campaign shard, proving each process tree absent before its row ends
and whatever its workers held returns to ready."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable

from kaizen_components.paths import shown_error, shown_path
from ... import process_identity
from . import cleanup_failures, stop_control, stop_quiescence
from .stop_control import Identity, ProcessTable


def stop_now(
    campaign_root: Path,
    *,
    process_table: Callable[[], ProcessTable] | None = None,
    terminate: Callable[[int], bool] | None = None,
    capture_identity: Callable[[int], Identity] | None = None,
    quiesce: Callable[[int], bool] | None = None,
    resume: Callable[[int], bool] | None = None,
    pause: Callable[[float], None] = time.sleep,
    database: Path | None = None,
) -> dict[str, Any]:
    """Stop the process tree of every controller row of the campaign shard that has not ended.

    Each controller's recorded process identity pins its tree, so a recycled process number is never touched. A
    controller whose root process is gone can be finished only from the stop targets an earlier stop of the same
    row persisted, because its orphaned descendants cannot otherwise be found.
    """

    root = Path(campaign_root).resolve(strict=True)
    read = process_table or stop_control._read_table
    capture = capture_identity or process_identity.capture_identity
    rows = stop_control._rows(root, database)
    try:
        stop_control._validated_table(read)
    except OSError as exc:
        reports = [
            {
                "controller_id": controller["controller_id"],
                "terminated": False,
                "descendants": 0,
                "absence_proven": False,
                "skipped": shown_error(exc),
            }
            for controller in rows
        ]
        return {
            "campaign_root": shown_path(root),
            "controllers": reports,
            "terminated": 0,
            "controllers_ended": 0,
            "process_table_available": False,
            "problem": shown_error(exc),
        }

    reports: list[dict[str, Any]] = []
    table_available = True
    for controller in rows:
        report: dict[str, Any] = {
            "controller_id": controller["controller_id"],
            "terminated": False,
            "descendants": 0,
            "absence_proven": False,
        }
        expected, problem = stop_control._recorded_root_identity(controller)
        if expected is None:
            report["skipped"] = problem
            reports.append(report)
            continue
        stored, problem = stop_control._stored_targets(controller, expected, database=database)
        if problem:
            report["skipped"] = problem
            reports.append(report)
            continue
        try:
            table = stop_control._validated_table(read)
        except OSError as exc:
            table_available = False
            report["skipped"] = shown_error(exc)
            reports.append(report)
            continue
        root_absent, detail = stop_control._identity_absent(table, expected, capture)
        if root_absent is None:
            report["skipped"] = "controller identity unavailable: " + detail
            reports.append(report)
            continue
        if root_absent and not stored:
            report["skipped"] = (
                "controller root is absent or recycled and no persisted stop targets exist"
            )
            report["ownership_retained"] = "descendant absence cannot be proven"
            reports.append(report)
            continue

        acquired: list[stop_quiescence.QuiescedTree] = []
        tree: stop_quiescence.QuiescedTree | None = None
        try:
            tree = stop_quiescence.quiesce_tree(
                expected,
                list(stored),
                read_table=lambda: stop_control._validated_table(read),
                capture=capture,
                terminate=terminate,
                quiesce=quiesce,
                resume=resume,
                pause=pause,
                on_acquired=acquired.append,
            )
            table_available = stop_control._stop_tree(
                controller, expected, tree, report, read, capture, pause, database
            ) and table_available
            final_cleanup = tree.abort()
            if final_cleanup:
                report["resume_failures"] = final_cleanup
                report["absence_proven"] = False
                report["ownership_retained"] = "quiesced process could not be resumed"
        except stop_quiescence.QuiescenceError as exc:
            candidate = tree or (acquired[0] if acquired else None)
            cleanup = [] if candidate is None else candidate.abort()
            if tree is not None:
                if cleanup:
                    exc.add_note("stop target resume failures: " + "; ".join(cleanup))
                raise
            report["skipped"] = "quiescence failed: " + shown_error(exc)
            if cleanup:
                report["resume_failures"] = cleanup
            reports.append(report)
            continue
        except BaseException as primary:
            candidate = tree or (acquired[0] if acquired else None)
            try:
                cleanup = [] if candidate is None else candidate.abort()
            except BaseException as cleanup_error:  # noqa: BLE001 - preserve first interrupt
                cleanup_failures.reraise_with_cleanup(
                    primary,
                    cleanup_error,
                    primary_label="stop failed first",
                    cleanup_label="stop target release failed",
                )
            if cleanup:
                primary.add_note("stop target resume failures: " + "; ".join(cleanup))
            raise
        reports.append(report)

    return {
        "campaign_root": shown_path(root),
        "controllers": reports,
        "terminated": sum(1 for report in reports if report["terminated"]),
        "controllers_ended": sum(1 for report in reports if report.get("ended")),
        "process_table_available": table_available,
    }


__all__ = ("stop_now",)
