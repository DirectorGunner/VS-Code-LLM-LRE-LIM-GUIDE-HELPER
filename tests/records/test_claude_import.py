"""Claude transcript identity, incremental projection, and searchable event preservation."""

import unittest
import json
import hashlib

from import_fixture import ImportCase, encode
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import utc_text_hash
from kaizen_components.session_import.claude_code import parse
from kaizen_components.session_import import imports, session_reads


def message(session="parent", agent=None, text="hello"):
    row = {"type": "user", "sessionId": session, "uuid": "message-id",
           "timestamp": "2026-09-16T00:00:00Z", "message": {"content": text}}
    if agent is not None:
        row["agentId"] = agent
    return row


def started(agent="worker", line_key="run"):
    return {"type": "started", "key": line_key, "agentId": agent}


def result(*claims, agent="worker", line_key="run"):
    return {"type": "result", "key": line_key, "agentId": agent,
            "result": {"findings": [{"claim": claim} for claim in claims]}}


class ClaudeImportChecks(ImportCase):
    def rows(self, table, columns, order="id"):
        return self.fixture.execute(f"SELECT {columns} FROM {table} ORDER BY {order}").fetchall()

    def reconcile(self, registered):
        return imports.reconcile_sessions({"by_session_id": registered["session_id"],
                                          "provider": "claude"})

    def test_parent_and_agent_remain_distinct_in_both_orders(self):
        for index, child_first in enumerate((False, True)):
            parent = f"parent-{index}"
            tasks = [(f"{parent}.jsonl", message(parent)),
                     (f"agent-child-{index}.jsonl", message(parent, f"child-{index}"))]
            if child_first:
                tasks.reverse()
            imported = [self.register("claude", name, row) for name, row in tasks]
            self.assertEqual(len({entry["session_id"] for entry in imported}), 2)
        self.assertEqual(self.count("claude_agent_sessions"), 4)
        relations = self.rows("claude_agent_sessions", "parent_session_id, agent_id")
        self.assertCountEqual(relations, [(None, None), ("parent-0", "child-0"),
                                          (None, None), ("parent-1", "child-1")])

    def test_incomplete_agent_has_no_provisional_identity(self):
        path = self.path("agent-worker.jsonl")
        self.sources[path] = b'{"type":"user","sessionId":"parent'
        with self.assertRaises(KaizenDenied):
            imports.register_session({"provider": "claude", "source_path": path})
        self.assertEqual(self.count("claude_agent_sessions"), 0)
        saved = self.register("claude", "agent-worker.jsonl", message(agent="worker"))
        self.reconcile(saved)
        self.assertEqual(self.count("claude_agent_sessions"), 1)

    def test_replay_preserves_sealed_session_state(self):
        saved = self.register("claude", "parent.jsonl", message())
        self.fixture.execute("UPDATE claude_agent_sessions SET state = 'sealed' WHERE id = ?",
                             (saved["session_id"],))
        self.fixture.db.commit()
        self.reconcile(saved)
        self.assertEqual(self.rows("claude_agent_sessions", "state"), [("sealed",)])

    def test_agent_identity_waits_for_parent_evidence(self):
        row = message(agent="worker")
        del row["sessionId"]
        self.assertEqual(parse(encode(row), self.path("agent-worker.jsonl")).native_session_id, "")

    def test_explicit_sidechain_payload_identifies_renamed_agent(self):
        row = {**message(agent="worker"), "isSidechain": True}
        parsed = parse(encode(row), self.path("copied-transcript.jsonl"))
        self.assertEqual(parsed.native_session_id, "parent/agent/worker")
        self.assertEqual(parsed.columns["parent_session_id"], "parent")
        self.assertEqual(parsed.columns["agent_id"], "worker")

    def test_mixed_sidechain_payload_does_not_relabel_parent(self):
        side = {**message(agent="worker"), "isSidechain": True}
        parsed = parse(encode(message(), side), self.path("parent.jsonl"))
        self.assertEqual(parsed.native_session_id, "parent")
        self.assertIsNone(parsed.columns["agent_id"])

    def test_root_filename_overrides_a_sidechain_only_prefix(self):
        row = {**message(agent="worker"), "isSidechain": True}
        parsed = parse(encode(row), self.path("parent.jsonl"))
        self.assertEqual(parsed.native_session_id, "parent")

    def test_agent_id_without_sidechain_or_root_path_defers_identity(self):
        parsed = parse(encode(message(agent="worker")), self.path("copied-transcript.jsonl"))
        self.assertEqual(parsed.native_session_id, "")

    def test_hierarchical_journals_use_parent_and_run_identity(self):
        parent = "6ba7b810-9dad-41d1-80b4-00c04fd430c8"
        paths = [f"project/{parent}/subagents/workflows/{run}/journal.jsonl"
                 for run in ("first", "second")]
        saved = [self.register("claude", name, started()) for name in paths]
        self.assertNotEqual(saved[0]["native_session_id"], saved[1]["native_session_id"])
        self.assertEqual(self.rows("claude_agent_sessions", "parent_session_id"),
                         [(parent,), (parent,)])

    def test_flat_journals_use_full_source_path(self):
        saved = [self.register("claude", f"{folder}/journal.jsonl", started())
                 for folder in ("first", "second")]
        self.assertNotEqual(saved[0]["native_session_id"], saved[1]["native_session_id"])
        self.assertTrue(all(entry["native_session_id"].startswith("journal/") for entry in saved))
        self.reconcile(saved[0])
        self.assertEqual(self.count("claude_agent_sessions"), 2)

    def test_history_does_not_supply_transcript_identity(self):
        row = {"display": "text", "sessionId": "parent", "timestamp": 1}
        self.assertEqual(parse(encode(row), self.path("history.jsonl")).native_session_id, "")

    def test_result_arriving_after_started_retains_outputs(self):
        saved = self.register("claude", "journal.jsonl", started())
        self.replace("journal.jsonl", started(), result("late output"))
        self.reconcile(saved)
        self.assertEqual(self.rows("claude_session_subagent_output", "claim"), [("late output",)])
        self.reconcile(saved)
        self.assertEqual(self.count("claude_session_subagent_output"), 1)

    def test_repeated_key_replaces_metadata_and_shrinks_output_set(self):
        initial = (started(), result("old", "obsolete"))
        saved = self.register("claude", "journal.jsonl", *initial)
        complete = (*initial, started(agent="replacement"), result("new", agent="replacement"))
        self.replace("journal.jsonl", *complete)
        self.reconcile(saved)
        self.assertEqual(self.rows("claude_session_subagent", "agent_id, started_line, result_line"),
                         [("replacement", 3, 4)])
        self.assertEqual(self.rows("claude_session_subagent_output", "output_index, claim"), [(0, "new")])
        before = self.rows("claude_session_subagent_output", "id, content_hash")
        self.reconcile(saved)
        self.assertEqual(self.rows("claude_session_subagent_output", "id, content_hash"), before)

    def test_empty_latest_result_removes_old_outputs(self):
        initial = (started(), result("old"))
        saved = self.register("claude", "journal.jsonl", *initial)
        self.replace("journal.jsonl", *initial, result())
        self.reconcile(saved)
        self.assertEqual(self.count("claude_session_subagent_output"), 0)

    def test_whole_and_split_journals_have_equal_final_projections(self):
        initial = (started(), result("old", "obsolete"))
        complete = (*initial, started(agent="replacement"), result("new", agent="replacement"))
        whole = self.register("claude", "whole/journal.jsonl", *complete)
        split = self.register("claude", "split/journal.jsonl", *initial)
        self.replace("split/journal.jsonl", *complete)
        self.reconcile(split)

        def projection(saved):
            return self.fixture.execute(
                "SELECT s.agent_id, s.run_key, s.started_line, s.result_line, s.returned, "
                "s.output_shape, o.output_kind, o.output_index, o.claim "
                "FROM claude_session_subagent s JOIN claude_session_subagent_output o "
                "ON o.subagent_id = s.id WHERE s.claude_session_id = ? "
                "ORDER BY s.run_key, o.output_kind, o.output_index", (saved["session_id"],)).fetchall()

        self.assertEqual(projection(whole), projection(split))

    def test_projection_hashes_match_after_metadata_and_output_changes(self):
        initial = (started(), result("old", "obsolete"))
        saved = self.register("claude", "journal.jsonl", *initial)
        self.replace("journal.jsonl", *initial, started(agent="replacement"),
                     result("new", agent="replacement"))
        self.reconcile(saved)
        for table in ("claude_agent_sessions", "claude_session_subagent",
                      "claude_session_subagent_output"):
            cursor = self.fixture.execute(f"SELECT * FROM {table}")
            columns = [column[0] for column in cursor.description]
            for values in cursor.fetchall():
                row = dict(zip(columns, values))
                hashed = {key: value for key, value in row.items() if key not in
                          ("content_hash", "model_execution_id", "machine_id_hash", "creator_kind")}
                self.assertEqual(row["content_hash"], utc_text_hash(hashed), table)

    def test_plain_text_latest_result_replaces_structured_projection(self):
        row = result("unused")
        row["result"] = "finished without structured output"
        parsed = parse(encode(started(), result("old"), row), self.path("journal.jsonl"))
        outputs = parsed.children["subagent"][0]["outputs"]
        self.assertEqual(len(outputs), 1)
        self.assertEqual(json.loads(outputs[0]["body"]), row["result"])
        self.assertEqual(parsed.children["subagent"][0]["output_shape"], "string")

    def test_queue_occurrences_preserve_equal_time_and_identical_content(self):
        queue = {"type": "queue-operation", "sessionId": "parent", "operation": "enqueue",
                 "timestamp": "2026-09-16T00:00:00Z", "content": "first"}
        other = {**queue, "content": "second"}
        saved = self.register("claude", "parent.jsonl", queue, other, queue)
        self.assertEqual(self.count("claude_session_queue_event"), 3)
        self.assertEqual(self.rows("claude_session_queue_event", "source_line", "source_line"),
                         [(1,), (2,), (3,)])
        locators = self.rows("claude_session_queue_event", "byte_start, byte_length", "source_line")
        encoded = [encode(row).rstrip(b"\n") for row in (queue, other, queue)]
        expected = [(0, len(encoded[0])), (len(encoded[0]) + 1, len(encoded[1])),
                    (len(encoded[0]) + len(encoded[1]) + 2, len(encoded[2]))]
        self.assertEqual(locators, expected)
        self.reconcile(saved)
        self.assertEqual(self.count("claude_session_queue_event"), 3)

    def test_latch_and_agent_name_are_searchable_and_replay_safe(self):
        latch = {"type": "atis-latch", "sessionId": "parent", "atis": "latch needle"}
        name = {"type": "agent-name", "sessionId": "parent", "agentName": "named needle"}
        saved = self.register("claude", "parent.jsonl", latch, name)
        self.assertEqual(self.rows("claude_session_record", "kaizen_family", "line"),
                         [("system_event",), ("session_meta",)])
        found = session_reads.search_provider_sessions({"search_text": "needle", "provider": "claude"})
        self.assertEqual(found["count"], 2)
        self.reconcile(saved)
        self.assertEqual(self.count("claude_session_record_part"), 2)

    def test_event_values_obey_bounds_and_redaction(self):
        rows = ({"type": "atis-latch", "sessionId": "parent", "atis": "x" * 20000},
                {"type": "agent-name", "sessionId": "parent", "agentName": "sk-ant-secret"})
        parsed = parse(encode(*rows), self.path("parent.jsonl"))
        self.assertEqual(len(parsed.records), 2)
        long_part, secret_part = [record.parts[0] for record in parsed.records]
        self.assertEqual(long_part.value_bytes, 20000)
        self.assertTrue(long_part.truncated)
        self.assertLessEqual(len(long_part.value.encode("utf-8")), 16384)
        self.assertIsNone(secret_part.value)
        self.assertEqual(len(secret_part.value_sha256), 64)

    def test_result_text_is_bounded_redacted_and_source_hashed(self):
        element = {"claim": "sk-ant-secret", "summary": "é" * 20000, "line": 42,
                   "extra": "sk-proj-hidden", "reasoning": "hidden reasoning body",
                   "nested": {"image": {"data": "encoded image body"}},
                   "evidence": {"reasoning": "nested reasoning body"}}
        row = result()
        row["result"] = {"findings": [element]}
        saved = self.register("claude", "journal.jsonl", started(), row)
        cursor = self.fixture.execute("SELECT * FROM claude_session_subagent_output")
        stored = dict(zip((column[0] for column in cursor.description), cursor.fetchone()))
        self.assertIsNone(stored["claim"])
        self.assertIsNone(stored["evidence"])
        self.assertEqual(stored["line"], 42)
        self.assertLessEqual(len(stored["summary"]), 4000)
        visible = json.dumps(stored, ensure_ascii=False)
        for forbidden in ("sk-ant-", "sk-proj-", "hidden reasoning body", "encoded image body",
                          "nested reasoning body"):
            self.assertNotIn(forbidden, visible)
        self.assertEqual(len(stored["value_sha256"]), 64)
        source = json.dumps(element, ensure_ascii=False, sort_keys=True,
                            separators=(",", ":")).encode("utf-8")
        self.assertEqual(stored["value_sha256"], hashlib.sha256(source).hexdigest())
        self.assertEqual(stored["value_bytes"], len(source))
        self.assertEqual(stored["truncated"], 1)
        self.reconcile(saved)
        self.assertEqual(self.count("claude_session_subagent_output"), 1)

    def test_result_part_types_suppress_reasoning_and_image_bodies(self):
        row = result()
        row["result"] = {"findings": [
            {"type": "thinking", "claim": "private thought", "text": "more thought"},
            {"type": "image", "summary": "encoded image", "data": "base64"},
            {"summary": "safe finding", "nested": {"text": "visible nested result"}},
        ]}
        self.register("claude", "journal.jsonl", started(), row)
        outputs = self.rows("claude_session_subagent_output", "claim, summary, body", "output_index")
        self.assertEqual(outputs[0], (None, None, None))
        self.assertEqual(outputs[1], (None, None, None))
        self.assertEqual(outputs[2], (None, "safe finding", '{"nested":{"text":"visible nested result"}}'))

    def test_direct_media_and_redacted_thought_parts_keep_only_hashes(self):
        blocks = [
            {"type": "image", "source": {"type": "base64", "data": "private image bytes"}},
            {"type": "document", "source": {"type": "text", "data": "private document body"}},
            {"type": "redacted_thinking", "data": "encrypted thought bytes"},
        ]
        row = message()
        row["message"] = {"content": blocks}
        self.register("claude", "parent.jsonl", row)
        stored = self.rows("claude_session_record_part", "value, value_sha256, value_bytes", "part_index")
        for block, (value, digest, size) in zip(blocks, stored):
            source = json.dumps(block, ensure_ascii=False, sort_keys=True,
                                separators=(",", ":")).encode("utf-8")
            self.assertIsNone(value)
            self.assertEqual(digest, hashlib.sha256(source).hexdigest())
            self.assertEqual(size, len(source))

    def test_nested_tool_result_preserves_text_and_omits_media_and_thought(self):
        content = [
            {"type": "text", "text": "safe tool text"},
            {"type": "image", "source": {"type": "base64", "data": "private image bytes"}},
            {"type": "thinking", "thinking": "private thought"},
            {"wrapper": {"type": "document", "source": {"data": "private document body"}}},
        ]
        row = message()
        row["message"] = {"content": [{"type": "tool_result", "tool_use_id": "call", "content": content}]}
        self.register("claude", "parent.jsonl", row)
        stored = self.rows("claude_session_record_part", "value, value_sha256, value_bytes")[0]
        self.assertIn("safe tool text", stored[0])
        for forbidden in ("private image bytes", "private thought", "private document body"):
            self.assertNotIn(forbidden, stored[0])
        source = json.dumps(content, ensure_ascii=False, sort_keys=True,
                            separators=(",", ":")).encode("utf-8")
        self.assertEqual(stored[1:], (hashlib.sha256(source).hexdigest(), len(source)))

    def test_structured_latch_value_omits_nested_media_and_thought(self):
        value = {"label": "safe latch", "nested": {"type": "image", "data": "private pixels"},
                 "thinking": "private thinking", "more": [{"type": "text", "text": "safe note"}]}
        parsed = parse(encode({"type": "atis-latch", "sessionId": "parent", "atis": value}),
                       self.path("parent.jsonl"))
        stored = parsed.records[0].parts[0]
        self.assertIn("safe latch", stored.value)
        self.assertIn("safe note", stored.value)
        self.assertNotIn("private", stored.value)
        source = json.dumps(value, ensure_ascii=False, sort_keys=True,
                            separators=(",", ":")).encode("utf-8")
        self.assertEqual(stored.value_sha256, hashlib.sha256(source).hexdigest())
        self.assertEqual(stored.value_bytes, len(source))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": ["kaizen_components.session_import.claude_code",
                 "kaizen_components.session_import.claude_code.content",
                 "kaizen_components.session_import.claude_code.identity",
                 "kaizen_components.session_import.claude_code.results",
                 "kaizen_components.session_import.claude_code.parser",
                 "kaizen_components.session_import.claude_code.writer",
                 "kaizen_components.session_import.claude_code.schema"],
    "effect": "database",
}


if __name__ == "__main__":
    unittest.main(verbosity=2)
