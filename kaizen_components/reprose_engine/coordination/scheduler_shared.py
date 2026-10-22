"""The members the ReproseScheduler parts share, declared once so a type checker can follow them from part to part.

Each part imports these declarations only under TYPE_CHECKING and has object as its base while the code
runs, so nothing here ever runs.
"""

from __future__ import annotations

import threading
from pathlib import Path
from threading import Event
from typing import Any, Callable, Mapping, Sequence

from kaizen_components.reprose_engine.campaign import configuration
from kaizen_components.reprose_engine.campaign.configuration import Campaign
from kaizen_components.reprose_engine.coordination.runner_protocol import RunnerProtocolClient, TaskBinding
from kaizen_components.reprose_engine.coordination.scheduler_settings import ClaimedTask, SchedulerSettings


class ReproseSchedulerShared:
    _active: dict[str, ClaimedTask]
    _backoffs: int
    _callers: dict[str, Any]
    _claimed_total: int
    _clients: dict[str, RunnerProtocolClient]
    _completed_total: int
    _drain: Event
    _lock: threading.RLock
    _restarts: int
    _stop: threading.Event
    _stranded: list[ClaimedTask]
    _threads: list[threading.Thread]
    caller_factory: Callable[[], Any] | None
    campaign: Campaign
    campaign_id: str
    controller_id: str
    database: Path | None
    max_attempts: int
    root: Path
    runner_effort: str | None
    runner_model: str | None
    settings: SchedulerSettings
    shard: int
    stop_reason: str

    def _append_result(self, row: dict[str, Any]) -> None: ...
    def _bind_runner_task(self, task: ClaimedTask) -> TaskBinding: ...
    def _emit(self, event_type: str, **fields: Any) -> None: ...
    def _exchange(self, client: RunnerProtocolClient, task: ClaimedTask) -> Mapping[str, Any]: ...
    def _finish_run_cleanup(
        self,
        primary: BaseException | None,
        clients: Sequence[tuple[str, RunnerProtocolClient]],
        threads: Sequence[threading.Thread],
    ) -> None: ...
    def _make_clients(self) -> list[tuple[str, RunnerProtocolClient]]: ...
    def _notify_result(self, value: Mapping[str, Any]) -> None: ...
    def _raise_terminal_failures(self) -> None: ...
    def _reauthenticate_campaign(self) -> configuration.Campaign: ...
    def _record_result(self, task: ClaimedTask, outcome: str, **fields: Any) -> None: ...
    def _release(self, task: ClaimedTask, *, environment: bool, reason: str) -> None: ...
    def _resolve_task(self, client: RunnerProtocolClient, task: ClaimedTask, terminal: Mapping[str, Any]) -> None: ...
    def _retire_client(self, worker_id: str, client: RunnerProtocolClient) -> None: ...
    def _retry_stranded(self) -> None: ...
    def _teardown(
        self,
        clients: Sequence[tuple[str, RunnerProtocolClient]],
        threads: Sequence[threading.Thread],
        *,
        deadline: float,
    ) -> tuple[str, ...]: ...
    def _worker_entry(self, index: int, worker_id: str) -> None: ...
    def active_claims(self) -> list[dict[str, Any]]: ...
    def recent_results(self) -> list[dict[str, Any]]: ...
    def stop(self) -> None: ...
