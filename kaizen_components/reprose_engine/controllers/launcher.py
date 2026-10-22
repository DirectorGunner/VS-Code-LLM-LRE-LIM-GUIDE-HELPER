"""Start several detached cooperative controllers on one campaign from a single command.

Each controller is one `kaizen.py manage engines reprose --campaign <json> --workers <n>`
process, detached from this terminal, logging its console under the process/controllers
directory of the campaign's work folder. The campaign database stays the record of each controller's
work; the console log only catches what a controller prints before or after it. A launch whose workers,
added to those the live controllers in the database hold, would pass the worker budget starts nothing.

    python -m kaizen_components.reprose_engine.controllers.launcher --campaign <json>
        --controllers <n> [--workers <n>] [--stagger <seconds>] [--dry-run]
"""

from __future__ import annotations

from kaizen_components.paths import shown_error, shown_path
from kaizen_components.json_text import json_text
from kaizen_components.message_display import capture as owned_capture, exception as display_exception, text as owned_text, attach as display_attach

import argparse
import os
import subprocess
import sys
import time
from contextlib import ExitStack
from pathlib import Path
from typing import Any, Callable, Sequence

from ... import process_identity
from .. import campaign_layout
from ..database import controllers as controller_rows
from ..database.connection import DatabaseError
from ..settings import load_settings, resolve_workers
from ..provider_executable import CLAUDE_EXECUTABLE_ENV, resolve_claude
from . import harness_identity
from .launcher_rollback import LauncherRollbackError, _StartedController, _rollback_started
from . import cleanup_failures, launcher_binding, launcher_process, launcher_reconciliation, launcher_recovery, stop_control

TOOL_ROOT = Path(__file__).resolve().parents[3]
KAIZEN = TOOL_ROOT / "kaizen.py"
CONTROLLERS_DIRECTORY = "controllers"
DEFAULT_STAGGER = 0.0
CREATE_SUSPENDED = 0x00000004
_PENDING_ROLLBACKS: list[_StartedController] = []


def _work_folder(campaign_file: Path) -> Path:
    """The work folder that pairs with a campaign.json's campaign-files folder."""

    return campaign_layout.work_folder(Path(campaign_file).resolve().parent)


def controller_command(
    campaign_file: Path, workers: int, provider: str | None = None, *, max_files: int | None = None,
) -> list[str]:
    command = [
        sys.executable,
        str(KAIZEN),
        "manage",
        "engines",
        "reprose",
        "--campaign",
        str(campaign_file),
        "--workers",
        str(workers),
    ]
    if provider is not None:
        command += ["--provider", provider]
    if max_files is not None:
        command += ["--max_files", str(max_files)]
    return command


def _spawn(
    command: Sequence[str],
    log_path: Path,
    registry: list[_StartedController] | None = None,
    journal: launcher_recovery.LaunchJournal | None = None,
    controller_index: int = 1,
    provider_executable: str | None = None,
) -> _StartedController:
    from kaizen_components.paths import DATA_ROOT

    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8")
    if provider_executable is not None:
        env[CLAUDE_EXECUTABLE_ENV] = provider_executable
    flags = 0
    kwargs: dict[str, Any] = {}
    if os.name == "nt":
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        flags |= CREATE_SUSPENDED
    else:
        kwargs["start_new_session"] = True
    controller = _StartedController(None, None, os.name != "nt", str(log_path))
    pending = registry if registry is not None else _PENDING_ROLLBACKS
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        if journal is not None:
            journal.prepare_controller(
                controller_index, log_path, activated=controller.activated
            )
        launcher_binding.prepare(env, journal, controller_index)
        if os.name == "nt" and journal is not None and journal.payload.get("launch_contract"):
            from . import launcher_job

            controller.job = launcher_job.NamedJob.create(journal._controller(controller_index)["job_name"])
            kwargs["_launch_job"] = controller.job
        with log_path.open("ab") as handle:
            pending.append(controller)
            popen_kwargs = {
                "cwd": str(DATA_ROOT),
                "env": env,
                "stdin": subprocess.DEVNULL,
                "stdout": handle,
                "stderr": subprocess.STDOUT,
                "close_fds": True,
                "creationflags": flags,
                **kwargs,
            }
            launcher_process.acquire(
                controller,
                (list(command),),
                popen_kwargs,
                _capture_birth_identity,
                None if journal is None else lambda: journal.record_process(
                    controller_index,
                    launcher_recovery.controller_evidence(
                        controller, windows=os.name == "nt"
                    ),
                ),
            )
        if registry is None:
            pending.remove(controller)
        return controller
    except BaseException as primary:
        if not launcher_process.owns_os_process(controller.process):
            if controller.job is not None:
                controller.job.close()
            if controller in pending:
                pending.remove(controller)
            controller.process = None
            raise
        if registry is not None and controller in registry:
            raise
        try:
            _rollback_started([controller])
        except BaseException as cleanup:  # noqa: BLE001 - ownership loss replaces the cause
            if controller not in _PENDING_ROLLBACKS:
                _PENDING_ROLLBACKS.append(controller)
            if not isinstance(primary, Exception) or not isinstance(cleanup, Exception):
                cleanup_failures.reraise_with_cleanup(
                    primary,
                    cleanup,
                    primary_label="controller spawn failed first",
                    cleanup_label="controller rollback failed",
                )
            raise display_exception(LauncherRollbackError, 'launcher.spawn.rollback', primary=owned_capture(primary), cleanup=owned_capture(cleanup)) from primary
        if controller in _PENDING_ROLLBACKS:
            _PENDING_ROLLBACKS.remove(controller)
        raise


