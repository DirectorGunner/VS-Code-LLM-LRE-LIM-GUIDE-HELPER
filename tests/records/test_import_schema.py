"""Provider schema convergence, relationship integrity, and replay acceptance."""

from unittest.mock import patch

from import_fixture import ImportCase, encode
from records_fixture import RecordsFixture
from kaizen_components import db_schema
from kaizen_components.database_lifecycle import schema_initialize
from kaizen_components.hashing import utc_text_hash
from kaizen_components.planning_support import CreatorProvenance
from kaizen_components.session_import import imports, writer_support
from kaizen_components.session_import.schema import (
    SESSION_IMPORT_DDL, SESSION_IMPORT_REFERENCES, SESSION_IMPORT_TABLES,
)


ADDED_FIELDS = {
    "claude_agent_sessions": {"parent_session_id", "agent_id"},
    "claude_session_queue_event": {"source_line", "byte_start", "byte_length"},
    "claude_session_subagent_output": {"value_sha256", "value_bytes", "truncated"},
    "codex_agent_sessions": {"root_session_id", "parent_thread_id"},
    "codex_session_record": {"message_sha256", "author", "recipient"},
    "codex_session_token_usage": {
        "cache_write_input_tokens", "last_input_tokens", "last_cached_input_tokens",
        "last_cache_write_input_tokens", "last_output_tokens", "last_reasoning_output_tokens",
        "last_total_tokens", "model_context_window",
    },
    "codex_session_subagent": {"record_id", "source_line", "trigger_turn"},
}
PROVENANCE = {"model_execution_id", "machine_id_hash", "creator_kind"}


def envelope(kind, payload):
    return {"type": kind, "timestamp": "2026-09-17T00:00:00Z", "payload": payload}


