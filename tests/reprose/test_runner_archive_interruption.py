"""Keep returned provider bytes when final-answer reading is interrupted."""

import base64
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from kaizen_components.reprose_engine.runners import codex_runner
from kaizen_components.reprose_engine.runners.session_archive import CampaignCall


class RunnerArchiveInterruptionTests(unittest.TestCase):
    def setUp(self):
        parent = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"])
        parent.mkdir(parents=True, exist_ok=True)
        temporary = TemporaryDirectory(prefix="runner-archive-", dir=parent)
        self.root = Path(temporary.name)

        def cleanup():
            temporary.cleanup()
            self.assertFalse(self.root.exists())

        self.addCleanup(cleanup)

    def assert_bytes(self, field, expected):
        if field["encoding"] == "utf-8":
            actual = field["text"].encode("utf-8")
        else:
            self.assertEqual(field["encoding"], "base64")
            actual = base64.b64decode(field["base64"], validate=True)
        self.assertEqual(actual, expected)
        self.assertEqual(field["bytes"], len(expected))
        self.assertEqual(field["sha256"], sha256(expected).hexdigest())

    def interrupted_answer_read(self, *, provider_failed):
        output = b'{"type":"thread.started","thread_id":"synthetic-thread"}\r\n'
        error = b"synthetic warning\xff\x00\r\n"
        return_code = 9 if provider_failed else 0
        interruption = KeyboardInterrupt("answer read interrupted")
        runner = codex_runner.CodexRunner.__new__(codex_runner.CodexRunner)
        runner.args = SimpleNamespace(runner_model=None, runner_effort=None, call_timeout=1)
        runner.scratch = self.root
        call = SimpleNamespace(
            schema_path=self.root / "schema.json",
            answer_path=self.root / "answer.json",
            prompt_reader=lambda: BytesIO(b"synthetic prompt"),
        )
        provider_error = codex_runner.ProviderInvocationError(
            "synthetic process failure", output, error,
            failure_kind="nonzero-exit", return_code=return_code,
        ) if provider_failed else None
        archive = CampaignCall(self.root, "codex", "task", "author", "synthetic prompt", None, None)
        with patch.object(runner, "_command_prefix", return_value=["never-executed"]):
            with patch.object(runner, "_answer_evidence", side_effect=interruption) as answer_read:
                with patch.object(codex_runner, "run_provider", side_effect=provider_error,
                                  return_value=(return_code, output, error)) as provider:
                    with self.assertRaises(KeyboardInterrupt) as raised:
                        with archive:
                            runner._call_held(call, {}, "task", "author", archive)
        self.assertIs(raised.exception, interruption)
        provider.assert_called_once()
        answer_read.assert_called_once_with(call)
        retained = json.loads(archive.path.read_bytes())
        self.assertEqual(retained["state"], "failed")
        self.assertEqual(retained["error"], {"type": "KeyboardInterrupt", "message": str(interruption)})
        self.assertEqual(retained["return_code"], return_code)
        self.assert_bytes(retained["stdout"], output)
        self.assert_bytes(retained["stderr"], error)
        self.assertEqual(retained["native_session_ids"], ["synthetic-thread"])
        self.assertIsNone(retained["answer"])
        self.assertEqual(retained["answer_state"], "not-applicable")

    def test_answer_read_interruption_preserves_successful_provider_streams(self):
        self.interrupted_answer_read(provider_failed=False)

    def test_answer_read_interruption_preserves_failed_provider_streams(self):
        self.interrupted_answer_read(provider_failed=True)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.runners.codex_runner",
        "kaizen_components.reprose_engine.runners.session_archive",
    ],
}
