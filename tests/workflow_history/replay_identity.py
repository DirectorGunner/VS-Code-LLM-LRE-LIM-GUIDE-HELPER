"""Static test mixins for workflow_history."""

from __future__ import annotations

from tests._workflow_history_support import (
    DDL,
    INDEXES,
    KaizenDenied,
    MAX_WORKFLOW_EVENT_BYTES,
    ModelIOStore,
    WorkflowJournal,
    agent_event_add,
    build_workflow_relaunch_intent,
    hashlib,
    json,
    patch,
    sqlite3,
    uuid,
    workflow_input_sha256,
    workflow_relaunch_intent_sha256,
)
class WorkflowJournalTestPart1:

    def setUp(self) -> None:
        """Create exact event/model-I/O tables, minimal parent rows, and deterministic transaction providers."""

        self.conn = sqlite3.connect(":memory:")
        self.addCleanup(self.conn.close)
        self.conn.executescript(
            "CREATE TABLE agent_sessions(id TEXT PRIMARY KEY,is_test INTEGER NOT NULL);"
            "CREATE TABLE agent_runs("
            "id TEXT PRIMARY KEY,session_id TEXT,state TEXT,failure_category TEXT,is_test INTEGER NOT NULL);"
            "CREATE TABLE agent_events("
            "id TEXT PRIMARY KEY,created_at TEXT NOT NULL,agent_run_id TEXT NOT NULL,sequence_no INTEGER NOT NULL,"
            "source_event_id TEXT,correlation_id TEXT,event_kind TEXT NOT NULL,marker TEXT NOT NULL,code TEXT,name TEXT,"
            "status_message TEXT,summary TEXT NOT NULL,body TEXT NOT NULL,content_hash TEXT NOT NULL);"
            "CREATE UNIQUE INDEX idx_agent_events_source ON agent_events(agent_run_id,source_event_id) "
            "WHERE source_event_id IS NOT NULL;"
        )
        self.conn.execute(next(stmt for stmt in DDL if "CREATE TABLE IF NOT EXISTS model_io_entries" in stmt))
        for statement in INDEXES:
            if "idx_model_io_" in statement:
                self.conn.execute(statement)
        self.conn.execute(
            "INSERT INTO agent_sessions(id,is_test) VALUES ('session-1',0),('session-2',0)"
        )
        self.conn.execute(
            "INSERT INTO agent_runs(id,session_id,state,is_test) VALUES "
            "('run-1','session-1','running',0),('run-2','session-2','running',0)"
        )
        self.conn.commit()
        self._clock_tick = 0
        self._model_event_tick = 0
        self._t6_event_tick = 0
        self._uuid_tick = 0
        self.store = ModelIOStore(
            write_tx=self._write_tx,
            read_retry=lambda operation: operation(self.conn),
            ensure_schema=lambda: None,
            clock=self._clock,
            event_id_factory=self._model_event_id,
        )
        patches = (
            patch("kaizen_components.agent_run_state.lifecycle.write_tx", self._write_tx),
            patch("kaizen_components.agent_run_state.lifecycle.now", self._clock),
            patch("kaizen_components.agent_run_state.lifecycle.new_id", self._t6_event_id),
        )
        for active in patches:
            active.start()
            self.addCleanup(active.stop)
        self.journal = WorkflowJournal(
            event_writer=agent_event_add,
            read_retry=lambda operation: operation(self.conn),
            ensure_schema=lambda: None,
            uuid_factory=self._workflow_uuid,
        )

    def _write_tx(self, operation):
        """Run one production-style operation atomically and roll back every failure."""

        self.conn.execute("BEGIN")
        try:
            result = operation(self.conn, 1)
            self.conn.commit()
            return result
        except Exception:
            self.conn.rollback()
            raise

    def _clock(self) -> str:
        """Return deterministic increasing timestamps."""

        self._clock_tick += 1
        return f"2026-07-18T00:00:{self._clock_tick:02d}+00:00"

    def _model_event_id(self) -> str:
        """Return one unique D15 event identity."""

        self._model_event_tick += 1
        return f"ae-model-{self._model_event_tick}"

    def _t6_event_id(self, prefix: str) -> str:
        """Return one unique T6 event identity while preserving the requested prefix."""

        self._t6_event_tick += 1
        return f"{prefix}-workflow-{self._t6_event_tick}"

    def _workflow_uuid(self) -> uuid.UUID:
        """Return a different valid UUIDv4 candidate on every creation attempt."""

        self._uuid_tick += 1
        return uuid.UUID(int=self._uuid_tick, version=4)

    def _inbound(
        self,
        source: str,
        boundary_kind: str,
        *,
        session_id: str = "session-1",
        agent_run_id: str = "run-1",
    ) -> str:
        """Commit one exact inbound D15 occurrence and return its stable identity."""

        ack = self.store.commit_inbound(
            session_id=session_id,
            agent_run_id=agent_run_id,
            source_event_id=source,
            boundary_kind=boundary_kind,
            payload=json.dumps({"source": source}, separators=(",", ":")).encode("utf-8"),
        )
        return ack["model_io_id"]

    def _launch(self, source: str, tool_use_id: str) -> dict:
        """Commit and journal one workflow creation."""

        return self.journal.record(
            session_id="session-1",
            agent_run_id="run-1",
            source_model_io_id=self._inbound(source, "callback_input"),
            source_kind="launching",
            state="launching",
            tool_use_id=tool_use_id,
        )

    def _workflow_launch(self, source: str, tool_use_id: str) -> tuple[dict, str, dict, dict]:
        """Commit a canonical Workflow callback and its launching projection for revision tests."""

        workflow_input = {"script": source, "args": {"cache": "preserve"}}
        callback = {
            "callback": "canUseTool",
            "tool_name": "Workflow",
            "tool_input": workflow_input,
            "options": {"toolUseID": tool_use_id},
        }
        original = self.store.commit_inbound(
            session_id="session-1",
            agent_run_id="run-1",
            source_event_id=f"callback:{tool_use_id}",
            boundary_kind="callback_input",
            payload=json.dumps(callback, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"),
        )["model_io_id"]
        launched = self.journal.record(
            session_id="session-1",
            agent_run_id="run-1",
            source_model_io_id=original,
            source_kind="launching",
            state="launching",
            tool_use_id=tool_use_id,
        )
        return launched, original, callback, workflow_input

    def _workflow_revision(
        self,
        original: str,
        callback: dict,
        workflow_input: dict,
        source_event_id: str,
    ) -> tuple[str, str]:
        """Record one canonical immutable Workflow revision and return its identity and input digest."""

        envelope = {
            "edited_payload": {**callback, "tool_input": workflow_input},
            "reason": source_event_id,
            "revises_model_io_id": original,
        }
        payload = json.dumps(envelope, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        revision = self.store.record_revision(
            session_id="session-1",
            agent_run_id="run-1",
            source_event_id=source_event_id,
            payload=payload,
            revises_model_io_id=original,
        )
        digest = hashlib.sha256(
            json.dumps(workflow_input, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        return revision["model_io_id"], digest

    def _sdk_update(
        self,
        workflow_id: str,
        source: str,
        source_kind: str,
        state: str,
        *,
        tool_use_id: str | None = None,
        provider_task_id: str | None = None,
        provider_run_id: str | None = None,
        stop_state: str = "not_requested",
    ) -> dict:
        """Commit an SDK-message occurrence and journal one linked workflow update."""

        return self.journal.record(
            session_id="session-1",
            agent_run_id="run-1",
            source_model_io_id=self._inbound(source, "sdk_message"),
            source_kind=source_kind,
            state=state,
            workflow_id=workflow_id,
            tool_use_id=tool_use_id,
            provider_task_id=provider_task_id,
            provider_run_id=provider_run_id,
            stop_state=stop_state,
        )

    def test_creation_replay_uses_persisted_uuid_and_rejects_changed_metadata(self):
        """A retry may mint a throwaway UUID candidate, but T6 reread returns the first durable mapping and rejects drift."""

        source_model_io_id = self._inbound("callback-1", "callback_input")
        arguments = {
            "session_id": "session-1",
            "agent_run_id": "run-1",
            "source_model_io_id": source_model_io_id,
            "source_kind": "launching",
            "state": "launching",
            "tool_use_id": "tool-1",
        }
        first = self.journal.record(**arguments)
        replay = self.journal.record(**arguments)
        self.assertNotEqual(self._uuid_tick, 1, "the replay should prove a fresh candidate cannot replace persisted identity")
        self.assertEqual(replay["workflow_id"], first["workflow_id"])
        self.assertTrue(replay["deduplicated"])
        row = self.conn.execute(
            "SELECT correlation_id,event_kind,marker,body FROM agent_events "
            "WHERE source_event_id LIKE 'workflow_projection:v1:%'"
        ).fetchone()
        self.assertEqual(row[:3], (first["workflow_id"], "verification", "point"))
        self.assertLessEqual(len(row[3].encode("utf-8")), MAX_WORKFLOW_EVENT_BYTES)
        self.assertEqual(
            self.conn.execute(
                "SELECT COUNT(*) FROM agent_events WHERE source_event_id LIKE 'workflow_projection:v1:%'"
            ).fetchone()[0],
            1,
        )
        with self.assertRaises(KaizenDenied) as changed:
            self.journal.record(**arguments, provider_run_id="different-run")
        self.assertEqual(changed.exception.code, "DENIED_WORKFLOW_REPLAY_MISMATCH")

    def test_relaunch_creation_binds_accepted_intent_predecessor_and_successor_callback_durably(self):
        """A successor creation survives replay only when every immutable relaunch boundary is causally linked."""

        launched, original, _callback, source_input = self._workflow_launch("return 1", "tool-predecessor")
        predecessor_id = launched["workflow_id"]
        self._sdk_update(
            predecessor_id, "output-predecessor", "workflow_output", "launching",
            tool_use_id="tool-predecessor", provider_task_id="task-predecessor",
            provider_run_id="wf_predecessor-run-1",
        )
        self._sdk_update(
            predecessor_id, "started-predecessor", "task_started", "running",
            provider_task_id="task-predecessor", provider_run_id="wf_predecessor-run-1",
        )
        self._sdk_update(
            predecessor_id, "terminal-predecessor", "task_notification", "killed",
            provider_task_id="task-predecessor", provider_run_id="wf_predecessor-run-1",
        )
        intent = build_workflow_relaunch_intent("resume", source_input, {
            "workflow_id": predecessor_id,
            "session_id": "session-1",
            "source_model_io_id": original,
            "input_sha256": workflow_input_sha256(source_input),
            "state": "killed",
            "source": "kaizen",
            "provider_run_id": "wf_predecessor-run-1",
        }, session_id="session-1")
        intent_payload = json.dumps(intent, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        prepared = self.store.prepare_outbound(
            session_id="session-1", agent_run_id="run-1", source_event_id="relaunch-intent",
            boundary_kind="control_request", payload=intent_payload,
        )
        self.store.transition_outbound(
            model_io_id=prepared["model_io_id"], delivery_state="accepted",
            transition_source_id="relaunch-intent-accepted",
        )
        successor_callback = {
            "callback": "canUseTool", "tool_name": "Workflow", "tool_input": intent["expected_input"],
            "options": {"toolUseID": "tool-successor"},
        }
        successor_source = self.store.commit_inbound(
            session_id="session-1", agent_run_id="run-1", source_event_id="callback-successor",
            boundary_kind="callback_input",
            payload=json.dumps(successor_callback, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(),
        )["model_io_id"]
        arguments = {
            "session_id": "session-1",
            "agent_run_id": "run-1",
            "source_model_io_id": successor_source,
            "source_kind": "launching",
            "state": "launching",
            "tool_use_id": "tool-successor",
            "predecessor_workflow_id": predecessor_id,
            "relaunch_route": "resume",
            "relaunch_intent_model_io_id": prepared["model_io_id"],
            "relaunch_intent_sha256": workflow_relaunch_intent_sha256(intent),
            "relaunch_expected_input_sha256": intent["expected_input_sha256"],
        }
        first = self.journal.record(**arguments)
        self.store.transition_outbound(
            model_io_id=prepared["model_io_id"], delivery_state="committed",
            transition_source_id="relaunch-intent-committed",
        )
        replay = self.journal.record(**arguments)
        self.assertEqual(replay["workflow_id"], first["workflow_id"])
        self.assertTrue(replay["deduplicated"])
        row = next(
            item for item in self.journal.page(session_id="session-1", agent_run_id="run-1")["workflows"]
            if item["workflow_id"] == first["workflow_id"]
        )
        self.assertEqual(row["predecessor_workflow_id"], predecessor_id)
        self.assertEqual(row["relaunch_intent_model_io_id"], prepared["model_io_id"])
        self.assertEqual(row["relaunch_route"], "resume")
        self.assertNotIn("source_revision_id", row)

        transition = self.conn.execute(
            "SELECT id,body FROM agent_events WHERE correlation_id = ? ORDER BY sequence_no LIMIT 1 OFFSET 1",
            (prepared["model_io_id"],),
        ).fetchone()
        transition_body = json.loads(transition[1])
        transition_body["source_revision_id"] = "revision-injected"
        self.conn.execute(
            "UPDATE agent_events SET body = ? WHERE id = ?",
            (json.dumps(transition_body, sort_keys=True, separators=(",", ":")), transition[0]),
        )
        with self.assertRaises(KaizenDenied) as conditional_drift:
            self.journal.page(session_id="session-1", agent_run_id="run-1")
        self.assertEqual(conditional_drift.exception.code, "DENIED_WORKFLOW_HISTORY_LINEAGE")
        self.conn.execute("UPDATE agent_events SET body = ? WHERE id = ?", (transition[1], transition[0]))
        self.conn.commit()

        prepared_only = self.store.prepare_outbound(
            session_id="session-1", agent_run_id="run-1", source_event_id="relaunch-intent-prepared-only",
            boundary_kind="control_request", payload=intent_payload,
        )
        denied_arguments = {
            **arguments,
            "relaunch_intent_model_io_id": prepared_only["model_io_id"],
            "tool_use_id": "tool-denied-successor",
            "source_model_io_id": self.store.commit_inbound(
                session_id="session-1", agent_run_id="run-1", source_event_id="callback-denied-successor",
                boundary_kind="callback_input",
                payload=json.dumps({
                    **successor_callback, "options": {"toolUseID": "tool-denied-successor"},
                }, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(),
            )["model_io_id"],
        }
        for name, changed in {
            "prepared_only": denied_arguments,
            "foreign_intent": {**denied_arguments, "relaunch_intent_model_io_id": original},
            "changed_hash": {**denied_arguments, "relaunch_intent_sha256": "0" * 64},
            "changed_route": {**denied_arguments, "relaunch_route": "restart"},
        }.items():
            with self.subTest(name=name), self.assertRaises(KaizenDenied) as denied:
                self.journal.record(**changed)
            self.assertEqual(denied.exception.code, "DENIED_WORKFLOW_HISTORY_LINEAGE")