class ImportSchemaChecks(ImportCase):
    def _provider_schema(self):
        with patch.object(db_schema, "DDL", SESSION_IMPORT_DDL), \
                patch.object(db_schema, "INDEXES", ()), patch.object(db_schema, "ADDITIVE_COLUMNS", ()):
            fixture = RecordsFixture()
        self.addCleanup(fixture.close)
        return fixture

    def _columns(self, fixture, table):
        return {row[1]: row[2:] for row in fixture.execute(f"PRAGMA table_info({table})")}

    def _records(self, provider):
        rows = {}
        for table in SESSION_IMPORT_TABLES:
            if not table.startswith(provider + "_"):
                continue
            cursor = self.fixture.execute(f"SELECT * FROM {table} ORDER BY id")
            columns = tuple(column[0] for column in cursor.description)
            rows[table] = [dict(zip(columns, row)) for row in cursor.fetchall()]
        return rows

    def _assert_hashes(self, records):
        for table, rows in records.items():
            for row in rows:
                with self.subTest(table=table, row=row["id"]):
                    payload = {key: value for key, value in row.items()
                               if key not in PROVENANCE | {"content_hash"}}
                    self.assertEqual(row["content_hash"], utc_text_hash(payload))
                    self.assertEqual(row["machine_id_hash"], "a" * 64)
                    self.assertEqual(row["creator_kind"], "deterministic_tool")
                    self.assertIsNone(row["model_execution_id"])

    def test_additive_reconcile_matches_fresh_provider_columns_and_is_idempotent(self):
        additions = [item for item in db_schema.ADDITIVE_COLUMNS if item[0] in SESSION_IMPORT_TABLES]
        actual = {(table, column) for table, column, _ in additions}
        expected = {(table, column) for table, columns in ADDED_FIELDS.items() for column in columns}
        self.assertTrue(expected.issubset(actual), expected - actual)
        self.assertEqual(len(actual), len(additions), "duplicate additive column declarations")
        fresh, warm = self._provider_schema(), self._provider_schema()
        for table, column, _ in additions:
            self.assertIn(column, self._columns(fresh, table))
            warm.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
            self.assertNotIn(column, self._columns(warm, table))
        with patch.object(schema_initialize, "ADDITIVE_COLUMNS", additions), \
                patch.object(schema_initialize, "ADDITIVE_INDEX_SQL", ()):
            schema_initialize._apply_additive_columns(warm)
            before = warm.db.execute("SELECT name,sql FROM sqlite_master ORDER BY name").fetchall()
            schema_initialize._apply_additive_columns(warm)
            self.assertEqual(warm.db.execute("SELECT name,sql FROM sqlite_master ORDER BY name").fetchall(), before)
        for table in SESSION_IMPORT_TABLES:
            with self.subTest(table=table):
                self.assertEqual(self._columns(warm, table), self._columns(fresh, table))
        names = [row[0] for row in warm.db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        self.assertTrue(all(name.startswith("test_") for name in names), names)

    def test_source_record_reference_is_declared_and_resolves(self):
        reference = ("codex_session_subagent", "record_id", "codex_session_record", "id")
        self.assertIn(reference, SESSION_IMPORT_REFERENCES)
        self.assertIn(reference, db_schema.REFERENCES)
        self.register("codex", "links.jsonl", envelope("session_meta", {"id": "links"}),
                      envelope("inter_agent_communication_metadata", {"trigger_turn": "first"}),
                      envelope("inter_agent_communication_metadata", {"trigger_turn": "second"}))
        rows = self.fixture.execute(
            "SELECT a.source_line, r.line, a.trigger_turn, a.codex_session_id=r.codex_session_id "
            "FROM codex_session_subagent a JOIN codex_session_record r ON r.id=a.record_id "
            "ORDER BY a.source_line").fetchall()
        self.assertEqual(rows, [(2, 2, "first", 1), (3, 3, "second", 1)])
        for child, column, parent, parent_column in SESSION_IMPORT_REFERENCES:
            with self.subTest(child=child, column=column):
                self.assertIn(column, self._columns(self.fixture, child))
                self.assertIn(parent_column, self._columns(self.fixture, parent))
                orphans = self.fixture.execute(
                    f"SELECT COUNT(*) FROM {child} c LEFT JOIN {parent} p ON p.{parent_column}=c.{column} "
                    f"WHERE c.{column} IS NOT NULL AND p.{parent_column} IS NULL").fetchone()[0]
                self.assertEqual(orphans, 0)

    def test_codex_replay_preserves_all_provider_rows_hashes_and_creator_provenance(self):
        saved = self.register("codex", "stable.jsonl", envelope("session_meta", {"id": "stable"}),
            envelope("event_msg", {"type": "task_started", "turn_id": "turn"}),
            envelope("response_item", {"type": "message", "role": "assistant",
                                      "content": [{"type": "output_text", "text": "hello"}]}),
            envelope("event_msg", {"type": "token_count", "info": {"total_token_usage": {"input_tokens": 3}},
                                   "rate_limits": {"primary": {"used_percent": 5}}}),
            envelope("inter_agent_communication_metadata", {"trigger_turn": "turn"}),
            envelope("event_msg", {"type": "task_complete", "turn_id": "turn"}))
        self._assert_replay("codex", saved)

    def test_claude_replay_preserves_all_provider_rows_hashes_and_creator_provenance(self):
        saved = self.register("claude", "claude.jsonl",
            {"type": "user", "sessionId": "parent", "uuid": "user", "message": {"content": "hello"}},
            {"type": "queue-operation", "sessionId": "parent", "operation": "enqueue",
             "timestamp": "2026-09-17T00:00:00Z", "content": "queued"},
            {"type": "started", "key": "run", "agentId": "worker"},
            {"type": "result", "key": "run", "agentId": "worker",
             "result": {"findings": [{"claim": "retained result"}]}})
        self.assertEqual(self.count("claude_session_subagent_output"), 1)
        self._assert_replay("claude", saved)

    def test_codex_structured_tail_matches_whole_import(self):
        tail = [
            envelope("event_msg", {"type": "task_started", "turn_id": "turn"}),
            envelope("response_item", {"type": "agent_message", "author": "assistant",
                "recipient": "all", "content": [{"type": "output_text", "text": "retained"}]}),
            envelope("event_msg", {"type": "token_count", "info": {
                "total_token_usage": {"input_tokens": 100, "cache_write_input_tokens": 11},
                "last_token_usage": {"input_tokens": 20, "cache_write_input_tokens": 3},
                "model_context_window": 4000}}),
            envelope("inter_agent_communication_metadata", {"trigger_turn": "turn"}),
            envelope("event_msg", {"type": "task_complete", "turn_id": "turn"}),
        ]
        whole = self.register("codex", "whole.jsonl", envelope("session_meta", {"id": "whole"}), *tail)
        split_rows = [envelope("session_meta", {"id": "split"}), *tail]
        full = encode(*split_rows)
        boundary = len(encode(*split_rows[:3])) + 34
        path = self.path("split.jsonl")
        self.sources[path] = full[:boundary]
        split = imports.register_session({"provider": "codex", "source_path": path})
        self.assertEqual(self.fixture.execute(
            "SELECT COUNT(*) FROM codex_session_token_usage u JOIN codex_session_record r "
            "ON r.id=u.record_id WHERE r.codex_session_id=?", (split["session_id"],)).fetchone()[0], 0)
        self.sources[path] = full
        imports.reconcile_sessions({"provider": "codex", "by_session_id": split["session_id"]})
        queries = [
            "SELECT native_type,native_payload_type,line,author,recipient,message_sha256 "
            "FROM codex_session_record WHERE codex_session_id=? ORDER BY line",
            "SELECT r.line,p.part_index,p.part_type,p.value,p.value_sha256,p.value_bytes,p.truncated "
            "FROM codex_session_record_part p JOIN codex_session_record r ON r.id=p.record_id "
            "WHERE r.codex_session_id=? ORDER BY r.line,p.part_index",
            "SELECT r.line,u.input_tokens,u.cache_write_input_tokens,u.last_input_tokens,"
            "u.last_cache_write_input_tokens,u.model_context_window FROM codex_session_token_usage u "
            "JOIN codex_session_record r ON r.id=u.record_id WHERE r.codex_session_id=? ORDER BY r.line",
            "SELECT turn_id,started_at,completed_at,turn_state FROM codex_session_turn "
            "WHERE codex_session_id=? ORDER BY turn_id",
            "SELECT r.line,a.source_line,a.trigger_turn FROM codex_session_subagent a "
            "JOIN codex_session_record r ON r.id=a.record_id WHERE a.codex_session_id=? ORDER BY r.line",
        ]
        for sql in queries:
            with self.subTest(query=sql):
                expected = self.fixture.execute(sql, (whole["session_id"],)).fetchall()
                actual = self.fixture.execute(sql, (split["session_id"],)).fetchall()
                self.assertEqual(actual, expected)
        usage = self.fixture.execute(queries[2], (split["session_id"],)).fetchall()
        self.assertEqual(usage, [(4, 100, 11, 20, 3, 4000)])

    def _assert_replay(self, provider, saved):
        before = self._records(provider)
        self._assert_hashes(before)
        attempt_count = self.count("import_attempt")
        other_creator = CreatorProvenance(machine_id_hash="b" * 64, creator_kind="human")
        with patch.object(writer_support, "creator_provenance", return_value=other_creator):
            replay = imports.reconcile_sessions({"provider": provider, "by_session_id": saved["session_id"]})
        self.assertEqual(replay["imported_rows"], 0)
        self.assertEqual(self._records(provider), before)
        self._assert_hashes(self._records(provider))
        self.assertEqual(self.count("import_attempt"), attempt_count + 1)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.session_import.schema", "kaizen_components.db_schema_additive",
                 "kaizen_components.database_lifecycle.schema_initialize",
                 "kaizen_components.session_import.imports", "kaizen_components.session_import.writer_support"],
}
