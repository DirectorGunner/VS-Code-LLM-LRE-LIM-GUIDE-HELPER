"""Bound shutdown of the standalone monitor process, including blocked Python threads."""

from __future__ import annotations

import os
import threading


EXIT_PROCESS_TIMEOUT = 15.0
INCOMPLETE_SHUTDOWN_EXIT_CODE = 3


class MonitorExitGuard:
    """Arm only when the standalone GUI exits; never target another process or PID."""

    def __init__(self) -> None:
        self._finished = threading.Event()
        self._worker: threading.Thread | None = None

    def arm(self) -> None:
        if self._worker is not None:
            return
        self._worker = threading.Thread(
            target=self._wait, name="reprose-monitor-exit", daemon=True,
        )
        try:
            self._worker.start()
        except BaseException:
            os._exit(INCOMPLETE_SHUTDOWN_EXIT_CODE)

    def _wait(self) -> None:
        if not self._finished.wait(EXIT_PROCESS_TIMEOUT):
            # No blocking logging or cleanup may delay this final process-local exit.
            # Windows closes the existing kill-on-close runner job handles on exit.
            os._exit(INCOMPLETE_SHUTDOWN_EXIT_CODE)

    def complete(self) -> None:
        """Disarm only after normal cleanup proved absence of owned workers."""

        self._finished.set()
        if self._worker is not None:
            self._worker.join()
