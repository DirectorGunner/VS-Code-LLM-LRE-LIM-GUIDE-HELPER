"""The whole window stylesheet rendered from one token set, with no toolkit import so a headless process can render it.

The grid is quiet: one subtle separator under each row, no alternating row colour, a raised header with room for the
sort indicator, and tinted hover and selection. Chips, badges, tabs, splitter handles, scrollbars, and tooltips take
the same tokens. Widgets opt into a variant through a dynamic property named role, and a primary button through
accent. Menus and the menu bar take the same tokens, with a checkable entry's indicator drawn as the checkboxes are.
Body text takes the chosen font weight; headings, section captions, header sections, accent buttons, and
badges take heavier installed faces. Every padding, minimum height, radius, and indicator is laid out for the default
font size and scales with the chosen one, so no control is shorter than the text it holds; borders stay hairlines.
"""

from __future__ import annotations

from .explorer_theme import ThemeTokens

RADIUS = 4
SMALL_RADIUS = 3
BAR_RADIUS = 2
SCROLLBAR_WIDTH = 10
SCROLLBAR_RADIUS = 5
SCROLLBAR_LENGTH = 24
ITEM_PADDING = 8
CONTROL_HEIGHT = 20
LINE_HEIGHT = 18
TOGGLE_HEIGHT = 16
ARROW_SIZE = 12
DROP_DOWN_WIDTH = 22
INDICATOR_SIZE = 14
MENU_TEXT_INSET = 28
CHIP_RADIUS = 11
TONE_CHIP_RADIUS = 10
PROGRESS_HEIGHT = 3
CHIP_FILL_ALPHA = 0.18
CHIP_BORDER_ALPHA = 0.55
CHIP_TONES = ("success", "warning", "danger")


def tint(colour: str, alpha: float) -> str:
    """One #rrggbb token colour as an rgba() value with the given opacity, for fills over the panel."""
    red, green, blue = (int(colour[position:position + 2], 16) for position in (1, 3, 5))
    return f"rgba({red}, {green}, {blue}, {round(alpha * 255)})"


def stylesheet(tokens: ThemeTokens) -> str:
    """The stylesheet for one token set."""
    t = tokens
    return "\n".join(part.strip() for part in (
        _base(t), _panels(t), _grid(t), _header(t), _tabs(t), _inputs(t), _buttons(t), _chips_and_badges(t),
        _scrollbars(t), _menus_and_tooltips(t), _states(t),
    ))


def _base(t: ThemeTokens) -> str:
    return f"""
QMainWindow, QDialog {{ background: {t.window}; color: {t.text}; }}
QWidget {{ color: {t.text}; font-family: "{t.font_family}"; font-size: {t.font_size_points}pt;
    font-weight: {t.font_weight}; selection-background-color: {t.selection}; selection-color: {t.text}; }}
QWidget[role="mono"], QPlainTextEdit, QTextEdit {{ font-family: "{t.monospace_family}";
    font-size: {t.monospace_size_points}pt; }}
QPlainTextEdit[role="prose"] {{ font-family: "{t.font_family}"; font-size: {t.font_size_points}pt; }}
QLabel {{ background: transparent; }}
QLabel[role="muted"] {{ color: {t.text_muted}; }}
QWidget[role="mono-muted"] {{ color: {t.text_muted}; font-family: "{t.monospace_family}";
    font-size: {t.monospace_size_points}pt; }}
QLabel[role="title"] {{ font-weight: {t.emphasis_weight()}; font-size: {t.font_size_points + 2}pt; }}
QLabel[role="section"] {{ color: {t.text_muted}; font-weight: {t.emphasis_weight()}; letter-spacing: 1px; }}
QLabel[role="danger"] {{ color: {t.danger}; }}
QStatusBar {{ background: {t.panel}; color: {t.text_muted}; border-top: 1px solid {t.border_subtle}; }}
QStatusBar::item {{ border: none; }}
QSplitter::handle {{ background: {t.border_subtle}; }}
QSplitter::handle:horizontal {{ width: 1px; }}
QSplitter::handle:vertical {{ height: 1px; }}
QSplitter::handle:hover {{ background: {t.accent}; }}
"""


