"""The members the ProgressWindow parts share, declared once so a type checker can follow them from part to part.

Each part imports these declarations only under TYPE_CHECKING and has object as its base while the code
runs, so nothing here ever runs.
"""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QLabel,
    QMainWindow,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QTabWidget,
    QTreeWidget,
)
from typing import Any, Callable, Mapping

from kaizen_components.reprose_engine.monitor.monitor_action_worker import (
    ActionResult,
    MonitorActionWorker,
    MonitorCommandWorker,
)
from kaizen_components.reprose_engine.monitor.monitor_observer import MonitorObserver
from kaizen_components.reprose_engine.settings import EngineSettings


class ProgressWindowShared(QMainWindow):
    _action_worker: MonitorActionWorker
    _close_errors: list[BaseException]
    _closing: bool
    _command_worker: MonitorCommandWorker
    _deferred_command_cleanups: list[Callable[[], Any]]
    _engine_settings: EngineSettings
    _history_limit: int
    _observer: MonitorObserver
    activity_text: QLabel
    ai_controller_badge: QLabel
    claims: QTreeWidget
    controller_badge: QLabel
    counts_text: QLabel
    current_text: QLabel
    data_badge: QLabel
    diagnostics: QPlainTextEdit
    events: QPlainTextEdit
    footer: QLabel
    found_campaigns: Any
    freshness_badge: QLabel
    metric_values: list[Any]
    open_button: QPushButton
    outcome_detail: QPlainTextEdit
    outcomes: QTreeWidget
    outcomes_tab_index: int
    pause_button: QPushButton
    phase_text: QLabel
    progress: QProgressBar
    progress_text: QLabel
    recent: QTreeWidget
    refresh_ms: int
    refresh_now: QPushButton
    refresh_timer: QTimer
    resume_button: QPushButton
    run_button: Any
    settings_view: QPlainTextEdit
    span_progress: QProgressBar
    span_text: QLabel
    status_badge: QLabel
    stop_button: QPushButton
    subtitle: QLabel
    tabs: QTabWidget
    work_tab_index: int

    def _action_error(self, message: str) -> None: ...
    def _paint_refresh_failure(
        self,
        error: Exception,
        action_state: Mapping[str, Any],
        *,
        controls_uncertain: bool=...,
    ) -> None: ...
    def _paint_sample(self, snapshot: Any, action_state: Mapping[str, Any], *, controls_current: bool=...) -> None: ...
    def _paint_switching(self) -> None: ...
    def _reconcile_completed_command(self, result: ActionResult) -> None: ...
    def _root_text(self) -> str: ...
    def _set_footer(self, text: str, kind: str=...) -> None: ...
    def refresh(self) -> None: ...
    def _paint_buttons(
        self,
        state: Mapping[str, Any],
        read_ok: bool,
        *,
        uncertain: bool=...,
    ) -> None: ...
