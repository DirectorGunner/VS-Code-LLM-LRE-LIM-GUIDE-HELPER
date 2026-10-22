"""Registered identity, atomic reconciliation and final audit hashes."""

from unittest.mock import patch

from import_fixture import ImportCase, encode
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import utc_text_hash
from kaizen_components.session_import import imports, writer_support
from kaizen_components.session_import.parsers import detect_provider
from kaizen_components.session_import.schema import SESSION_IMPORT_TABLES
from kaizen_components.database_lifecycle.write_sanitization import SanitizingConnection


def meta(identity="thread"):
    return {"type": "session_meta", "payload": {"id": identity, "source": "cli"}}


class IntegrityChecks(ImportCase):
    def provider_snapshot(self):
        return {table: self.fixture.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
                for table in SESSION_IMPORT_TABLES if table != "import_attempt"}

    def assert_failed_attempt(self, error, expected_class="conflict"):
        self.assertIn("required_action", error.fields)
        attempt_id = error.fields["attempt_id"]
        cursor = self.fixture.execute("SELECT * FROM import_attempt WHERE id=?", (attempt_id,))
        row = dict(zip((column[0] for column in cursor.description), cursor.fetchone()))
        expected_hash = row.pop("content_hash")
        self.assertEqual(expected_hash, utc_text_hash(row))
        self.assertEqual(row["state"], "failed")
        self.assertEqual(row["result_class"], expected_class)
        self.assertEqual(row["diagnostic"], error.code)
        self.assertEqual((row["imported_count"], row["error_count"]), (0, 1))
        self.assertIsNone(row["applied_at"])

    def test_replaced_identity_is_refused(self):
        session = self.register("codex", "identity.jsonl", meta())
        before = self.provider_snapshot()
        self.replace("identity.jsonl", meta("replacement"))
        with self.assertRaises(KaizenDenied) as caught:
            imports.reconcile_sessions({"by_session_id": session["session_id"], "provider": "codex"})
        self.assertEqual(self.provider_snapshot(), before)
        self.assert_failed_attempt(caught.exception)

    def test_shortened_source_preserves_every_provider_row(self):
        session = self.register("codex", "shortened.jsonl", meta())
        before = self.provider_snapshot()
        self.sources[self.path("shortened.jsonl")] = encode(meta())[:10]
        with self.assertRaises(KaizenDenied) as caught:
            imports.reconcile_sessions({"by_session_id": session["session_id"], "provider": "codex"})
        self.assertEqual(caught.exception.code, "DENIED_TRANSCRIPT_SHRANK")
        self.assertEqual(self.provider_snapshot(), before)
        self.assert_failed_attempt(caught.exception)

    def test_same_length_prefix_change_preserves_every_provider_row(self):
        session = self.register("codex", "prefix.jsonl", meta())
        before = self.provider_snapshot()
        changed = meta()
        changed["payload"]["source"] = "new"
        self.assertEqual(len(encode(changed)), len(encode(meta())))
        self.replace("prefix.jsonl", changed)
        with self.assertRaises(KaizenDenied) as caught:
            imports.reconcile_sessions({"by_session_id": session["session_id"], "provider": "codex"})
        self.assertEqual(caught.exception.code, "DENIED_TRANSCRIPT_PREFIX_CHANGED")
        self.assertEqual(self.provider_snapshot(), before)
        self.assert_failed_attempt(caught.exception)

    def test_disallowed_registered_path_is_not_read_or_written(self):
        session = self.register("codex", "boundary.jsonl", meta())
        before = self.provider_snapshot()
        with patch("kaizen_components.paths.declared_roots", return_value=(self.root / "other",)), \
                patch.object(imports, "read_transcript") as read:
            with self.assertRaises(KaizenDenied) as caught:
                imports.reconcile_sessions({"by_session_id": session["session_id"], "provider": "codex"})
        self.assertEqual(caught.exception.code, "DENIED_PATH_OUTSIDE_ROOTS")
        self.assertIn("required_action", caught.exception.fields)
        read.assert_not_called()
        self.assertEqual(self.provider_snapshot(), before)
        self.assert_failed_attempt(caught.exception, "error")

    def test_sweep_rolls_back_denied_member(self):
        failed = self.register("codex", "failed.jsonl", meta("failed"))
        self.register("codex", "good.jsonl", meta("good"))
        appended = {"type": "event_msg", "payload": {"type": "agent_message", "message": "new"}}
        self.replace("failed.jsonl", meta("failed"), appended)
        self.replace("good.jsonl", meta("good"), appended)
        original = imports.codex.write_records

        def fail_late(conn, session_id, attempt_id, session, seen):
            counts = original(conn, session_id, attempt_id, session, seen)
            if session.native_session_id == "failed":
                raise KaizenDenied("DENIED_TEST_SOURCE", {"required_action": "inspect the source"}, exit_code=2)
            return counts

        with patch.object(imports.codex, "write_records", side_effect=fail_late):
            result = imports.reconcile_sessions({"all": True, "provider": "codex"})
        count = self.fixture.execute("SELECT COUNT(*) FROM codex_session_record WHERE codex_session_id=?",
                                     (failed["session_id"],)).fetchone()[0]
        self.assertEqual(count, 1)
        self.assertEqual(self.count("codex_session_record"), 3)
        self.assertEqual(result["refused"][0]["required_action"], "inspect the source")

    def test_attempt_hash_matches_final_values_on_import_and_replay(self):
        session = self.register("codex", "audit.jsonl", meta())
        replay = imports.reconcile_sessions({"by_session_id": session["session_id"], "provider": "codex"})
        cursor = self.fixture.execute("SELECT * FROM import_attempt ORDER BY created_at,id")
        rows = [dict(zip((column[0] for column in cursor.description), row)) for row in cursor.fetchall()]
        for row in rows:
            expected = row.pop("content_hash")
            self.assertEqual(expected, utc_text_hash(row))
        self.assertEqual(replay["imported_rows"], 0)
        replay_id = replay["sessions"][0]["attempt_id"]
        self.assertEqual(next(row["result_class"] for row in rows if row["id"] == replay_id), "replayed")
        self.assertEqual(session["content_hash"], self.fixture.execute(
            "SELECT content_hash FROM import_attempt WHERE id=?", (session["attempt_id"],)).fetchone()[0])

    def test_known_history_is_refused_without_provider_rows(self):
        with self.assertRaises(KaizenDenied):
            self.register("claude", "history.jsonl", {"sessionId": "parent", "display": "prompt", "timestamp": 1})
        self.assertEqual(self.count("claude_agent_sessions"), 0)

    def test_provider_detection_uses_top_level_envelopes(self):
        result = self.register("claude", "nested.jsonl", {
            "type": "assistant", "sessionId": "claude-thread", "uuid": "message",
            "message": {"role": "assistant", "content": [{"type": "tool_use", "id": "tool",
                "name": "synthetic", "input": {"type": "session_meta", "payload": {"id": "nested"}}}]}})
        self.assertEqual(result["provider"], "claude")
        self.assertEqual(result["native_session_id"], "claude-thread")
        partial = encode(meta())[:-3]
        self.assertIsNone(detect_provider(partial))
        self.assertEqual(detect_provider(encode(meta())), "codex")

    def test_known_log_shapes_after_non_witness_prefix_are_refused(self):
        sources = (("claude", {"sessionId": "parent", "display": "prompt", "timestamp": 1}),
                   ("codex", {"session_id": "thread", "text": "prompt", "ts": 1}),
                   ("codex", {"metadata": {}, "response": {}}))
        for index, (provider, row) in enumerate(sources):
            with self.subTest(provider=provider, row=row):
                with self.assertRaises(KaizenDenied) as caught:
                    self.register(provider, f"prefixed-{index}.jsonl", {}, row)
                self.assertEqual(caught.exception.code, "DENIED_IMPORT_SOURCE_KIND")
        self.assertEqual(self.count("claude_agent_sessions"), 0)
        self.assertEqual(self.count("codex_agent_sessions"), 0)

    def test_unknown_events_survive_after_transcript_witness(self):
        result = self.register("codex", "unknown.jsonl", {"type": "future_header"}, meta(),
                               {"type": "response.future", "payload": {"new": "field"}})
        self.assertEqual(result["native_session_id"], "thread")
        self.assertEqual(self.count("codex_session_record"), 3)
        self.assertTrue(any("response.future" in finding for finding in result["findings"]))

    def test_audit_write_failure_preserves_primary_typed_source_denial(self):
        original = self.fixture.write
        calls = 0

        def unavailable_audit(operation, *, session_import_providers):
            nonlocal calls
            calls += 1
            if calls == 1:
                return original(operation, session_import_providers=session_import_providers)
            raise OSError("synthetic audit database failure")

        with patch.object(imports, "write_tx", side_effect=unavailable_audit):
            with self.assertRaises(KaizenDenied) as caught:
                self.register("claude", "refused.jsonl", {"display": "prompt", "sessionId": "history"})
        self.assertEqual(caught.exception.code, "DENIED_IMPORT_SOURCE_KIND")
        self.assertEqual(caught.exception.fields["audit_failure"]["error_type"], "OSError")
        self.assertNotIn("attempt_id", caught.exception.fields)
        self.assertEqual(self.count("import_attempt"), 0)
        self.assertEqual(self.count("claude_agent_sessions"), 0)

    def test_audit_write_failure_preserves_internal_error_and_rolls_back(self):
        original = self.fixture.write
        calls = 0

        def unavailable_audit(operation, *, session_import_providers):
            nonlocal calls
            calls += 1
            if calls == 1:
                return original(operation, session_import_providers=session_import_providers)
            raise OSError("synthetic audit database failure")

        with patch.object(imports, "write_tx", side_effect=unavailable_audit), \
                patch.object(imports.codex, "write_records", side_effect=RuntimeError("synthetic writer failure")):
            with self.assertRaises(KaizenDenied) as caught:
                self.register("codex", "internal.jsonl", meta())
        self.assertEqual(caught.exception.code, "DENIED_IMPORT_INTERNAL_ERROR")
        self.assertEqual(caught.exception.fields["error_type"], "RuntimeError")
        self.assertEqual(caught.exception.fields["audit_failure"]["error_type"], "OSError")
        self.assertNotIn("attempt_id", caught.exception.fields)
        self.assertEqual(self.count("import_attempt"), 0)
        self.assertEqual(self.count("codex_agent_sessions"), 0)

    def test_unicode_source_has_typed_denial(self):
        with self.assertRaises(KaizenDenied):
            self.register("codex", "unicode.jsonl", meta(), {
                "type": "event_msg", "payload": {"type": "agent_message", "message": "\ud800"}})
        self.assertEqual(self.count("codex_agent_sessions"), 0)

    def test_invalid_identity_has_safe_failure_audit(self):
        write = self.fixture.write

        def sanitized_write(operation, *, session_import_providers):
            return write(lambda conn, attempt: operation(SanitizingConnection(conn), attempt),
                         session_import_providers=session_import_providers)

        self.enterContext(patch.object(imports, "write_tx", side_effect=sanitized_write))
        with self.assertRaises(KaizenDenied) as caught:
            self.register("codex", "invalid.jsonl", meta("bad\u0000identity"))
        self.assertEqual(caught.exception.code, "DENIED_IMPORT_SESSION_IDENTITY_INVALID")
        self.assertEqual(self.count("codex_agent_sessions"), 0)
        row = self.fixture.execute("SELECT state, native_session_id, error_count FROM import_attempt").fetchone()
        self.assertEqual(row, ("failed", "", 1))

    def test_internal_failure_rolls_back_entire_sweep(self):
        self.register("codex", "one.jsonl", meta("one"))
        self.register("codex", "two.jsonl", meta("two"))
        message = {"type": "response_item", "payload": {"type": "message", "role": "assistant", "content": "new"}}
        self.replace("one.jsonl", meta("one"), message)
        self.replace("two.jsonl", meta("two"), message)
        original = imports.codex.write_records

        def broken_writer(conn, session_id, attempt_id, session, seen):
            counts = original(conn, session_id, attempt_id, session, seen)
            if session.native_session_id == "two":
                raise ValueError("internal invariant failed")
            return counts

        with patch.object(imports.codex, "write_records", side_effect=broken_writer):
            with self.assertRaises(KaizenDenied) as caught:
                imports.reconcile_sessions({"all": True, "provider": "codex"})
        self.assertEqual(caught.exception.code, "DENIED_IMPORT_INTERNAL_ERROR")
        self.assertEqual(self.count("codex_session_record"), 2)
        self.assertEqual(self.count("import_attempt"), 3)

    def test_hashes_use_persisted_sqlite_values(self):
        self.register("codex", "affinity.jsonl", meta(), {
            "type": "event_msg", "ordinal": "1", "payload": {"type": "token_count",
                "rate_limits": {"primary": {"used_percent": 5}}}})
        for table in ("codex_session_record", "codex_session_token_usage"):
            cursor = self.fixture.execute(f"SELECT * FROM {table}")
            for values in cursor.fetchall():
                row = dict(zip((column[0] for column in cursor.description), values))
                expected = row.pop("content_hash")
                for key in ("model_execution_id", "machine_id_hash", "creator_kind"):
                    row.pop(key)
                self.assertEqual(expected, utc_text_hash(row))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "subjects": ["kaizen_components.session_import"], "effect": "database",
}
