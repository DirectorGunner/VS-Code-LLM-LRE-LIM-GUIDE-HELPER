"""Qt-independent ownership for retryable Reprose monitor cleanup."""

from __future__ import annotations

from typing import Any

from .controller_bounds import ControllerError


DEFAULT_CLEANUP_TIMEOUT = 5.0


def cleanup_retryable(error: BaseException) -> bool:
    """Return false when cleanup evidence explicitly forbids retry."""

    default = not bool(getattr(error, "cleanup_unproven", False))
    return bool(getattr(error, "retryable", default))


class MonitorCleanupError(ControllerError):
    """Retain the object that still owns cleanup after a bounded attempt."""

    def __init__(self, message: str, owner: Any, *, retryable: bool = True) -> None:
        super().__init__(message)
        self.owner = owner
        self.retryable = retryable

    def retry_cleanup(self, timeout: float = DEFAULT_CLEANUP_TIMEOUT) -> None:
        """Retry the retained owner's cleanup contract."""

        if not self.retryable:
            raise ControllerError("monitor cleanup is not safely retryable")
        self.owner.shutdown_after_event_loop(timeout)


class DetachedControllerCleanup:
    """Own a controller when GUI construction failed before a window existed."""

    def __init__(self, controller: Any) -> None:
        self.controller = controller

    def shutdown_after_event_loop(
        self, _timeout: float = DEFAULT_CLEANUP_TIMEOUT
    ) -> None:
        if self.controller is not None:
            self.controller.close()
            self.controller = None


class DetachedWindowCleanup:
    """Retain fallback timer and controller cleanup without requiring a window API."""

    def __init__(self, window: Any) -> None:
        self.timer = getattr(window, "refresh_timer", None)
        self.controller = getattr(window, "controller", None)

    def shutdown_after_event_loop(
        self, _timeout: float = DEFAULT_CLEANUP_TIMEOUT
    ) -> None:
        errors: list[BaseException] = []
        if self.timer is not None:
            try:
                self.timer.stop()
            except BaseException as error:  # noqa: BLE001 - retain failed ownership
                errors.append(error)
            else:
                self.timer = None
        if self.controller is not None:
            try:
                self.controller.close()
            except BaseException as error:  # noqa: BLE001 - retain failed ownership
                errors.append(error)
            else:
                self.controller = None
        if errors:
            primary = errors[0]
            failure = MonitorCleanupError(
                "fallback GUI cleanup failed",
                self,
                retryable=all(cleanup_retryable(error) for error in errors),
            )
            for error in errors:
                failure.add_note(f"{type(error).__name__}: {error}")
            raise failure from primary


__all__ = (
    "DEFAULT_CLEANUP_TIMEOUT",
    "DetachedControllerCleanup",
    "DetachedWindowCleanup",
    "MonitorCleanupError",
    "cleanup_retryable",
)
