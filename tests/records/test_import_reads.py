"""Synthetic retrieval checks over test-prefixed provider tables."""

import hashlib
import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture
from kaizen_components.denials import KaizenDenied
from kaizen_components.session_import import session_reads as reads, writer_support

STAMP = "2026-09-17T00:00:00Z"


class ImportReadChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(reads, writer_support)
        self.addCleanup(self.fixture.close)

    def row(self, table, **values):
        return writer_support.insert_row(self.fixture, table, "test", values)

    def session(self, provider, name, state="active", **extra):
        return self.row(f"{provider}_agent_sessions", native_session_id=name,
                        transcript_path=f"synthetic/{name}.jsonl", provider=provider,
                        parser_version="test", controller_classification="externally_controlled",
                        source_machine_id_hash="a" * 64, observed_byte_length=10,
                        verified_prefix_bytes=10, verified_prefix_sha256="b" * 64,
                        first_seen_at=STAMP, last_seen_at=STAMP, record_count=0,
                        state=state, created_at=STAMP, **extra)

    def record(self, provider, session, line, **extra):
        return self.row(f"{provider}_session_record", **{f"{provider}_session_id": session},
                        import_attempt_id="test_attempt", native_type="message",
                        kaizen_family="assistant_message", occurred_at=STAMP,
                        byte_start=line * 10, byte_length=10, line=line, **extra)

    def part(self, provider, record, value, index=0):
        return self.row(f"{provider}_session_record_part", record_id=record,
                        part_index=index, part_type="text", value=value,
                        value_sha256=hashlib.sha256(value.encode()).hexdigest(),
                        value_bytes=len(value.encode()), truncated=0)

    def compaction(self, session, line=10, summary=None):
        record = self.record("codex", session, line)
        return self.row("codex_session_compaction", record_id=record,
                        summary_message=summary, replacement_count=1)

    def retained(self, compaction, value, linked=None):
        return self.row("codex_session_compaction_message", compaction_id=compaction,
                        message_index=0, value=value, codex_session_record_id=linked,
                        value_sha256=hashlib.sha256(value.encode()).hexdigest(),
                        value_bytes=len(value.encode()), truncated=0)

    def output(self, session, body, result_line=12):
        run = self.row("claude_session_subagent", claude_session_id=session,
                       agent_id="agent", run_key="run", result_line=result_line, returned=1)
        return self.row("claude_session_subagent_output", subagent_id=run,
                        output_kind="results", output_index=0, body=body)

    def search(self, text, **filters):
        return reads.search_provider_sessions({"search_text": text, **filters})["matches"]

    def test_codex_timeline_preserves_source_order_with_optional_and_repeated_ordinals(self):
        session = self.session("codex", "timeline")
        for line, ordinal, turn in ((1, None, None), (2, 0, "a"), (3, 1, "a"), (4, 0, "b")):
            self.record("codex", session, line, ordinal=ordinal, turn_id=turn)
        result = reads.check_provider_sessions({"by_session_id": session, "timeline": True})
        self.assertEqual([row["line"] for row in result["sessions"][0]["timeline"]], [1, 2, 3, 4])

    def test_literal_substrings_escape_underscore_percent_and_escape_character(self):
        session = self.session("codex", "literal")
        values = ["foo_bar", "fooXbar", "50%", "50 units", "slash\\_%", "slash\\ZZZ"]
        for line, value in enumerate(values, 1):
            self.part("codex", self.record("codex", session, line), value)
        for query in ("foo_bar", "50%", "slash\\_%"):
            with self.subTest(query=query):
                self.assertEqual([row["value"] for row in self.search(query)], [query])

    def test_state_filter_composes_with_explicit_lookup_recent_drift_and_totals(self):
        active = self.session("claude", "active")
        sealed = self.session("codex", "sealed", "sealed")
        with patch.object(reads, "_current_length", return_value=20):
            result = reads.check_provider_sessions({"by_session_id": f"{active},{sealed}",
                "in_state": "sealed", "list_recent": 10, "drift": True, "total": True})
        self.assertEqual([row["id"] for row in result["sessions"]], [sealed])
        self.assertEqual([row["id"] for row in result["recent"]], [sealed])
        self.assertEqual([row["id"] for row in result["drift"]["grown"]], [sealed])
        self.assertEqual(result["totals"]["all"], 1)

    def test_retained_compaction_text_has_its_source_locator(self):
        session = self.session("codex", "retained")
        stored = self.retained(self.compaction(session), "retained needle")
        matches = self.search("needle")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["source_kind"], "compaction_message")
        self.assertEqual(matches[0]["source_id"], stored)
        self.assertEqual(matches[0]["line"], 10)
        self.assertEqual(matches[0]["byte_start"], 100)
        self.assertEqual(matches[0]["transcript_path"], "synthetic/retained.jsonl")

    def test_compaction_summary_is_searchable(self):
        session = self.session("codex", "summary")
        stored = self.compaction(session, summary="summary needle")
        matches = self.search("needle")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["source_id"], stored)
        self.assertEqual(matches[0]["source_kind"], "compaction_summary")

    def test_compaction_link_to_record_parts_does_not_repeat_a_match(self):
        session = self.session("codex", "linked")
        record = self.record("codex", session, 1)
        part = self.part("codex", record, "linked needle")
        self.retained(self.compaction(session), "linked needle", linked=record)
        matches = self.search("needle")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["source_id"], part)
        self.assertEqual(matches[0]["source_kind"], "record_part")

    def test_linked_compaction_retains_matches_absent_from_stored_record_parts(self):
        session = self.session("codex", "bounded")
        record = self.record("codex", session, 1)
        self.part("codex", record, "bounded prefix")
        stored = self.retained(self.compaction(session), "bounded prefix retained needle", linked=record)
        matches = self.search("needle")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["source_id"], stored)

    def test_latest_subagent_output_uses_result_source_line_and_field_locator(self):
        session = self.session("claude", "subagent")
        stored = self.output(session, "subagent needle")
        matches = self.search("needle")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["source_kind"], "subagent_output")
        self.assertEqual(matches[0]["source_id"], stored)
        self.assertEqual(matches[0]["source_field"], "body")
        self.assertEqual(matches[0]["line"], 12)
        self.assertIsNone(matches[0]["occurred_at"])
        self.assertIsNone(matches[0]["byte_start"])

    def test_extended_search_applies_provider_session_state_and_global_limit(self):
        codex = self.session("codex", "codex", "sealed")
        claude = self.session("claude", "claude")
        self.retained(self.compaction(codex), "shared needle")
        self.output(claude, "shared needle")
        self.part("codex", self.record("codex", codex, 1), "shared needle")
        self.assertEqual(len(self.search("needle", limit=1)), 1)
        self.assertEqual(len(self.search("needle", state="sealed")), 2)
        self.assertEqual(len(self.search("needle", provider="claude")), 1)
        self.assertEqual(len(self.search("needle", by_session_id="claude")), 1)
        self.assertEqual(self.search("needle", by_session_id="claude", state="sealed"), [])

    def test_search_order_and_limit_are_stable_across_sources(self):
        session = self.session("codex", "order")
        self.part("codex", self.record("codex", session, 1), "needle oldest")
        self.compaction(session, line=3, summary="needle newest")
        self.retained(self.compaction(session, line=2), "needle middle")
        self.assertEqual([row["value"] for row in self.search("needle", limit=2)],
                         ["needle newest", "needle middle"])

    def test_nonpositive_search_limits_are_refused_before_querying(self):
        for limit in (0, -1):
            with self.subTest(limit=limit):
                with self.assertRaises(KaizenDenied) as refused:
                    self.search("needle", limit=limit)
                self.assertIn("required_action", refused.exception.fields)

    def test_invalid_recent_limits_are_refused_before_querying(self):
        for limit in (0, -1, "invalid"):
            with self.subTest(limit=limit), patch.object(reads, "read_retry") as query:
                with self.assertRaises(KaizenDenied) as refused:
                    reads.check_provider_sessions({"list_recent": limit})
                self.assertEqual(refused.exception.code, "DENIED_RECENT_LIMIT")
                self.assertIn("required_action", refused.exception.fields)
                query.assert_not_called()

    def test_positive_recent_limit_accepts_integer_text_and_bounds_results(self):
        self.session("claude", "first")
        self.session("codex", "second")
        result = reads.check_provider_sessions({"list_recent": "1"})
        self.assertEqual(len(result["recent"]), 1)

    def test_reads_do_not_modify_rows(self):
        session = self.session("codex", "readonly")
        self.retained(self.compaction(session), "needle")
        self.fixture.db.commit()
        before = "\n".join(self.fixture.db.iterdump())
        self.fixture.db.execute("PRAGMA query_only=ON")
        reads.check_provider_sessions({"by_session_id": session, "timeline": True})
        self.search("needle")
        self.assertEqual("\n".join(self.fixture.db.iterdump()), before)

    def test_check_exposes_codex_root_and_parent_context(self):
        session = self.session("codex", "child", root_session_id="root", parent_thread_id="parent")
        result = reads.check_provider_sessions({"by_session_id": session, "list_recent": 1})
        for key in ("sessions", "recent"):
            self.assertEqual(result[key][0]["root_session_id"], "root")
            self.assertEqual(result[key][0]["parent_thread_id"], "parent")

    def test_check_exposes_claude_parent_and_agent_context(self):
        session = self.session("claude", "agent", parent_session_id="parent", agent_id="agent-id")
        result = reads.check_provider_sessions({"by_session_id": session, "list_recent": 1})
        for key in ("sessions", "recent"):
            self.assertEqual(result[key][0]["parent_session_id"], "parent")
            self.assertEqual(result[key][0]["agent_id"], "agent-id")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": ["kaizen_components.session_import.session_reads",
                 "kaizen_components.session_import.session_search"],
    "effect": "database",
}


if __name__ == "__main__":
    unittest.main()
