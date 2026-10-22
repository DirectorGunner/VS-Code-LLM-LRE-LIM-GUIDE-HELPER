"""Pre-owned subprocess construction with interruption-deferred worker joining."""

from __future__ import annotations

from kaizen_components.paths import shown_error
from kaizen_components.language_text import word
from kaizen_components.message_display import capture as owned_capture, text as owned_text
from . import launcher_diagnostics as _diagnostics

from kaizen_components.message_display import exception as display_exception

import os
import subprocess
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, TypeGuard


AMBIGUOUS_STARTUP_STEPS = 4


def _after_os_acquisition(_process: subprocess.Popen) -> None:
    """Injection boundary after the OS child exists but before construction returns."""


def _initialize_popen(
    process: subprocess.Popen, args: tuple[Any, ...], kwargs: dict[str, Any]
) -> None:
    subprocess.Popen.__init__(process, *args, **kwargs)


class OwnedPopen(subprocess.Popen):
    """Publish its object to the owner before base construction can create a child."""

    _child_created: bool

    def __new__(cls, owner: Any, *_args: Any, **_kwargs: Any) -> "OwnedPopen":
        process = super().__new__(cls)
        process._child_created = False
        process._kaizen_os_acquired = False
        owner.process = process
        return process

    def __init__(self, _owner: Any, *args: Any, **kwargs: Any) -> None:
        self._launch_job = kwargs.pop("_launch_job", None)
        _initialize_popen(self, args, kwargs)

    def _execute_child(self, *args: Any, **kwargs: Any) -> None:
        if self._launch_job is None:
            getattr(super(), "_execute_child")(*args, **kwargs)
        else:
            from .launcher_job import execute_child

            execute_child(self._launch_job, self, *args, **kwargs)
        self._kaizen_os_acquired = True
        _after_os_acquisition(self)


@dataclass(slots=True)
class _Acquisition:
    done: threading.Event = field(default_factory=threading.Event)
    gate: threading.Lock = field(default_factory=threading.Lock)
    acquired: bool = False
    cancelled: bool = False
    startup_ambiguous: bool = False
    error: BaseException | None = None


def _done(state: _Acquisition) -> bool:
    return state.done.is_set()


def _alive(worker: threading.Thread) -> bool:
    return worker.is_alive()


def _rejected(state: _Acquisition) -> bool:
    with state.gate:
        return state.cancelled and not state.acquired


def _ambiguous(state: _Acquisition) -> bool:
    with state.gate:
        return state.startup_ambiguous and not state.acquired


def _cancel_unacquired(state: _Acquisition) -> bool:
    with state.gate:
        if state.acquired:
            return False
        state.cancelled = True
        return True


def _claim_acquisition(state: _Acquisition) -> bool:
    with state.gate:
        if state.cancelled:
            return False
        state.acquired = True
        return True


def _wait_step(done: threading.Event) -> None:
    done.wait(0.05)


def _join_step(worker: threading.Thread) -> None:
    worker.join(0.05)


def _startup_rejection_proven(worker: threading.Thread) -> bool:
    with getattr(threading, "_active_limbo_lock"):
        return not getattr(worker, "_started").is_set() and worker not in getattr(threading, "_limbo")


def _start_worker(worker: threading.Thread, state: _Acquisition) -> None:
    try:
        worker.start()
    except BaseException as exc:
        try:
            rejected = _startup_rejection_proven(worker)
        except BaseException as evidence_error:  # noqa: BLE001 - cancellation still bounds startup
            rejected = False
            exc.add_note(
                "launcher startup evidence failed: "
                f"{type(evidence_error).__name__}: {shown_error(evidence_error)}"
            )
        with state.gate:
            if not state.acquired:
                if rejected:
                    state.cancelled = True
                else:
                    state.startup_ambiguous = True
        raise


def _remember(
    current: BaseException | None, failure: BaseException
) -> BaseException:
    if current is None:
        return failure
    current.add_note(
        f"later launcher acquisition interruption: {type(failure).__name__}: {failure}"
    )
    return current


def _worker(
    state: _Acquisition,
    controller: Any,
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    capture_identity: Callable[[int], dict[str, Any]],
    publish: Callable[[], None] | None,
) -> None:
    try:
        if not _claim_acquisition(state):
            return
        process = OwnedPopen(controller, *args, **kwargs)
        try:
            controller.identity = capture_identity(process.pid)
        except Exception as exc:  # noqa: BLE001 - keep exact process ownership
            controller.identity = {
                "state": "unavailable",
                "reason": word('runtime.reprose_engine.controllers.answer.identity_capture_failed', error=exc),
            }
        if publish is not None:
            publish()
    except BaseException as exc:  # noqa: BLE001 - caller owns exact worker failure
        state.error = exc
    finally:
        state.done.set()


