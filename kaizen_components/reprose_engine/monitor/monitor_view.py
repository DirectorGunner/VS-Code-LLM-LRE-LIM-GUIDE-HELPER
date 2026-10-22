"""Lazily enter the PySide6 Reprose progress window."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from kaizen_components.paths import shown_error
from .campaign_controller import ReproseController
from .controller_bounds import ControllerError
from .group_progress import GroupController
from .monitor_cleanup import DetachedControllerCleanup
from .monitor_cleanup import DetachedWindowCleanup
from .monitor_cleanup import MonitorCleanupError
from .monitor_cleanup import cleanup_retryable
from .monitor_exit import MonitorExitGuard
from .progress_reader import ProgressReader


def _close_after_failure(
    controller: ReproseController | GroupController | None, error: BaseException
) -> None:
    if controller is None:
        return
    owner = DetachedControllerCleanup(controller)
    try:
        owner.shutdown_after_event_loop()
    except BaseException as cleanup_error:
        retained = MonitorCleanupError(
            "GUI setup failed and controller cleanup is retained",
            owner,
            retryable=cleanup_retryable(cleanup_error),
        )
        retained.add_note(f"setup also failed: {type(error).__name__}: {error}")
        retained.add_note(
            f"controller cleanup also failed: {type(cleanup_error).__name__}: "
            f"{shown_error(cleanup_error)}"
        )
        raise retained from error


def _build_gui(
    reader: ProgressReader | None,
    controller: ReproseController | GroupController | None,
    refresh_ms: int,
    build: Callable[[Path], tuple[ProgressReader, ReproseController | GroupController]],
    *,
    recent_limit: int | None = None,
):
    """Construct the application and window without entering the event loop."""

    try:
        import PySide6  # noqa: F401 - prove the optional toolkit exists before lazy import
    except ImportError as exc:
        error = ControllerError(
            "the GUI toolkit is unavailable; use --smoke for headless monitoring"
        )
        _close_after_failure(controller, error)
        raise error from exc
    try:
        from .monitor_window import build_gui
    except BaseException as error:
        _close_after_failure(controller, error)
        raise
    return build_gui(reader, controller, refresh_ms, build, recent_limit=recent_limit)


def _shutdown_window(window: object) -> None:
    """Use the real window's owned shutdown contract after the Qt loop ends."""

    cleanup_owner = window
    try:
        shutdown = getattr(type(window), "shutdown_after_event_loop", None)
        if callable(shutdown):
            shutdown(window)
            return
        cleanup_owner = DetachedWindowCleanup(window)
        cleanup_owner.shutdown_after_event_loop()
    except BaseException as error:
        if isinstance(error, MonitorCleanupError):
            raise
        retained = MonitorCleanupError(
            "GUI shutdown failed before cleanup absence was proved",
            cleanup_owner,
            retryable=cleanup_retryable(error),
        )
        retained.add_note(f"{type(error).__name__}: {shown_error(error)}")
        raise retained from error


def _run_gui(
    reader: ProgressReader | None,
    controller: ReproseController | GroupController | None,
    refresh_ms: int,
    build: Callable[[Path], tuple[ProgressReader, ReproseController | GroupController]],
    *,
    recent_limit: int | None = None,
) -> int:
    """Show the monitor and return after its event loop closes."""

    application, window = _build_gui(reader, controller, refresh_ms, build, recent_limit=recent_limit)
    guard = MonitorExitGuard()
    window._exit_guard = guard
    try:
        window.show()
        result = int(application.exec())
    except BaseException as error:
        guard.arm()
        try:
            _shutdown_window(window)
        except BaseException as cleanup_error:
            cleanup_error.add_note(
                "event loop also failed: "
                f"{type(error).__name__}: {shown_error(error)}"
            )
            raise cleanup_error from error
        guard.complete()
        raise
    guard.arm()
    _shutdown_window(window)
    guard.complete()
    return result


__all__ = ("_build_gui", "_run_gui")