def _panels(t: ThemeTokens) -> str:
    s = t.scaled
    return f"""
QFrame[role="panel"] {{ background: {t.panel}; border: none; }}
QFrame[role="header"] {{ background: {t.panel_raised}; border-bottom: 1px solid {t.border}; }}
QFrame[role="footer"] {{ background: {t.panel}; border-top: 1px solid {t.border_subtle}; }}
QFrame[role="card"] {{ background: {t.panel_raised}; border: 1px solid {t.border_subtle};
    border-radius: {s(RADIUS)}px; }}
QScrollArea {{ background: {t.panel}; border: none; }}
QScrollArea > QWidget > QWidget {{ background: {t.panel}; }}
QPlainTextEdit, QTextEdit {{ background: {t.input}; color: {t.text}; border: 1px solid {t.border_subtle};
    border-radius: {s(RADIUS)}px; padding: {s(6)}px; }}
QPlainTextEdit:focus, QTextEdit:focus {{ border: 1px solid {t.accent}; }}
"""


def _grid(t: ThemeTokens) -> str:
    s = t.scaled
    return f"""
QTableView, QTreeView, QListView {{ background: {t.panel}; alternate-background-color: {t.panel};
    color: {t.text}; border: none; outline: none; gridline-color: {t.border_subtle};
    selection-background-color: {t.selection}; selection-color: {t.text}; }}
QTableView::item, QTreeView::item, QListView::item {{ padding: 0px {s(ITEM_PADDING)}px;
    border-bottom: 1px solid {t.border_subtle}; }}
QTableView::item:hover, QTreeView::item:hover, QListView::item:hover {{ background: {t.hover}; }}
QTableView::item:selected, QTreeView::item:selected, QListView::item:selected {{
    background: {t.selection}; color: {t.text}; }}
QTableView::item:focus, QTreeView::item:focus, QListView::item:focus {{ border: 1px solid {t.accent}; }}
QTableView QTableCornerButton::section {{ background: {t.panel_raised}; border: none;
    border-bottom: 1px solid {t.border}; }}
QTreeView::branch {{ background: {t.panel}; }}
"""


def _header(t: ThemeTokens) -> str:
    s = t.scaled
    return f"""
QHeaderView {{ background: {t.panel_raised}; border: none; }}
QHeaderView::section {{ background: {t.panel_raised}; color: {t.text_muted}; font-weight: {t.emphasis_weight()};
    padding: {s(4)}px {s(18)}px {s(4)}px {s(8)}px; border: none; border-right: 1px solid {t.border_subtle};
    border-bottom: 1px solid {t.border}; }}
QHeaderView[role="fit"]::section {{ padding: {s(4)}px {s(6)}px; }}
QHeaderView::section:hover {{ background: {t.hover}; color: {t.text}; }}
QHeaderView::section:checked {{ color: {t.accent}; }}
QHeaderView::up-arrow, QHeaderView::down-arrow {{ width: {s(ARROW_SIZE)}px; height: {s(ARROW_SIZE)}px;
    subcontrol-position: center right; subcontrol-origin: padding; right: {s(4)}px; }}
QHeaderView::section:vertical {{ padding: 0px {s(6)}px; color: {t.text_muted}; font-weight: {t.font_weight};
    border-right: 1px solid {t.border}; }}
"""


def _tabs(t: ThemeTokens) -> str:
    s = t.scaled
    return f"""
QTabWidget::pane {{ background: {t.panel}; border: none; border-top: 1px solid {t.border_subtle}; }}
QTabBar {{ background: {t.panel_raised}; }}
QTabBar::tab {{ background: {t.panel_raised}; color: {t.text_muted}; padding: {s(6)}px {s(14)}px; margin-right: 1px;
    border-bottom: 2px solid transparent; }}
QTabBar::tab:hover {{ background: {t.hover}; color: {t.text}; }}
QTabBar::tab:selected {{ background: {t.panel}; color: {t.text}; border-bottom: 2px solid {t.accent}; }}
QTabBar::close-button {{ subcontrol-position: right; margin-left: {s(6)}px; }}
QTabBar::close-button:hover {{ background: {t.hover}; border-radius: {s(RADIUS)}px; }}
"""