def acquire(
    controller: Any,
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    capture_identity: Callable[[int], dict[str, Any]],
    publish: Callable[[], None] | None = None,
) -> Any:
    """Construct while every caller interruption is deferred through terminal join."""

    state = _Acquisition()
    worker = threading.Thread(
        target=_worker,
        args=(state, controller, args, kwargs, capture_identity, publish),
        name=f"reprose-launch-acquire-{id(state):x}",
    )
    deferred: BaseException | None = None
    try:
        _start_worker(worker, state)
    except BaseException as exc:  # noqa: BLE001 - native startup may be ambiguous
        deferred = exc
    ambiguous_steps = 0
    while True:
        try:
            terminal = _done(state)
            rejected = _rejected(state)
            ambiguous = _ambiguous(state)
        except BaseException as exc:  # noqa: BLE001 - defer predicate interruption
            deferred = _remember(deferred, exc)
            continue
        if rejected:
            if deferred is None:
                raise display_exception(RuntimeError, 'launcher.acquisition.rejected')
            raise deferred.with_traceback(deferred.__traceback__)
        if terminal:
            break
        if ambiguous:
            ambiguous_steps += 1
            if ambiguous_steps >= AMBIGUOUS_STARTUP_STEPS:
                _cancel_unacquired(state)
                continue
        try:
            _wait_step(state.done)
        except BaseException as exc:  # noqa: BLE001 - defer wait interruption
            deferred = _remember(deferred, exc)
    while True:
        try:
            alive = _alive(worker)
        except BaseException as exc:  # noqa: BLE001 - defer predicate interruption
            deferred = _remember(deferred, exc)
            continue
        if not alive:
            break
        try:
            _join_step(worker)
        except BaseException as exc:  # noqa: BLE001 - terminal join is mandatory
            deferred = _remember(deferred, exc)
    if deferred is not None:
        if state.error is not None:
            deferred.add_note(
                "launcher acquisition worker failed: "
                f"{type(state.error).__name__}: {state.error}"
            )
        raise deferred.with_traceback(deferred.__traceback__)
    if state.error is not None:
        raise state.error.with_traceback(state.error.__traceback__)
    if not owns_os_process(controller.process):
        raise display_exception(RuntimeError, 'launcher.acquisition.no_outcome')
    return controller.process


def owns_os_process(process: Any) -> bool:
    if process is None:
        return False
    return bool(
        getattr(process, "_kaizen_os_acquired", False)
        or getattr(process, "_child_created", False)
    )


def _posix_proc_root() -> Path | None:
    root = Path("/proc")
    return root if os.name != "nt" and root.is_dir() else None


def capture_posix_identity(pid: int) -> dict[str, Any]:
    """Capture Linux boot/start ticks and process group as a PID-reuse-safe birth ID."""

    proc = _posix_proc_root()
    if proc is None:
        return {"state": "unavailable", "reason": "posix_birth_unsupported"}
    try:
        stat = (proc / str(pid) / "stat").read_text(encoding="utf-8")
        boot_id = (proc / "sys/kernel/random/boot_id").read_text(
            encoding="utf-8"
        ).strip()
        suffix = stat[stat.rindex(")") + 2:].split()
        start_ticks = int(suffix[19])
        process_group = int(suffix[2])
    except FileNotFoundError:
        return {"state": "unavailable", "reason": "exited"}
    except (OSError, UnicodeError, ValueError, IndexError) as exc:
        return {
            "state": "unavailable",
            "reason": f"posix_birth_unavailable:{type(exc).__name__}",
        }
    return {
        "state": "ok",
        "pid": int(pid),
        "boot_id": boot_id,
        "start_time_ticks": start_ticks,
        "process_group": process_group,
    }


def controller_evidence(controller: Any, *, windows: bool) -> dict[str, Any]:
    identity = (
        dict(controller.identity)
        if isinstance(controller.identity, dict)
        else {"state": "unavailable", "reason": word('runtime.reprose_engine.controllers.answer.process_birth_identity_captured')}
    )
    return {
        "pid": controller.pid,
        "birth_identity": identity,
        "process_group": None if windows else identity.get("process_group"),
        "activated": bool(controller.activated),
        "log_path": controller.log_path,
    }


