"""The conformance page of the Reprose monitor window, acting on the campaign the window shows."""

from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QScrollArea, QStackedWidget, QVBoxLayout, QWidget

from ..monitor.monitor_action_worker import MonitorCommandWorker
from .panel_actions import PanelActions
from .panel_forms import build_forms
from .texts import text


def shown_campaign(window):
    """The ID and database of the one campaign the monitor window shows, or None when it shows none, or several
    campaigns' roots at once."""

    from .. import campaign_layout

    reader = getattr(window, "reader", None)
    if reader is None:
        return None
    roots = getattr(reader, "roots", None) or (reader.root,)
    try:
        found = {campaign_layout.campaign_id(root) for root in roots}
    except (campaign_layout.CampaignLayoutError, IndexError):
        return None
    return (found.pop(), getattr(reader, "database", None)) if len(found) == 1 else None


class ConformancePanel(PanelActions, QWidget):
    def __init__(self, parent=None, *, campaign=None, session_factory=None):
        """``campaign`` names the shown campaign's ID and database, or None; ``session_factory`` makes the session
        of one campaign."""

        super().__init__(parent)
        from .session import Session
        self.session_factory = session_factory or Session
        self.campaign = campaign or (lambda: None)
        self.session = None
        self._closing = False
        self.input_buttons = []
        self.worker = MonitorCommandWorker(self.finished, self)
        self.setObjectName("ConformanceBody")
        build_forms(self)
        self.apply_palette("dark")
        self.set_busy(False)
        self.refresh_campaign()

    def apply_palette(self, name):
        from ..monitor.monitor_theme import _gui_palette
        palette = _gui_palette(name)
        self.setStyleSheet(
            f'QWidget#ConformanceBody {{ background-color: {palette["window"]}; }} '
            f'QLineEdit, QPlainTextEdit {{ background-color: {palette["input"]}; '
            f'color: {palette["foreground"]}; border: 1px solid {palette["border"]}; '
            'border-radius: 4px; padding: 4px; }'
        )

    def cancel(self):
        if self.session is not None:
            self.session.cancel()

    def stop(self, timeout=0.0):
        """Cancel the running operation and stop the worker; once it stopped, close the session."""

        self._closing = True
        self.cancel()
        stopped = self.worker.stop(timeout)
        if stopped:
            self.worker.drain_completed()
            if self.session is not None:
                self.session.close()
        return stopped


def install_selector(window):
    """Keep rewrite construction and controllers intact; create conformance lazily."""
    rewrite = window.takeCentralWidget()
    container = QWidget()
    container.setObjectName("MonitorBody")
    layout = QVBoxLayout(container)
    bar = QHBoxLayout()
    selector = QComboBox()
    selector.setAccessibleName(text("operation"))
    selector.addItems([text("rewrite"), text("title")])
    bar.addWidget(QLabel(text("operation")))
    bar.addWidget(selector)
    bar.addStretch(1)
    layout.addLayout(bar)
    pages = QStackedWidget()
    pages.addWidget(rewrite)
    layout.addWidget(pages, 1)
    window.setCentralWidget(container)
    window.operation_selector = selector
    window.operation_pages = pages
    window.conformance_panel = None
    def choose(index):
        if index == 1 and window.conformance_panel is None:
            panel = ConformancePanel(pages, campaign=lambda: shown_campaign(window))
            window.conformance_panel = panel
            panel.apply_palette(window.theme_name)
            window.dark_mode.toggled.connect(lambda _checked: panel.apply_palette(window.theme_name))
            scroll = QScrollArea(pages)
            scroll.setWidgetResizable(True)
            scroll.setWidget(panel)
            pages.addWidget(scroll)
        if index == 1 and window.conformance_panel is not None:
            window.conformance_panel.refresh_campaign()
        pages.setCurrentIndex(index)
    selector.currentIndexChanged.connect(choose)
