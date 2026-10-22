"""PySide6 progress window for one Reprose campaign or read-only campaign group."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtCore import QTimer
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication
from PySide6.QtWidgets import QAbstractItemView
from PySide6.QtWidgets import QCheckBox
from PySide6.QtWidgets import QComboBox
from PySide6.QtWidgets import QGridLayout
from PySide6.QtWidgets import QHBoxLayout
from PySide6.QtWidgets import QMainWindow
from PySide6.QtWidgets import QPlainTextEdit
from PySide6.QtWidgets import QProgressBar
from PySide6.QtWidgets import QPushButton
from PySide6.QtWidgets import QScrollArea
from PySide6.QtWidgets import QSplitter
from PySide6.QtWidgets import QTabWidget
from PySide6.QtWidgets import QVBoxLayout
from PySide6.QtWidgets import QWidget

from kaizen_components.paths import shown_error
from .. import settings
from .campaign_controller import ReproseController
from .campaign_discovery_records import MAX_RESULTS
from .group_progress import GroupController
from .group_progress import GroupReader
from .monitor_actions import FIND_PLACEHOLDER
from .monitor_actions import DISCOVERY_TEXT
from .monitor_actions import MonitorActions
from .monitor_action_worker import MonitorActionWorker
from .monitor_action_worker import MonitorCommandWorker
from .monitor_observer import MonitorObserver
from .monitor_painting import MonitorPainting
from .monitor_projection_rows import Presentation
from .monitor_projection_rows import MONITOR_TEXT
from .monitor_spans import SPAN_TEXT
from .monitor_shutdown import EXIT_WORKER_TIMEOUT
from .monitor_shutdown import MonitorShutdown
from .monitor_cleanup import DetachedControllerCleanup
from .monitor_cleanup import MonitorCleanupError
from .monitor_exit import MonitorExitGuard
from .monitor_shutdown import _ConstructionWorkerError
from .monitor_theme import DEFAULT_GUI_THEME
from .monitor_widgets import card
from .monitor_widgets import label
from .monitor_widgets import tree
from .progress_reader import ProgressReader


CLAIM_COLUMNS = (
    ("Worker", 120, False), ("File / task", 410, True),
    ("Phase", 160, False), ("Spans", 75, False), ("Try", 55, False),
)

RECENT_COLUMNS = (
    ("Time", 80, False), ("File", 390, True), ("Worker", 180, False),
)

OUTCOME_COLUMNS = (
    ("Time", 155, False), ("Controller / worker", 125, False),
    ("File / task", 330, True), ("Outcome", 135, False),
    ("Try", 55, False), ("Flags", 190, False),
)

METRIC_TITLES = (
    "Completed files",
    "Remaining",
    "Active claims",
    MONITOR_TEXT["runner_calls"],
    MONITOR_TEXT["schedulers_workers"],
    "Stage / shard",
)

class ProgressWindow(MonitorActions, MonitorPainting, MonitorShutdown, QMainWindow):
    """Campaign overview, truthful observation, bounded evidence, and local controls."""

    def __init__(
        self,
        reader: ProgressReader | GroupReader | None,
        controller: ReproseController | GroupController | None,
        refresh_ms: int,
        build: Callable[[Path], tuple[ProgressReader, ReproseController | GroupController]],
        *,
        recent_limit: int | None = None,
    ) -> None:
        super().__init__()
        self.reader = reader
        self.controller = controller
        self.refresh_ms = refresh_ms
        self.build_controller = build
        self.theme_name = DEFAULT_GUI_THEME
        self._closing = False
        self._runner_notice: str | None = None
        self._discovery_notice: str | None = None
        self._action_notice: str | None = None
        self._footer_kind = "muted"
        self._last_status_kind = "muted"
        self._last_data_kind = "muted"
        self._last_controller_kind = "muted"
        self._last_ai_kind = "warning"
        self._last_good_at: datetime | None = None
        self._last_presentation: Presentation | None = None
        self._last_action_state: dict[str, Any] = {}
        self._command_sequence: int | None = None
        self._command_kind: str | None = None
        self._command_notice: str | None = None
        self._command_pending_error: str | None = None
        self._deferred_command_cleanups: list[Callable[[], Any]] = []
        self._close_errors: list[BaseException] = []
        self._exit_guard: MonitorExitGuard | None = None
        self.setWindowTitle("Document reprose progress")
        self.resize(1280, 900)
        self.setMinimumSize(760, 560)
        self._action_worker = MonitorActionWorker(self._action_finished, self)
        self._command_worker = MonitorCommandWorker(self._command_finished, self)
        self._observer = MonitorObserver(self._observation_finished, self)
        try:
            self._engine_settings = settings.load_settings()
            self._history_limit = (
                getattr(reader, "recent_limit", self._engine_settings.history_limit)
                if recent_limit is None else recent_limit
            )
            if type(self._history_limit) is not int or not 1 <= self._history_limit <= 1000:
                raise ValueError("recent_limit must be between 1 and 1000")
            self._build_widgets()
            self._apply_theme()
            self.refresh_timer = QTimer(self)
            self.refresh_timer.setInterval(refresh_ms)
            self.refresh_timer.timeout.connect(self.refresh)
            self._load_found_campaigns()
            self._validate_runner()
            self.refresh()
            self.refresh_timer.start()
        except BaseException as error:
            try:
                stopped = self._stop_workers_bounded(EXIT_WORKER_TIMEOUT)
            except BaseException as worker_error:
                cleanup_error = _ConstructionWorkerError(
                    "GUI construction failed and worker shutdown raised before absence "
                    "was proved",
                    self,
                )
                cleanup_error.add_note(
                    f"construction also failed: {type(error).__name__}: {shown_error(error)}"
                )
                cleanup_error.add_note(
                    f"worker shutdown also failed: {type(worker_error).__name__}: "
                    f"{shown_error(worker_error)}"
                )
                raise cleanup_error from error
            if not all(stopped):
                active = self._active_worker_names(stopped)
                cleanup_error = _ConstructionWorkerError(
                    "GUI construction failed and worker shutdown could not be proved: "
                    f"{', '.join(active)}",
                    self,
                )
                cleanup_error.add_note(
                    "construction also failed: "
                    f"{type(error).__name__}: {shown_error(error)}"
                )
                raise cleanup_error from error
            if self.controller is not None:
                try:
                    self.controller.close()
                except BaseException as controller_error:
                    cleanup_error = MonitorCleanupError(
                        "GUI construction failed and controller cleanup could not be proved",
                        self,
                    )
                    cleanup_error.add_note(
                        "construction also failed: "
                        f"{type(error).__name__}: {shown_error(error)}"
                    )
                    cleanup_error.add_note(
                        "controller cleanup also failed: "
                        f"{type(controller_error).__name__}: {shown_error(controller_error)}"
                    )
                    raise cleanup_error from error
                self.controller = None
            raise

    def _build_widgets(self) -> None:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setCentralWidget(scroll)
        body = QWidget()
        body.setObjectName("MonitorBody")
        body.setMinimumWidth(700)
        scroll.setWidget(body)
        column = QVBoxLayout(body)
        column.setContentsMargins(18, 16, 18, 16)
        column.setSpacing(12)

        self.dark_mode = QCheckBox("Dark mode")
        self.dark_mode.setChecked(self.theme_name == "dark")
        self.dark_mode.setAccessibleDescription("Switch the monitor palette for this window")
        self.dark_mode.toggled.connect(self._toggle_theme)
        header = QHBoxLayout()
        header.addWidget(label("Document reprose progress", "Title"))
        header.addStretch(1)
        header.addWidget(self.dark_mode)
        column.addLayout(header)

        self.subtitle = label(self._root_text(), "Muted", wrap=True)
        column.addWidget(self.subtitle)
        column.addWidget(self._overview())
        column.addWidget(self._controls())
        column.addWidget(self._tabs(), 1)
        column.addLayout(self._footer())
        from ..conformance.panel import install_selector
        install_selector(self)

    def _overview(self) -> QWidget:
        frame, layout = card()
        self.progress_text = label("Recorded completions 0 of 0", "CardHeading")
        self.status_badge = label(MONITOR_TEXT["scheduler_status"].format(status="monitor-only"), "StatusBadge")
        self.status_badge.setAccessibleName(MONITOR_TEXT["scheduler_label"])
        self.data_badge = label("", "StatusBadge")
        self.data_badge.setAccessibleName("Monitor data health")
        self.data_badge.hide()
        self.controller_badge = label("", "StatusBadge", wrap=True)
        self.controller_badge.setAccessibleName(MONITOR_TEXT["last_scheduler_label"])
        self.controller_badge.hide()
        self.freshness_badge = label("activity time unavailable", "CardMuted")
        heading = QHBoxLayout()
        heading.addWidget(self.progress_text)
        heading.addStretch(1)
        heading.addWidget(self.freshness_badge)
        heading.addWidget(self.data_badge)
        heading.addWidget(self.controller_badge)
        heading.addWidget(self.status_badge)
        layout.addLayout(heading)
        self.ai_controller_badge = label(MONITOR_TEXT["ai_unavailable"], "StatusBadge", wrap=True)
        self.ai_controller_badge.setTextFormat(Qt.TextFormat.PlainText)
        self.ai_controller_badge.setAccessibleName(MONITOR_TEXT["ai_label"])
        layout.addWidget(self.ai_controller_badge)

        self.progress = QProgressBar()
        self.progress.setAccessibleName("Campaign completion")
        self.progress.setAccessibleDescription(
            "Counts finished author tasks; conformance tasks appear in the task counts"
        )
        self.progress.setToolTip(
            "Counts the campaign's finished author tasks in the campaign database; "
            "conformance tasks appear in the task counts."
        )
        self.progress.setTextVisible(False)
        layout.addWidget(self.progress)

        self.span_text = label(SPAN_TEXT["unavailable"], "CardHeading", wrap=True)
        self.span_text.setAccessibleName(SPAN_TEXT["label"])
        self.span_progress = QProgressBar()
        self.span_progress.setAccessibleName(SPAN_TEXT["bar_label"])
        self.span_progress.setAccessibleDescription(SPAN_TEXT["description"])
        self.span_progress.setFormat(SPAN_TEXT["bar_format"])
        layout.addWidget(self.span_text)
        layout.addWidget(self.span_progress)

        metrics = QGridLayout()
        metrics.setHorizontalSpacing(18)
        metrics.setVerticalSpacing(6)
        self.metric_values = []
        for index, title in enumerate(METRIC_TITLES):
            holder = QWidget()
            stack = QVBoxLayout(holder)
            stack.setContentsMargins(0, 0, 10, 0)
            stack.setSpacing(2)
            title_widget = label(title, "CardMuted", wrap=True)
            if index == 4:
                title_widget.setToolTip(MONITOR_TEXT["schedulers_workers_description"])
            stack.addWidget(title_widget)
            value = label("-", "MetricValue", wrap=True)
            stack.addWidget(value)
            self.metric_values.append(value)
            metrics.addWidget(holder, index // 3, index % 3)
        layout.addLayout(metrics)

        self.current_text = label("Current work: -", wrap=True)
        self.phase_text = label("Phase: -", "CardMuted", wrap=True)
        self.counts_text = label("Task counts: -", "CardMuted", wrap=True)
        self.activity_text = label("Last activity: -", "CardMuted", wrap=True)
        for widget in (
            self.current_text,
            self.phase_text,
            self.counts_text,
            self.activity_text,
        ):
            layout.addWidget(widget)
        return frame

    def _controls(self) -> QWidget:
        frame, layout = card()
        layout.addWidget(label("Execution controls - this window only", "CardHeading"))
        layout.addWidget(label(
            "Campaign status includes every observed peer. These buttons affect only work "
            "started by this window.",
            "CardMuted",
            wrap=True,
        ))
        self.found_campaigns = QComboBox()
        self.found_campaigns.setAccessibleName("Discovered campaigns")
        self.found_campaigns.setMinimumWidth(260)
        self.found_campaigns.activated.connect(self._pick_found_campaign)
        self.found_campaigns.addItem(FIND_PLACEHOLDER, None)
        self.open_button = QPushButton("Open campaign...")
        self.open_button.setToolTip("Choose a campaign directory to monitor")
        self.open_button.clicked.connect(self._choose_campaign)
        picker = QHBoxLayout()
        picker.addWidget(self.found_campaigns, 1)
        picker.addWidget(self.open_button)
        layout.addLayout(picker)
        self.discovery_bound = label(
            f"Picker lists up to {MAX_RESULTS} recently discovered campaigns. "
            "Open campaign can select any other campaign root.",
            "CardMuted",
            wrap=True,
        )
        layout.addWidget(self.discovery_bound)
        self.discovery_details = QPlainTextEdit()
        self.discovery_details.setReadOnly(True)
        self.discovery_details.setAccessibleName(DISCOVERY_TEXT["details_name"])
        self.discovery_details.setMaximumHeight(120)
        self.discovery_details.hide()
        layout.addWidget(self.discovery_details)

        self.run_button = QPushButton("Run claimed files")
        self.run_button.setObjectName("Accent")
        self.run_button.setAccessibleDescription("Start work from this monitor window")
        self.run_button.clicked.connect(lambda: self._control("run"))
        self.pause_button = QPushButton("Stop new launches")
        self.pause_button.setAccessibleDescription(
            "Let active work finish and stop new launches from this monitor window"
        )
        self.pause_button.clicked.connect(lambda: self._control("pause"))
        self.resume_button = QPushButton("Enable next launch")
        self.resume_button.setAccessibleDescription("Resume launches from this monitor window")
        self.resume_button.clicked.connect(lambda: self._control("resume"))
        self.stop_button = QPushButton("Stop local run")
        self.stop_button.setObjectName("Danger")
        self.stop_button.setAccessibleDescription("Stop work started by this monitor window")
        self.stop_button.clicked.connect(lambda: self._control("stop"))
        actions = QHBoxLayout()
        for button in (
            self.run_button,
            self.pause_button,
            self.resume_button,
            self.stop_button,
        ):
            actions.addWidget(button)
        actions.addStretch(1)
        layout.addLayout(actions)
        return frame

    def _tabs(self) -> QTabWidget:
        self.tabs = QTabWidget()
        self.tabs.setAccessibleName("Campaign details")
        self.tabs.setMinimumHeight(310)
        self.work_tab_index = self.tabs.addTab(self._work_tab(), "Work")
        self.outcomes_tab_index = self.tabs.addTab(self._outcomes_tab(), "Outcomes")
        self.tabs.addTab(self._activity_tab(), "Activity")
        self.tabs.addTab(self._diagnostics_tab(), "Diagnostics")
        self.tabs.addTab(self._settings_tab(), MONITOR_TEXT["settings_tab"])
        return self.tabs

    def _work_tab(self) -> QSplitter:
        claims_panel, claims_layout = card()
        claims_layout.addWidget(label("Active claims", "CardHeading"))
        self.claims = tree(CLAIM_COLUMNS, accessible_name="Active claims")
        claims_layout.addWidget(self.claims)
        recent_panel, recent_layout = card()
        recent_layout.addWidget(label("Recent completions", "CardHeading"))
        self.recent = tree(RECENT_COLUMNS, accessible_name="Recent completions")
        recent_layout.addWidget(self.recent)
        panes = QSplitter(Qt.Orientation.Horizontal)
        panes.setChildrenCollapsible(False)
        panes.addWidget(claims_panel)
        panes.addWidget(recent_panel)
        panes.setStretchFactor(0, 3)
        panes.setStretchFactor(1, 2)
        return panes

    def _outcomes_tab(self) -> QWidget:
        panel, layout = card()
        self.outcomes = tree(OUTCOME_COLUMNS, accessible_name="Recent outcomes and findings")
        self.outcomes.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.outcomes.itemSelectionChanged.connect(self._show_outcome_detail)
        self.outcome_detail = QPlainTextEdit()
        self.outcome_detail.setAccessibleName("Selected outcome details")
        self.outcome_detail.setReadOnly(True)
        self.outcome_detail.setFont(
            QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        )
        self.outcome_detail.setPlaceholderText("Select an outcome to inspect every retained field.")
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self.outcomes)
        splitter.addWidget(self.outcome_detail)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        layout.addWidget(splitter)
        return panel

    def _activity_tab(self) -> QWidget:
        panel, layout = card()
        self.events = QPlainTextEdit()
        self.events.setAccessibleName("Recent controller activity")
        self.events.setReadOnly(True)
        self.events.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        layout.addWidget(self.events)
        return panel

    def _diagnostics_tab(self) -> QWidget:
        panel, layout = card()
        self.diagnostics = QPlainTextEdit()
        self.diagnostics.setAccessibleName("Campaign diagnostics")
        self.diagnostics.setReadOnly(True)
        self.diagnostics.setFont(
            QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        )
        layout.addWidget(self.diagnostics)
        return panel

    def _footer(self) -> QHBoxLayout:
        self.footer = label("Starting monitor...", "Footer", wrap=True)
        self.refresh_now = QPushButton("Refresh now")
        self.refresh_now.setToolTip("Read the current campaign state now")
        self.refresh_now.clicked.connect(self.refresh)
        layout = QHBoxLayout()
        layout.addWidget(self.footer, 1)
        layout.addWidget(self.refresh_now)
        layout.addWidget(label(f"Refresh: {self.refresh_ms / 1000:g}s", "Muted"))
        return layout

    def _settings_tab(self) -> QWidget:
        panel, layout = card()
        self.settings_view = QPlainTextEdit()
        self.settings_view.setReadOnly(True)
        self.settings_view.setAccessibleName(MONITOR_TEXT["settings_name"])
        layout.addWidget(self.settings_view)
        return panel

def build_gui(
    reader: ProgressReader | GroupReader | None,
    controller: ReproseController | GroupController | None,
    refresh_ms: int,
    build: Callable[[Path], tuple[ProgressReader, ReproseController | GroupController]],
    *,
    recent_limit: int | None = None,
) -> tuple[QApplication, ProgressWindow]:
    try:
        application = QApplication.instance() or QApplication([])
        assert isinstance(application, QApplication)  # the monitor reuses or makes a widget application
    except BaseException as error:
        if controller is not None:
            owner = DetachedControllerCleanup(controller)
            try:
                owner.shutdown_after_event_loop()
            except BaseException as cleanup_error:
                retained = MonitorCleanupError(
                    "GUI application construction failed and controller cleanup is retained",
                    owner,
                )
                retained.add_note(
                    f"application construction failed: {type(error).__name__}: {shown_error(error)}"
                )
                retained.add_note(
                    f"controller cleanup also failed: {type(cleanup_error).__name__}: "
                    f"{shown_error(cleanup_error)}"
                )
                raise retained from error
        raise
    window = ProgressWindow(reader, controller, refresh_ms, build, recent_limit=recent_limit)
    return application, window


__all__ = ("ProgressWindow", "build_gui")
