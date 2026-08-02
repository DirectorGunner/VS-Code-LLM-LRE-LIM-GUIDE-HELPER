"""Static test mixins for provider_io."""

from __future__ import annotations

from tests._provider_io_target_support import (
    DDL,
    INDEXES,
    KaizenDenied,
    ProviderIOStore,
    _event,
    _hook_pair,
    base64,
    db,
    hashlib,
    json,
    mock,
    scan_provider_io_invariants,
    sqlite3,
    validate_provider_event,
    validate_provider_pair,
)
class ProviderIOStoreTestPart1:
    def setUp(self) -> None:
        self.conn = sqlite3.connect(":memory:")
        self.addCleanup(self.conn.close)
        self.conn.executescript(
            "CREATE TABLE agent_sessions(id TEXT PRIMARY KEY,controller TEXT NOT NULL,is_test INTEGER NOT NULL);"
            "CREATE TABLE agent_runs("
            "id TEXT PRIMARY KEY,session_id TEXT,state TEXT,failure_category TEXT,is_test INTEGER NOT NULL);"
            "CREATE TABLE agent_events("
            "id TEXT PRIMARY KEY,created_at TEXT NOT NULL,agent_run_id TEXT NOT NULL,sequence_no INTEGER NOT NULL,"
            "source_event_id TEXT,correlation_id TEXT,event_kind TEXT NOT NULL,marker TEXT NOT NULL,code TEXT,name TEXT,"
            "status_message TEXT,summary TEXT NOT NULL,body TEXT NOT NULL,content_hash TEXT NOT NULL);"
            "CREATE UNIQUE INDEX idx_agent_events_source ON agent_events(agent_run_id,source_event_id) "
            "WHERE source_event_id IS NOT NULL;"
        )
        self.conn.execute(next(
            statement for statement in DDL if "CREATE TABLE IF NOT EXISTS provider_io_entries" in statement
        ))
        for statement in INDEXES:
            if "idx_provider_io_" in statement:
                self.conn.execute(statement)
        self.conn.execute(
            "INSERT INTO agent_sessions(id,controller,is_test) VALUES ('session-1','observed',0)"
        )
        self.conn.execute(
            "INSERT INTO agent_runs(id,session_id,state,failure_category,is_test) "
            "VALUES ('run-1','session-1','running',NULL,0)"
        )
        self.conn.commit()
        self.ids = iter(f"id-{index}" for index in range(1, 100))
        self.patches = [
            mock.patch.object(db, "write_tx", self._write_tx),
            mock.patch.object(db, "read_retry", lambda operation: operation(self.conn)),
            mock.patch.object(db, "fetch_one", lambda sql, params=(): self.conn.execute(sql, params).fetchone()),
            mock.patch.object(db, "fetch_all", lambda sql, params=(): self.conn.execute(sql, params).fetchall()),
            mock.patch.object(db, "new_id", lambda _prefix: next(self.ids)),
            mock.patch.object(db, "now", lambda: "2026-07-22T00:00:00+00:00"),
        ]
        for patcher in self.patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.store = ProviderIOStore()

    def _write_tx(self, operation):
        self.conn.execute("BEGIN")
        try:
            result = operation(self.conn, 1)
            self.conn.commit()
            return result
        except Exception:
            self.conn.rollback()
            raise

    def test_exact_replay_deduplicates_but_consecutive_identical_events_survive(self):
        payload = b"same visible text"
        first_event = _event("ingress-1", "source-1")
        first = self.store.record(first_event, payload, session_id="session-1", agent_run_id="run-1")
        replay = self.store.record(
            {**first_event, "ingress_event_id": "ingress-retry"},
            payload, session_id="session-1", agent_run_id="run-1",
        )
        self.assertTrue(replay["deduplicated"])
        self.assertEqual(replay["provider_io_id"], first["provider_io_id"])
        second = self.store.record(
            _event("ingress-2", "source-2"),
            payload, session_id="session-1", agent_run_id="run-1",
        )
        self.assertNotEqual(second["provider_io_id"], first["provider_io_id"])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM provider_io_entries").fetchone()[0], 2)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM agent_events").fetchone()[0], 4)
        with self.assertRaises(KaizenDenied) as mismatch:
            self.store.record(
                {**first_event, "ingress_event_id": "ingress-bad"},
                b"changed", session_id="session-1", agent_run_id="run-1",
            )
        self.assertEqual(mismatch.exception.code, "DENIED_PROVIDER_IO_REPLAY_MISMATCH")

    def test_chronological_replay_gap_and_exact_chunk_are_exposed(self):
        # Random durable IDs sort opposite commit order while db.now is intentionally tied.
        self.ids = iter([
            "pio-z", "event-z1", "event-z2",
            "pio-a", "event-a1", "event-a2",
        ])
        first = self.store.record(
            _event("ingress-1", "source-1"),
            b"same visible text", session_id="session-1", agent_run_id="run-1",
        )
        gap_event = validate_provider_event({
            "type": "provider-event-v1", "ingress_event_id": "ingress-gap",
            "provider": "codex", "transport_id": "codex-cli",
            "vendor_session_root_id": "vendor-session", "capture_kind": "gap",
            "visibility": "capture_gap", "display_text": "Capture gap",
        })
        self.store.record(gap_event, b"Capture gap", session_id="session-1", agent_run_id="run-1")
        replay = self.store.list_entries({"session_id": "session-1"})
        self.assertEqual([entry["capture_kind"] for entry in replay["entries"]], ["assistant_message", "gap"])
        after = self.store.list_entries({
            "session_id": "session-1", "after_id": first["provider_io_id"],
        })
        self.assertEqual([entry["capture_kind"] for entry in after["entries"]], ["gap"])
        chunk = self.store.list_entries({"provider_io_id": first["provider_io_id"], "index": 0})
        self.assertEqual(base64.b64decode(chunk["chunk"]["data_b64"]), b"same visible text")
        self.assertEqual(scan_provider_io_invariants(self.conn)["violations"], 0)
        self.conn.execute(
            "UPDATE provider_io_entries SET payload = X'00' WHERE id = ?", (first["provider_io_id"],),
        )
        self.assertGreater(scan_provider_io_invariants(self.conn)["violations"], 0)

    def test_failed_provider_row_insert_rolls_back_both_events(self):
        self.conn.execute(
            "CREATE TRIGGER deny_provider_insert BEFORE INSERT ON provider_io_entries "
            "BEGIN SELECT RAISE(ABORT, 'denied'); END"
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.record(
                _event("ingress-atomic", "source-atomic"),
                b"same visible text", session_id="session-1", agent_run_id="run-1",
            )
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM provider_io_entries").fetchone()[0], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM agent_events").fetchone()[0], 0)

    def test_atomic_pair_commit_replay_mismatch_and_gap_failure_rollback(self):
        pair, occurrence_payload, gap_payload = _hook_pair("atomic-pair")
        first = self.store.record_pair(
            pair,
            occurrence_payload,
            gap_payload,
            session_id="session-1",
            agent_run_id="run-1",
        )
        self.assertEqual(first["type"], "provider_io_pair_ack")
        self.assertFalse(first["deduplicated"])
        replay = self.store.replay_pair_ack(pair)
        self.assertIsNotNone(replay)
        self.assertTrue(replay["deduplicated"])
        repeated = self.store.record_pair(
            pair,
            occurrence_payload,
            gap_payload,
            session_id="session-1",
            agent_run_id="run-1",
        )
        self.assertTrue(repeated["deduplicated"])
        self.assertEqual(
            repeated["occurrence"]["provider_io_id"],
            first["occurrence"]["provider_io_id"],
        )
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM provider_io_entries").fetchone()[0], 2)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM agent_events").fetchone()[0], 4)

        mismatched = validate_provider_pair({
            **pair,
            "gap_payload_bytes": len(gap_payload + b"x"),
            "gap_payload_sha256": hashlib.sha256(gap_payload + b"x").hexdigest(),
        })
        with self.assertRaises(KaizenDenied) as denied:
            self.store.record_pair(
                mismatched,
                occurrence_payload,
                gap_payload + b"x",
                session_id="session-1",
                agent_run_id="run-1",
            )
        self.assertEqual(denied.exception.code, "DENIED_PROVIDER_IO_PAIR_REPLAY_MISMATCH")

    def test_atomic_pair_rolls_back_occurrence_when_gap_insert_fails(self):
        self.conn.execute(
            "CREATE TRIGGER deny_gap_insert BEFORE INSERT ON provider_io_entries "
            "WHEN NEW.capture_kind = 'gap' BEGIN SELECT RAISE(ABORT, 'denied gap'); END"
        )
        pair, occurrence_payload, gap_payload = _hook_pair("rollback-pair")
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.record_pair(
                pair,
                occurrence_payload,
                gap_payload,
                session_id="session-1",
                agent_run_id="run-1",
            )
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM provider_io_entries").fetchone()[0], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM agent_events").fetchone()[0], 0)

    def test_identical_hook_bytes_in_distinct_pairs_remain_distinct_occurrences(self):
        first_pair, occurrence_payload, gap_payload = _hook_pair("identical-one")
        second_pair, _, _ = _hook_pair("identical-two")
        first = self.store.record_pair(
            first_pair,
            occurrence_payload,
            gap_payload,
            session_id="session-1",
            agent_run_id="run-1",
        )
        second = self.store.record_pair(
            second_pair,
            occurrence_payload,
            gap_payload,
            session_id="session-1",
            agent_run_id="run-1",
        )
        self.assertNotEqual(
            first["occurrence"]["provider_io_id"],
            second["occurrence"]["provider_io_id"],
        )
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM provider_io_entries").fetchone()[0], 4)

    def test_raw_payload_never_enters_agent_event_projection(self):
        payload = b'{"token":"raw-secret-sentinel","internal":{"reasoning":"private"}}'
        event = _event("ingress-secret", "source-secret")
        event.pop("display_text")
        ack = self.store.record(event, payload, session_id="session-1", agent_run_id="run-1")
        stored = self.conn.execute(
            "SELECT payload FROM provider_io_entries WHERE id = ?", (ack["provider_io_id"],),
        ).fetchone()
        self.assertEqual(stored[0], payload)
        bodies = [
            row[0] for row in self.conn.execute(
                "SELECT body FROM agent_events WHERE agent_run_id = 'run-1'"
            ).fetchall()
        ]
        self.assertFalse(any("raw-secret-sentinel" in body or '"token"' in body for body in bodies))

    def test_replay_and_integrity_reject_created_and_projected_event_corruption(self):
        payload = b"same visible text"
        cases = (
            ("created_event_id", "body", "PROVIDER_IO_CREATED_EVENT"),
            ("created_event_id", "content_hash", "PROVIDER_IO_CREATED_EVENT"),
            ("projected_event_id", "body", "PROVIDER_IO_PROJECTED_EVENT"),
            ("projected_event_id", "content_hash", "PROVIDER_IO_PROJECTED_EVENT"),
        )
        for index, (event_key, column, expected_code) in enumerate(cases):
            event = _event(f"integrity-{index}", f"integrity-source-{index}")
            ack = self.store.record(event, payload, session_id="session-1", agent_run_id="run-1")
            self.conn.execute(
                f"UPDATE agent_events SET {column} = ? WHERE id = ?",
                (f"tampered-{index}", ack[event_key]),
            )
            self.conn.commit()
            scanned = scan_provider_io_invariants(self.conn, limit=100)
            self.assertIn(
                expected_code,
                {
                    item["code"] for item in scanned["sample"]
                    if item["provider_io_id"] == ack["provider_io_id"]
                },
            )
            with self.assertRaises(KaizenDenied) as denied:
                self.store.replay_ack(
                    event,
                    payload_sha256=hashlib.sha256(payload).hexdigest(),
                    payload_bytes=len(payload),
                )
            self.assertEqual(denied.exception.code, "DENIED_PROVIDER_IO_REPLAY_MISMATCH")

    def test_neutral_claude_hook_transport_persists(self):
        event = validate_provider_event({
            "type": "provider-event-v1", "ingress_event_id": "claude-hook-ingress",
            "provider": "claude", "transport_id": "claude-hook",
            "vendor_session_root_id": "claude-session", "capture_kind": "status",
            "visibility": "displayed_to_user", "display_text": "hook delivered",
        })
        ack = self.store.record(
            event, b'{"hook_event_name":"status"}',
            session_id="session-1", agent_run_id="run-1",
        )
        row = self.conn.execute(
            "SELECT transport_id,provider FROM provider_io_entries WHERE id = ?",
            (ack["provider_io_id"],),
        ).fetchone()
        self.assertEqual(row, ("claude-hook", "claude"))

    def test_neutral_codex_hook_transport_persists(self):
        event = validate_provider_event({
            "type": "provider-event-v1", "ingress_event_id": "codex-hook-ingress",
            "provider": "codex", "transport_id": "codex-hook",
            "vendor_session_root_id": "codex-session", "capture_kind": "status",
            "visibility": "displayed_to_user", "display_text": "hook delivered",
        })
        ack = self.store.record(
            event, b'{"hook_event_name":"PostCompact"}',
            session_id="session-1", agent_run_id="run-1",
        )
        row = self.conn.execute(
            "SELECT transport_id,provider,payload FROM provider_io_entries WHERE id = ?",
            (ack["provider_io_id"],),
        ).fetchone()
        self.assertEqual(row, ("codex-hook", "codex", b'{"hook_event_name":"PostCompact"}'))

    def test_provider_activity_preserves_two_turn_grouping_and_order(self):
        first = _event("reasoning-1", "reasoning-source-1", kind="visible_reasoning_summary")
        second = {
            **_event("action-2", "action-source-2", kind="action_start"),
            "vendor_turn_id": "turn-2",
        }
        self.store.record(first, b"reasoning", session_id="session-1", agent_run_id="run-1")
        self.store.record(second, b"action", session_id="session-1", agent_run_id="run-1")
        bodies = [
            json.loads(row[0]) for row in self.conn.execute(
                "SELECT body FROM agent_events WHERE event_kind = 'provider_activity' ORDER BY rowid"
            ).fetchall()
        ]
        self.assertEqual([body["vendor_turn_id"] for body in bodies], ["turn-1", "turn-2"])
        self.assertEqual(
            [body["capture_kind"] for body in bodies],
            ["visible_reasoning_summary", "action_start"],
        )

    def test_driven_text_stays_activity_while_observed_text_projects_chat(self):
        observed = self.store.record(
            _event("observed-message", "observed-source"),
            b"observed", session_id="session-1", agent_run_id="run-1",
        )
        observed_body = json.loads(self.conn.execute(
            "SELECT body FROM agent_events WHERE id = ?", (observed["projected_event_id"],),
        ).fetchone()[0])
        self.assertEqual(observed_body["source"], "observed")
        self.assertEqual(observed_body["turn_id"], "turn-1")

        self.conn.execute("UPDATE agent_sessions SET controller = 'driven' WHERE id = 'session-1'")
        self.conn.commit()
        driven = self.store.record(
            {
                **_event("driven-message", "driven-source", kind="assistant_final"),
                "vendor_turn_id": "turn-2",
            },
            b"driven", session_id="session-1", agent_run_id="run-1",
        )
        kind, body_text = self.conn.execute(
            "SELECT event_kind,body FROM agent_events WHERE id = ?",
            (driven["projected_event_id"],),
        ).fetchone()
        self.assertEqual(kind, "provider_activity")
        body = json.loads(body_text)
        self.assertEqual(body["controller"], "driven")
        self.assertEqual(body["vendor_turn_id"], "turn-2")
