"""Kaizen's children answer for their parent's project: each launch starts its child in the selected project's data root
with the engine root first on its import path, read in process with the process starts captured, and one real module
child started that way from a scratch Kaizen folder (tests/project_fixture.py)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from typing import Any
from unittest.mock import patch

from kaizen_components import paths, vector_store
from kaizen_components.manage import gui_service
from kaizen_components.reprose_engine.controllers import launcher, launcher_process
from kaizen_components.verify import service as verify_service
from tests.project_fixture import FLAGS, ScratchRoots, scratch_base


class LaunchChecks(unittest.TestCase):
    """Each launch with the selection's data root patched to a scratch Kaizen folder; nothing starts."""

    def setUp(self):
        self.base = scratch_base(self, "children-")
        self.data = self.base / "Kaizen_app"
        self.data.mkdir()
        patcher = patch.object(paths, "DATA_ROOT", self.data)
        patcher.start()
        self.addCleanup(patcher.stop)

    def assert_started_in_the_data_root(self, options: dict[str, Any], module: bool = True) -> None:
        self.assertEqual(options["cwd"], str(self.data))
        if module:
            self.assertEqual(options["env"]["PYTHONPATH"].split(os.pathsep)[0], str(paths.ENGINE_ROOT))

    def test_the_vector_funnel(self):
        with patch.object(subprocess, "Popen") as popen:
            vector_store._spawn_funnel("corpus_check")
        (argv,), options = popen.call_args
        self.assertEqual(argv[1:3], ["-m", "kaizen_components.vector_funnel"])
        self.assert_started_in_the_data_root(options)

    def test_the_test_runner(self):
        request = self.base / "request.json"
        request.write_bytes(b'{"target": "tests.test_project_children"}')
        with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")) as run:
            verify_service._test(None, "run", {"--input_json": str(request)})
        (argv,), options = run.call_args
        self.assertEqual(argv[1:], [str(paths.ENGINE_ROOT / "tests" / "run_tests.py"), "tests.test_project_children"])
        self.assert_started_in_the_data_root(options)

    def test_a_gui_window(self):
        argv = [sys.executable, "-m", "kaizen_components.database_explorer.explorer_commands"]
        with patch.object(gui_service, "DATA_ROOT", self.data), patch.object(subprocess, "Popen") as popen:
            gui_service._spawn(argv, self.base / "logs" / "window.log")
        (started,), options = popen.call_args
        self.assertEqual(started, argv)
        self.assert_started_in_the_data_root(options)

    def test_the_reprose_controller(self):
        command = launcher.controller_command(self.base / "campaign.json", 1)
        with patch.object(launcher_process, "acquire") as acquire:
            launcher._spawn(command, self.base / "logs" / "controller.log", registry=[])
        (started,), options = acquire.call_args.args[1:3]
        self.assertEqual(started[:2], [sys.executable, str(paths.ENGINE_ROOT / "kaizen.py")])
        self.assert_started_in_the_data_root(options, module=False)


class RealChildCheck(unittest.TestCase):
    def test_a_module_child_started_in_a_kaizen_folder_imports_and_opens_its_projects_database(self):
        roots = ScratchRoots(scratch_base(self, "children-"))
        roots.reconcile()
        code = roots.code_folder("app", git=False)
        answer, exit_code = roots.run(code, "manage", "projects", "initialize")
        self.assertEqual((answer.get("status"), exit_code), ("OK", 0), answer)
        data = roots.projects / answer["data_root"]
        done = subprocess.run(
            [sys.executable, "-B", "-m", "kaizen_components.database_explorer.explorer_commands", "--smoke"],
            cwd=str(data), env=paths.child_environment(roots.environment(PYTHONPATH=None)), capture_output=True,
            text=True, encoding="utf-8", stdin=subprocess.DEVNULL, creationflags=FLAGS, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout)["session"]["path"], "$DATA_ROOT/db/kaizen.db")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": ["kaizen_components.paths", "kaizen_components.vector_store", "kaizen_components.manage.gui_service",
                 "kaizen_components.reprose_engine.controllers.launcher"],
}


if __name__ == "__main__":
    unittest.main()
