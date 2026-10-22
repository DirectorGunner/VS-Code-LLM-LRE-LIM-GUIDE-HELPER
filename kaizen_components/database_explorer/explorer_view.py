"""Run the explorer window: prove the toolkit imports before the window module is touched, load the remembered
settings, build the application and the window on one open engine session, run the event loop, and close every session
after it returns."""

from __future__ import annotations

import importlib
from dataclasses import replace
from pathlib import Path

from ..paths import shown_error
from .explorer_settings import load
from .read_contract import ReadEngine, open_sessions

TOOLKIT_MODULE = "PySide6.QtWidgets"


def prove_toolkit() -> str:
    """Empty when the toolkit imports, else the import error text."""
    try:
        importlib.import_module(TOOLKIT_MODULE)
    except ImportError as error:
        return shown_error(error)
    return ""


def run_window(engine: ReadEngine, theme_name: str | None, settings_path: Path) -> int:
    """Show the window on the engine with the settings the file remembers, a theme given for this launch in place of the
    remembered theme, and the reason a settings file was not used in the status bar; run the loop until the window
    closes and leave no session open."""
    from PySide6.QtWidgets import QApplication

    from .explorer_window import ExplorerWindow

    saved, reason = load(settings_path)
    launch = saved if theme_name is None else replace(saved, theme=theme_name)
    application = QApplication.instance() or QApplication([])
    window = ExplorerWindow(launch, settings_path, saved)
    try:
        window.attach(engine)
        if reason:
            window.status(reason)
        window.show()
        status = application.exec()
    finally:
        window.detach()
        close_every_session()
    return int(status)


def close_every_session() -> None:
    for session in open_sessions():
        session.close()
