"""The provider a runner command names, from its exact known entry points only, and the scheduler command's route
through one direct controller, which closes before reporting success and cannot report success after a cleanup
failure."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from tests.reprose import test_settings
from kaizen_components.reprose_engine.coordination import scheduler_commands
from kaizen_components.reprose_engine.monitor import campaign_controller as controllers
from kaizen_components.reprose_engine.monitor.controller_bounds import ControllerError, PYTHON


RUNNERS = test_settings.ROOT / "kaizen_components" / "reprose_engine" / "runners"
ROOT = os.environ["KAIZEN_TEST_FIXTURE_ROOT"]


class ProviderCommandTests(unittest.TestCase):
    def test_exact_known_entrypoints_only(self) -> None:
        for name in ("codex", "claude"):
            path = str(RUNNERS / f"{name}_runner.py")
            self.assertEqual(controllers.provider_for_command([path]), name)
            self.assertEqual(controllers.provider_for_command([str(PYTHON), "-B", path]), name)
            self.assertEqual(controllers.provider_for_command([
                str(PYTHON), "-m", f"kaizen_components.reprose_engine.runners.{name}_runner",
            ]), name)
        self.assertIsNone(controllers.provider_for_command(None))
        self.assertIsNone(controllers.provider_for_command([str(PYTHON)]))
        self.assertIsNone(controllers.provider_for_command([str(PYTHON), "somewhere/codex_runner.py"]))
        self.assertIsNone(controllers.provider_for_command(["unrelated", str(RUNNERS / "codex_runner.py")]))


class SchedulerCommandTests(unittest.TestCase):
    def run_command(self, result, *arguments, close_error=None):
        """Run the scheduler command over a stand-in controller whose run ends with ``result``, and return the exit
        code, the output, the errors and the stand-in's constructor."""

        with patch.object(scheduler_commands, "ReproseController") as constructor:
            controller = constructor.return_value
            controller.wait.return_value = {"last_result": result}
            controller.close.side_effect = close_error
            with patch.object(scheduler_commands.sys, "stdout", new_callable=io.StringIO) as output, \
                    patch.object(scheduler_commands.sys, "stderr", new_callable=io.StringIO) as errors:
                code = scheduler_commands.main(["--runner", "fixture", "--campaign-root", ROOT, *arguments])
            controller.close.assert_called_once()
        return code, output.getvalue(), errors.getvalue(), constructor

    def test_the_command_runs_one_direct_controller_and_closes_it_before_success(self) -> None:
        code, output, errors, constructor = self.run_command({"claimed": 2, "completed": 2})
        self.assertEqual((code, json.loads(output), errors), (0, {"claimed": 2, "completed": 2}, ""))
        constructor.assert_called_once_with(Path(ROOT), runner_command=["fixture"], workers=None, task_timeout=None)
        constructor.return_value.start_one.assert_called_once_with(max_files=None)

    def test_the_run_bounds_reach_the_controller_and_a_failed_file_exits_one(self) -> None:
        code, output, _errors, constructor = self.run_command(
            {"claimed": 3, "completed": 2}, "--workers", "2", "--max-files", "3", "--task-timeout", "30")
        self.assertEqual((code, json.loads(output)), (1, {"claimed": 3, "completed": 2}))
        constructor.assert_called_once_with(Path(ROOT), runner_command=["fixture"], workers=2, task_timeout=30.0)
        constructor.return_value.start_one.assert_called_once_with(max_files=3)

    def test_an_incomplete_result_is_refused_after_the_close(self) -> None:
        code, output, errors, _constructor = self.run_command({"claimed": 1})
        self.assertEqual((code, output), (3, ""))
        self.assertIn("scheduler returned no complete result", errors)

    def test_cleanup_failure_cannot_report_success(self) -> None:
        code, output, errors, _constructor = self.run_command(
            {"claimed": 1, "completed": 1}, close_error=ControllerError("cleanup unproven"))
        self.assertEqual((code, output), (3, ""))
        self.assertIn("cleanup unproven", errors)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.coordination.scheduler_commands",
        "kaizen_components.reprose_engine.monitor.campaign_controller",
        "kaizen_components.reprose_engine.monitor.controller_bounds",
    ],
}


if __name__ == "__main__":
    unittest.main()
