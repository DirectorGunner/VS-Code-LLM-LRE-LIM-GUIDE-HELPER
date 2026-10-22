"""AI-supervisor wire settings, strict decisions over admission and batched reviews, archives, call rows, lifecycle,
and failure cleanup."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import tomllib
from types import SimpleNamespace
from typing import Any
import unittest
from unittest.mock import patch

from tests.reprose import test_settings
from kaizen_components import configuration_settings
from kaizen_components.paths import shown_path
from kaizen_components.reprose_engine import settings
from kaizen_components.reprose_engine.controllers import controller_decisions as decisions
from kaizen_components.reprose_engine.controllers import controller_transports as transports
from kaizen_components.reprose_engine.controllers.provider_controller import ProviderController, ControllerDecisionError
from kaizen_components.reprose_engine.database import campaigns as campaign_rows, records
from kaizen_components.reprose_engine.database.connection import DatabaseError
from kaizen_components.reprose_engine.runners import provider_process
from kaizen_components.reprose_engine.runners import provider_process_jobs

CAMPAIGN = "202610140000_provider_fixture_run"
CONTROLLER = "fixture-controller"
USAGE = {"input_tokens": 12, "output_tokens": 3, "cache_read_input_tokens": 5}
# The provider spawn is replaced where this stands as its input, so no input stream is opened.
NO_INPUT: Any = None


class ProviderControllerTests(unittest.TestCase):
    def setUp(self):
        base = test_settings.WORK_ROOT
        existed = base.exists()
        base.mkdir(parents=True, exist_ok=True)
        if not existed:
            self.addCleanup(base.rmdir)
        temporary = tempfile.TemporaryDirectory(prefix="AI controller ", dir=base)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.database = self.root / "db" / "reprose.db"
        campaign_rows.register(CAMPAIGN, "provider_fixture", "fixture", None, [(0, "fixture/a.md", None)],
                               path=self.database)
        self.tree = tomllib.loads(test_settings.CONFIGURATION)
        self.patch(configuration_settings, "document", side_effect=lambda: test_settings.fixture_document(self.tree))
        self.patch(transports, "executable_for", side_effect=lambda provider: provider + ".exe")
        self.events = []
        self.calls = []
        self.answer = {"action": "continue", "reason": "No unresolved deterministic findings."}
        self.return_code = 0
        self.failure = None
        self.unknown_cleanup = False
        self.codex_events = b'{"type":"turn.completed","usage":{"input_tokens":12}}\n'
        self.run_provider = self.patch(transports, "run_provider", side_effect=self.provider)

    def patch(self, target, name, **kwargs):
        replacement = patch.object(target, name, **kwargs)
        self.addCleanup(replacement.stop)
        return replacement.start()

    def make(self, provider):
        controller = ProviderController(self.root, provider=provider, controller_id=CONTROLLER,
                                        settings=settings.load_settings(), campaign_id=CAMPAIGN,
                                        database=self.database)
        controller.on_lifecycle = lambda state: self.events.append(
            (state, controller.active_calls, controller.last_call_id))
        return controller

    def provider(self, command, **kwargs):
        prompt = kwargs["stdin"].read().decode("utf-8")
        self.calls.append((list(command), kwargs, prompt))
        kwargs["on_lifecycle"]("active")
        if "--output-last-message" in command:
            answer = command[command.index("--output-last-message") + 1]
            Path(answer).write_bytes(json.dumps(self.answer).encode("utf-8"))
            stdout = self.codex_events
        else:
            stdout = json.dumps({"type": "result", "structured_output": self.answer, "usage": USAGE,
                                 "total_cost_usd": 0.25, "duration_api_ms": 900}).encode()
        kwargs["on_lifecycle"]("unknown" if self.unknown_cleanup else "idle")
        if self.failure is not None:
            raise self.failure
        return self.return_code, stdout, b"provider diagnostic" if self.return_code else b""

    def archives(self):
        return [json.loads(path.read_text(encoding="utf-8"))
                for path in sorted((self.root / "sessions").rglob("*.json"))]

    def call_rows(self):
        return records.calls(CAMPAIGN, path=self.database)

    def assert_scratch_empty(self):
        scratch = self.root / "process" / "scratch"
        self.assertFalse(scratch.exists() and any(scratch.iterdir()))

    def validated(self):
        """The decision the provider returns and records: the answer with its guidance and retire lists."""

        return {**self.answer, "guidance": [], "retire": []}

    def test_claude_wire_uses_controller_settings_and_disables_tools_without_changing_parent_env(self):
        with patch.dict(os.environ, {"CLAUDE_CODE_EFFORT_LEVEL": "low", "CLAUDECODE": "1"}):
            controller = self.make("claude")
            self.assertEqual(controller.decide("admission", {"remaining": 1}), self.validated())
            command, options, _prompt = self.calls[0]
            selected = self.tree["reprose_engine"]["claude"]
            self.assertEqual(command[command.index("--model") + 1], selected["controller_model"])
            self.assertEqual(command[command.index("--effort") + 1], selected["controller_effort"])
            self.assertEqual(command[command.index("--tools") + 1], "")
            self.assertIn("--safe-mode", command)
            self.assertIn("--strict-mcp-config", command)
            self.assertNotIn("CLAUDE_CODE_EFFORT_LEVEL", options["env"])
            self.assertEqual(os.environ["CLAUDE_CODE_EFFORT_LEVEL"], "low")
        archived = self.archives()[0]
        self.assertEqual(archived["model"], selected["controller_model"])
        self.assertEqual(archived["tag"], "controller-admission")
        self.assertEqual(archived["patches"], [])
        self.assertEqual(archived["usage"]["decision"], self.validated())
        self.assertEqual(archived["usage"]["role"], "controller")
        self.assertEqual(controller.last_call_id, archived["call_id"])
        self.assertEqual([(state, count) for state, count, _call in self.events],
                         [("working", 0), ("working", 1), ("working", 0), ("standby", 0)])
        self.assertTrue(all(call == controller.last_call_id for _state, _count, call in self.events[1:]))
        self.assert_scratch_empty()
        controller.close()
        self.assertTrue(controller.closed)

    @unittest.skipUnless(os.name == "nt", "Codex path isolation requires Windows no-delete leases")
    def test_codex_wire_uses_controller_settings_and_preserves_auth_environment_with_private_runtime(self):
        controller = self.make("codex")
        self.assertEqual(controller.decide("admission", {"remaining": 1}), self.validated())
        command, options, prompt = self.calls[0]
        selected = self.tree["reprose_engine"]["codex"]
        self.assertEqual(command[command.index("-m") + 1], selected["controller_model"])
        self.assertIn('model_reasoning_effort="' + selected["controller_effort"] + '"', command)
        for flag in ("--ignore-user-config", "--ephemeral", "--output-schema", "--skip-git-repo-check"):
            self.assertIn(flag, command)
        self.assertEqual(command[command.index("--sandbox") + 1], "read-only")
        self.assertEqual(options["env"].get("CODEX_HOME"), os.environ.get("CODEX_HOME"))
        self.assertTrue(Path(options["env"]["CODEX_SQLITE_HOME"]).is_relative_to(self.root / "process" / "scratch"))
        self.assertFalse(Path(options["env"]["CODEX_SQLITE_HOME"]).exists())
        self.assertIn("Do not", prompt)
        archived = self.archives()[0]
        self.assertEqual(archived["answer_state"], "retained")
        self.assertEqual(archived["model"], selected["controller_model"])
        self.assertEqual(archived["effort"], selected["controller_effort"])
        [row] = self.call_rows()
        self.assertEqual((row["role"], row["outcome"], row["input_tokens"]), ("supervisor", "answered", 12))
        self.assert_scratch_empty()
        controller.close()

    def test_each_decision_is_one_call_row_naming_its_stage_and_batch(self):
        controller = self.make("claude")
        controller.decide("admission", {"remaining": 2})
        admission_call = controller.last_call_id
        self.answer = {"action": "pause", "reason": "Most results fail across different files."}
        batch = {"results": [{"rel": f"fixture/{name}.md", "outcome": "rejected"} for name in ("a", "b", "c")],
                 "results_not_shown": 0}
        self.assertEqual(controller.decide("review", batch), self.validated())
        rows = self.call_rows()
        selected = self.tree["reprose_engine"]["claude"]
        self.assertEqual([(row["role"], row["controller_id"], row["outcome"], row["model"], row["effort"])
                          for row in rows],
                         [("supervisor", CONTROLLER, "answered", selected["controller_model"],
                           selected["controller_effort"])] * 2)
        self.assertEqual([(row["input_tokens"], row["output_tokens"], row["cache_read_tokens"], row["cost"])
                          for row in rows], [(12, 3, 5, 0.25)] * 2)
        self.assertEqual([row["detail"] for row in rows], [
            {"stage": "admission", "call_id": admission_call, "action": "continue",
             "reason": "No unresolved deterministic findings.", "results": None, "api_ms": 900},
            {"stage": "review", "call_id": controller.last_call_id, "action": "pause",
             "reason": "Most results fail across different files.", "results": 3, "api_ms": 900},
        ])
        archives = {archive["call_id"]: path for archive, path in
                    zip(self.archives(), sorted((self.root / "sessions").rglob("*.json")))}
        self.assertEqual([row["archive"] for row in rows],
                         [shown_path(archives[admission_call]), shown_path(archives[controller.last_call_id])])
        self.assertIsNone(controller.unrecorded_call)
        controller.close()

    def test_a_refused_call_row_leaves_the_decision_standing_and_names_the_call(self):
        controller = self.make("claude")
        with patch.object(records, "add_call", side_effect=DatabaseError("database is locked")):
            self.assertEqual(controller.decide("admission", {"remaining": 1}), self.validated())
        self.assertEqual(controller.unrecorded_call, controller.last_call_id)
        self.assertEqual(self.call_rows(), [])
        self.answer = {"action": "rewrite", "reason": "outside authority"}
        with patch.object(records, "add_call", side_effect=DatabaseError("database is locked")):
            with self.assertRaises(ControllerDecisionError) as failed:
                controller.decide("review", {"results": []})
        self.assertEqual(controller.unrecorded_call, controller.last_call_id)
        self.assertIn("controller call row was not recorded", "\n".join(getattr(failed.exception, "__notes__", [])))
        controller.close()

    def test_decision_shape_is_strict(self):
        for value in ({}, [], {"action": "retry", "reason": "x"}, {"action": True, "reason": "x"},
                      {"action": "pause", "reason": " "}, {"action": "pause", "reason": 4},
                      {"action": "pause", "reason": "x", "tool": "execute"},
                      {"action": "pause", "reason": "x" * (decisions.MAX_REASON_CHARS + 1)}):
            with self.subTest(value=str(value)[:80]), self.assertRaises(ControllerDecisionError):
                decisions.validate(value)
        for raw in (b'{"action":"continue","action":"pause","reason":"x"}', b'{"value":NaN}', b'not json'):
            with self.subTest(raw=raw), self.assertRaises(ControllerDecisionError):
                decisions.decode(raw)
        self.assertEqual(decisions.validate({"action": "pause", "reason": "Unresolved failure."})["action"], "pause")

    def test_ephemeral_calls_include_only_bounded_explicit_prior_decisions(self):
        controller = self.make("claude")
        for number in range(7):
            controller.decide("admission" if number == 0 else "review", {"completed": number})
        prompt = self.calls[-1][2]
        context = json.loads(prompt.split("Campaign evidence:\n", 1)[1])
        self.assertEqual(len(context["prior_decisions"]), decisions.HISTORY_LIMIT)
        self.assertEqual([decision["stage"] for decision in context["prior_decisions"]], ["review"] * 4)
        self.assertEqual(context["facts"], {"completed": 6})
        self.assertEqual(len({archive["call_id"] for archive in self.archives()}), 7)
        self.assertEqual(len(self.call_rows()), 7)
        self.assertNotIn("--resume", self.calls[-1][0])
        self.assertEqual(controller.session_mode, "ephemeral")
        self.assert_scratch_empty()
        controller.close()

    def test_oversized_or_invalid_facts_fail_before_any_provider(self):
        # Facts of any shape, a list among them, which the decision refuses.
        facts: Any
        for facts in ({"text": "x" * decisions.MAX_FACT_BYTES}, {"value": float("nan")}, []):
            with self.subTest(facts=str(facts)[:80]):
                controller = self.make("claude")
                with self.assertRaises(ControllerDecisionError):
                    controller.decide("admission", facts)
                controller.close()
        self.run_provider.assert_not_called()
        self.assertFalse((self.root / "sessions").exists())
        self.assertEqual(self.call_rows(), [])

    def test_an_invalid_model_decision_is_a_failed_call_and_a_later_review_calls_again(self):
        self.answer = {"action": "rewrite", "reason": "outside authority"}
        controller = self.make("claude")
        with self.assertRaises(ControllerDecisionError):
            controller.decide("admission", {"remaining": 1})
        self.assertEqual(self.archives()[0]["state"], "failed")
        self.assertEqual(self.events[-1][0], "error")
        self.assertTrue(controller.cleanup_proven)
        self.answer = {"action": "continue", "reason": "The batch shows ordinary file outcomes."}
        self.assertEqual(controller.decide("review", {"results": [{"outcome": "rejected"}]}), self.validated())
        self.assertEqual(self.run_provider.call_count, 2)
        failed, answered = self.call_rows()
        self.assertEqual((failed["outcome"], failed["detail"]["stage"], failed["detail"]["action"]),
                         ("failed", "admission", None))
        self.assertIn("ControllerDecisionError", failed["detail"]["error"])
        self.assertEqual((answered["outcome"], answered["detail"]["stage"], answered["detail"]["results"]),
                         ("answered", "review", 1))
        self.assert_scratch_empty()
        controller.close()

    def test_nonzero_exit_retains_raw_evidence_and_cleans_owned_scratch(self):
        self.return_code = 2
        controller = self.make("claude")
        with self.assertRaises(ControllerDecisionError):
            controller.decide("admission", {"remaining": 1})
        archived = self.archives()[0]
        self.assertEqual(archived["return_code"], 2)
        self.assertEqual(archived["stderr"]["text"], "provider diagnostic")
        self.assertEqual(archived["state"], "failed")
        [row] = self.call_rows()
        self.assertEqual((row["outcome"], row["detail"]["call_id"]), ("failed", archived["call_id"]))
        self.assertTrue(controller.cleanup_proven)
        self.assert_scratch_empty()
        controller.close()

    def test_timeout_with_proven_child_absence_is_archived_and_cleanup_succeeds(self):
        self.failure = transports.ProviderInvocationError("fixture timeout", b"partial", b"timeout details",
                                                        failure_kind="timeout", return_code=None)
        controller = self.make("claude")
        with self.assertRaises(ControllerDecisionError):
            controller.decide("admission", {"remaining": 1})
        self.assertEqual(self.archives()[0]["stdout"]["text"], "partial")
        self.assertTrue(controller.cleanup_proven)
        self.assert_scratch_empty()
        controller.close()

    def test_unknown_provider_cleanup_never_claims_standby_or_closed_and_refuses_later_calls(self):
        self.unknown_cleanup = True
        self.failure = transports.ProviderInvocationError("fixture cleanup uncertainty", b"partial", b"unknown",
                                                        failure_kind="shutdown", return_code=0)
        controller = self.make("claude")
        with self.assertRaises(ControllerDecisionError) as failed:
            controller.decide("admission", {"remaining": 1})
        self.assertTrue(getattr(failed.exception, "cleanup_unproven", False))
        self.assertIsNone(controller.active_calls)
        self.assertFalse(controller.cleanup_proven)
        self.assertFalse(any(state == "standby" for state, _count, _call in self.events))
        with self.assertRaises(ControllerDecisionError):
            controller.decide("review", {"results": []})
        self.assertEqual(self.run_provider.call_count, 1)
        with self.assertRaises(ControllerDecisionError):
            controller.close()
        self.assertFalse(controller.closed)
        assert controller.scratch is not None
        self.assertTrue(controller.scratch.exists())

    @unittest.skipUnless(os.name == "nt", "Codex path isolation requires Windows no-delete leases")
    def test_codex_tool_event_refuses_decision_and_cleans_runtime(self):
        self.codex_events = b'{"type":"item.completed","item":{"type":"command_execution"}}\n'
        controller = self.make("codex")
        with self.assertRaisesRegex(ControllerDecisionError, "attempted a tool"):
            controller.decide("admission", {"remaining": 1})
        self.assertTrue(controller.cleanup_proven)
        self.assert_scratch_empty()
        controller.close()

    @unittest.skipUnless(os.name == "nt", "Codex path isolation requires Windows no-delete leases")
    def test_codex_runtime_cleanup_failure_retains_ownership_and_blocks_close(self):
        self.patch(transports.codex_support, "remove_private_runtime",
                   side_effect=RuntimeError("fixture cleanup failure"))
        controller = self.make("codex")
        with self.assertRaises(ControllerDecisionError) as failed:
            controller.decide("admission", {"remaining": 1})
        self.assertTrue(getattr(failed.exception, "cleanup_unproven", False))
        self.assertFalse(controller.cleanup_proven)
        assert controller.scratch is not None
        self.assertTrue(controller.scratch.exists())
        self.assertFalse(any(state == "standby" for state, _count, _call in self.events))
        with self.assertRaises(ControllerDecisionError):
            controller.close()
        self.assertFalse(controller.closed)

    def test_close_cancels_an_active_call_before_the_configured_timeout(self):
        controller = self.make("claude")
        entered = threading.Event()
        errors = []

        def blocking(_command, **kwargs):
            kwargs["on_lifecycle"]("active")
            entered.set()
            for _ in range(400):
                if kwargs["cancel"]():
                    kwargs["on_lifecycle"]("idle")
                    raise transports.ProviderInvocationError("cancelled", b"", b"", failure_kind="cancelled",
                                                             return_code=1)
                threading.Event().wait(0.005)
            raise AssertionError("provider cancellation was never requested")

        self.run_provider.side_effect = blocking

        def decide():
            try:
                controller.decide("admission", {"remaining": 1})
            except BaseException as error:
                errors.append(error)

        worker = threading.Thread(target=decide)
        closer = None
        worker.start()
        try:
            self.assertTrue(entered.wait(1))
            self.assertEqual(controller.active_calls, 1)
            closer = threading.Thread(target=controller.close)
            closer.start()
            closer.join(1)
            self.assertFalse(closer.is_alive(), "close waited for the full provider timeout")
        finally:
            controller.cancel()
            worker.join(3)
            if closer is not None:
                closer.join(3)
        self.assertFalse(worker.is_alive())
        self.assertTrue(controller.closed)
        self.assertTrue(controller.cleanup_proven)
        self.assertEqual(controller.active_calls, 0)
        self.assertEqual(len(errors), 1)
        self.assertIsInstance(errors[0], ControllerDecisionError)
        self.assert_scratch_empty()


class CodexExecutableTests(unittest.TestCase):
    def test_native_executable_wins_when_wrapper_is_also_on_path(self):
        locations = {"codex.exe": "fixture/native/codex.exe", "codex.cmd": "fixture/npm/codex.cmd"}
        with patch.object(transports.codex_support.shutil, "which", side_effect=locations.get) as find:
            self.assertEqual(transports.executable_for("codex"), locations["codex.exe"])
        find.assert_called_once_with("codex.exe")

    def test_wrapper_fallbacks_remain_available_without_native_executable(self):
        for fallback in ("codex.cmd", "codex.bat", "codex"):
            with self.subTest(fallback=fallback):
                locations = {fallback: "fixture/" + fallback}
                with patch.object(transports.codex_support.shutil, "which", side_effect=locations.get):
                    self.assertEqual(transports.executable_for("codex"), locations[fallback])
        with patch.object(transports.codex_support.shutil, "which", return_value="fixture/codex.ps1"):
            with self.assertRaises(ControllerDecisionError):
                transports.executable_for("codex")


class ProviderCancellationTests(unittest.TestCase):
    def test_cancelled_communication_uses_owned_cleanup_and_preserves_partial_streams(self):
        for absent in (True, False):
            with self.subTest(absence_proven=absent):
                cancelled = threading.Event()
                states = []

                def communicate(timeout):
                    self.assertLessEqual(timeout, 0.1)
                    cancelled.set()
                    raise subprocess.TimeoutExpired("fixture", timeout, output=b"partial", stderr=b"diagnostic")

                child = SimpleNamespace(communicate=communicate, returncode=1)
                cleanup_result = (b"retained", b"retained-error", [], absent, None)
                with patch.object(provider_process, "spawn_provider", return_value=child), \
                        patch.object(provider_process, "cleanup_failed_child", return_value=cleanup_result) as cleanup:
                    with self.assertRaises(provider_process_jobs.ProviderInvocationError) as failed:
                        provider_process.run_provider(["fixture"], cwd=".", env={}, stdin=NO_INPUT, timeout=900,
                                                      cancel=cancelled.is_set, on_lifecycle=states.append)
                self.assertEqual(failed.exception.failure_kind, "cancelled")
                self.assertEqual(failed.exception.stdout, b"retained")
                self.assertEqual(cleanup.call_args.args[-2:], (b"partial", b"diagnostic"))
                self.assertEqual(states, ["active", "idle" if absent else "unknown"])

    def test_no_cancel_callback_preserves_single_full_timeout_communication(self):
        child = SimpleNamespace(returncode=0)
        with patch.object(provider_process, "spawn_provider", return_value=child), \
                patch.object(provider_process, "shutdown_completed_child", return_value=[]), \
                patch.object(child, "communicate", create=True, return_value=(b"answer", b"")) as communicate:
            result = provider_process.run_provider(["fixture"], cwd=".", env={}, stdin=NO_INPUT, timeout=900)
        self.assertEqual(result, (0, b"answer", b""))
        communicate.assert_called_once_with(900)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.controllers.controller_transports",
        "kaizen_components.reprose_engine.controllers.provider_controller",
        "kaizen_components.reprose_engine.database.records",
        "kaizen_components.reprose_engine.runners.provider_process_jobs",
    ],
}


if __name__ == "__main__":
    unittest.main()
