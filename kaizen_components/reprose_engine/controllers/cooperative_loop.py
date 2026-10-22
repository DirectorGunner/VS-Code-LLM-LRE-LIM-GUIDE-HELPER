"""Work one campaign shard as one controller over the campaign database.

The controller joins the database under the machine's worker budget, its supervisor admits it, and then every worker
claims, works and finishes one task at a time until no work is left, a stop request arrives, the claim limit is
reached, three environment back-offs come in a row or the supervisor pauses it. A heartbeat ticker renews the
controller's row and its workers' task leases, reads stop requests and checks for tool drift. A file's outcome never
pauses this controller or any other: a file rejected twice is set aside for the owner.
"""

from __future__ import annotations

from kaizen_components.paths import shown_error, shown_path
from kaizen_components.payload_display import capture_field, owned_payload

import os
import sys
import threading
from argparse import Namespace
from pathlib import Path
from typing import Any, Callable, Mapping

from ... import process_identity
from .. import campaign_layout
from ..campaign import completion_catalog, configuration
from ..database import controllers
from ..database.connection import BUSY_TIMEOUT_SECONDS, DatabaseError
from ..settings import load_settings, resolve_runner, resolve_workers, resolve_task_timeout
from ..monitor.campaign_controller import ReproseController
from ..monitor.controller_results import UNCLEAN_ENDS, run_end
from . import launcher_binding
from .cooperative_loop_steps import ControllerStop, JoinState, _now, run_summary

RUNNERS_DIR = Path(__file__).resolve().parents[1] / "runners"
RUNNER_FILES: dict[str, Path] = {
    "claude": RUNNERS_DIR / "claude_runner.py",
    "codex": RUNNERS_DIR / "codex_runner.py",
}

# A heartbeat in flight can wait out the database's busy timeout before the ticker sees that the run ended.
TICKER_JOIN_TIMEOUT = BUSY_TIMEOUT_SECONDS + 5.0


def load_or_drift(root: Path, *, database: Path | None = None) -> configuration.Campaign:
    """Continue the campaign with current engine checks before a cooperative join."""

    from ..campaign import current_engine
    return current_engine.load(root, database=database)


def _standing(campaign: configuration.Campaign | None, database: Path | None) -> dict[str, Any]:
    """The shard's author tasks in the campaign database: completed, skipped, set aside, remaining and total."""

    if campaign is None:
        return {"completed": None, "total": None}
    try:
        status = completion_catalog.status_campaign(campaign, database=database)
    except Exception as exc:  # noqa: BLE001 - an end record must survive a status read that failed
        return {"completed": None, "total": None, "error": f"{type(exc).__name__}: {shown_error(exc)}"}
    counts = status["tasks"]
    return {
        "completed": counts["done"],
        "skipped": counts["skipped"],
        "set_aside": counts["set_aside"],
        "remaining": counts["ready"] + counts["claimed"] + counts["set_aside"],
        "total": status["manifest_count"],
    }


def _launch_binding(root: Path, identity: Any) -> dict[str, Any] | None:
    """The launch journal entry this process bound itself to when a launch started it, else None.

    The launch service captures the binding before it joins, so this reads that capture back. A binding that
    cannot be read leaves the row unbound, which launch reconciliation never takes as a handoff.
    """

    try:
        return launcher_binding.capture(root, identity)
    except (launcher_binding.ControllerError, OSError):
        return None


def _claims(run: Mapping[str, Any]) -> dict[str, Any]:
    """The claims this controller's run made, when the run reported them."""

    claimed, completed = run.get("claimed"), run.get("completed")
    if type(claimed) is not int or type(completed) is not int:
        return {}
    return {"files_claimed": claimed, "files_completed": completed, "files_failed": claimed - completed}


