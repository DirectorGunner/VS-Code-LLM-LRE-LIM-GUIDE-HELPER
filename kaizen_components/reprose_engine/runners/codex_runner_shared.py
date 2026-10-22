"""The members the CodexRunner parts share, declared once so a type checker can follow them from part to part.

Each part imports these declarations only under TYPE_CHECKING and has object as its base while the code
runs, so nothing here ever runs.
"""

from __future__ import annotations

from _thread import LockType
from typing import Any, Callable


class CodexRunnerShared:
    cancelled: set[str]
    tripped: str
    write_lock: LockType

    def _note_failure(self, reason: str) -> None: ...
    def _reporter(self, execution_id: Any, task_id: str) -> Callable[[int], None]: ...
    def _solve(
        self,
        packet: dict[str, Any],
        task_id: str,
        report: Callable[[int], None],
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]: ...
