"""Keep provider invocation and child environments bound to runner settings."""

from argparse import Namespace
from contextlib import nullcontext
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import threading
import unittest
from unittest.mock import Mock, patch

from tests.reprose.test_runtime_settings import RuntimeFixture
from tests.reprose import test_settings
from kaizen_components.reprose_engine import settings
from kaizen_components.reprose_engine.runners import claude_runner, codex_runner


class ProviderRoleSettingsTests(RuntimeFixture):
    def setUp(self):
        super().setUp()
        parent = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"]).resolve()
        parent.relative_to((test_settings.ROOT / "work").resolve())
        parent.mkdir(parents=True, exist_ok=True)
        temporary = TemporaryDirectory(prefix="provider-roles-", dir=parent)
        self.scratch = Path(temporary.name)

        def cleanup():
            temporary.cleanup()
            self.assertFalse(self.scratch.exists())

        self.addCleanup(cleanup)
        for provider in ("codex", "claude"):
            self.values[provider].update(
                runner_model=f"{provider}-runner",
                runner_effort="low",
                controller_model=f"{provider}-controller",
                controller_effort="high",
            )

    def runner(self, kind, provider):
        runner = object.__new__(kind)
        runner.args = settings.resolve_runner(provider, Namespace())
        runner.scratch = self.scratch
        runner.executable = "never-executed"
        return runner

    def test_claude_native_arguments_and_child_environment_keep_runner_selection(self):
        runner = self.runner(claude_runner.ClaudeRunner, "claude")
        runner.context_flags = []
        captured = {}
        inherited = {
            "CLAUDE_CODE_EFFORT_LEVEL": "max",
            "CLAUDE_CODE_OAUTH_TOKEN": "synthetic-subscription-token",
            "ANTHROPIC_AUTH_TOKEN": "synthetic-auth-token",
            "CLAUDE_CONFIG_DIR": "synthetic-config-location",
        }

        def invoke(command, **kwargs):
            captured.update(command=command, environment=kwargs["env"], prompt=kwargs["stdin"].read())
            return 0, b'{"type":"result","structured_output":{"patches":[]}}', b""

        with patch.dict(os.environ, inherited, clear=True):
            with patch.object(claude_runner, "run_provider", side_effect=invoke) as provider:
                patches, _ = runner._call_provider("synthetic prompt", "task", "author", Mock())
            self.assertEqual(dict(os.environ), inherited)
        provider.assert_called_once()
        self.assertEqual(patches, [])
        self.assertEqual(captured["prompt"], b"synthetic prompt")
        command = captured["command"]
        self.assertEqual(command[command.index("--model") + 1], "claude-runner")
        self.assertEqual(command[command.index("--effort") + 1], "low")
        self.assertNotIn("claude-controller", command)
        self.assertNotIn("--bare", command)
        child = captured["environment"]
        self.assertNotIn("CLAUDE_CODE_EFFORT_LEVEL", child)
        self.assertEqual(child["CLAUDE_CODE_SKIP_PROMPT_HISTORY"], "1")
        for name in ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CONFIG_DIR"):
            self.assertEqual(child[name], inherited[name])
        self.assertFalse((self.scratch / "task.author.prompt.txt").exists())

    def test_codex_native_arguments_keep_runner_selection(self):
        runner = self.runner(codex_runner.CodexRunner, "codex")
        call = Mock(
            spec=codex_runner.CodexCallWorkspace,
            schema_path=self.scratch / "schema.json",
            answer_path=self.scratch / "answer.json",
            prompt_reader=lambda: BytesIO(b"synthetic prompt"),
        )
        answer = b'{"patches":[]}'
        evidence = (answer, "readable", None, len(answer), "observed")
        captured = {}
        child_environment = {"CODEX_HOME": "synthetic-profile-location"}

        def invoke(command, **kwargs):
            captured.update(command=command, environment=kwargs["env"], prompt=kwargs["stdin"].read())
            return 0, b'{"type":"turn.completed","usage":{}}\n', b""

        with patch.object(runner, "_command_prefix", return_value=["never-executed"]):
            with patch.object(runner, "_answer_evidence", return_value=evidence):
                with patch.object(codex_runner, "run_provider", side_effect=invoke) as provider:
                    patches, _ = runner._call_held(call, child_environment, "task", "author", Mock())
        provider.assert_called_once()
        self.assertEqual(patches, [])
        self.assertEqual(captured["prompt"], b"synthetic prompt")
        command = captured["command"]
        self.assertEqual(command[command.index("-m") + 1], "codex-runner")
        self.assertEqual(command[command.index("-c") + 1], 'model_reasoning_effort="low"')
        # The owner's user configuration never rides in a runner call, as the supervisor's transport ignores it.
        self.assertEqual(command[command.index("exec") + 1], "--ignore-user-config")
        self.assertNotIn("codex-controller", command)
        self.assertIs(captured["environment"], child_environment)
        self.assertEqual(child_environment, {"CODEX_HOME": "synthetic-profile-location"})

    def test_codex_rate_limit_detection_requires_native_error_events(self):
        for event in ({"type": "error", "message": "last status: 429 Too Many Requests"},
                      {"type": "turn.failed", "error": {"message": "HTTP 429"}}):
            self.assertTrue(codex_runner._rate_limit_failure(json.dumps(event)))
        for text in ("429 Too Many Requests", "not JSON", "[]",
                     json.dumps({"type": "item.completed", "message": "HTTP 429"}),
                     json.dumps({"type": "error", "message": "HTTP 503"}),
                     json.dumps({"type": "error", "message": "identifier 14290"})):
            self.assertFalse(codex_runner._rate_limit_failure(text))

    def test_codex_rate_limit_retains_native_failure_evidence(self):
        runner = self.runner(codex_runner.CodexRunner, "codex")
        call = Mock(spec=codex_runner.CodexCallWorkspace, schema_path=self.scratch / "schema.json",
                    answer_path=self.scratch / "answer.json", prompt_reader=lambda: BytesIO(b"prompt"))
        output = b'{"type":"turn.failed","error":{"message":"HTTP 429 Too Many Requests"}}\n'
        record = Mock()
        with (
            patch.object(runner, "_command_prefix", return_value=["never-executed"]),
            patch.object(runner, "_answer_evidence", return_value=(None, "absent", None, 0, "observed")),
            patch.object(codex_runner, "run_provider", return_value=(1, output, b"warning")) as provider,
            patch.object(codex_runner, "retained_failure_message", return_value="retained failure") as retained,
        ):
            with self.assertRaises(codex_runner.CodexRateLimitError) as raised:
                runner._call_held(call, {}, "task", "author", record)
        provider.assert_called_once()
        retained.assert_called_once()
        record.capture.assert_any_call(output, b"warning", 1)
        self.assertFalse(raised.exception.retryable)
        self.assertEqual(str(raised.exception.__cause__), "retained failure")

    def test_codex_rate_limit_ends_runner_after_one_nonretryable_task_failure(self):
        runner = self.runner(codex_runner.CodexRunner, "codex")
        runner.campaign_root = self.scratch
        runner.refusal = None
        runner.terminal_error = None
        runner.tripped = ""
        runner.consecutive_failures = 0
        runner.write_lock = threading.Lock()
        failure = codex_runner.CodexRateLimitError()
        service = sys.modules[codex_runner.ClaudeRunner.handle.__module__]
        with (
            patch.object(runner, "_child_environment", return_value={}),
            patch.object(runner, "_reporter", return_value=Mock()),
            patch.object(runner, "_solve",
                         side_effect=lambda packet, task, report: runner._call("prompt", task, "author")),
            patch.object(runner, "_call_held", side_effect=failure) as provider,
            patch.object(codex_runner, "CampaignCall", return_value=nullcontext(Mock())),
            patch.object(codex_runner, "held_runtime_launch_lease", return_value=nullcontext(self.scratch)),
            patch.object(codex_runner, "held_codex_call", return_value=nullcontext(Mock())),
            patch.object(service, "_emit") as emit,
        ):
            with self.assertRaises(codex_runner.CodexRateLimitError):
                runner.handle({"packet": {}, "task_id": "task", "execution_id": "execution"})
        provider.assert_called_once()
        failures = [call.args[0] for call in emit.call_args_list if call.args[0]["type"] == "task/failed"]
        self.assertEqual(len(failures), 1)
        self.assertFalse(failures[0]["retryable"])
        self.assertIn("DENIED_CODEX_RATE_LIMIT", failures[0]["error"])
        self.assertIs(runner.terminal_error, failure)


if __name__ == "__main__":
    unittest.main()

KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.settings",
        "kaizen_components.reprose_engine.controllers.controller_transports",
        "kaizen_components.reprose_engine.runners.codex_runner",
        "kaizen_components.reprose_engine.runners.claude_runner_service",
    ],
}