def _activate(
    started: _StartedController, before_resume: Callable[[], None] | None = None
) -> None:
    if started.activated:
        return
    from ...orchestration.children import _resume_main_thread

    if before_resume is not None:
        before_resume()
    process = started.process
    assert process is not None  # a started controller holds the process its spawn acquired
    started.activated = True
    _resume_main_thread(process)


def _capture_birth_identity(pid: int) -> dict[str, Any]:
    if os.name == "nt":
        return process_identity.capture_identity(pid)
    return launcher_recovery.capture_posix_identity(pid)


def launch(
    campaign_file: Path,
    *,
    controllers: int,
    workers: int | None = None,
    provider: str | None = None,
    stagger: float = DEFAULT_STAGGER,
    dry_run: bool = False,
    max_files: int | None = None,
    provider_executable: str | None = None,
    database: Path | None = None,
) -> list[dict[str, Any]]:
    """Start the controllers, pausing `stagger` seconds between starts; return one row each.

    A campaign-files folder or work folder outside every allocated folder of its anchor raises
    WorkContainmentError before any step. The requested workers, added to the workers the live
    controllers of the campaign database hold, must fit ``max_total_workers``; each controller still
    joins the budget itself, so one that lost a race for the last workers refuses alone.
    """

    folder = campaign_layout.require_campaign_folder(Path(campaign_file).parent)
    campaign_layout.require_work_folder(campaign_layout.work_folder(folder))
    campaign_file = Path(campaign_file).resolve()
    if not campaign_file.is_file():
        raise display_exception(FileNotFoundError, 'launcher.campaign.missing', path=owned_capture(campaign_file))
    if not 1 <= controllers <= 64:
        raise display_exception(ValueError, 'launcher.controllers.bound')
    if max_files is not None and (type(max_files) is not int or max_files < 1):
        raise display_exception(ValueError, 'launcher.max_files.bound')
    provider = harness_identity.detect().harness if provider is None else provider
    if provider == "claude" and provider_executable is None:
        provider_executable = resolve_claude().path
    engine = load_settings()
    workers = resolve_workers(provider, workers, engine=engine)
    held = sum(int(row["workers"]) for row in controller_rows.live(stale_seconds=engine.stale_seconds, path=database))
    if held + controllers * workers > engine.max_total_workers:
        raise display_exception(
            ValueError, 'launcher.workers.capacity', controllers=owned_capture(controllers),
            workers=owned_capture(workers), held=owned_capture(held), maximum=owned_capture(engine.max_total_workers),
            flag_controllers=owned_capture(owned_text('flag.controllers')),
            flag_workers=owned_capture(owned_text('flag.workers')))
    log_root = _work_folder(campaign_file) / "process" / CONTROLLERS_DIRECTORY
    pending_pids = [row.pid for row in _PENDING_ROLLBACKS if row.process is not None]
    identifier = launcher_recovery.launch_id()
    with ExitStack() as admission:
        journal = None
        if dry_run:
            launcher_reconciliation.check_admission(
                log_root, windows=os.name == "nt",
                read_table=lambda: stop_control._validated_table(stop_control._read_table),
                capture_identity=_capture_birth_identity, local_pids=pending_pids,
            )
        else:
            directories = admission.enter_context(launcher_recovery.admission_directories(log_root))
            for directory in directories:
                launcher_reconciliation.reconcile_admission(
                    directory,
                    windows=os.name == "nt",
                    read_table=lambda: stop_control._validated_table(stop_control._read_table),
                    capture_identity=_capture_birth_identity,
                    local_pids=pending_pids,
                )
            journal = launcher_recovery.LaunchJournal.create(
                log_root, identifier, windows=os.name == "nt",
                creator_identity=_capture_birth_identity(os.getpid()),
                contained=os.name == "nt",
            )
        rows: list[dict[str, Any]] = []
        started: list[_StartedController] = []
        try:
            for index in range(1, controllers + 1):
                command = controller_command(
                    campaign_file, workers, provider,
                    **({"max_files": max_files} if max_files is not None else {}),
                )
                log_path = log_root / f"controller-{identifier}-{index}.log"
                controller = None if dry_run else _spawn(
                    command, log_path, started, journal, index,
                    **({"provider_executable": provider_executable} if provider_executable is not None else {}),
                )
                if controller is not None:
                    if controller not in started:
                        started.append(controller)
                    if (
                        os.name == "nt"
                        and stop_control._normal_identity(controller.identity, pid=controller.pid) is None
                    ):
                        raise display_exception(OSError, 'launcher.identity.capture', pid=owned_capture(controller.pid))
                rows.append({
                    "index": index,
                    "pid": None if controller is None else controller.pid,
                    "log": shown_path(log_path),
                    "command": command,
                })
            for index, controller in enumerate(started):
                _activate(
                    controller,
                    None if journal is None else lambda index=index: (
                        journal.record_activation(index + 1)
                    ),
                )
                if index + 1 < len(started) and stagger > 0:
                    time.sleep(stagger)
            if journal is not None:
                journal.record_launch_complete()
        except BaseException as launch_error:
            try:
                _rollback_started(started)
            except BaseException as rollback_error:  # noqa: BLE001 - ownership failure is fatal
                for controller in started:
                    if controller.process is not None and controller not in _PENDING_ROLLBACKS:
                        _PENDING_ROLLBACKS.append(controller)
                recovery_error: BaseException | None = None
                try:
                    if journal is not None:
                        journal.record_failure(rollback_error)
                except BaseException as exc:  # noqa: BLE001 - report lost durable authority
                    recovery_error = exc
                recovery_capture = owned_capture(
                    owned_text('rollback.recovery.retained', path=owned_capture(journal.path))
                    if recovery_error is None and journal is not None
                    else owned_text('rollback.recovery.failed', error_name=owned_capture(type(recovery_error).__name__),
                                    error=owned_capture(recovery_error), path=owned_capture(None if journal is None else journal.path))
                )
                recovery_note = recovery_capture.canonical
                launch_error.add_note(recovery_note)
                rollback_error.add_note(recovery_note)
                if recovery_error is not None and not isinstance(recovery_error, Exception):
                    recovery_error.add_note(
                        f"controller startup failed: {type(launch_error).__name__}: {shown_error(launch_error)}"
                    )
                    recovery_error.add_note(
                        f"controller rollback failed: {type(rollback_error).__name__}: "
                        f"{shown_error(rollback_error)}"
                    )
                    raise recovery_error.with_traceback(recovery_error.__traceback__)
                if (
                    not isinstance(launch_error, Exception)
                    or not isinstance(rollback_error, Exception)
                ):
                    cleanup_failures.reraise_with_cleanup(
                        launch_error,
                        rollback_error,
                        primary_label="controller startup failed first",
                        cleanup_label="controller startup rollback failed",
                    )
                raise display_exception(LauncherRollbackError, 'launcher.startup.rollback', startup=owned_capture(launch_error), rollback=owned_capture(rollback_error), recovery=recovery_capture) from launch_error
            if journal is not None:
                try:
                    journal.rollback_proven()
                except BaseException as recovery_error:  # noqa: BLE001 - absence is proven
                    cleanup_failures.reraise_with_cleanup(
                        launch_error,
                        recovery_error,
                        primary_label="controller startup failed before proven rollback",
                        cleanup_label="proven rollback journal finalization failed",
                    )
            raise
        finally:
            primary = sys.exc_info()[1]
            close_error = None
            for controller in started:
                if controller.job is not None:
                    try:
                        controller.job.close()
                    except BaseException as exc:
                        if close_error is None:
                            close_error = exc
                        else:
                            close_error.add_note(f"additional job-handle close failed: {shown_error(exc)}")
            if close_error is not None:
                if primary is not None:
                    cleanup_failures.reraise_with_cleanup(
                        primary, close_error, primary_label="controller launch failed",
                        cleanup_label="launcher job-handle release failed",
                    )
                raise close_error
        return rows


