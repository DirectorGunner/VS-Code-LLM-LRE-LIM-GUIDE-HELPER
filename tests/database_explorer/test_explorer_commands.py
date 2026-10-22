"""Focused checks for the explorer entry point: parser defaults with no theme and the settings file under the runtime
root, an invalid option, the smoke mode as a subprocess printing the session facts and the catalog as JSON without
importing the toolkit, a missing path refused with status 3 and no file created, and an offscreen window run closed by
a timer that returns 0, opens in the launch theme with the reason an invalid settings file was not loaded in the status
bar and the file unchanged, and leaves no open session in the engine registry."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import threading
import unittest
from contextlib import redirect_stderr
from dataclasses import replace
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from kaizen_components import paths  # noqa: E402
from kaizen_components.database_explorer import explorer_commands, explorer_view  # noqa: E402
from kaizen_components.database_explorer.engine_sqlite import SqliteEngine  # noqa: E402
from kaizen_components.database_explorer.explorer_settings import DEFAULTS, SETTINGS_FILE_NAME, load  # noqa: E402
from kaizen_components.database_explorer.explorer_window import ExplorerWindow  # noqa: E402
from kaizen_components.database_explorer.read_contract import open_sessions  # noqa: E402
from tests.database_explorer.explorer_fixture import (  # noqa: E402
    PAIR_ROWS, PARENT_COUNT, REPO_ROOT, ROW_COUNT, build_sqlite_fixture, scratch_directory,
)

MODULE = "kaizen_components.database_explorer.explorer_commands"
SMOKE_RUNNER = Path(__file__).with_name("smoke_without_toolkit.py")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
CLOSE_DELAY_MS = 150
WATCHDOG_MS = 8000
INVALID_SETTINGS = b"{"


def run_entry(arguments: list[str]) -> subprocess.CompletedProcess:
    environment = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, "-B", *arguments], cwd=str(REPO_ROOT), env=environment,
                          capture_output=True, text=True, encoding="utf-8", timeout=90, creationflags=NO_WINDOW)


class ExplorerCommandChecks(unittest.TestCase):
    def setUp(self):
        self.directory = scratch_directory(self)
        self.fixture = build_sqlite_fixture(self.directory / "fixture.db")

    def test_parser_defaults_and_an_invalid_option(self):
        defaults = explorer_commands.build_parser().parse_args([])
        self.assertEqual((defaults.database_path, defaults.theme, defaults.smoke), (str(paths.DB_PATH), None, False))
        self.assertEqual(explorer_commands.SETTINGS_PATH,
                         paths.RUNTIME_ROOT / "database_explorer" / "explorer_settings.json")
        with redirect_stderr(io.StringIO()) as captured, self.assertRaises(SystemExit) as raised:
            explorer_commands.main(["--theme", "sepia"])
        self.assertEqual(raised.exception.code, explorer_commands.EXIT_USAGE)
        self.assertIn("--theme", captured.getvalue())

    def test_smoke_mode_prints_session_and_catalog_as_json_without_the_toolkit(self):
        result = run_entry([str(SMOKE_RUNNER), str(self.fixture)])
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        session, catalog = report["session"], report["catalog"]
        self.assertEqual((session["engine"], session["read_only"], session["path"], session["selected_by"]),
                         ("sqlite", True, paths.shown_path(self.fixture), "default"))
        self.assertGreater(session["file_size"], 0)
        self.assertEqual([table["name"] for table in catalog["tables"]], ["children", "pairs", "parents"])
        self.assertEqual([table["row_count"] for table in catalog["tables"]], [ROW_COUNT, len(PAIR_ROWS), PARENT_COUNT])
        self.assertEqual([view["name"] for view in catalog["views"]], ["child_labels"])
        self.assertEqual([(entry["name"], entry["table_name"]) for entry in catalog["indexes"]],
                         [("children_parent", "children")])
        self.assertEqual([entry["name"] for entry in catalog["triggers"]], ["children_touch"])
        spawned = run_entry(["-m", MODULE, "--database-path", str(self.fixture), "--smoke"])
        self.assertEqual(spawned.returncode, 0, spawned.stderr)
        self.assertEqual(json.loads(spawned.stdout)["session"]["engine"], "sqlite")

    def test_missing_path_returns_3_and_creates_no_file(self):
        absent = self.directory / "absent.db"
        result = run_entry(["-m", MODULE, "--database-path", str(absent), "--smoke"])
        self.assertEqual(result.returncode, explorer_commands.EXIT_REFUSED)
        self.assertEqual(result.stderr.strip().splitlines(), [f"refused: No file at {paths.shown_path(absent)}."])
        self.assertEqual(result.stdout, "")
        self.assertFalse(absent.exists())
        with redirect_stderr(io.StringIO()) as captured:
            status = explorer_commands.main(["--database-path", str(absent)])
        self.assertEqual((status, captured.getvalue().strip()),
                         (explorer_commands.EXIT_REFUSED, f"refused: No file at {paths.shown_path(absent)}."))
        self.assertFalse(absent.exists())

    def test_offscreen_run_closes_the_window_and_leaves_no_session(self):
        application = QApplication.instance() or QApplication([])
        engine = SqliteEngine.open(self.fixture)
        self.addCleanup(engine.close)
        settings_path = self.directory / SETTINGS_FILE_NAME
        settings_path.write_bytes(INVALID_SETTINGS)
        observed = {}

        def close_window():
            windows = [widget for widget in QApplication.topLevelWidgets()
                       if isinstance(widget, ExplorerWindow) and widget.isVisible()]
            observed["visible"] = len(windows)
            observed["title"] = windows[0].windowTitle() if windows else ""
            observed["status"] = windows[0].statusBar().currentMessage() if windows else ""
            observed["settings"] = windows[0].settings if windows else None
            for window in windows:
                window.close()

        watchdog = QTimer()
        watchdog.setSingleShot(True)
        watchdog.timeout.connect(application.quit)
        watchdog.start(WATCHDOG_MS)
        QTimer.singleShot(CLOSE_DELAY_MS, close_window)
        threads_before = threading.active_count()
        status = explorer_view.run_window(engine, "light", settings_path)
        watchdog.stop()
        _defaults, reason = load(settings_path)
        self.assertTrue(reason.startswith(f"Settings not loaded from {paths.shown_path(settings_path)}: "
                                          "the file is not valid JSON: "),
                        reason)
        self.assertEqual((status, observed), (0, {"visible": 1, "title": "fixture.db - Kaizen database explorer",
                                                  "status": reason, "settings": replace(DEFAULTS, theme="light")}))
        self.assertEqual(settings_path.read_bytes(), INVALID_SETTINGS)
        self.assertTrue(engine.closed)
        self.assertNotIn(engine, open_sessions())
        self.assertEqual(threading.active_count(), threads_before)
        self.assertEqual([widget for widget in QApplication.topLevelWidgets() if widget.isVisible()], [])
        self.assertEqual(explorer_view.prove_toolkit(), "")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.database_explorer.explorer_commands",
        "kaizen_components.database_explorer.explorer_view",
        "kaizen_components.database_explorer.explorer_settings",
        "kaizen_components.database_explorer.read_contract",
    ],
    "effect": "subprocess",
}

if __name__ == "__main__":
    unittest.main()
