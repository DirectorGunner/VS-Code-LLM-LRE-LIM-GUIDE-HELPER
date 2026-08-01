"""Static test mixins for claude_runtime."""

from __future__ import annotations

class CompiledFakeWorkerTestPart5:

    def test_large_tool_result_is_chunked_in_memory_and_duplicate_resolution_refused(self) -> None:
        process, output = self.start_worker()
        self.initialize(process, output, {
            "auth_mode": "subscription", "model": "model-a", "reasoning_effort": "high", "max_turns": 8,
        })
        prompt = "TOOL"
        self.start_turn(process, output, "turn-large-tool", "turn-large-tool", prompt)
        seen: list[dict[str, object]] = []
        while not any(value.get("event") == "tool.invoke" for value in seen):
            seen.extend(self.receive(output))
        call_id = next(value for value in seen if value.get("event") == "tool.invoke")["body"]["call_id"]
        content = "LARGE_CALLBACK_TOKEN_" + "x" * (256 * 1024)
        callback = {"call_id": call_id, "ok": True, "result": {"status": "OK", "content": content}}
        puts_before = sum(frame["op"] == "journal.put" for frame in self._sent_frames)
        journal_id, prepared = self.put_journal(
            process, output, "callback_output", callback, turn_id="turn-large-tool",
        )
        self.assertTrue(prepared["ok"], prepared)
        puts_after = sum(frame["op"] == "journal.put" for frame in self._sent_frames)
        self.assertGreaterEqual(puts_after - puts_before, 2)
        result_frame = self.frame("tool-large-result", "tool.result", turn_id="turn-large-tool",
                                  body={"journal_id": journal_id})
        self.send(process, result_frame)
        accepted = self.wait_response(output, "tool-large-result")
        self.assertTrue(accepted["ok"])
        while not any(value.get("event") == "turn.result" for value in seen):
            seen.extend(self.receive(output))
        duplicate = dict(result_frame)
        duplicate["id"] = "tool-large-duplicate"
        self.send(process, duplicate)
        refused = self.wait_response(output, "tool-large-duplicate")
        self.assertFalse(refused["ok"])
        self.assertEqual(refused["error"]["code"], "DENIED_WORKER_PROTOCOL")
        self.assertTrue(self.close_session(process, output, "close-large-tool")["ok"])
        process.wait(timeout=5)
        self.assertEqual(process.returncode, 0)
        self.assert_no_text_model_io_artifacts(prompt, "LARGE_CALLBACK_TOKEN_")

    def test_large_tool_result_journal_hash_mismatch_is_refused(self) -> None:
        process, output = self.start_worker()
        self.initialize(process, output, {
            "auth_mode": "subscription", "model": "model-a", "reasoning_effort": "high", "max_turns": 8,
        })
        prompt = "TOOL corrupt"
        self.start_turn(process, output, "turn-corrupt-tool", "turn-corrupt-tool", prompt)
        seen: list[dict[str, object]] = []
        while not any(value.get("event") == "tool.invoke" for value in seen):
            seen.extend(self.receive(output))
        call_id = next(value for value in seen if value.get("event") == "tool.invoke")["body"]["call_id"]
        content = "CORRUPT_CALLBACK_TOKEN_" + "x" * (256 * 1024)
        _, refused = self.put_journal(
            process,
            output,
            "callback_output",
            {"call_id": call_id, "ok": True, "result": {"status": "OK", "content": content}},
            turn_id="turn-corrupt-tool",
            corrupt_sha256=True,
        )
        self.assertFalse(refused["ok"])
        self.assertEqual(refused["error"]["code"], "DENIED_MODEL_IO_HASH_MISMATCH")
        self.assert_no_text_model_io_artifacts(prompt, "CORRUPT_CALLBACK_TOKEN_")

    def test_proposal_content_is_exactly_journaled_without_projection_or_staging(self) -> None:
        process, output = self.start_worker()
        self.initialize(process, output, {
            "auth_mode": "subscription", "model": "model-a", "reasoning_effort": "high", "max_turns": 8,
        })
        prompt = "PROPOSE"
        self.start_turn(process, output, "turn-proposal", "turn-proposal", prompt)
        seen: list[dict[str, object]] = []
        while not any(value.get("event") == "tool.invoke" for value in seen):
            seen.extend(self.receive(output))
        invoke = next(value for value in seen if value.get("event") == "tool.invoke")
        self.assertNotIn("input", invoke["body"])
        callback_input = self.journal_value(invoke["body"]["journal_id"])
        change = callback_input["input"]["changes"][0]
        self.assertEqual(change["content"], "replacement")
        self.assertNotIn("content_ref", change)
        self.assertEqual(list((self.session / "outbox").iterdir()), [])
        call_id = invoke["body"]["call_id"]
        accepted = self.send_tool_result(
            process,
            output,
            "tool-proposal-result",
            "turn-proposal",
            {"call_id": call_id, "ok": False, "error": {"code": "DENIED_POLICY", "message": "rejected"}},
        )
        self.assertTrue(accepted["ok"], accepted)
        while not any(value.get("event") == "turn.result" for value in seen):
            seen.extend(self.receive(output))
        self.assertTrue(self.close_session(process, output, "close-proposal")["ok"])
        process.wait(timeout=5)
        self.assertEqual(process.returncode, 0)
        self.assert_no_text_model_io_artifacts(prompt, "replacement")
