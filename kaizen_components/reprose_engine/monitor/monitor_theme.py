"""Colour palettes the progress window offers, resolved without importing a GUI toolkit."""

from __future__ import annotations

from .controller_bounds import ControllerError


DEFAULT_GUI_THEME = "dark"


_GUI_THEMES = {
    "dark": {
        "window": "#0d1117",
        "panel": "#161b22",
        "input": "#0d1117",
        "heading": "#21262d",
        "foreground": "#e6edf3",
        "muted": "#8b949e",
        "accent": "#58a6ff",
        "selection": "#1f6feb",
        "success": "#3fb950",
        "warning": "#d29922",
        "danger": "#f85149",
        "border": "#30363d",
        "success_foreground": "#0d1117",
        "danger_foreground": "#0d1117",
    },
    "light": {
        "window": "#f6f8fa",
        "panel": "#ffffff",
        "input": "#ffffff",
        "heading": "#f6f8fa",
        "foreground": "#1f2328",
        "muted": "#57606a",
        "accent": "#0969da",
        "selection": "#0969da",
        "success": "#1a7f37",
        "warning": "#9a6700",
        "danger": "#cf222e",
        "border": "#d0d7de",
        "success_foreground": "#ffffff",
        "danger_foreground": "#ffffff",
    },
}


def _gui_palette(name: str) -> dict[str, str]:
    """Return an isolated palette for one supported GUI theme, importing no toolkit."""

    palette = _GUI_THEMES.get(name)
    if palette is None:
        raise ControllerError(f"unknown GUI theme: {name!r}")
    return dict(palette)
