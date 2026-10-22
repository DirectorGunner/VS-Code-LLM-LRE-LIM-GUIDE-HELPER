"""The module the gui leaf spawns: parse the options, open the database read-only, and either print the session
facts and the catalog as one JSON document (--smoke, no toolkit) or run the window through explorer_view with the
settings file under the runtime root.

Exit status: 0 when the window closes normally or the smoke read succeeds, 2 on an invalid option, 3 when the open
is refused or the toolkit is missing; a refusal is one line on stderr, never a traceback.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any, Sequence

from kaizen_components.json_text import json_text
from .. import paths
from .engine_selection import open_database
from .explorer_settings import SETTINGS_FILE_NAME
from .explorer_text import refusal_text, text
from .explorer_theme import THEME_NAMES
from .explorer_view import prove_toolkit, run_window
from .read_contract import ReadEngine, ReadRefusal

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_REFUSED = 3
JSON_INDENT = 2
SETTINGS_PATH = paths.RUNTIME_ROOT / "database_explorer" / SETTINGS_FILE_NAME


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=text("cli.program"), description=text("cli.description"))
    parser.add_argument("--database-path", default=str(paths.DB_PATH), help=text("cli.database_path"))
    parser.add_argument("--theme", choices=THEME_NAMES, default=None, help=text("cli.theme"))
    parser.add_argument("--smoke", action="store_true", help=text("cli.smoke"))
    return parser


def smoke_report(engine: ReadEngine) -> dict[str, Any]:
    """The session facts and the catalog with row counts, as plain values."""
    session = engine.session()
    catalog = engine.catalog()
    return {
        "session": {**asdict(session), "path": paths.shown_path(session.path)},
        "catalog": {group: [asdict(entry) for entry in getattr(catalog, group)]
                    for group in ("tables", "views", "indexes", "triggers")},
    }


def main(argv: Sequence[str] | None = None) -> int:
    arguments = build_parser().parse_args(argv)
    if not arguments.smoke:
        reason = prove_toolkit()
        if reason:
            print(text("cli.toolkit_missing", reason=reason), file=sys.stderr)
            return EXIT_REFUSED
    try:
        engine = open_database(Path(arguments.database_path))
    except ReadRefusal as refusal:
        print(text("cli.refused", message=refusal_text(refusal)), file=sys.stderr)
        return EXIT_REFUSED
    if arguments.smoke:
        try:
            print(json_text(smoke_report(engine), indent=JSON_INDENT, default=str))
        finally:
            engine.close()
        return EXIT_OK
    return run_window(engine, arguments.theme, SETTINGS_PATH)


if __name__ == "__main__":
    sys.exit(main())