def _inputs(t: ThemeTokens) -> str:
    s = t.scaled
    return f"""
QLineEdit, QComboBox, QSpinBox {{ background: {t.input}; color: {t.text}; border: 1px solid {t.border};
    border-radius: {s(RADIUS)}px; padding: {s(4)}px {s(8)}px; min-height: {s(CONTROL_HEIGHT)}px; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border: 1px solid {t.accent}; }}
QLineEdit:disabled, QComboBox:disabled {{ color: {t.text_muted}; }}
QLineEdit::placeholder {{ color: {t.text_muted}; }}
QLineEdit[role="mono"], QLineEdit[role="mono-muted"] {{ background: transparent; border: none; border-radius: 0px;
    padding: 0px; min-height: {s(LINE_HEIGHT)}px; }}
QLineEdit[role="mono"]:focus, QLineEdit[role="mono-muted"]:focus {{ border: none; }}
QComboBox::drop-down {{ border: none; width: {s(DROP_DOWN_WIDTH)}px; }}
QComboBox QAbstractItemView {{ background: {t.panel_raised}; color: {t.text}; border: 1px solid {t.border};
    selection-background-color: {t.selection}; outline: none; }}
QCheckBox {{ spacing: {s(6)}px; }}
QCheckBox::indicator {{ width: {s(INDICATOR_SIZE)}px; height: {s(INDICATOR_SIZE)}px; border: 1px solid {t.border};
    border-radius: {s(SMALL_RADIUS)}px; background: {t.input}; }}
QCheckBox::indicator:checked {{ background: {t.accent}; border-color: {t.accent}; }}
"""


def _buttons(t: ThemeTokens) -> str:
    s = t.scaled
    return f"""
QPushButton, QToolButton {{ background: {t.panel_raised}; color: {t.text}; border: 1px solid {t.border};
    border-radius: {s(RADIUS)}px; padding: {s(4)}px {s(12)}px; min-height: {s(CONTROL_HEIGHT)}px; }}
QPushButton:hover, QToolButton:hover {{ background: {t.hover}; border-color: {t.text_muted}; }}
QPushButton:pressed, QToolButton:pressed {{ background: {t.selection}; }}
QPushButton:focus, QToolButton:focus {{ border: 1px solid {t.accent}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {t.text_muted}; border-color: {t.border_subtle}; }}
QPushButton[accent="true"] {{ background: {t.accent}; color: {t.accent_foreground}; border-color: {t.accent};
    font-weight: {t.emphasis_weight()}; }}
QPushButton[accent="true"]:hover {{ background: {t.accent}; border-color: {t.text}; }}
QToolButton[role="flat"] {{ background: transparent; border: 1px solid transparent; padding: {s(2)}px {s(6)}px; }}
QToolButton[role="flat"]:hover {{ background: {t.hover}; border-color: {t.border}; }}
QToolButton[role="link"] {{ background: transparent; border: none; color: {t.accent}; padding: {s(2)}px {s(4)}px;
    text-align: left; }}
QToolButton[role="link"]:hover {{ text-decoration: underline; }}
QToolButton[role="toggle"] {{ padding: {s(1)}px {s(8)}px; min-height: {s(TOGGLE_HEIGHT)}px; color: {t.text_muted}; }}
QToolButton[role="toggle"]:checked {{ background: {t.selection}; border-color: {t.accent}; color: {t.text}; }}
"""


def _chips_and_badges(t: ThemeTokens) -> str:
    s = t.scaled
    return f"""
QFrame[role="chip"] {{ background: {t.panel_raised}; border: 1px solid {t.border};
    border-radius: {s(CHIP_RADIUS)}px; padding: 0px {s(2)}px 0px {s(8)}px; }}
QFrame[role="chip"] QLabel {{ background: transparent; color: {t.text}; }}
QFrame[role="chip"] QToolButton {{ background: transparent; border: none; color: {t.text_muted};
    padding: 0px {s(4)}px; min-height: {s(TOGGLE_HEIGHT)}px; }}
QFrame[role="chip"] QToolButton:hover {{ color: {t.danger}; }}
QLabel[role="badge"] {{ background: {t.accent}; color: {t.accent_foreground}; font-weight: {t.strong_weight()};
    padding: {s(2)}px {s(8)}px; border-radius: {s(RADIUS)}px; letter-spacing: 1px; }}
QLabel[role="badge-muted"] {{ background: {t.panel_raised}; color: {t.text_muted}; padding: {s(2)}px {s(8)}px;
    border: 1px solid {t.border_subtle}; border-radius: {s(RADIUS)}px; }}
QLabel[role="count"] {{ color: {t.text_muted}; font-family: "{t.monospace_family}"; }}
{_tone_chips(t)}
"""


