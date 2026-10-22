"""Run the explorer smoke mode on the path given as the only argument, then exit 9 when the toolkit was imported
along the way, else with the smoke status; the JSON document reaches stdout untouched."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from kaizen_components.database_explorer.explorer_commands import main  # noqa: E402

TOOLKIT_IMPORTED = 9


def toolkit_imported() -> bool:
    return any(name == "PySide6" or name.startswith("PySide6.") for name in sys.modules)


if __name__ == "__main__":
    status = main(["--database-path", sys.argv[1], "--smoke"])
    sys.exit(TOOLKIT_IMPORTED if toolkit_imported() else status)
