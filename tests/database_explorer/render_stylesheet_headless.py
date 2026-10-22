"""Render both explorer stylesheets in a process that never imports the toolkit, and print their lengths as JSON.

The theme test runs this by path: it fails when a text, theme, or styles module pulls PySide6 into the process.
"""

from __future__ import annotations

import json
import sys

from kaizen_components.database_explorer import explorer_styles, explorer_text, explorer_theme


def toolkit_imported() -> bool:
    return any(name == "PySide6" or name.startswith("PySide6.") for name in sys.modules)


def main() -> int:
    if toolkit_imported():
        raise SystemExit("the toolkit was imported while rendering the stylesheet")
    lengths = {name: len(explorer_styles.stylesheet(tokens)) for name, tokens in explorer_theme.THEMES.items()}
    lengths["text_keys"] = len(explorer_text.TEXT)
    print(json.dumps(lengths))
    return 0


if __name__ == "__main__":
    sys.exit(main())
