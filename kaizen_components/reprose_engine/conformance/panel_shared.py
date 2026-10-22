"""The members the ConformancePanel parts share, declared once so a type checker can follow them from part to part.

Each part imports these declarations only under TYPE_CHECKING and has object as its base while the code
runs, so nothing here ever runs.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from PySide6.QtWidgets import (
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTreeWidget,
    QWidget,
)

from kaizen_components.reprose_engine.conformance.session import Session
from kaizen_components.reprose_engine.monitor.monitor_action_worker import ActionResult, MonitorCommandWorker


class ConformancePanelShared(QWidget):
    _closing: bool
    buttons: dict[str, QPushButton]
    campaign: Callable[[], tuple[str, Path | None] | None]
    campaign_label: QLabel
    details: QPlainTextEdit
    input_buttons: list[Any]
    lines: dict[str, QLineEdit]
    outputs: QTreeWidget
    session: Session | None
    session_factory: Callable[..., Session]
    status: QLabel
    texts: dict[str, QPlainTextEdit]
    worker: MonitorCommandWorker

    def cancel(self) -> None: ...
    def finished(self, result: ActionResult) -> None: ...
