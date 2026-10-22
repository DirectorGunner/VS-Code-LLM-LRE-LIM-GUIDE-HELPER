"""Synthetic Codex identity, relationships, content, and compaction regressions."""

import json
import hashlib
import unittest
from unittest.mock import patch

from import_fixture import ImportCase, encode
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import utc_text_hash
from kaizen_components.session_import import imports, writer_support
from kaizen_components.session_import.parsed import sha256_text
from kaizen_components.session_import.codex.parser import parse


def envelope(kind, payload):
    return {"type": kind, "timestamp": "2026-09-16T00:00:00Z", "payload": payload}


def metadata(identity, **values):
    return envelope("session_meta", {"id": identity, **values})


def message(text, role="assistant"):
    return envelope("response_item", {"type": "message", "role": role,
                                     "content": [{"type": "output_text", "text": text}]})


class CodexImportChecks(ImportCase):
    def register(self, name, *rows):
        return super().register("codex", name, *rows)

    def replay(self, result):
        return imports.reconcile_sessions({"by_session_id": result["session_id"],
                                           "provider": "codex"})

    def test_child_identity_and_latest_own_metadata_in_both_orders(self):
        for order in (0, 1):
            root, child = f"root-{order}", f"child-{order}"
            root_rows = [metadata(root, source="cli")]
            source = {"subagent": {"thread_spawn": {"parent_thread_id": root, "depth": 1}}}
            child_rows = [metadata(child, session_id=root, source=source, cwd="initial"),
                          metadata(root, source="foreign", cwd="foreign"),
                          metadata(child, cwd="latest", source=None)]
            rows = [(root, root_rows), (child, child_rows)]
            for name, content in rows[::1 if order == 0 else -1]:
                self.register(name + ".jsonl", *content)
            stored = self.fixture.execute(
                "SELECT native_session_id, root_session_id, parent_thread_id, cwd, source "
                "FROM codex_agent_sessions WHERE native_session_id = ?", (child,)).fetchone()
            self.assertEqual(stored[:4], (child, root, root, "latest"))
            self.assertEqual(json.loads(stored[4]), source)

    def test_missing_complete_identity_is_deferred(self):
        path = str(self.root / "rollout-incomplete.jsonl")
        self.sources[path] = b'{"type":"session_meta","payload":{"id":"unfinished'
        with self.assertRaises(KaizenDenied) as denied:
            imports.register_session({"provider": "codex", "source_path": path})
        self.assertEqual(denied.exception.code, "DENIED_IMPORT_SESSION_IDENTITY_MISSING")
        self.assertEqual(self.fixture.execute("SELECT COUNT(*) FROM codex_agent_sessions").fetchone()[0], 0)

    def test_source_bounds_keep_valid_json_and_string_values(self):
        oversized = {"subagent": {"thread_spawn": {"parent_thread_id": "parent", "extra": "x" * 18000}}}
        parsed = parse(encode(metadata("bounded", source=oversized)))
        source = json.loads(parsed.columns["source"])
        self.assertTrue(source["truncated"])
        self.assertEqual(len(source["sha256"]), 64)
        self.assertEqual(parsed.columns["parent_thread_id"], "parent")
        result = self.register("string.jsonl", metadata("string", source="vscode"))
        self.assertEqual(self.fixture.execute(
            "SELECT source FROM codex_agent_sessions WHERE id=?", (result["session_id"],)).fetchone()[0], "vscode")

    def test_replay_and_growth_preserve_sealed_state(self):
        result = self.register("sealed.jsonl", metadata("sealed"))
        writer_support.update_row(self.fixture, "codex_agent_sessions", result["session_id"], {"state": "sealed"})
        self.fixture.db.commit()
        self.replay(result)
        self.sources[str(self.root / "sealed.jsonl")] += encode(message("new text"))
        self.replay(result)
        self.assertEqual(self.fixture.execute(
            "SELECT state FROM codex_agent_sessions WHERE id=?", (result["session_id"],)).fetchone()[0], "sealed")

    def test_agent_message_uses_the_supplied_message_field(self):
        parsed = parse(encode(metadata("message-field"),
                              envelope("event_msg", {"type": "agent_message", "message": "displayed answer"})))
        self.assertEqual(parsed.records[1].parts[0].value, "displayed answer")
        self.assertEqual(parsed.records[1].columns["role"], "assistant")

    def test_empty_instructions_are_a_non_null_metadata_update(self):
        parsed = parse(encode(metadata("instructions", instructions="initial"),
                              metadata("instructions", instructions=""),
                              metadata("foreign", instructions="foreign")))
        self.assertEqual(parsed.columns["base_instructions_sha256"], sha256_text(""))

    def test_growing_turns_and_sessions_have_current_hashes(self):
        rows = [metadata("hashes", source="cli"),
                envelope("turn_context", {"turn_id": "turn", "model": "model-a"}),
                envelope("event_msg", {"type": "task_started", "turn_id": "turn"})]
        result = self.register("hashes.jsonl", *rows)
        self.sources[str(self.root / "hashes.jsonl")] += encode(
            metadata("hashes", cwd="new cwd"),
            envelope("event_msg", {"type": "task_complete", "turn_id": "turn", "duration_ms": 10}))
        self.replay(result)
        for table in ("codex_agent_sessions", "codex_session_turn"):
            cursor = self.fixture.execute(f"SELECT * FROM {table}")
            names = [column[0] for column in cursor.description]
            stored = dict(zip(names, cursor.fetchone()))
            digest = utc_text_hash({key: value for key, value in stored.items()
                                    if key not in {"content_hash", "machine_id_hash", "creator_kind", "model_execution_id"}})
            self.assertEqual(stored["content_hash"], digest)

    def test_source_occurrences_and_activity_have_record_links(self):
        rows = [metadata("events"),
                envelope("inter_agent_communication_metadata", {"trigger_turn": "turn-a"}),
                envelope("inter_agent_communication_metadata", {"trigger_turn": "turn-a"}),
                envelope("inter_agent_communication_metadata", {"trigger_turn": "turn-b"}),
                envelope("event_msg", {"type": "sub_agent_activity", "event_id": "activity",
                                        "agent_thread_id": "child", "kind": "completed"}),
                envelope("inter_agent_communication_metadata", {})]
        result = self.register("events.jsonl", *rows)
        query = ("SELECT a.source_line, a.trigger_turn, a.event_id, r.line "
                 "FROM codex_session_subagent a JOIN codex_session_record r ON r.id=a.record_id "
                 "ORDER BY a.source_line")
        expected = [(2, "turn-a", None, 2), (3, "turn-a", None, 3),
                    (4, "turn-b", None, 4), (5, None, "activity", 5)]
        self.assertEqual(self.fixture.execute(query).fetchall(), expected)
        self.replay(result)
        self.assertEqual(self.fixture.execute(query).fetchall(), expected)

    def test_compactions_use_earlier_role_compatible_full_hashes(self):
        long_text = "q" * 18000
        history = [{"role": "assistant", "content": [{"type": "output_text", "text": text}]}
                   for text in ("same", "later only", long_text)]
        content = [message("same", "user"), message("same"), message("same"),
                   message(long_text), envelope("compacted", {"replacement_history": history})]
        counter = iter(range(10000, 0, -1))
        with patch.object(writer_support, "new_id", lambda prefix: f"{prefix}_{next(counter):05d}"):
            whole = self.register("whole.jsonl", metadata("whole"), *content, message("later only"))
            split = self.register("split.jsonl", metadata("split"), *content)
            self.sources[str(self.root / "split.jsonl")] += encode(message("later only"))
            self.replay(split)
        query = ("SELECT m.message_index, r.line, m.value, m.truncated "
                 "FROM codex_session_compaction_message m "
                 "JOIN codex_session_compaction c ON c.id=m.compaction_id "
                 "JOIN codex_session_record owner ON owner.id=c.record_id "
                 "LEFT JOIN codex_session_record r ON r.id=m.codex_session_record_id "
                 "WHERE owner.codex_session_id=? ORDER BY m.message_index")
        expected = [(0, 3, None, 0), (1, None, "later only", 0), (2, 5, None, 1)]
        for result in (whole, split):
            self.assertEqual(self.fixture.execute(query, (result["session_id"],)).fetchall(), expected)

    def test_roles_and_known_payloads_are_searchable_without_bodies(self):
        rows = [metadata("payloads"), *(message("role text", role)
                 for role in ("user", "assistant", "system", "developer")),
                envelope("response_item", {"type": "web_search_call", "action": {"query": "web needle"}}),
                envelope("response_item", {"type": "tool_search_call", "call_id": "find",
                                             "arguments": {"query": "tool needle", "limit": 3}}),
                envelope("response_item", {"type": "tool_search_output", "call_id": "find",
                                             "tools": [{"name": "found tool"}]}),
                envelope("event_msg", {"type": "mcp_tool_call_end", "call_id": "mcp",
                                        "invocation": {"server": "server", "tool": "tool"},
                                        "result": {"Ok": {"content": [
                                            {"type": "text", "text": "mcp needle"},
                                            {"type": "image", "data": "private image body"}]}}}),
                envelope("response_item", {"type": "image_generation_call", "id": "image",
                                             "result": "private generated body",
                                             "revised_prompt": "prompt needle", "status": "completed"}),
                envelope("event_msg", {"type": "image_generation_end", "call_id": "image",
                                        "result": "private second body", "saved_path": "image.png"}),
                envelope("response_item", {"type": "reasoning", "summary": [
                    {"type": "reasoning", "text": "private reasoning"}]}),
                envelope("event_msg", {"type": "future_kind", "text": "unknown content"})]
        parsed = parse(encode(*rows))
        self.assertEqual([row.kaizen_family for row in parsed.records[1:5]],
                         ["human_input", "model_message", "system_event", "system_event"])
        self.assertEqual([row.kaizen_family for row in parsed.records[5:11]],
                         ["web_access", "tool_call", "tool_result", "tool_result", "tool_call", "tool_result"])
        values = "\n".join(part.value or "" for row in parsed.records for part in row.parts)
        for text in ("web needle", "tool needle", "found tool", "mcp needle", "prompt needle", "image.png"):
            self.assertIn(text, values)
        for text in ("private image body", "private generated body", "private second body", "private reasoning"):
            self.assertNotIn(text, values)
        self.assertTrue(any("future_kind" in finding for finding in parsed.findings))
        self.assertIsNone(parsed.records[5].columns.get("call_id"))
        self.assertTrue(any(part.value is None and part.value_bytes for part in parsed.records[9].parts))

    def test_payload_bounds_redaction_and_multiblock_hashes(self):
        blocks = [{"type": "output_text", "text": "first"}, {"type": "output_text", "text": "second"}]
        rows = [metadata("boundaries"), envelope("response_item", {"type": "message", "role": "assistant", "content": blocks}),
                envelope("compacted", {"replacement_history": [{"role": "assistant", "content": blocks}]}),
                envelope("response_item", {"type": "tool_search_call", "arguments": {"query": "x" * 18000}}),
                envelope("response_item", {"type": "tool_search_output", "tools": [{"name": "sk-proj-synthetic"}]}),
                envelope("response_item", {"type": "message", "role": "user", "content": [
                    {"type": "input_image", "image_url": "data:image/png;base64,synthetic image body"}]})]
        parsed = parse(encode(*rows))
        self.assertTrue(parsed.records[3].parts[0].truncated)
        self.assertLessEqual(len(parsed.records[3].parts[0].value.encode("utf-8")), 16384)
        self.assertIsNone(parsed.records[4].parts[0].value)
        self.assertIsNone(parsed.records[5].parts[0].value)
        result = self.register("boundaries.jsonl", *rows)
        row = self.fixture.execute(
            "SELECT m.codex_session_record_id FROM codex_session_compaction_message m").fetchone()
        line = self.fixture.execute("SELECT line FROM codex_session_record WHERE id=?", row).fetchone()[0]
        self.assertEqual(line, 2)
        self.replay(result)

    def test_filtered_payload_hashes_cover_the_complete_original(self):
        payload = {"Ok": {"content": [{"type": "text", "text": "safe text"},
                                      {"type": "image", "data": "private image bytes"}]}}
        source = {"image": {"type": "image", "data": "private source bytes"}, "extra": "x" * 18000}
        parsed = parse(encode(metadata("source-hashes", source=source),
                              envelope("event_msg", {"type": "mcp_tool_call_end", "result": payload})))
        stored = next(part for part in parsed.records[1].parts if part.part_type == "result")
        original = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        self.assertEqual(stored.value_sha256, hashlib.sha256(original).hexdigest())
        self.assertEqual(stored.value_bytes, len(original))
        self.assertIn("safe text", stored.value)
        self.assertNotIn("private image bytes", stored.value)
        metadata_digest = json.loads(parsed.columns["source"])
        original_source = json.dumps(source, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        self.assertEqual(metadata_digest["sha256"], hashlib.sha256(original_source).hexdigest())
        self.assertEqual(metadata_digest["bytes"], len(original_source))
        payload["Ok"]["content"][1]["data"] = "sk-proj-synthetic-secret"
        parsed = parse(encode(metadata("redacted"),
                              envelope("event_msg", {"type": "mcp_tool_call_end", "result": payload})))
        self.assertIsNone(next(part for part in parsed.records[1].parts if part.part_type == "result").value)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": ["kaizen_components.session_import.codex.parser",
                 "kaizen_components.session_import.codex.payloads",
                 "kaizen_components.session_import.codex.writer",
                 "kaizen_components.session_import.codex.schema"],
    "effect": "database",
}


if __name__ == "__main__":
    unittest.main(verbosity=2)
