"""The members the RunnerClient parts share, declared once so a type checker can follow them from part to part.

Each part imports these declarations only under TYPE_CHECKING and has object as its base while the code
runs, so nothing here ever runs.
"""

from __future__ import annotations

import threading
from threading import Condition, RLock
from typing import Any, Mapping

from kaizen_components.reprose_engine.coordination.call_activity import CallActivity
from kaizen_components.reprose_engine.monitor.runner_task_state import RunnerTaskState
from kaizen_components.reprose_engine.runners.provider_process import ProviderChild


class RunnerClientShared:
    _bindings: dict[str, RunnerTaskState]
    _call_activity: CallActivity
    _cleanup_lock: RLock
    _condition: Condition
    _diagnostics: bytearray
    _owned_child: ProviderChild | None
    _reader: threading.Thread | None
    _ready: bool
    _stderr_reader: threading.Thread | None
    _terminals: dict[str, dict[str, Any]]

    def _retire(self, task_id: str) -> None: ...
    def send(self, value: Mapping[str, Any]) -> None: ...
