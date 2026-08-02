"""Static test mixins for provider_io."""

from __future__ import annotations

from tests._provider_io_target_support import (
    DDL,
    KaizenDenied,
    Supervisor,
    _event,
    agent_runs,
    db,
    hashlib,
    mock,
    sqlite3,
    threading,
)
class ProviderCaptureSettlementTestPart1:
    def test_closed_observed_session_identity_cannot_be_reopened(self):
        supervisor = Supervisor.__new__(Supervisor)
        supervisor._provider_capture_lock = threading.RLock()
        supervisor._provider_capture_sessions = {}
        supervisor._provider_capture_runs = {}
        event = _event("after-end", "source-after-end")
        with mock.patch.object(
            db, "fetch_one", return_value=("session-closed", "closed"),
        ), mock.patch.object(
            agent_runs, "agent_run_start",
        ) as run_start:
            with self.assertRaises(KaizenDenied) as denied:
                supervisor._provider_capture_run(event)
        self.assertEqual(denied.exception.code, "DENIED_PROVIDER_SESSION_REUSE")
        run_start.assert_not_called()

    def test_session_end_retry_deduplicates_capture_then_finishes_settlement(self):
        supervisor = Supervisor.__new__(Supervisor)
        key = "codex-cli:vendor-session"
        supervisor._provider_capture_lock = threading.RLock()
        supervisor._provider_capture_sessions = {key: "session-1"}
        supervisor._provider_capture_runs = {key: "run-1"}
        terminal = {"value": False}
        supervisor._safe_reduce = lambda _run_id: {"terminal": terminal["value"]}
        supervisor._clear_ownership = mock.Mock()
        event = _event("ingress-end", "source-end", kind="session_end")
        ack = {"session_id": "session-1", "agent_run_id": "run-1"}
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        conn.execute(
            "CREATE TABLE agent_sessions(id TEXT PRIMARY KEY,state TEXT,is_test INTEGER NOT NULL)"
        )
        conn.execute(
            "INSERT INTO agent_sessions(id,state,is_test) VALUES ('session-1','open',0)"
        )
        calls = {"writes": 0, "finalizes": 0}

        def finalize(_args):
            calls["finalizes"] += 1
            terminal["value"] = True

        def write_tx(operation):
            calls["writes"] += 1
            if calls["writes"] == 1:
                raise RuntimeError("injected close failure")
            result = operation(conn, 1)
            conn.commit()
            return result

        with mock.patch.object(agent_runs, "agent_run_finalize", finalize), \
                mock.patch.object(db, "write_tx", write_tx):
            with self.assertRaises(RuntimeError):
                supervisor._settle_provider_capture(event, ack)
            self.assertEqual(supervisor._provider_capture_runs[key], "run-1")
            supervisor._settle_provider_capture(event, ack)

        self.assertEqual(calls["finalizes"], 1)
        self.assertEqual(conn.execute(
            "SELECT state FROM agent_sessions WHERE id = 'session-1'"
        ).fetchone()[0], "closed")
        self.assertNotIn(key, supervisor._provider_capture_runs)
        self.assertNotIn(key, supervisor._provider_capture_sessions)
        supervisor._clear_ownership.assert_called_once_with("run-1")

class ProviderIOSchemaMigrationTestPart1:
    def test_warm_table_is_rebuilt_for_codex_hook_without_losing_rows(self):
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        current = next(
            statement for statement in DDL
            if "CREATE TABLE IF NOT EXISTS provider_io_entries" in statement
        )
        conn.execute(current.replace(", 'codex-hook'", ""))
        conn.execute(
            "INSERT INTO provider_io_entries "
            "(id,created_at,session_id,agent_run_id,created_event_id,projected_event_id,"
            "ingress_event_id,transport_id,provider,vendor_session_root_id,capture_kind,visibility,"
            "display_text,payload_format,payload,payload_sha256,payload_bytes) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                "pio-old", "2026-07-22T00:00:00Z", "session-1", "run-1", "event-1", "event-2",
                "ingress-old", "codex-cli", "codex", "vendor-old", "status", "displayed_to_user",
                "old row", "provider-event-bytes-v1", b"old", hashlib.sha256(b"old").hexdigest(), 3,
            ),
        )
        conn.commit()

        db._migrate_provider_io_entries(conn)

        schema = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'provider_io_entries'"
        ).fetchone()[0]
        self.assertIn("'codex-hook'", schema)
        self.assertEqual(
            conn.execute(
                "SELECT transport_id,payload FROM provider_io_entries WHERE id = 'pio-old'"
            ).fetchone(),
            ("codex-cli", b"old"),
        )