def _tone_chips(t: ThemeTokens) -> str:
    """One chip rule per tone plus the neutral accent chip and the muted chip, filled and bordered by alpha tints."""
    s = t.scaled
    colours = [(tone, getattr(t, tone)) for tone in CHIP_TONES] + [("neutral", t.accent), ("muted", t.text_muted)]
    return "\n".join(
        f'QLabel[role="chip-{tone}"] {{ color: {colour}; background: {tint(colour, CHIP_FILL_ALPHA)}; '
        f"border: 1px solid {tint(colour, CHIP_BORDER_ALPHA)}; border-radius: {s(TONE_CHIP_RADIUS)}px; "
        f"padding: {s(1)}px {s(9)}px; }}"
        for tone, colour in colours)


def _scrollbars(t: ThemeTokens) -> str:
    s = t.scaled
    return f"""
QScrollBar:vertical {{ background: {t.panel}; width: {s(SCROLLBAR_WIDTH)}px; margin: 0px; }}
QScrollBar:horizontal {{ background: {t.panel}; height: {s(SCROLLBAR_WIDTH)}px; margin: 0px; }}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{ background: {t.border};
    border-radius: {s(SCROLLBAR_RADIUS)}px; min-height: {s(SCROLLBAR_LENGTH)}px;
    min-width: {s(SCROLLBAR_LENGTH)}px; }}
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {{ background: {t.text_muted}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0px; height: 0px; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
"""


def _menus_and_tooltips(t: ThemeTokens) -> str:
    s = t.scaled
    return f"""
QMenuBar {{ background: {t.panel_raised}; color: {t.text}; border-bottom: 1px solid {t.border};
    padding: {s(2)}px {s(6)}px; }}
QMenuBar::item {{ background: transparent; padding: {s(4)}px {s(10)}px; border-radius: {s(RADIUS)}px; }}
QMenuBar::item:selected {{ background: {t.hover}; }}
QMenuBar::item:pressed {{ background: {t.selection}; }}
QMenu {{ background: {t.panel_raised}; color: {t.text}; border: 1px solid {t.border}; padding: {s(4)}px; }}
QMenu::item {{ padding: {s(4)}px {s(24)}px {s(4)}px {s(MENU_TEXT_INSET)}px; border-radius: {s(RADIUS)}px; }}
QMenu::item:selected {{ background: {t.selection}; }}
QMenu::item:disabled {{ color: {t.text_muted}; }}
QMenu::indicator {{ width: {s(INDICATOR_SIZE)}px; height: {s(INDICATOR_SIZE)}px; margin-left: {s(8)}px;
    border: 1px solid {t.border}; border-radius: {s(SMALL_RADIUS)}px; background: {t.input}; }}
QMenu::indicator:checked {{ background: {t.accent}; border-color: {t.accent}; }}
QMenu::separator {{ height: 1px; background: {t.border_subtle}; margin: {s(4)}px {s(8)}px; }}
QToolTip {{ background: {t.panel_raised}; color: {t.text}; border: 1px solid {t.border};
    padding: {s(4)}px {s(8)}px; }}
"""


def _states(t: ThemeTokens) -> str:
    s = t.scaled
    return f"""
QFrame[role="state"] {{ background: {t.panel}; border: none; }}
QFrame[role="state"] QLabel[role="state-title"] {{ color: {t.text}; font-weight: {t.emphasis_weight()};
    font-size: {t.font_size_points + 1}pt; }}
QFrame[role="state"] QLabel[role="state-detail"] {{ color: {t.text_muted}; }}
QFrame[role="skeleton"] {{ background: {t.panel_raised}; border-radius: {s(RADIUS)}px; }}
QProgressBar {{ background: {t.panel_raised}; border: none; border-radius: {s(BAR_RADIUS)}px;
    height: {s(PROGRESS_HEIGHT)}px; }}
QProgressBar::chunk {{ background: {t.accent}; border-radius: {s(BAR_RADIUS)}px; }}
QLabel[role="success"] {{ color: {t.success}; }}
QLabel[role="warning"] {{ color: {t.warning}; }}
"""