def reconcile_launches(campaign_file: Path) -> None:
    """Use the same retained-ownership gate before a foreground controller starts."""
    log_root = _work_folder(campaign_file) / "process" / CONTROLLERS_DIRECTORY
    pending = [row.pid for row in _PENDING_ROLLBACKS if row.process is not None]
    with launcher_recovery.admission_directories(log_root) as directories:
        for directory in directories:
            launcher_reconciliation.reconcile_admission(
                directory, windows=os.name == "nt", local_pids=pending,
                read_table=lambda: stop_control._validated_table(stop_control._read_table),
                capture_identity=_capture_birth_identity,
            )


def admit_controller(campaign_file: Path) -> dict[str, Any] | None:
    """Join an already admitted child launch, or reconcile a new foreground admission."""
    try:
        binding = launcher_binding.capture(
            _work_folder(campaign_file), _capture_birth_identity(os.getpid())
        )
    except launcher_binding.ControllerError as exc:
        binding_message = owned_capture(exc, conversion='s')
        binding_error = launcher_recovery.RecoveryAdmissionError(binding_message.canonical)
        if binding_message.message is not None:
            display_attach(binding_error, binding_message.message)
        raise binding_error from exc
    if binding is None:
        reconcile_launches(campaign_file)
    return binding


def check_recovery(campaign_file: Path) -> None:
    """Inspect launch recovery without provider settings, locks, or journal mutation."""
    log_root = _work_folder(campaign_file) / "process" / CONTROLLERS_DIRECTORY
    launcher_reconciliation.check_admission(
        log_root, windows=os.name == "nt",
        local_pids=[row.pid for row in _PENDING_ROLLBACKS if row.process is not None],
        read_table=lambda: stop_control._validated_table(stop_control._read_table),
        capture_identity=_capture_birth_identity,
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="reprose-launcher", description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--campaign", type=Path, required=True, help="campaign.json path")
    parser.add_argument("--controllers", type=int, default=1, help="controller process count, 1..64; total workers must fit the shared cap")
    parser.add_argument("--workers", type=int, default=None, help="worker override within configuration.toml caps")
    parser.add_argument("--provider", choices=("codex", "claude"), help="runner provider; omitted detects the invoking harness; propagated to every child")
    parser.add_argument("--stagger", type=float, default=DEFAULT_STAGGER, help="seconds between controller activations")
    parser.add_argument("--dry-run", action="store_true", help="print the commands without starting anything")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        rows = launch(
            args.campaign,
            controllers=args.controllers,
            workers=args.workers,
            provider=args.provider,
            stagger=args.stagger,
            dry_run=args.dry_run,
        )
    except harness_identity.HarnessUnknown:
        sys.stderr.write("reprose-launcher: no supported harness detected; pass --provider codex or --provider claude\n")
        return 3
    except (OSError, ValueError, DatabaseError) as exc:
        sys.stderr.write(f"reprose-launcher: {shown_error(exc)}\n")
        return 3
    for row in rows:
        sys.stdout.write(json_text(row, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
