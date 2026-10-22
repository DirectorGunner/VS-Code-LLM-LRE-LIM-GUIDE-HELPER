"""The explorer window's remembered settings, the theme, the font size, and the font weight, read from and written to
one JSON file.

A missing file answers the defaults. A file that cannot be read, is not valid JSON, or holds anything but the three
known settings with valid values answers the defaults with a reason naming the file and the fault, so the window can
show it. A save writes a temporary file in the settings directory and replaces the settings file with it; a failed save
removes the temporary file and answers the reason. Nothing here imports the toolkit.
"""

from __future__ import annotations

import json
import os
import tempfile
from contextlib import suppress
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from kaizen_components.json_text import json_text
from ..paths import shown_error, shown_path
from .explorer_text import text
from .explorer_theme import (
    FONT_SIZE_DEFAULT, FONT_SIZE_MAX, FONT_SIZE_MIN, FONT_SIZES, FONT_WEIGHT_NAMES, THEME_DARK, THEME_NAMES,
    WEIGHT_REGULAR, ThemeTokens, tokens_for,
)

SETTINGS_FILE_NAME = "explorer_settings.json"
JSON_INDENT = 2
TEMPORARY_SUFFIX = ".tmp"
CHOICE_SETTINGS = {"theme": THEME_NAMES, "font_weight": FONT_WEIGHT_NAMES}


@dataclass(frozen=True)
class ExplorerSettings:
    theme: str = THEME_DARK
    font_size: int = FONT_SIZE_DEFAULT
    font_weight: str = WEIGHT_REGULAR

    def tokens(self) -> ThemeTokens:
        """The theme's token set at this font size and weight."""
        return tokens_for(self.theme, self.font_size, self.font_weight)


DEFAULTS = ExplorerSettings()
SETTING_NAMES = tuple(asdict(DEFAULTS))


def load(path: Path) -> tuple[ExplorerSettings, str]:
    """The settings the file holds and an empty reason; the defaults and an empty reason when there is no file; the
    defaults and the reason the file was not used otherwise."""
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return DEFAULTS, ""
    except json.JSONDecodeError as error:
        return DEFAULTS, not_loaded(path, text("settings.fault.invalid_json", reason=shown_error(error)))
    except (OSError, UnicodeDecodeError) as error:
        return DEFAULTS, not_loaded(path, text("settings.fault.unreadable", reason=shown_error(error)))
    fault = document_fault(document)
    if fault:
        return DEFAULTS, not_loaded(path, fault)
    return ExplorerSettings(**document), ""


def document_fault(document: Any) -> str:
    """Empty when the document is one object holding exactly the known settings with valid values, else the first
    fault found."""
    if not isinstance(document, dict):
        return text("settings.fault.not_object")
    unknown = [name for name in document if name not in SETTING_NAMES]
    if unknown:
        return text("settings.fault.unknown_setting", name=unknown[0])
    missing = [name for name in SETTING_NAMES if name not in document]
    if missing:
        return text("settings.fault.missing_setting", name=missing[0])
    for name, choices in CHOICE_SETTINGS.items():
        value = document[name]
        if not isinstance(value, str) or value not in choices:
            return text("settings.fault.choice", name=name, value=shown(value), choices=", ".join(choices))
    size = document["font_size"]
    if isinstance(size, bool) or not isinstance(size, int) or size not in FONT_SIZES:
        return text("settings.fault.font_size", value=shown(size), minimum=FONT_SIZE_MIN, maximum=FONT_SIZE_MAX)
    return ""


def shown(value: Any) -> str:
    """One settings value as it is written in the file."""
    return json_text(value)


def not_loaded(path: Path, fault: str) -> str:
    return text("settings.not_loaded", path=shown_path(Path(path)), fault=fault)


def save(path: Path, settings: ExplorerSettings) -> str:
    """Write the settings as JSON to a temporary file in the settings directory and replace the settings file with it;
    empty on success, else the reason, with no temporary file left behind."""
    path = Path(path)
    payload = (json_text(asdict(settings), indent=JSON_INDENT) + "\n").encode("utf-8")
    temporary: Path | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=f"{path.stem}.", suffix=TEMPORARY_SUFFIX)
        temporary = Path(name)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
        os.replace(temporary, path)
    except OSError as error:
        if temporary is not None:
            with suppress(OSError):
                temporary.unlink(missing_ok=True)
        return text("settings.not_saved", path=shown_path(path), reason=shown_error(error))
    return ""
