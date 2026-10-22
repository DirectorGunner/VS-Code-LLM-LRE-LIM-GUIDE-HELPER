"""Built-in invocation and executable help without model calls or live campaign writes."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from tests.reprose import test_settings
from kaizen_components.message_display import render_error
from kaizen_components.paths import shown_path
from kaizen_components.reprose_engine.monitor import campaign_controller, controller_files, monitor_commands
from kaizen_components.reprose_engine.monitor.controller_bounds import ControllerError, PYTHON
from kaizen_components.reprose_engine.monitor.launcher_text import text
from kaizen_components.reprose_engine.monitor.runner_launch import complete_builtin_command
from kaizen_components.reprose_engine.coordination import scheduler_commands
from kaizen_components.savmi import catalogue


RUNNERS = test_settings.ROOT / "kaizen_components/reprose_engine/runners"
ROOT = os.environ["KAIZEN_TEST_FIXTURE_ROOT"]


class RunnerLaunchTests(unittest.TestCase):
    def setUp(self) -> None:
        base = test_settings.WORK_ROOT
        existed = base.exists()
        base.mkdir(parents=True, exist_ok=True)
        if not existed:
            self.addCleanup(base.rmdir)
        temporary = tempfile.TemporaryDirectory(prefix="runner launch ", dir=base)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def command(self, provider="codex", supplied=None):
        return complete_builtin_command(
            supplied or [str(RUNNERS / f"{provider}_runner.py")],
            root=self.root, controller_id="test-controller",
        )

    def test_both_builtins_have_exact_separate_arguments_and_no_shell_quotes(self):
        for provider in ("codex", "claude"):
            command = self.command(provider)
            self.assertEqual(command[:3], [str(PYTHON), "-B", str(RUNNERS / f"{provider}_runner.py")])
            self.assertEqual(command[3:], ["--campaign-root", str(self.root), "--scratch",
                                          str(self.root / "process/scratch/test-controller")])
            self.assertEqual(campaign_controller.provider_for_command(command), provider)

    def test_explicit_storage_arguments_and_interpreter_are_preserved(self):
        supplied = [str(PYTHON), "-u", str(RUNNERS / "codex_runner.py"),
                    "--scratch", str(self.root / "process/scratch/custom"),
                    "--campaign-root=" + str(self.root), "--runner-model", "explicit", "--runner-effort=medium"]
        self.assertEqual(self.command(supplied=supplied), supplied)
        self.assertEqual(self.command(supplied=self.command()), self.command())

    def test_module_invocation_is_not_prefixed_again(self):
        supplied = [str(PYTHON), "-B", "-m", "kaizen_components.reprose_engine.runners.codex_runner"]
        self.assertEqual(self.command(supplied=supplied)[:4], supplied)

    def test_custom_python_filename_does_not_impersonate_builtin(self):
        impostor = self.root / "codex_runner.py"
        impostor.touch()
        self.assertIsNone(campaign_controller.provider_for_command([str(impostor)]))
        with patch.object(campaign_controller, "complete_builtin_command") as complete:
            self.assertEqual(campaign_controller._normalise_runner_command([str(impostor)]), [str(impostor)])
            complete.assert_not_called()

    def test_existing_custom_executable_arguments_are_preserved(self):
        supplied = [str(PYTHON), "-u", "custom.py", "argument with spaces"]
        self.assertEqual(campaign_controller._normalise_runner_command(supplied), supplied)
        self.assertIsNone(campaign_controller.provider_for_command(supplied))

    def test_a_runner_executable_that_is_not_a_file_is_refused_with_its_path_in_each_language(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        folder = self.root / "runner ñ folder"
        folder.mkdir()
        path = shown_path(folder.resolve())
        with patch.object(catalogue, "pack_name", return_value="english"):
            with self.assertRaises(ControllerError) as caught:
                controller_files._normalise_runner_command([str(folder), "--flag"])
            error = caught.exception
            english = "runner executable is not a file: " + path
            self.assertEqual((str(error), error.args), (english, (english,)))
            for language, shown in (("spanish", "El ejecutable del ejecutor no es un archivo: " + path),
                                    ("english", english)):
                with catalogue.using_language(language):
                    self.assertEqual(render_error(error), shown)
            self.assertEqual(str(error), english)

    @unittest.skipUnless(os.name == "nt", "native Windows launch check")
    def test_native_builtin_handshakes_exit_on_eof_without_authoring(self):
        for provider in ("codex", "claude"):
            with self.subTest(provider=provider):
                command = self.command(provider)
                environment = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
                result = subprocess.run(command, cwd=test_settings.ROOT, input=b"", capture_output=True,
                                        env=environment, timeout=30)
                self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
                events = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
                self.assertEqual(len(events), 1)
                self.assertEqual(events[0]["type"], "runner/ready")
                self.assertEqual(result.stderr, b"")
                self.assertFalse(list(self.root.rglob("codex-runtime")))


class RunnerHelpTests(unittest.TestCase):
    def test_native_help_exits_zero_on_stdout_and_explains_storage_and_bound(self):
        for module, flag in (("monitor.monitor_commands", "--run-one"),
                             ("coordination.scheduler_commands", "--max-files")):
            with self.subTest(module=module):
                result = subprocess.run(
                    [str(PYTHON), "-B", "-m", "kaizen_components.reprose_engine." + module, "--help"],
                    cwd=test_settings.ROOT, capture_output=True, timeout=30,
                )
                self.assertEqual(result.returncode, 0)
                self.assertEqual(result.stderr, b"")
                output = result.stdout.decode()
                for term in ("Windows PowerShell", "codex_runner.py", "claude_runner.py",
                             "automatically", "configuration.toml", flag):
                    self.assertIn(term, output)

    def test_examples_parse_to_exact_builtin_and_one_page_limit(self):
        for key, parser in (("monitor_examples", monitor_commands._build_parser()),
                            ("scheduler_examples", scheduler_commands._parser())):
            example = text(key)
            lines = [line.strip().removesuffix("`").strip() for line in example.splitlines()]
            args = []
            for line in lines:
                if line.startswith("--"):
                    if line.startswith("--workers"):
                        args.extend(line.split())
                    elif " " in line:
                        option, value = line.split(" ", 1)
                        args.extend((option, value.strip('"')))
                    else:
                        args.append(line)
            parsed = parser.parse_args(args)
            self.assertEqual(parsed.runner.resolve(), RUNNERS / "codex_runner.py")
            if key == "monitor_examples":
                self.assertTrue(parsed.run_one)
                monitor_commands._resolve_options(parsed)
                self.assertEqual(parsed.workers, 1)
            else:
                self.assertEqual((parsed.workers, parsed.max_files), (1, 1))

    def test_scheduler_forwards_one_file_bound_and_closes_controller(self):
        controller = Mock()
        controller.wait.return_value = {"last_result": {"claimed": 1, "completed": 1}}
        with patch.object(scheduler_commands, "ReproseController", return_value=controller), \
                redirect_stdout(io.StringIO()):
            code = scheduler_commands.main(["--campaign-root", ROOT, "--runner", str(RUNNERS / "codex_runner.py"),
                                            "--workers", "1", "--max-files", "1"])
        self.assertEqual(code, 0)
        controller.start_one.assert_called_once_with(max_files=1)
        controller.close.assert_called_once()

    def test_monitor_runs_one_file_and_keeps_gui_closed(self):
        for result, expected in (({"claimed": 1, "completed": 1}, 0), ({"claimed": 1, "completed": 0}, 1)):
            with self.subTest(result=result):
                made, starts, closes = [], [], []

                class StandInController:
                    def __init__(self, root, **kwargs):
                        made.append(kwargs)

                    def start_one(self, **kwargs):
                        starts.append(kwargs)

                    def wait(self, timeout):
                        return {"status": "completed", "last_result": result}

                    def close(self):
                        closes.append(True)

                reader = Mock()
                reader.read.return_value.errors = []
                with patch.object(monitor_commands, "ReproseController", StandInController), \
                        patch.object(monitor_commands, "ProgressReader", return_value=reader), \
                        patch.object(monitor_commands.configuration, "load_campaign"), \
                        patch.object(monitor_commands, "_run_gui") as gui, redirect_stdout(io.StringIO()):
                    code = monitor_commands.main(["--campaign-root", ROOT, "--run-one",
                                                  "--runner", str(RUNNERS / "codex_runner.py")])
                self.assertEqual(code, expected)
                self.assertEqual((starts, closes), ([{"max_files": 1}], [True]))
                self.assertEqual(made[0]["workers"], 1)
                gui.assert_not_called()

    def test_monitor_one_page_rejects_multiple_workers_before_controller(self):
        with patch.object(monitor_commands, "ReproseController") as controller, redirect_stderr(io.StringIO()):
            code = monitor_commands.main(["--run-one", "--workers", "2", "--runner", str(RUNNERS / "codex_runner.py")])
        self.assertEqual(code, 2)
        controller.assert_not_called()


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": [
        "kaizen_components.reprose_engine.coordination.scheduler_commands",
        "kaizen_components.reprose_engine.monitor.campaign_controller",
        "kaizen_components.reprose_engine.monitor.controller_bounds",
        "kaizen_components.reprose_engine.monitor.launcher_text",
        "kaizen_components.reprose_engine.monitor.monitor_commands",
        "kaizen_components.reprose_engine.monitor.runner_launch",
    ],
}


if __name__ == "__main__":
    unittest.main()