def _identity_valid(identity: object, pid: object, *, windows: bool) -> TypeGuard[dict[str, Any]]:
    if not isinstance(pid, int) or isinstance(pid, bool) or pid < 1:
        return False
    if not isinstance(identity, dict) or identity.get("state") != "ok":
        return False
    if identity.get("pid") != pid:
        return False
    if windows:
        return (
            isinstance(identity.get("creation_time_100ns"), int)
            and not isinstance(identity["creation_time_100ns"], bool)
            and identity["creation_time_100ns"] > 0
            and isinstance(identity.get("image_path"), str)
            and bool(identity["image_path"])
        )
    return (
        isinstance(identity.get("boot_id"), str)
        and bool(identity["boot_id"])
        and type(identity.get("start_time_ticks")) is int
        and identity["start_time_ticks"] > 0
        and type(identity.get("process_group")) is int
        and identity["process_group"] > 0
    )


def _same_identity(left: dict[str, Any], right: dict[str, Any], *, windows: bool) -> bool:
    if windows:
        return (
            left["pid"] == right.get("pid")
            and left["creation_time_100ns"] == right.get("creation_time_100ns")
            and os.path.normcase(left["image_path"])
            == os.path.normcase(str(right.get("image_path") or ""))
        )
    return (
        left["pid"] == right.get("pid")
        and left["boot_id"] == right.get("boot_id")
        and left["start_time_ticks"] == right.get("start_time_ticks")
        and left["process_group"] == right.get("process_group")
    )


def _descendants(table: dict[int, tuple[int, str]], pid: int) -> list[int]:
    found: list[int] = []
    frontier = [pid]
    while frontier:
        parent = frontier.pop()
        for child, row in table.items():
            if row[0] == parent and child not in found:
                found.append(child)
                frontier.append(child)
    return found


def _posix_group_absence(process_group: int, *, _display=None) -> tuple[bool, str]:
    try:
        getattr(os, "killpg")(process_group, 0)
    except ProcessLookupError:
        return True, ""
    except BaseException as exc:  # noqa: BLE001 - unavailable evidence fails closed
        return False, _diagnostics.record(owned_text('recovery.group.exception', error_name=owned_capture(type(exc).__name__), error=owned_capture(exc)), _display)
    return False, _diagnostics.record(owned_text('recovery.group.active'), _display)


def _utc_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        return None
    return parsed


def _controller_adoptions(
    directory: Path,
    controllers: list[dict[str, Any]],
    *,
    windows: bool,
    launch_id: str | None = None,
) -> list[dict[str, Any]] | None:
    """Bind every launched process of a journal to the controller row it handed its ownership to, or return None.

    A journal entry with a launch token is adopted by the row whose launch binding matches that entry, the launch
    and the row's own process identity, which covers a redirector whose child became the controller. An entry
    without a token is adopted by the row whose process identity is the launched process itself. Rows come from the
    campaign database of the journal's campaign, in every state, and each row adopts at most one entry.
    """

    if not windows:
        return None
    from .. import campaign_layout
    from ..database import controllers as controller_rows
    from ..database.connection import DatabaseError
    from . import launcher_binding
    try:
        rows = controller_rows.listing(campaign_layout.campaign_id(directory.parent.parent))
    except (DatabaseError, ValueError):
        return None
    adopted: list[dict[str, Any]] = []
    taken: set[str] = set()
    for row in controllers:
        pid = row.get("pid")
        identity = row.get("birth_identity")
        if not isinstance(pid, int) or not _identity_valid(identity, pid, windows=windows):
            return None
        match: dict[str, Any] | None = None
        for candidate in rows:
            controller_identity = candidate["process_identity"]
            actual_pid = candidate["pid"]
            binding = candidate["launcher_binding"]
            bound = launch_id is not None and launcher_binding.matches(binding, launch_id, row, controller_identity)
            if (
                candidate["controller_id"] not in taken
                and candidate["controller_id"].rsplit("-", 1)[-1] == str(actual_pid)
                and _identity_valid(controller_identity, actual_pid, windows=True)
                and (bound or (not row.get("launch_token")
                               and _same_identity(identity, controller_identity, windows=True)))
            ):
                match = {
                    "index": row["index"],
                    "pid": pid,
                    "controller_id": candidate["controller_id"],
                    "started_at": candidate["started_at"],
                    "birth_identity": dict(controller_identity),
                }
                if bound:
                    assert isinstance(binding, dict)  # matches accepted only a dict binding
                    match["launcher_binding"] = dict(binding)
                taken.add(candidate["controller_id"])
                break
        if match is None:
            return None
        adopted.append(match)
    return adopted


__all__ = [
    "OwnedPopen",
    "acquire",
    "capture_posix_identity",
    "owns_os_process",
    "controller_evidence",
]
