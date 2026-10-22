"""Observed Claude structural variants preserve explicit content and metadata projections."""

import hashlib
import json
import unittest

from import_fixture import ImportCase, encode
from kaizen_components.session_import import imports, session_reads
from kaizen_components.session_import.claude_code import parse


class ClaudeStructureChecks(ImportCase):
    def test_semantic_data_fields_do_not_retain_inline_image_bodies(self):
        from kaizen_components.session_import.claude_code.content import part

        value = {"data": "data:image/png;base64,SYNTHETIC_IMAGE_BODY", "count": 1}
        projected = part(0, "tool_result", value)
        self.assertEqual(json.loads(projected.value), {"count": 1})
        original = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        self.assertEqual(projected.value_sha256, hashlib.sha256(original.encode()).hexdigest())
        self.assertIsNone(part(0, "tool_result", value["data"]).value)

    def test_result_field_context_excludes_bodies_without_hiding_semantic_names(self):
        values = {"image_link": "data:image/png;base64,SYNTHETIC_IMAGE_BODY",
                  "encryptedContent": "private ciphertext", "signature": "private signature",
                  "redacted-thinking": "private thought", "document": "guide.md",
                  "data": {"count": 3}, "image": {"name": "plot.png", "width": 20},
                  "media": {"type": "image", "source": {"type": "base64", "data": "private pixels"}},
                  "empty": "", "null": None}
        saved = self.register("claude", "journal.jsonl", {"type": "result", "key": "run", "result": values})
        rows = self.fixture.execute(
            "SELECT output_kind, body, value_sha256 FROM claude_session_subagent_output").fetchall()
        outputs = {kind: (body, digest) for kind, body, digest in rows}
        for key in ("image_link", "encryptedContent", "signature", "redacted-thinking", "media"):
            self.assertIsNone(outputs[key][0], key)
        self.assertEqual(json.loads(outputs["document"][0]), "guide.md")
        self.assertEqual(json.loads(outputs["data"][0]), {"count": 3})
        self.assertEqual(json.loads(outputs["image"][0]), {"name": "plot.png", "width": 20})
        self.assertEqual(json.loads(outputs["empty"][0]), "")
        self.assertIsNone(json.loads(outputs["null"][0]))
        self.assertEqual(outputs["image_link"][1], hashlib.sha256(values["image_link"].encode()).hexdigest())
        self.assertEqual(outputs["encryptedContent"][1], hashlib.sha256(values["encryptedContent"].encode()).hexdigest())
        imports.reconcile_sessions({"by_session_id": saved["session_id"], "provider": "claude"})
        self.assertEqual(self.count("claude_session_subagent_output"), len(values))
        plain = parse(encode({"type": "result", "key": "plain", "result": values["image_link"]}),
                      self.path("plain/journal.jsonl"))
        self.assertIsNone(plain.children["subagent"][0]["outputs"][0]["body"])

    def test_system_top_level_content_is_searchable_and_source_hashed(self):
        for index, subtype in enumerate(("informational", "compact_boundary")):
            content = f"visible system notice {index}"
            row = {"type": "system", "subtype": subtype, "sessionId": f"parent-{index}",
                   "uuid": f"notice-{index}", "content": content,
                   "timestamp": "2026-09-17T00:00:00Z"}
            saved = self.register("claude", f"parent-{index}.jsonl", row)
            found = session_reads.search_provider_sessions({"search_text": content, "provider": "claude"})
            self.assertEqual(found["count"], 1)
            stored = self.fixture.execute(
                "SELECT p.part_type, p.value_sha256, p.value_bytes FROM claude_session_record_part p "
                "JOIN claude_session_record r ON r.id = p.record_id WHERE r.claude_session_id = ?",
                (saved["session_id"],)).fetchone()
            self.assertEqual(stored, ("system_content", hashlib.sha256(content.encode()).hexdigest(),
                                      len(content.encode())))
            imports.reconcile_sessions({"by_session_id": saved["session_id"], "provider": "claude"})
        self.assertEqual(self.count("claude_session_record_part"), 2)

    def test_system_top_level_content_keeps_existing_redaction_and_bounds(self):
        row = {"type": "system", "subtype": "informational", "sessionId": "parent",
               "uuid": "notice", "content": "sk-ant-private", "level": "info"}
        self.register("claude", "parent.jsonl", row)
        stored = self.fixture.execute("SELECT value, value_bytes FROM claude_session_record_part "
                                      "WHERE part_type = 'system_content'").fetchall()
        self.assertEqual(stored, [(None, len(row["content"]))])

    def test_frame_and_artifact_metadata_are_searchable_without_inferred_links(self):
        rows = [
            {"type": "frame-link", "artifactCount": 1, "frameUrl": "https://example.invalid/frame",
             "path": "note.md", "title": "frame title"},
            {"type": "artifact-comment-monitor", "v": 1, "artifacts": {
                "artifact-native": {"state": "open", "title": "monitor title", "writtenAtMs": 10}}},
            {"type": "artifact-autoreact-ledger", "v": 1, "accountUuid": "account-native",
             "artifacts": {"artifact-native": {"everBaselined": True, "savedAt": 11,
                                              "threads": [], "turnTimestamps": []}}},
        ]
        for row in rows:
            row["sessionId"] = "parent"
        saved = self.register("claude", "parent.jsonl", *rows)
        families = self.fixture.execute("SELECT kaizen_family FROM claude_session_record").fetchall()
        self.assertEqual(families, [("system_event",)] * 3)
        text = str(self.fixture.execute("SELECT part_type, value FROM claude_session_record_part").fetchall())
        for expected in ("frame title", "monitor title", "artifact-native", "everBaselined"):
            self.assertIn(expected, text)
        before = self.count("claude_session_record_part")
        imports.reconcile_sessions({"by_session_id": saved["session_id"], "provider": "claude"})
        self.assertEqual(self.count("claude_session_record_part"), before)

    def test_a_line_whose_type_is_not_text_is_skipped_with_a_finding(self):
        rows = [{"type": "frame-link", "sessionId": "parent", "title": "frame title"},
                {"type": ["artifact-comment-monitor"], "sessionId": "parent",
                 "artifacts": {"artifact-native": {"title": "monitor title"}}}]
        saved = self.register("claude", "parent.jsonl", *rows)
        self.assertEqual(self.count("claude_session_record"), 1)
        self.assertIn("line 2: type is not text, skipped", saved["findings"])
        text = str(self.fixture.execute("SELECT part_type, value FROM claude_session_record_part").fetchall())
        self.assertIn("frame title", text)
        self.assertNotIn("monitor title", text)

    def test_attachment_context_is_visible_and_source_file_bodies_are_hash_only(self):
        bodies = [
            {"type": "queued_command", "prompt": [{"type": "text", "text": "queued instruction"},
                {"type": "image", "source": {"type": "base64", "data": "private pixels"}}]},
            {"type": "hook_additional_context", "content": ["hook reminder"], "hookName": "on-stop"},
            {"type": "structured_output", "data": {"patches": [{"span_id": "span-one",
                                                                  "replacement_text": "visible patch"}]}},
            {"type": "file", "filename": "source.txt", "content": {"type": "text", "file": {
                "content": "private file body", "filePath": "source.txt", "numLines": 1}}},
            {"type": "invoked_skills", "skills": [{"name": "sample", "path": "skill.md",
                                                       "content": "private skill body"}]},
            {"type": "plan_file_reference", "planFilePath": "plan.md", "planContent": "private plan"},
        ]
        rows = [{"type": "attachment", "sessionId": "parent", "attachment": body} for body in bodies]
        self.register("claude", "parent.jsonl", *rows)
        text = str(self.fixture.execute("SELECT value FROM claude_session_record_part").fetchall())
        for expected in ("queued instruction", "hook reminder", "visible patch", "source.txt", "skill.md"):
            self.assertIn(expected, text)
        for forbidden in ("private pixels", "private file body", "private skill body", "private plan"):
            self.assertNotIn(forbidden, text)
        hashes = self.fixture.execute(
            "SELECT value_sha256, value_bytes FROM claude_session_record_part WHERE value IS NULL").fetchall()
        self.assertIn((hashlib.sha256(b"private plan").hexdigest(), len(b"private plan")), hashes)

    def test_semantic_data_document_and_images_keys_survive_media_filter(self):
        value = {"data": {"count": 3}, "document": "guide.md", "images": ["plot.png"],
                 "media": {"type": "image", "source": {"data": "private bytes"}},
                 "thinking": "private thought"}
        row = {"type": "assistant", "sessionId": "parent", "message": {"content": [
            {"type": "tool_use", "id": "call", "name": "inspect", "input": value}]}}
        built = parse(encode(row), self.path("parent.jsonl")).records[0].parts[0]
        retained = json.loads(built.value)
        self.assertEqual(retained, {"data": {"count": 3}, "document": "guide.md", "images": ["plot.png"]})

    def test_arbitrary_result_fields_nested_values_and_unsafe_names_are_bounded(self):
        result = {"counts": {"passed": 3, "data": {"items": [1, None, True]}},
                  "answer": "visible answer", "misc": [None, {"detail": "nested visible"}],
                  "private": {"type": "thinking", "thinking": "private thought"},
                  "media": {"type": "image", "data": "private image"},
                  "sk-ant-secret-key": "safe value", "long": "x" * 6000,
                  "control\u0001name": "safe second value"}
        self.register("claude", "journal.jsonl", {"type": "result", "key": "run", "result": result})
        rows = self.fixture.execute(
            "SELECT output_kind, output_index, body, value_sha256, value_bytes, truncated "
            "FROM claude_session_subagent_output ORDER BY output_kind, output_index").fetchall()
        by_kind = {(row[0], row[1]): row for row in rows}
        self.assertEqual(json.loads(by_kind[("counts", 0)][2])["data"], {"items": [1, None, True]})
        self.assertEqual(json.loads(by_kind[("answer", 0)][2]), "visible answer")
        self.assertIsNone(json.loads(by_kind[("misc", 0)][2]))
        self.assertIn("nested visible", by_kind[("misc", 1)][2])
        self.assertIsNone(by_kind[("private", 0)][2])
        self.assertIsNone(by_kind[("media", 0)][2])
        self.assertEqual(len(by_kind[("long", 0)][2]), 4000)
        self.assertEqual(by_kind[("long", 0)][4:], (6000, 1))
        for row in rows:
            self.assertNotIn("sk-ant-", row[0])
            self.assertNotIn("\u0001", row[0])
        self.assertEqual(len(rows), 9)
        self.assertNotIn("sk-ant-", self.fixture.execute(
            "SELECT output_shape FROM claude_session_subagent").fetchone()[0])

    def test_result_name_namespaces_and_scalar_types_survive_replay_and_plain_text(self):
        unsafe = "space key"
        collision = "field_" + hashlib.sha256(unsafe.encode()).hexdigest()
        values = {unsafe: "one", collision: "two", "integer": 1, "string": "1", "null": None,
                  "empty": "", "true": True, "reasoning": "private thought"}
        row = {"type": "result", "key": "run", "result": values}
        saved = self.register("claude", "journal.jsonl", row)
        kinds = self.fixture.execute("SELECT output_kind, body FROM claude_session_subagent_output").fetchall()
        self.assertEqual(len(kinds), len(values))
        bodies = dict(kinds)
        self.assertIsInstance(json.loads(bodies["integer"]), int)
        self.assertIsInstance(json.loads(bodies["string"]), str)
        self.assertIsNone(json.loads(bodies["null"]))
        self.assertEqual(json.loads(bodies["empty"]), "")
        self.assertIs(json.loads(bodies["true"]), True)
        self.assertIsNone(bodies["reasoning"])
        imports.reconcile_sessions({"by_session_id": saved["session_id"], "provider": "claude"})
        self.assertEqual(self.count("claude_session_subagent_output"), len(values))
        self.replace("journal.jsonl", row, {"type": "result", "key": "run", "result": "plain final reply"})
        imports.reconcile_sessions({"by_session_id": saved["session_id"], "provider": "claude"})
        outputs = self.fixture.execute("SELECT body, value_sha256 FROM claude_session_subagent_output").fetchall()
        self.assertEqual(len(outputs), 1)
        self.assertEqual(json.loads(outputs[0][0]), "plain final reply")
        self.assertEqual(outputs[0][1], hashlib.sha256(b"plain final reply").hexdigest())

    def test_message_metadata_and_tool_envelope_exclude_source_bodies(self):
        rows = [{"type": "assistant", "sessionId": "parent", "perTurnEffort": "high",
                 "apiErrorStatus": 429, "message": {"id": "message-native", "content": []}},
                {"type": "user", "sessionId": "parent", "sourceToolUseID": "call-native",
                 "toolUseResult": {"durationMs": 42, "status": "complete", "totalTokens": 100,
                                   "filePath": "visible.txt", "originalFile": "private original body",
                                   "file": {"filePath": "visible.txt", "content": "private file body"}},
                 "message": {"content": [{"type": "tool_result", "tool_use_id": "call-native",
                                           "content": "visible output", "is_error": True}]}}]
        self.register("claude", "parent.jsonl", *rows)
        self.assertEqual(self.fixture.execute("SELECT effort FROM claude_session_record "
                                             "WHERE native_type = 'assistant'").fetchall(), [("high",)])
        text = str(self.fixture.execute("SELECT part_type, value FROM claude_session_record_part").fetchall())
        for expected in ("42", "complete", "100", "visible.txt", "is_error", "429", "call-native"):
            self.assertIn(expected, text)
        self.assertNotIn("private original body", text)
        self.assertNotIn("private file body", text)

    def test_prompt_snapshot_and_unknown_attachment_retain_source_hash_without_body(self):
        bodies = [{"type": "prompt_snapshot", "cliPrefix": "visible prefix",
                   "systemPrompt": ["private base instruction"]},
                  {"type": "unrecognized-attachment", "content": "private unknown body"}]
        built = parse(encode(*[{"type": "attachment", "sessionId": "parent", "attachment": body}
                               for body in bodies]), self.path("parent.jsonl"))
        text = str([element.value for record in built.records for element in record.parts])
        self.assertIn("visible prefix", text)
        self.assertNotIn("private base instruction", text)
        self.assertNotIn("private unknown body", text)
        self.assertEqual(len(built.findings), 1)
        unknown = built.records[1].parts[-1]
        self.assertIsNone(unknown.value)
        self.assertEqual(unknown.value_bytes, len(json.dumps(bodies[1], sort_keys=True, separators=(",", ":"))))

    def test_queue_occurrences_search_and_session_metadata_redaction(self):
        first = {"type": "queue-operation", "sessionId": "parent", "operation": "enqueue",
                 "content": "literal 100%_queued", "reason": "visible queue reason"}
        saved = self.register("claude", "parent.jsonl", first)
        last_prompt = {"type": "last-prompt", "sessionId": "parent", "lastPrompt": "sk-ant-private"}
        title = {"type": "custom-title", "sessionId": "parent", "customTitle": "safe title"}
        self.replace("parent.jsonl", first, first, last_prompt, title)
        imports.reconcile_sessions({"by_session_id": saved["session_id"], "provider": "claude"})
        imports.reconcile_sessions({"by_session_id": saved["session_id"], "provider": "claude"})
        self.assertEqual(self.count("claude_session_queue_event"), 2)
        self.assertEqual(self.count("claude_session_record"), 4)
        found = session_reads.search_provider_sessions({"provider": "claude", "search_text": "100%_queued"})
        self.assertEqual(found["count"], 2)
        self.assertEqual(self.fixture.execute("SELECT last_prompt, custom_title FROM claude_agent_sessions").fetchall(),
                         [(None, "safe title")])
        self.assertEqual(self.fixture.execute("SELECT value_sha256 FROM claude_session_record_part "
                                             "WHERE part_type = 'event_lastPrompt'").fetchall(),
                         [(hashlib.sha256(b"sk-ant-private").hexdigest(),)])

    def test_nonnumeric_result_line_is_visible_without_changing_typed_line(self):
        value = {"claim": "visible", "line": "12-14"}
        self.register("claude", "journal.jsonl", {"type": "result", "key": "run", "result": {"findings": [value]}})
        stored = self.fixture.execute("SELECT line, body, value_sha256 FROM claude_session_subagent_output").fetchone()
        self.assertIsNone(stored[0])
        self.assertEqual(json.loads(stored[1]), {"line": "12-14"})
        self.assertEqual(stored[2], hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest())

    def test_hook_command_redaction_and_raw_stream_queue_hashes(self):
        value = "raw\u0001stream"
        rows = [{"type": "attachment", "sessionId": "parent", "attachment": {
            "type": "hook_success", "command": "sk-ant-synthetic", "stdout": value, "stderr": value}},
                {"type": "queue-operation", "sessionId": "parent", "operation": "enqueue", "content": value}]
        self.register("claude", "parent.jsonl", *rows)
        digest = hashlib.sha256(value.encode()).hexdigest()
        stored = self.fixture.execute("SELECT command, stdout_sha256, stderr_sha256 FROM claude_session_attachment").fetchone()
        self.assertEqual(stored, (None, digest, digest))
        self.assertEqual(self.fixture.execute("SELECT content_sha256 FROM claude_session_queue_event").fetchone(), (digest,))

    def test_attribution_content_metadata_and_explicit_compaction_boundaries(self):
        rows = [{"type": "assistant", "sessionId": "parent", "attributionMcpServer": "server-one",
                 "attributionMcpTool": "tool-one", "supersedesUuids": ["prior-native"],
                 "message": {"content": [{"type": "tool_use", "id": "call", "name": "tool",
                                           "input": {}, "caller": {"type": "direct"}}]}},
                {"type": "user", "sessionId": "parent", "message": {"content": [{
                    "type": "document", "title": "document title", "source": {"type": "text", "data": "private document"}}]}},
                {"type": "system", "sessionId": "parent", "subtype": "compact_boundary",
                 "compactMetadata": {"preservedSegment": {"anchorUuid": "anchor-native", "headUuid": "head-native",
                                                          "tailUuid": "tail-native"}, "preCompactDiscoveredTools": ["tool-one"]}}]
        self.register("claude", "parent.jsonl", *rows)
        text = str(self.fixture.execute("SELECT value FROM claude_session_record_part").fetchall())
        for expected in ("server-one", "tool-one", "prior-native", "direct", "document title", "anchor-native", "head-native"):
            self.assertIn(expected, text)
        self.assertNotIn("private document", text)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": ["kaizen_components.session_import.claude_code.parser",
                 "kaizen_components.session_import.claude_code.content",
                 "kaizen_components.session_import.claude_code.attachments",
                 "kaizen_components.session_import.claude_code.events",
                 "kaizen_components.session_import.claude_code.messages",
                 "kaizen_components.session_import.claude_code.results"],
    "effect": "database",
}


if __name__ == "__main__":
    unittest.main(verbosity=2)
