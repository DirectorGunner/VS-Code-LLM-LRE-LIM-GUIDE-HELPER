"""Static test mixins for workflow_history."""

from __future__ import annotations

from tests._workflow_history_support import (
    KaizenDenied,
    build_workflow_relaunch_intent,
    json,
    workflow_relaunch_intent_sha256,
)
class WorkflowJournalTestPart2:

    def test_projection_requires_committed_exact_boundary_and_same_session_run(self):
        """Cross-run, wrong-boundary, and outbound-prepared evidence cannot authorize a workflow projection."""

        cross_run = self._inbound("cross-run", "callback_input", session_id="session-2", agent_run_id="run-2")
        with self.assertRaises(KaizenDenied) as cross:
            self.journal.record(
                session_id="session-1",
                agent_run_id="run-1",
                source_model_io_id=cross_run,
                source_kind="launching",
                state="launching",
                tool_use_id="tool-cross",
            )
        self.assertEqual(cross.exception.code, "DENIED_WORKFLOW_HISTORY_LINEAGE")

        wrong_boundary = self._inbound("wrong-boundary", "sdk_message")
        with self.assertRaises(KaizenDenied) as wrong:
            self.journal.record(
                session_id="session-1",
                agent_run_id="run-1",
                source_model_io_id=wrong_boundary,
                source_kind="launching",
                state="launching",
                tool_use_id="tool-wrong",
            )
        self.assertEqual(wrong.exception.code, "DENIED_WORKFLOW_HISTORY_LINEAGE")

        prepared = self.store.prepare_outbound(
            session_id="session-1",
            agent_run_id="run-1",
            source_event_id="outbound-control",
            boundary_kind="control_request",
            payload=b'{"op":"stop"}',
        )
        created = self._launch("callback-prepared", "tool-prepared")
        with self.assertRaises(KaizenDenied) as outbound:
            self.journal.record(
                session_id="session-1",
                agent_run_id="run-1",
                source_model_io_id=prepared["model_io_id"],
                source_kind="stop_accepted",
                state="stopping",
                workflow_id=created["workflow_id"],
                provider_task_id="task-prepared",
                stop_state="accepted",
            )
        self.assertEqual(outbound.exception.code, "DENIED_WORKFLOW_HISTORY_LINEAGE")

    def test_restart_proof_uses_durable_terminal_execution_and_rejects_tampering_or_extra_callbacks(self):
        """Restart brightens only from exact persisted predecessor, intent, callback, and fresh terminal execution."""

        launched, original, callback, source_input = self._workflow_launch("return 1", "tool-restart-source")
        predecessor_id = launched["workflow_id"]

        def sdk_event(
            workflow_id: str,
            source_event_id: str,
            value: dict,
            source_kind: str,
            state: str,
            *,
            tool_use_id: str | None = None,
            provider_task_id: str | None = None,
            provider_run_id: str | None = None,
        ) -> dict:
            source_model_io_id = self.store.commit_inbound(
                session_id="session-1",
                agent_run_id="run-1",
                source_event_id=source_event_id,
                boundary_kind="sdk_message",
                payload=json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(),
            )["model_io_id"]
            return self.journal.record(
                session_id="session-1",
                agent_run_id="run-1",
                workflow_id=workflow_id,
                source_model_io_id=source_model_io_id,
                source_kind=source_kind,
                state=state,
                tool_use_id=tool_use_id,
                provider_task_id=provider_task_id,
                provider_run_id=provider_run_id,
            )

        sdk_event(
            predecessor_id,
            "restart-source-output",
            {"subtype": "workflow_output", "task_id": "task-restart-source"},
            "workflow_output",
            "launching",
            tool_use_id="tool-restart-source",
            provider_task_id="task-restart-source",
            provider_run_id="wf_restart-source-run",
        )
        sdk_event(
            predecessor_id,
            "restart-source-started",
            {"subtype": "task_started", "task_id": "task-restart-source"},
            "task_started",
            "running",
            provider_task_id="task-restart-source",
            provider_run_id="wf_restart-source-run",
        )
        sdk_event(
            predecessor_id,
            "restart-source-terminal",
            {"subtype": "task_notification", "task_id": "task-restart-source", "status": "completed"},
            "task_notification",
            "completed",
            provider_task_id="task-restart-source",
            provider_run_id="wf_restart-source-run",
        )
        revision_id, revision_sha256 = self._workflow_revision(
            original,
            callback,
            source_input,
            "restart-source-revision",
        )
        self.journal.record_revision_lineage(
            session_id="session-1",
            agent_run_id="run-1",
            workflow_id=predecessor_id,
            source_model_io_id=original,
            source_revision_id=revision_id,
            revision_input_sha256=revision_sha256,
            revision_route="save",
        )
        intent = build_workflow_relaunch_intent("restart", source_input, {
            "workflow_id": predecessor_id,
            "session_id": "session-1",
            "source_model_io_id": original,
            "source_revision_id": revision_id,
            "revision_input_sha256": revision_sha256,
            "state": "completed",
            "source": "kaizen",
            "provider_run_id": "wf_restart-source-run",
        }, session_id="session-1")
        prepared = self.store.prepare_outbound(
            session_id="session-1",
            agent_run_id="run-1",
            source_event_id="restart-intent",
            boundary_kind="control_request",
            payload=json.dumps(intent, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(),
        )
        self.store.transition_outbound(
            model_io_id=prepared["model_io_id"],
            delivery_state="accepted",
            transition_source_id="restart-intent-accepted",
        )
        successor_callback = {
            "callback": "canUseTool",
            "tool_name": "Workflow",
            "tool_input": intent["expected_input"],
            "options": {"toolUseID": "tool-restart-successor"},
        }
        successor_source = self.store.commit_inbound(
            session_id="session-1",
            agent_run_id="run-1",
            source_event_id="restart-successor-callback",
            boundary_kind="callback_input",
            turn_id="turn-restart",
            payload=json.dumps(
                successor_callback,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode(),
        )["model_io_id"]
        successor = self.journal.record(
            session_id="session-1",
            agent_run_id="run-1",
            source_model_io_id=successor_source,
            source_kind="launching",
            state="launching",
            tool_use_id="tool-restart-successor",
            predecessor_workflow_id=predecessor_id,
            relaunch_route="restart",
            relaunch_intent_model_io_id=prepared["model_io_id"],
            relaunch_intent_sha256=workflow_relaunch_intent_sha256(intent),
            relaunch_expected_input_sha256=intent["expected_input_sha256"],
            relaunch_source_revision_id=revision_id,
        )
        successor_id = successor["workflow_id"]
        sdk_event(
            successor_id,
            "restart-successor-output",
            {"subtype": "workflow_output", "task_id": "task-restart-successor"},
            "workflow_output",
            "launching",
            tool_use_id="tool-restart-successor",
            provider_task_id="task-restart-successor",
            provider_run_id="wf_restart-successor-run",
        )
        sdk_event(
            successor_id,
            "restart-successor-started",
            {"subtype": "task_started", "task_id": "task-restart-successor"},
            "task_started",
            "running",
            provider_task_id="task-restart-successor",
            provider_run_id="wf_restart-successor-run",
        )
        successor_terminal = sdk_event(
            successor_id,
            "restart-successor-terminal",
            {"subtype": "task_notification", "task_id": "task-restart-successor", "status": "completed"},
            "task_notification",
            "completed",
            provider_task_id="task-restart-successor",
            provider_run_id="wf_restart-successor-run",
        )
        self.store.transition_outbound(
            model_io_id=prepared["model_io_id"],
            delivery_state="committed",
            transition_source_id="restart-intent-committed",
        )
        proof = self.journal.build_relaunch_route_proof(
            session_id="session-1",
            agent_run_id="run-1",
            successor_workflow_id=successor_id,
        )
        self.assertIsNotNone(proof)
        assert proof is not None
        self.assertEqual(proof["route"], "restart")
        self.assertEqual(proof["source_revision_id"], revision_id)
        self.assertEqual(proof["workflow_tool_call_count"], 1)
        self.assertEqual(proof["unauthorized_effect_count"], 0)
        self.assertTrue(proof["fresh_execution"])
        terminal_model_io_id = successor_terminal["projection"]["source_model_io_id"]
        original_payload = self.conn.execute(
            "SELECT payload FROM model_io_entries WHERE id = ?",
            (terminal_model_io_id,),
        ).fetchone()[0]
        self.conn.execute(
            "UPDATE model_io_entries SET payload = ? WHERE id = ?",
            (b"{}", terminal_model_io_id),
        )
        self.assertIsNone(self.journal.build_relaunch_route_proof(
            session_id="session-1",
            agent_run_id="run-1",
            successor_workflow_id=successor_id,
        ))
        self.conn.execute(
            "UPDATE model_io_entries SET payload = ? WHERE id = ?",
            (original_payload, terminal_model_io_id),
        )
        self.conn.commit()
        self.store.commit_inbound(
            session_id="session-1",
            agent_run_id="run-1",
            source_event_id="restart-extra-top-level-callback",
            boundary_kind="callback_input",
            turn_id="turn-restart",
            payload=json.dumps({
                "callback": "canUseTool",
                "tool_name": "Read",
                "tool_input": {"path": "README.md"},
                "options": {"toolUseID": "tool-unexpected"},
            }, sort_keys=True, separators=(",", ":")).encode(),
        )
        self.assertIsNone(self.journal.build_relaunch_route_proof(
            session_id="session-1",
            agent_run_id="run-1",
            successor_workflow_id=successor_id,
        ))

    def test_save_and_edit_revision_lineage_is_durable_distinct_and_metadata_only(self):
        """Save/Edit append distinct exact links; duplicate replay deduplicates and later events retain lineage."""

        launched, original, callback, original_input = self._workflow_launch("private original source", "tool-revision")
        save_revision, save_digest = self._workflow_revision(
            original,
            callback,
            original_input,
            "revision-save",
        )
        with self.assertRaises(KaizenDenied) as edit_first:
            self.journal.record_revision_lineage(
                session_id="session-1",
                agent_run_id="run-1",
                workflow_id=launched["workflow_id"],
                source_model_io_id=original,
                source_revision_id=save_revision,
                revision_input_sha256=save_digest,
                revision_route="edit",
            )
        self.assertEqual(edit_first.exception.code, "DENIED_WORKFLOW_REVISION_LINEAGE")
        save = self.journal.record_revision_lineage(
            session_id="session-1",
            agent_run_id="run-1",
            workflow_id=launched["workflow_id"],
            source_model_io_id=original,
            source_revision_id=save_revision,
            revision_input_sha256=save_digest,
            revision_route="save",
        )
        replay = self.journal.record_revision_lineage(
            session_id="session-1",
            agent_run_id="run-1",
            workflow_id=launched["workflow_id"],
            source_model_io_id=original,
            source_revision_id=save_revision,
            revision_input_sha256=save_digest,
            revision_route="save",
        )
        self.assertEqual(replay["event_id"], save["event_id"])
        self.assertTrue(replay["deduplicated"])

        second_save_revision, second_save_digest = self._workflow_revision(
            original,
            callback,
            original_input,
            "revision-second-save",
        )
        with self.assertRaises(KaizenDenied) as second_save:
            self.journal.record_revision_lineage(
                session_id="session-1",
                agent_run_id="run-1",
                workflow_id=launched["workflow_id"],
                source_model_io_id=original,
                source_revision_id=second_save_revision,
                revision_input_sha256=second_save_digest,
                revision_route="save",
            )
        self.assertEqual(second_save.exception.code, "DENIED_WORKFLOW_REVISION_LINEAGE")

        edited_input = {"script": "private edited source", "args": {"cache": "preserve"}}
        edit_revision, edit_digest = self._workflow_revision(original, callback, edited_input, "revision-edit")
        edit = self.journal.record_revision_lineage(
            session_id="session-1",
            agent_run_id="run-1",
            workflow_id=launched["workflow_id"],
            source_model_io_id=original,
            source_revision_id=edit_revision,
            revision_input_sha256=edit_digest,
            revision_route="edit",
        )
        self.assertNotEqual(edit["source_event_id"], save["source_event_id"])
        self._sdk_update(
            launched["workflow_id"],
            "revision-followup",
            "task_started",
            "running",
            provider_task_id="task-revision",
        )
        late_replay = self.journal.record_revision_lineage(
            session_id="session-1",
            agent_run_id="run-1",
            workflow_id=launched["workflow_id"],
            source_model_io_id=original,
            source_revision_id=edit_revision,
            revision_input_sha256=edit_digest,
            revision_route="edit",
        )
        self.assertEqual(late_replay["event_id"], edit["event_id"])
        self.assertTrue(late_replay["deduplicated"])
        row = self.journal.page(session_id="session-1", agent_run_id="run-1")["workflows"][0]
        self.assertEqual(row["original_source_model_io_id"], original)
        self.assertEqual(row["source_revision_id"], edit_revision)
        self.assertEqual(row["revision_input_sha256"], edit_digest)
        self.assertEqual(row["revision_route"], "edit")
        self.assertEqual(row["controls"], {})
        revision_bodies = [
            json.loads(item[0])
            for item in self.conn.execute(
                "SELECT body FROM agent_events WHERE source_event_id LIKE 'workflow_projection:v1:%' ORDER BY sequence_no"
            ).fetchall()
            if json.loads(item[0]).get("source_kind") == "revision_recorded"
        ]
        self.assertEqual([item["revision_route"] for item in revision_bodies], ["save", "edit"])
        self.assertTrue(all(set(item) <= {
            "schema", "source", "workflow_id", "session_id", "agent_run_id", "source_model_io_id",
            "source_kind", "state", "control_confidence", "stop_state", "tool_use_id", "provider_task_id",
            "provider_run_id", "source_revision_id", "revision_input_sha256", "revision_route",
        } for item in revision_bodies))
        self.assertNotIn("private original source", " ".join(json.dumps(item) for item in revision_bodies))
        self.assertNotIn("private edited source", " ".join(json.dumps(item) for item in revision_bodies))
