"""Every command starts with the command grammar and the shared top level, never another engine or the test data."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FLAGS = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
# Runs one command through the entry point in a fresh process and prints every module it loaded.
PROBE = (
    "import contextlib, io, json, sys\n"
    "from kaizen_components.savmi import entrypoint\n"
    "with contextlib.redirect_stdout(io.StringIO()):\n"
    "    entrypoint.main(sys.argv[1:])\n"
    "print(json.dumps(sorted(sys.modules)))\n"
)
ENGINES = ("kaizen_components.orchestration", "kaizen_components.reprose_engine")
TEST_DATA = ("test_data_store", "retained_test_rows", "test_data_contract", "db_schema_test_data")


def loaded(*argv):
    done = subprocess.run([sys.executable, "-B", "-c", PROBE, *argv], cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"}, creationflags=FLAGS)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout.splitlines()[-1])


class StartupPoolChecks(unittest.TestCase):
    def test_a_warm_command_loads_no_engine_or_test_data_module(self):
        # The first run checks the packs when the cache is cold, which loads the engines' own checks.
        loaded("adapt", "task", "complete", "--help")
        modules = loaded("adapt", "task", "complete", "--help")
        self.assertIn("kaizen_components.savmi.parser", modules)
        self.assertEqual([module for module in modules
                          if module.startswith(ENGINES) or module.rsplit(".", 1)[-1] in TEST_DATA], [])

    def test_the_reprose_controller_command_still_enters_the_launcher_console(self):
        modules = loaded("manage", "engines", "reprose", "--help")
        self.assertIn("kaizen_components.reprose_engine.controllers.launcher_console", modules)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": ["kaizen_components.savmi.entrypoint", "kaizen_components.savmi.catalogue",
                 "kaizen_components.savmi.catalogue.pack_check", "kaizen_components.paths"],
}