def runner_command(
    harness: str,
    root: Path,
    controller_id: str,
    *,
    runner_model: str,
    runner_effort: str,
    call_timeout: float,
    max_repairs: int,
    failure_limit: int,
) -> list[str]:
    """Build the worker command that spawns this harness's runner by file path, with this controller's scratch."""

    runner = RUNNER_FILES[harness]
    if not runner.is_file():
        raise ControllerStop("runner-missing", {"harness": harness, "runner": str(runner)})
    scratch = root / "process" / "scratch" / controller_id
    scratch.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable,
        str(runner),
        "--scratch",
        str(scratch),
        "--campaign-root",
        str(root),
        "--call-timeout",
        str(call_timeout),
        "--max-repairs", str(max_repairs),
        "--failure-limit", str(failure_limit),
    ]
    if runner_model:
        command += ["--runner-model", runner_model]
    if runner_effort:
        command += ["--runner-effort", runner_effort]
    return command


def join_campaign(
    campaign_file: Path,
    *,
    harness: str,
    runner_harness: str | None = None,
    workers: int | None = None,
    runner_model: str | None = None,
    runner_effort: str | None = None,
    controller_model: str | None = None,
    controller_effort: str | None = None,
    call_timeout: float | None = None,
    task_timeout: float | None = None,
    max_repairs: int | None = None,
    failure_limit: int | None = None,
    max_files: int | None = None,
    emit: Callable[[dict[str, Any]], None] | None = None,
    database: Path | None = None,
) -> dict[str, Any]:
    """Work one campaign shard as one controller until a stop condition ends it, and return the end record.

    The controller joins the campaign database under ``max_total_workers``: a machine already at budget refuses it
    with stop reason ``lane-budget`` naming the holders, and a campaign the database does not hold refuses it with
    ``unregistered``. After its supervisor admits it, its workers run until the shard's author tasks are all done
    or skipped (``complete``), only files set aside after two rejections remain (``set-aside``), ``max_files``
    claims were made (``file-limit``), a stop request arrives (``stop-requested``), three environment back-offs
    come in a row (``blocked``) or the supervisor pauses it. ``emit`` receives every file result and controller
    record as it happens, and the database keeps the file results as events. The returned record names the stop
    reason, the claims this controller made and the shard's standing when it ended.

    A controller a launch started records its launch binding on its row, so launch reconciliation can prove the
    launched process handed its ownership to that row. A stop before the controller is created puts the binding on
    the end record too, as evidence that this launched process did no campaign work.

    ``harness`` is the controller's: it names the row and the supervisor's provider, whose controller model and
    effort ``controller_model`` and ``controller_effort`` replace when given. ``runner_harness``, the same by
    default, is the workers' provider: it resolves the workers, the runner and its command, so a Claude Code
    supervisor can drive Codex runners.
    """

    if max_files is not None and (type(max_files) is not int or max_files < 1):
        raise ValueError("max_files must be a positive integer")
    from ..monitor.controller_supervision import ControllerSupervisionError

    engine = load_settings()
    supervisor = engine.require_provider(harness)
    runner_harness = harness if runner_harness is None else runner_harness
    if runner_harness not in RUNNER_FILES:
        raise ValueError(f"runner_harness must be one of {', '.join(sorted(RUNNER_FILES))}")
    for name, value in (("controller_model", controller_model), ("controller_effort", controller_effort)):
        if value is not None and (type(value) is not str or not value.strip()):
            raise ValueError(f"{name} must be non-empty text")
    controller_model = supervisor.controller_model if controller_model is None else controller_model
    controller_effort = supervisor.controller_effort if controller_effort is None else controller_effort
    workers = resolve_workers(runner_harness, workers, engine=engine)
    args = resolve_runner(runner_harness, Namespace(runner_model=runner_model, runner_effort=runner_effort,
                          call_timeout=call_timeout, max_repairs=max_repairs,
                          failure_limit=failure_limit))
    runner_model, runner_effort, call_timeout = args.runner_model, args.runner_effort, args.call_timeout
    # resolve_runner filled every unset override
    assert runner_model is not None and runner_effort is not None and call_timeout is not None
    task_timeout = resolve_task_timeout(task_timeout, engine=engine)
    root = campaign_layout.work_folder(campaign_layout.config_for(Path(campaign_file).resolve(strict=False)).parent)
    shard = campaign_layout.shard_of(root)
    controller_id = controllers.controller_id_for(harness, os.getpid())
    identity = process_identity.capture_identity(os.getpid())
    binding = _launch_binding(root, identity)
    join = JoinState(
        root=root, controller_id=controller_id, engine=engine,
        check_drift=lambda folder: load_or_drift(folder, database=database), database=database,
        tell=emit if emit is not None else (lambda record: None),
    )
    campaign: configuration.Campaign | None = None
    run: dict[str, Any] = {}
    joined = False
    construction_started = False
    ticker_done = threading.Event()
    ticker: threading.Thread | None = None
    final: dict[str, Any] | None = None

    try:
        campaign = load_or_drift(root, database=database)
        join.campaign_id = campaign_layout.campaign_id(root)
        settings = {
            "workers": workers,
            "runner_harness": runner_harness,
            "runner_model": runner_model,
            "runner_effort": runner_effort,
            "controller_model": controller_model,
            "controller_effort": controller_effort,
            "controller_settings_applied": False,
            "call_timeout": call_timeout,
            "task_timeout": task_timeout,
            "max_files": max_files,
        }
        try:
            row = controllers.join(
                controller_id, join.campaign_id, harness=harness, pid=os.getpid(), workers=workers, shard=shard,
                process_identity=identity, launcher_binding=binding, settings=settings,
                max_total_workers=engine.max_total_workers, stale_seconds=engine.stale_seconds, path=database,
            )
        except controllers.BudgetDenied as exc:
            detail = owned_payload(dict(exc.detail), required_action=(capture_field(exc.detail, "required_action")
                if type(exc.detail.get("required_action")) is str else None))
            raise ControllerStop("lane-budget", detail) from exc
        except controllers.ControllerRefused as exc:
            if exc.reason != "unregistered":
                raise
            raise ControllerStop(
                "unregistered", {"campaign": shown_path(root), "campaign_id": join.campaign_id},
            ) from exc
        joined = True
        ticker = threading.Thread(
            target=join.tick, args=(ticker_done,), name="reprose-controller-heartbeat", daemon=True,
        )
        ticker.start()
        join.record_event(
            {
                "event": "controller-start",
                "ts": _now(),
                "controller_id": controller_id,
                "harness": harness,
                "campaign": shown_path(root),
                "campaign_id": join.campaign_id,
                "shard": shard,
                "settings": {**settings, "worker_budget": {"budget": row["budget"], "held": row["held"]}},
            }
        )
        join.raise_if_stopped()
        construction_started = True
        controller = ReproseController(
            root,
            runner_command=runner_command(
                runner_harness, root, controller_id, runner_model=runner_model, runner_effort=runner_effort,
                call_timeout=call_timeout, max_repairs=args.max_repairs, failure_limit=args.failure_limit,
            ),
            task_timeout=task_timeout,
            workers=workers,
            controller_id=controller_id,
            joined=True,
            on_result=join.record_result,
            campaign_facts=_standing(campaign, database),
            database=database,
            controller_provider=harness,
            controller_model=controller_model,
            controller_effort=controller_effort,
        )
        join.controller = controller
        try:
            current = controller.start_one(should_stop=join.should_stop, max_files=max_files)
            join.record_event({
                "event": "controller-ready", "ts": _now(), "controller_id": controller_id,
                "ai_controller": current.get("ai_controller"), "settings": current.get("effective_settings"),
            })
            state = controller.wait(None)
        except ControllerStop:
            raise
        except ControllerSupervisionError as exc:
            join.supervision_stop(exc.stop_reason, controller.snapshot().get("ai_controller") or {},
                                  error=shown_error(exc))
        except Exception as exc:  # noqa: BLE001 - a failed run ends this controller and no other
            join.run_failed(exc, controller.snapshot().get("last_result"))
        run = run_summary(state.get("last_result"))
        ai_state = state.get("ai_controller") or {}
        if ai_state.get("stop_reason"):
            join.supervision_stop(ai_state["stop_reason"], ai_state, last_result=run)
        if run.get("outcome") == "error" or "claimed" not in run:
            join.run_failed(RuntimeError(str(run.get("error") or "the run returned no result")), run)
        join.raise_if_stopped()
        raise ControllerStop(run_end(run), {"campaign": shown_path(root), "last_result": run})
    except ControllerStop as stop:
        standing = _standing(campaign, database)
        final = {
            "event": "controller-end",
            "ts": _now(),
            "controller_id": controller_id,
            "harness": harness,
            "campaign": shown_path(root),
            "campaign_id": join.campaign_id,
            "shard": shard,
            "stop_reason": stop.reason,
            "campaign_completed": standing["completed"],
            "campaign_set_aside": standing.get("set_aside"),
            "campaign_total": standing["total"],
            **({"campaign_status_error": standing["error"]} if "error" in standing else {}),
            **_claims(run),
            **stop.detail,
        }
        final = owned_payload(final, required_action=(capture_field(stop.detail, "required_action")
            if type(stop.detail.get("required_action")) is str else None))
        if not construction_started and binding is not None:
            final.update(before_controller_creation=True, launcher_binding=binding)
    except KeyboardInterrupt:
        standing = _standing(campaign, database)
        final = {
            "event": "controller-end",
            "ts": _now(),
            "controller_id": controller_id,
            "harness": harness,
            "campaign": shown_path(root),
            "campaign_id": join.campaign_id,
            "shard": shard,
            "stop_reason": "interrupted",
            "campaign_completed": standing["completed"],
            "campaign_set_aside": standing.get("set_aside"),
            "campaign_total": standing["total"],
            **_claims(run),
        }
    finally:
        active_error = sys.exception()
        close_problem: str | None = None
        cleanup_interrupt: KeyboardInterrupt | SystemExit | None = None
        if join.controller is not None:
            try:
                join.controller.close()
            except (KeyboardInterrupt, SystemExit) as exc:
                close_problem = f"{type(exc).__name__}: {shown_error(exc)}"
                cleanup_interrupt = exc
            except Exception as exc:  # noqa: BLE001 - an unproven cleanup keeps the controller row
                close_problem = f"{type(exc).__name__}: {shown_error(exc)}"
                if active_error is not None:
                    active_error.add_note("controller cleanup failed: " + close_problem)
        ticker_done.set()
        if ticker is not None:
            # A heartbeat that lands after the end renews nothing, because an ended row is never renewed.
            ticker.join(timeout=TICKER_JOIN_TIMEOUT)
        if joined and close_problem is None:
            # Runner processes whose stop is unproven keep the row, and its workers' budget, until its heartbeat
            # goes stale; a proven cleanup ends the row and returns anything still held to ready.
            reason = final["stop_reason"] if final is not None else "run-failed"
            try:
                ended = controllers.end(controller_id, reason, environment=reason in UNCLEAN_ENDS,
                                        detail=_claims(run) or None, path=database)
                ending: dict[str, Any] = {"ended": ended is not None}
            except DatabaseError as exc:
                ending = {"ended": False, "problem": f"{type(exc).__name__}: {shown_error(exc)}"}
            if final is not None:
                final["controller_end"] = ending
                if ending.get("problem") is not None:
                    final["work_stop_reason"] = final["stop_reason"]
                    final["stop_reason"] = "end-unrecorded"
            elif ending.get("problem") is not None and active_error is not None:
                active_error.add_note("controller end was not recorded: " + str(ending["problem"]))
        if final is not None and close_problem is not None:
            final["work_stop_reason"] = final["stop_reason"]
            final["stop_reason"] = "cleanup-unproven"
            final["cleanup_problem"] = close_problem
        if cleanup_interrupt is not None:
            cleanup_interrupt.add_note("controller cleanup is unproven; its row stays until its heartbeat goes stale")
            raise cleanup_interrupt
    assert final is not None
    join.record_event(final)
    return final


__all__ = (
    "RUNNER_FILES",
    "join_campaign",
    "load_or_drift",
    "runner_command",
)
