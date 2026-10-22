"""Regressions for Codex field shapes observed in authorized source snapshots."""

import hashlib
import json
import unittest

from import_fixture import ImportCase, encode
from test_codex_import import envelope, metadata
from kaizen_components.session_import.codex.parser import parse


class CodexStructureChecks(ImportCase):
    def test_base_instruction_hash_uses_original_control_characters(self):
        for index, value in enumerate(("source\u0001instructions", {"text": "source\u0001instructions"})):
            identity = f"instruction-hash-{index}"
            original = value if isinstance(value, str) else json.dumps(
                value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            self.register("codex", identity + ".jsonl", metadata(identity, base_instructions=value))
            stored = self.fixture.execute("SELECT base_instructions_sha256 FROM codex_agent_sessions "
                                          "WHERE native_session_id=?", (identity,)).fetchone()[0]
            self.assertEqual(stored, hashlib.sha256(original.encode("utf-8")).hexdigest())

    def test_cumulative_and_last_usage_remain_distinct(self):
        total = {"input_tokens": 80, "cached_input_tokens": 20, "cache_write_input_tokens": 8,
                 "output_tokens": 30, "reasoning_output_tokens": 15, "total_tokens": 110}
        last = {"input_tokens": 10, "cached_input_tokens": 2, "cache_write_input_tokens": 1,
                "output_tokens": 3, "reasoning_output_tokens": 2, "total_tokens": 13}
        self.register("codex", "usage.jsonl", metadata("usage"), envelope("event_msg", {
            "type": "token_count", "info": {"total_token_usage": total, "last_token_usage": last,
                                             "model_context_window": 1000}}),
            envelope("event_msg", {"type": "token_count", "info": {"total_token_usage": total}}))
        rows = self.fixture.execute(
            "SELECT u.input_tokens, u.cache_write_input_tokens, u.last_input_tokens, "
            "u.last_cached_input_tokens, u.last_cache_write_input_tokens, u.last_output_tokens, "
            "u.last_reasoning_output_tokens, u.last_total_tokens, u.model_context_window "
            "FROM codex_session_token_usage u JOIN codex_session_record r ON r.id=u.record_id ORDER BY r.line").fetchall()
        self.assertEqual(rows[0], (80, 8, 10, 2, 1, 3, 2, 13, 1000))
        self.assertEqual(rows[1], (80, 8, None, None, None, None, None, None, None))

    def test_a_completed_item_whose_type_is_not_text_reads_as_unclassified(self):
        self.register("codex", "listed.jsonl", metadata("listed"), envelope("event_msg", {
            "type": "item_completed", "item": {"type": ["UserMessage"]}}))
        row = self.fixture.execute("SELECT kaizen_family FROM codex_session_record WHERE line=2").fetchone()
        self.assertEqual(row, ("unclassified",))

    def test_agent_message_preserves_explicit_author_and_recipient(self):
        self.register("codex", "authors.jsonl", metadata("authors"), envelope("response_item", {
            "type": "agent_message", "author": "sender", "recipient": "receiver", "content": "message"}))
        row = self.fixture.execute("SELECT author, recipient FROM codex_session_record WHERE line=2").fetchone()
        self.assertEqual(row, ("sender", "receiver"))

    def test_reasoning_encrypted_payload_is_hashed_without_storage(self):
        parsed = parse(encode(metadata("reasoning"), envelope("response_item", {
            "type": "reasoning", "summary": [], "encrypted_content": "synthetic encrypted bytes"})))
        stored = next(part for part in parsed.records[1].parts if part.part_type == "encrypted_content")
        self.assertIsNone(stored.value)
        self.assertEqual(stored.value_sha256, hashlib.sha256(b"synthetic encrypted bytes").hexdigest())
        self.assertEqual(stored.value_bytes, len(b"synthetic encrypted bytes"))

    def test_supplemental_semantic_fields_keep_unique_part_indices(self):
        rows = [metadata("supplemental", git={"branch": "branch-name", "commit_hash": "revision"}),
                envelope("event_msg", {"type": "agent_message", "message": "answer text",
                                        "memory_citation": {"citations": ["source locator"]}}),
                envelope("event_msg", {"type": "task_complete", "turn_id": "turn",
                                        "last_agent_message": "completion text"}),
                envelope("event_msg", {"type": "item_completed", "turn_id": "turn", "thread_id": "thread",
                                        "completed_at_ms": 100, "item": {"type": "Plan", "id": "plan", "text": "plan text"}})]
        self.register("codex", "supplemental.jsonl", *rows)
        values = [row[0] for row in self.fixture.execute("SELECT value FROM codex_session_record_part WHERE value IS NOT NULL")]
        for text in ("branch-name", "answer text", "source locator", "completion text", "plan text"):
            self.assertTrue(any(text in value for value in values), text)

    def test_named_world_sections_preserve_environment_scope_and_hash_instructions(self):
        state = {"environments": {"current_date": "2026-09-17", "timezone": "UTC", "filesystem": "restricted",
                  "environments": {"local": {"cwd": "workspace", "shell": "shell", "status": "active"},
                                   "remote": {"cwd": "remote workspace", "shell": "other", "status": "idle"}}},
                 "agents_md": {"directory": "workspace", "text": "synthetic instructions"},
                 "skills": {"includeInstructions": True}, "apps_instructions": True, "permissions": "read-only"}
        self.register("codex", "world.jsonl", metadata("world"), envelope("world_state", {"full": True, "state": state}))
        world = self.fixture.execute("SELECT w.cwd,w.current_date,w.timezone,w.is_full FROM codex_session_world_state w").fetchone()
        self.assertEqual(world, (None, "2026-09-17", "UTC", 1))
        parts = {row[0]: row[1:] for row in self.fixture.execute(
            "SELECT part_type,value,value_sha256 FROM codex_session_record_part")}
        self.assertEqual(json.loads(parts["environments"][0]), state["environments"]["environments"])
        self.assertIsNone(parts["agents_md_text"][0])
        self.assertEqual(parts["agents_md_text"][1], hashlib.sha256(b"synthetic instructions").hexdigest())
        self.assertEqual(parts["permissions"][0], "read-only")

    def test_context_and_rate_limit_fields_keep_instruction_bodies_excluded(self):
        parsed = parse(encode(metadata("context"), envelope("turn_context", {
            "turn_id": "turn", "cwd": "workspace", "effort": "high", "summary": "auto",
            "collaboration_mode": {"mode": "default", "settings": {
                "model": "model", "reasoning_effort": "high", "developer_instructions": "private instructions"}}}),
            envelope("event_msg", {"type": "token_count", "rate_limits": {
                "primary": {"used_percent": 10, "window_minutes": 60, "resets_at": 100},
                "credits": {"balance": "3", "has_credits": True, "unlimited": False}}})))
        values = "\n".join(part.value or "" for record in parsed.records for part in record.parts)
        self.assertIn("workspace", values)
        self.assertIn("resets_at", values)
        self.assertNotIn("private instructions", values)
        hidden = next(part for part in parsed.records[1].parts if part.part_type == "developer_instructions")
        self.assertEqual(hidden.value_sha256, hashlib.sha256(b"private instructions").hexdigest())

    def test_optional_fields_produce_contiguous_part_indices(self):
        self.register("codex", "optional.jsonl", metadata("optional"), envelope("response_item", {
            "type": "image_generation_call", "status": "completed", "result": "synthetic body"}))
        rows = self.fixture.execute("SELECT part_index FROM codex_session_record_part ORDER BY part_index").fetchall()
        self.assertEqual(rows, [(0,), (1,)])

    def test_full_census_metadata_and_context_fields_are_retained(self):
        parsed = parse(encode(metadata("full", agent_nickname="agent", agent_path="agent/path",
            agent_role="reviewer", parent_thread_id="direct-parent", history_mode="full",
            memory_mode="enabled", multi_agent_version="v1", forked_from_id="fork-source",
            context_window={"type": "default"}), envelope("turn_context", {
                "turn_id": "turn", "approvals_reviewer": "user", "comp_hash": "digest",
                "multi_agent_mode": "on", "multi_agent_version": "v1", "workspace_roots": ["workspace"],
                "truncation_policy": {"mode": "tokens", "limit": 100}, "user_instructions": "private user instructions"}),
            envelope("world_state", {"state": {"environments": {"subagents": "agent context"}}})))
        self.assertEqual(parsed.columns["parent_thread_id"], "direct-parent")
        self.assertEqual(parsed.columns["multi_agent_version"], "v1")
        by_record = [{part.part_type: part for part in record.parts} for record in parsed.records]
        for key in ("agent_nickname", "agent_path", "agent_role", "history_mode", "memory_mode", "forked_from_id", "context_window"):
            self.assertIn(key, by_record[0])
        for key in ("approvals_reviewer", "comp_hash", "multi_agent_mode", "multi_agent_version", "workspace_roots", "truncation_policy"):
            self.assertIn(key, by_record[1])
        self.assertIsNone(by_record[1]["user_instructions"].value)
        self.assertEqual(by_record[2]["subagents"].value, "agent context")

    def test_patch_user_media_and_function_metadata_survive_projection(self):
        rows = [metadata("details"), envelope("event_msg", {"type": "patch_apply_end", "success": True,
                "changes": {"file.py": {"type": "update", "unified_diff": "diff text"}}, "stdout": "applied", "stderr": ""}),
                envelope("event_msg", {"type": "user_message", "message": "describe image", "local_images": ["image.png"],
                "images": ["image body"], "audio": ["audio body"], "local_audio": [], "text_elements": [], "client_id": "client"}),
                envelope("response_item", {"type": "function_call", "namespace": "tools", "name": "run", "arguments": "{}"}),
                envelope("response_item", {"type": "custom_tool_call", "status": "completed", "input": "input"})]
        parsed = parse(encode(*rows))
        by_record = [{part.part_type: part for part in record.parts} for record in parsed.records]
        self.assertIn("diff text", by_record[1]["changes"].value)
        self.assertEqual(by_record[1]["stdout"].value, "applied")
        self.assertIn("image.png", by_record[2]["local_images"].value)
        self.assertIsNone(by_record[2]["images"].value)
        self.assertIsNone(by_record[2]["audio"].value)
        self.assertEqual(by_record[3]["namespace"].value, "tools")
        self.assertEqual(by_record[4]["status"].value, "completed")

    def test_summary_search_and_settings_columns_apply_existing_redaction(self):
        secret = "sk-proj-synthetic-secret"
        settings = {"model": "model", "collaboration_mode": {"settings": {"developer_instructions": "private instructions"}}}
        parsed = parse(encode(metadata("redaction"), envelope("compacted", {"message": secret}),
            envelope("event_msg", {"type": "web_search_end", "query": secret,
                "action": {"type": "search", "query": "nested query"}, "results": [{"snippet": secret, "title": secret}]}),
            envelope("event_msg", {"type": "thread_settings_applied", "thread_settings": settings}),
            envelope("event_msg", {"type": "thread_goal_updated", "goal": {"objective": secret}})))
        self.assertIsNone(parsed.records[1].children["compaction"]["summary_message"])
        search = parsed.records[2].children["web_search"]
        self.assertIsNone(search["query"])
        self.assertIsNone(search["results"][0]["snippet"])
        self.assertNotIn("private instructions", parsed.columns["thread_settings"])
        self.assertIsNone(parsed.columns["thread_goal"])
        parts = {part.part_type: part for part in parsed.records[2].parts}
        self.assertIn("nested query", parts["action"].value)
        self.assertEqual(parts["query"].value_sha256, hashlib.sha256(secret.encode()).hexdigest())

    def test_native_usage_and_encrypted_compaction_keep_distinct_scopes(self):
        usage = {"input_tokens": 10, "output_tokens": 3, "cached_input_tokens": 2,
                 "cache_write_input_tokens": 1, "reasoning_output_tokens": 1, "total_tokens": 13}
        rows = [metadata("native-usage"), envelope("token_usage_record", {
            "turn_id": "turn", "root_turn_id": "root", "thread_id": "thread", "session_id": "root-session",
            "response_id": "response", "usage": usage, "thread_token_usage": {"input_tokens": 200},
            "turn_token_usage": {"input_tokens": 20}}), envelope("response_item", {
                "type": "compaction", "id": "compaction", "encrypted_content": "encrypted compaction"})]
        self.register("codex", "native-usage.jsonl", *rows)
        families = [row[0] for row in self.fixture.execute("SELECT kaizen_family FROM codex_session_record ORDER BY line")]
        self.assertEqual(families, ["session_meta", "token_usage", "compaction"])
        counters = self.fixture.execute("SELECT input_tokens,last_input_tokens FROM codex_session_token_usage").fetchone()
        self.assertEqual(counters, (10, None))
        values = {part.part_type: part.value for record in parse(encode(*rows)).records for part in record.parts}
        self.assertEqual(json.loads(values["thread_token_usage"]), {"input_tokens": 200})
        self.assertEqual(json.loads(values["turn_token_usage"]), {"input_tokens": 20})
        self.assertIsNone(values["encrypted_content"])

    def test_live_completed_item_types_keep_explicit_fields_and_hidden_bodies(self):
        items = [("AgentMessage", "model_message", {"text": "visible agent", "phase": "final_answer"}),
                 ("UserMessage", "human_input", {"content": [{"type": "text", "text": "visible user"}]}),
                 ("Reasoning", "reasoning", {"summary_text": ["private reasoning"], "raw_content": ["private raw"]}),
                 ("CommandExecution", "tool_result", {"command": ["command"], "aggregated_output": "output", "exit_code": 0}),
                 ("FileChange", "file_effect", {"changes": {"file.py": {"type": "update"}}, "stdout": "applied"}),
                 ("WebSearch", "web_access", {"query": "query", "action": {"type": "search", "query": "nested"}}),
                 ("ImageView", "tool_result", {"path": "image.png"}),
                 ("CollabAgentToolCall", "subagent", {"sender_thread_id": "sender", "receiver_thread_ids": ["receiver"]}),
                 ("SubAgentActivity", "subagent", {"agent_thread_id": "agent", "agent_path": "agent/path", "kind": "started"}),
                 ("ContextCompaction", "compaction", {}),
                 ("Extension", "system_event", {"kind": "image_gen.generation", "result": "private image", "savedPath": "saved.png"})]
        rows = [metadata("items")] + [envelope("event_msg", {"type": "item_completed", "item": {
            "type": kind, "id": str(index), **fields}}) for index, (kind, _, fields) in enumerate(items)]
        self.register("codex", "items.jsonl", *rows)
        parsed = parse(encode(*rows))
        self.assertEqual([record.kaizen_family for record in parsed.records[1:]], [family for _, family, _ in items])
        values = " ".join(part.value or "" for record in parsed.records for part in record.parts)
        for expected in ("visible agent", "visible user", "output", "file.py", "query", "image.png", "receiver", "saved.png"):
            self.assertIn(expected, values)
        for excluded in ("private reasoning", "private raw", "private image"):
            self.assertNotIn(excluded, values)

    def test_compaction_context_and_world_instruction_variants_remain_bounded(self):
        parsed = parse(encode(metadata("history", parent_thread_id="direct", source={
            "subagent": {"thread_spawn": {"parent_thread_id": "nested"}}}), envelope("compacted", {
            "message": "summary", "compaction_response_id": "response", "retained_context": {"count": 2},
            "guardian_history": [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": "retained"}]},
                                 {"type": "reasoning", "encrypted_content": "hidden history", "summary": ["hidden summary"]},
                                 {"type": "function_call", "name": "run", "namespace": "tool_namespace", "arguments": "{}"}],
            "replacement_history": [{"type": "compaction", "encrypted_content": "hidden replacement"}],
            "latest_token_usage_record": {"usage": {"input_tokens": 5}, "turn_id": "turn"}}),
            envelope("world_state", {"state": {"model": "model", "context_window_guidance": "private guidance",
                "collaboration_mode": {"mode": "default", "model": "model", "instructions": "private collaboration"},
                "permissions": {"instructions": "private permission", "approved_command_prefixes": [["cmd"]]},
                "managed_developer_instructions": {}, "multi_agent_mode": {"mode": "on"},
                "multi_agent_usage_hint": "private hint", "persistent_mode": {}, "orchestrator_skills": {"enabled": True},
                "personality": {"model": "model", "personality": "plain"}}})))
        self.assertEqual(parsed.columns["parent_thread_id"], "nested")
        values = " ".join(part.value or "" for record in parsed.records for part in record.parts)
        self.assertIn("retained", values)
        self.assertIn("tool_namespace", values)
        self.assertIn("cmd", values)
        for excluded in ("hidden history", "hidden summary", "hidden replacement", "private guidance",
                         "private collaboration", "private permission", "private hint"):
            self.assertNotIn(excluded, values)
        hashes = {part.value_sha256 for record in parsed.records for part in record.parts}
        self.assertIn(hashlib.sha256(b"hidden history").hexdigest(), hashes)
        guardian_metadata = [json.loads(part.value) for part in parsed.records[1].parts
                             if part.part_type == "guardian_history_metadata"]
        self.assertEqual(guardian_metadata[1]["source_index"], 1)
        self.assertEqual(guardian_metadata[1]["type"], "reasoning")

    def test_nested_context_honors_media_and_reasoning_exclusions(self):
        metadata_value = {"cwd": "safe workspace", "developer_instructions": "private developer",
                          "encrypted_content": "private reasoning", "preview": {"type": "image", "data": "private media"}}
        parsed = parse(encode(metadata("nested-context"), envelope("world_state", {
            "state": {"environments": {"environments": {"local": metadata_value}}}})))
        stored = next(part for part in parsed.records[1].parts if part.part_type == "environments")
        self.assertIn("safe workspace", stored.value)
        for excluded in ("private developer", "private reasoning", "private media"):
            self.assertNotIn(excluded, stored.value)
        original = json.dumps({"local": metadata_value}, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        self.assertEqual(stored.value_sha256, hashlib.sha256(original.encode()).hexdigest())


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "subjects": ["kaizen_components.session_import.codex.parser",
        "kaizen_components.session_import.codex.payloads", "kaizen_components.session_import.codex.writer",
        "kaizen_components.session_import.codex.schema", "kaizen_components.session_import.codex.metadata",
        "kaizen_components.session_import.codex.context", "kaizen_components.session_import.codex.items",
        "kaizen_components.session_import.codex.history"], "effect": "database",
}


if __name__ == "__main__":
    unittest.main()
