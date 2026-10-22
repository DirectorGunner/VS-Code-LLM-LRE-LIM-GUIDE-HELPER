"""Turn one colour palette into the window stylesheet, without importing a GUI toolkit.

The window asks for a stylesheet whenever its palette changes, so every colour decision lives
here as text rather than as a call against a widget. That keeps the theme switch a single
assignment on the top-level window, and it keeps this module importable in a headless process
that only wants to check what a theme would look like.
"""

from __future__ import annotations

from typing import Mapping


FOOTER_KINDS = frozenset({"muted", "accent", "success", "warning", "danger"})


def footer_colour(palette: Mapping[str, str], kind: str) -> str:
    """Return the colour a footer message is painted in, defaulting to the muted tone."""

    return palette[kind if kind in FOOTER_KINDS else "muted"]


def stylesheet(palette: Mapping[str, str]) -> str:
    """Return the whole window stylesheet for one palette."""

    return f"""
QWidget {{
    color: {palette["foreground"]};
}}
QMainWindow, QScrollArea, QWidget#MonitorBody {{
    background-color: {palette["window"]};
}}
QFrame#Card {{
    background-color: {palette["panel"]};
    border: 1px solid {palette["border"]};
    border-radius: 6px;
}}
QLabel#Title {{
    font-size: 18pt;
    font-weight: bold;
}}
QLabel#Muted, QLabel#CardMuted {{
    color: {palette["muted"]};
}}
QLabel#CardHeading, QLabel#MetricValue {{
    font-size: 12pt;
    font-weight: bold;
}}
QLabel#StatusBadge {{
    font-size: 12pt;
    font-weight: bold;
    padding: 2px 8px;
}}
QCheckBox {{
    spacing: 6px;
}}
QCheckBox:disabled {{
    color: {palette["muted"]};
}}
QPushButton {{
    background-color: {palette["heading"]};
    border: 1px solid {palette["border"]};
    border-radius: 4px;
    padding: 6px 12px;
}}
QPushButton:hover:enabled {{
    border-color: {palette["accent"]};
}}
QPushButton:focus, QComboBox:focus, QTreeWidget:focus, QPlainTextEdit:focus {{
    border: 2px solid {palette["accent"]};
}}
QPushButton:pressed:enabled {{
    background-color: {palette["border"]};
}}
QPushButton:disabled {{
    color: {palette["muted"]};
    border-color: {palette["border"]};
}}
QPushButton#Accent:enabled {{
    background-color: {palette["success"]};
    border-color: {palette["success"]};
    color: {palette["success_foreground"]};
}}
QPushButton#Accent:pressed:enabled {{
    background-color: {palette["selection"]};
}}
QPushButton#Danger:enabled {{
    background-color: {palette["danger"]};
    border-color: {palette["danger"]};
    color: {palette["danger_foreground"]};
}}
QPushButton#Danger:pressed:enabled {{
    background-color: {palette["border"]};
}}
QProgressBar {{
    background-color: {palette["heading"]};
    border: 1px solid {palette["border"]};
    border-radius: 4px;
    height: 14px;
    text-align: center;
}}
QProgressBar::chunk {{
    background-color: {palette["success"]};
    border-radius: 3px;
}}
QTreeWidget, QPlainTextEdit, QComboBox {{
    background-color: {palette["input"]};
    alternate-background-color: {palette["input"]};
    border: 1px solid {palette["border"]};
    border-radius: 4px;
    selection-background-color: {palette["selection"]};
    selection-color: #ffffff;
}}
QComboBox QAbstractItemView {{
    color: {palette["foreground"]};
    background-color: {palette["input"]};
    selection-background-color: {palette["selection"]};
    selection-color: #ffffff;
}}
QToolTip {{
    color: {palette["foreground"]};
    background-color: {palette["panel"]};
    border: 1px solid {palette["border"]};
}}
QTreeWidget::item {{
    padding: 3px 0px;
}}
QHeaderView::section {{
    background-color: {palette["heading"]};
    color: {palette["foreground"]};
    border: 0px;
    border-right: 1px solid {palette["border"]};
    padding: 5px 6px;
}}
QTabWidget::pane {{
    border: 1px solid {palette["border"]};
    border-radius: 4px;
}}
QTabBar::tab {{
    background-color: {palette["heading"]};
    border: 1px solid {palette["border"]};
    padding: 7px 14px;
}}
QTabBar::tab:selected {{
    color: {palette["accent"]};
    border-bottom: 2px solid {palette["accent"]};
}}
QScrollBar:vertical, QScrollBar:horizontal {{
    background-color: {palette["panel"]};
    border: 0px;
    width: 12px;
    height: 12px;
}}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{
    background-color: {palette["heading"]};
    border: 1px solid {palette["border"]};
    border-radius: 5px;
    min-height: 24px;
    min-width: 24px;
}}
QScrollBar::add-line, QScrollBar::sub-line {{
    height: 0px;
    width: 0px;
}}
QSplitter::handle {{
    background-color: {palette["window"]};
    width: 10px;
    height: 10px;
}}
"""
