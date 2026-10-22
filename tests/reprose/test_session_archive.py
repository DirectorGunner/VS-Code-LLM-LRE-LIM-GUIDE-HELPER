"""Campaign call storage with synthetic bytes; no provider or authentication calls."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import base64
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components.reprose_engine.monitor.controller_bounds import ControllerError
from kaizen_components.reprose_engine.runners import session_archive as archive


class CampaignArchiveTests(unittest.TestCase):
    def setUp(self):
        parent = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"])
        parent.mkdir(parents=True, exist_ok=True)
        temporary = TemporaryDirectory(prefix="campaign-call-", dir=parent)
        self.root = Path(temporary.name)

        def cleanup():
            temporary.cleanup()
            self.assertFalse(self.root.exists())

        self.addCleanup(cleanup)

    def call(self, **values):
        arguments = {"campaign_root": self.root, "provider": "claude_code", "task_id": "task",
                     "tag": "author", "prompt": "realistic synthetic prompt\n", "model": "model",
                     "effort": "high", "system_prompt": "synthetic system prompt"}
        return archive.CampaignCall(**(arguments | values))

    def read(self, call):
        return json.loads(call.path.read_bytes())

    def decoded(self, blob):
        if blob["encoding"] == "utf-8":
            value = blob["text"].encode("utf-8")
        else:
            self.assertEqual(blob["encoding"], "base64")
            value = base64.b64decode(blob["base64"], validate=True)
        self.assertEqual(blob["bytes"], len(value))
        self.assertEqual(blob["sha256"], sha256(value).hexdigest())
        return value

    def test_start_is_durable_before_body_and_finish_preserves_exact_streams(self):
        output = b'{"type":"result","session_id":"native-session","result":"answer"}\r\n'
        with self.call() as call:
            started = self.read(call)
            self.assertEqual(started["state"], "running")
            self.assertEqual(started["kind"], "reprose-provider-call")
            self.assertEqual(started["schema_version"], 1)
            self.assertEqual(started["call_id"], call.call_id)
            self.assertEqual(started["campaign_root"], str(self.root))
            self.assertEqual(started["prompt"], "realistic synthetic prompt\n")
            self.assertEqual(started["system_prompt"], "synthetic system prompt")
            self.assertEqual(call.path.parent, self.root / "sessions" / "claude_code")
            call.capture(output, b"warning\x00\r\n", 0)
            self.assertEqual(self.decoded(self.read(call)["stdout"]), output)
            call.finish([{"span_id": "span", "replacement_text": "answer"}], {"input_tokens": 3})
        final = self.read(call)
        self.assertEqual(final["state"], "answered")
        self.assertEqual(final["usage"], {"input_tokens": 3})
        self.assertEqual(final["patches"], [{"span_id": "span", "replacement_text": "answer"}])
        self.assertEqual(final["native_session_ids"], ["native-session"])
        self.assertEqual(self.decoded(final["stdout"]), output)
        self.assertEqual(self.decoded(final["stderr"]), b"warning\x00\r\n")
        self.assertTrue(final["finished_at"])

    def test_binary_and_answer_bytes_are_lossless(self):
        output, error, answer = bytes(range(256)), b"\xff\xfeerror", b"\x80answer\x00"
        with self.call(provider="codex") as call:
            call.capture(output, error, 0, answer=answer, answer_state="retained")
            call.finish([], {})
        held = self.read(call)
        for field, expected in (("stdout", output), ("stderr", error), ("answer", answer)):
            self.assertEqual(self.decoded(held[field]), expected)
        self.assertEqual(held["answer_observed_bytes"], len(answer))
        self.assertEqual(held["answer_size_basis"], "retained")
        self.assertEqual(call.path.parent.name, "codex")

    def test_unicode_and_empty_streams_reencode_to_original_bytes(self):
        output = "\ufeffUnicode \u2603\r\n".encode("utf-8")
        with self.call() as call:
            call.capture(output, b"", 0)
            call.finish([], {})
        self.assertEqual(self.decoded(self.read(call)["stdout"]), output)
        self.assertEqual(self.decoded(self.read(call)["stderr"]), b"")

    def test_jsonl_native_thread_identity_is_metadata_only(self):
        output = b'{"type":"thread.started","thread_id":"thread-1"}\nnot-json\n'
        with self.call(provider="codex") as call:
            call.capture(output, b"", 0)
            call.finish([], {})
        held = self.read(call)
        self.assertEqual(held["native_session_ids"], ["thread-1"])
        self.assertEqual(self.decoded(held["stdout"]), output)

    def test_failure_reraises_original_exception_and_preserves_capture(self):
        problem = RuntimeError("provider returned malformed output")
        with self.assertRaises(RuntimeError) as caught:
            with self.call() as call:
                call.capture(b"malformed", b"diagnostic", 2)
                raise problem
        self.assertIs(caught.exception, problem)
        held = self.read(call)
        self.assertEqual(held["state"], "failed")
        self.assertEqual(held["error"], {"type": "RuntimeError", "message": str(problem)})
        self.assertEqual(self.decoded(held["stdout"]), b"malformed")
        self.assertEqual(held["return_code"], 2)

    def test_interruption_is_recorded_without_swallowing_it(self):
        with self.assertRaises(KeyboardInterrupt):
            with self.call() as call:
                raise KeyboardInterrupt("interrupted")
        self.assertEqual(self.read(call)["error"]["type"], "KeyboardInterrupt")

    def test_interruption_attributes_retain_partial_streams_and_original_exception(self):
        for kind in (KeyboardInterrupt, SystemExit):
            with self.subTest(kind=kind.__name__):
                problem = kind("interrupted")
                problem.provider_stdout = b"partial\xffoutput"
                problem.provider_stderr = b"partial error"
                problem.provider_return_code = -1
                with self.assertRaises(kind) as caught:
                    with self.call() as call:
                        raise problem
                self.assertIs(caught.exception, problem)
                held = self.read(call)
                self.assertEqual(held["state"], "failed")
                self.assertEqual(self.decoded(held["stdout"]), problem.provider_stdout)
                self.assertEqual(self.decoded(held["stderr"]), problem.provider_stderr)
                self.assertEqual(held["return_code"], -1)

    def test_deep_json_does_not_prevent_retention_of_authoritative_raw_output(self):
        output = b"[" * 1500 + b"0" + b"]" * 1500
        loads = json.loads

        def bounded_decoder(value, *args, **kwargs):
            if value == output:
                raise RecursionError("native metadata nesting limit")
            return loads(value, *args, **kwargs)

        with self.call() as call:
            with patch.object(archive.json, "loads", side_effect=bounded_decoder):
                call.capture(output, b"", 0)
            call.finish([], {})
        self.assertEqual(self.decoded(self.read(call)["stdout"]), output)
        self.assertEqual(self.read(call)["native_session_ids"], [])

    def test_normal_exit_without_finish_is_explicit_failure(self):
        with self.assertRaisesRegex(RuntimeError, "without.*finish"):
            with self.call() as call:
                call.capture(b"unfinished", b"", 0)
        self.assertEqual(self.read(call)["state"], "failed")

    def test_answer_enrichment_preserves_existing_streams(self):
        with self.call(provider="codex") as call:
            call.capture(b"stdout", b"stderr", 0)
            call.capture(b"stdout", b"stderr", 0, answer=b"answer", answer_state="retained")
            with self.assertRaises(ValueError):
                call.capture(b"changed", b"stderr", 0)
            call.finish([], {})
        held = self.read(call)
        self.assertEqual(self.decoded(held["stdout"]), b"stdout")
        self.assertEqual(self.decoded(held["answer"]), b"answer")

    def test_missing_and_oversized_answer_evidence_is_retained(self):
        for state, observed, basis in (("absent", None, "unavailable"), ("oversized", 42, "read-lower-bound")):
            with self.subTest(state=state):
                with self.call(provider="codex") as call:
                    call.capture(b"raw", b"", 1, answer_state=state, answer_problem="answer unavailable",
                                 answer_observed_bytes=observed, answer_size_basis=basis)
                    call.finish([], {})
                held = self.read(call)
                self.assertIsNone(held["answer"])
                self.assertEqual((held["answer_state"], held["answer_observed_bytes"], held["answer_size_basis"]),
                                 (state, observed, basis))

    def test_repeated_tasks_and_concurrent_callers_get_distinct_files(self):
        def record(_):
            with self.call() as call:
                call.capture(b"result", b"", 0)
                call.finish([], {})
            return call.path

        with ThreadPoolExecutor(max_workers=4) as executor:
            paths = list(executor.map(record, range(12)))
        self.assertEqual(len(set(paths)), 12)
        with self.call() as restarted:
            restarted.capture(b"restart", b"", 0)
            restarted.finish([], {})
        self.assertNotIn(restarted.path, paths)
        self.assertEqual(len(list((self.root / "sessions" / "claude_code").glob("*.json"))), 13)
        self.assertTrue(all(json.loads(path.read_bytes())["state"] == "answered" for path in paths))

    def test_forced_filename_collision_refuses_before_overwriting_existing_call(self):
        with patch.object(archive, "uuid4", return_value=SimpleNamespace(hex="a" * 32)), \
                patch.object(archive, "datetime") as clock:
            clock.now.return_value = datetime(2026, 9, 18, tzinfo=timezone.utc)
            with self.call() as first:
                first.capture(b"first", b"", 0)
                first.finish([], {})
            original = first.path.read_bytes()
            provider = Mock()
            with self.assertRaises(FileExistsError):
                with self.call():
                    provider()
        provider.assert_not_called()
        self.assertEqual(first.path.read_bytes(), original)

    def test_task_and_tag_never_become_path_components(self):
        with self.call(task_id="../../elsewhere", tag="../tag:alternate") as call:
            call.capture(b"", b"", 0)
            call.finish([], {})
        self.assertRegex(call.path.name, r"^\d{8}T\d{12}Z-[0-9a-f]{32}\.json$")
        self.assertEqual(self.read(call)["task_id"], "../../elsewhere")
        self.assertEqual(call.path.parent, self.root / "sessions" / "claude_code")

    def test_invalid_provider_and_relative_or_parent_paths_are_rejected(self):
        for provider in ("claude", "../codex", "codex/child", "", None):
            with self.subTest(provider=provider), self.assertRaises((TypeError, ValueError)):
                self.call(provider=provider)
        for root in (Path("relative"), self.root / ".." / "elsewhere"):
            with self.subTest(root=root), self.assertRaises(ValueError):
                self.call(campaign_root=root)
        self.assertFalse((self.root / "sessions").exists())

    def test_unavailable_archive_prevents_provider_body_starting(self):
        provider = Mock()
        (self.root / "sessions").write_text("not a directory", encoding="utf-8", newline="\n")
        with self.assertRaises((ControllerError, OSError)):
            with self.call():
                provider()
        provider.assert_not_called()
        self.assertEqual((self.root / "sessions").read_text(), "not a directory")

    def test_tampered_archive_is_refused_without_overwriting_outside_bytes(self):
        call = self.call()
        call.__enter__()
        replacement = b'{"outside":"replacement"}\n'
        call.path.write_bytes(replacement)
        with self.assertRaises(ControllerError):
            call.capture(b"answer", b"", 0)
        problem = RuntimeError("provider stopped")
        self.assertFalse(call.__exit__(RuntimeError, problem, None))
        self.assertTrue(problem.__notes__)
        self.assertEqual(call.path.read_bytes(), replacement)

    def test_no_directory_handles_remain_held_during_call(self):
        with self.call() as call:
            directory = call.path.parent
            renamed = directory.with_name("moved")
            directory.rename(renamed)
            renamed.rename(directory)
            call.capture(b"answer", b"", 0)
            call.finish([], {})
        self.assertEqual(self.read(call)["state"], "answered")

    def test_replaced_archive_directory_is_refused_without_writing_new_target(self):
        call = self.call()
        call.__enter__()
        directory = call.path.parent
        saved = directory.with_name("saved")
        directory.rename(saved)
        directory.mkdir()
        with self.assertRaises(ControllerError):
            call.capture(b"answer", b"", 0)
        problem = RuntimeError("provider stopped")
        self.assertFalse(call.__exit__(RuntimeError, problem, None))
        self.assertTrue(problem.__notes__)
        self.assertEqual(list(directory.iterdir()), [])
        self.assertEqual(json.loads((saved / call.path.name).read_bytes())["state"], "running")

    def test_finish_publication_failure_preserves_captured_bytes_and_reports_error(self):
        with self.assertRaisesRegex(OSError, "disk unavailable"):
            with self.call() as call:
                call.capture(b"answer", b"stderr", 0)
                with patch.object(archive.GuardedPublication, "publish", side_effect=OSError("disk unavailable")):
                    call.finish([], {})
        held = self.read(call)
        self.assertEqual(held["state"], "failed")
        self.assertEqual(self.decoded(held["stdout"]), b"answer")
        self.assertEqual(list(call.path.parent.glob("*.tmp")), [])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.monitor.controller_bounds",
        "kaizen_components.reprose_engine.runners.session_archive",
    ],
}


if __name__ == "__main__":
    unittest.main()
