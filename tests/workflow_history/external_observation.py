"""Static test mixins for workflow_history."""

from __future__ import annotations

from tests._workflow_history_support import (
    EXTERNAL_WORKFLOW_PROJECTION_SCHEMA,
    KaizenDenied,
    SimpleNamespace,
    WorkflowJournal,
    agent_event_add,
    hashlib,
    json,
)
class WorkflowJournalTestPart4:

    def test_external_observation_rejects_raw_provider_event(self):
        """Writer input fails closed before persistence if it includes any raw provider event or text carrier."""

        observation = {
            "schema": EXTERNAL_WORKFLOW_PROJECTION_SCHEMA,
            "source": "external",
            "authority": "observational",
            "control_confidence": "none",
            "controls": {},
            "observation_key": "1" * 64,
            "root_fingerprint": "2" * 64,
            "relative_path": "77777777-7777-4777-8777-777777777777.jsonl",
            "scope": "file:" + "3" * 64,
            "provider_task_id": "task-corrupt",
            "state": "running",
            "last_event_kind": "task_started",
            "event_count": 1,
            "snapshot_sha256": "4" * 64,
            "event": {"description": "private"},
        }
        with self.assertRaises(KaizenDenied) as raw:
            self.journal.record_external(session_id="session-1", agent_run_id="run-1", observation=observation)
        self.assertEqual(raw.exception.code, "DENIED_WORKFLOW_EVENT_INVALID")

    def test_external_identity_race_returns_the_first_landed_uuid(self):
        """A competing identity winner is reread after T6 dedup instead of being replaced by the caller candidate."""

        observation = {
            "schema": EXTERNAL_WORKFLOW_PROJECTION_SCHEMA,
            "source": "external",
            "authority": "observational",
            "control_confidence": "none",
            "controls": {},
            "observation_key": "5" * 64,
            "root_fingerprint": "6" * 64,
            "relative_path": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb.jsonl",
            "scope": "file:" + "7" * 64,
            "provider_task_id": "task-race",
            "state": "running",
            "last_event_kind": "task_started",
            "event_count": 1,
        }
        observation["snapshot_sha256"] = hashlib.sha256(
            json.dumps(observation, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        winner = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
        raced = False

        def racing_writer(args):
            nonlocal raced
            payload = json.loads(args.payload_json)
            if not raced and payload["source_event_id"].startswith("workflow_external_projection:v1:identity:"):
                raced = True
                body = json.loads(payload["body"])
                body["workflow_id"] = winner
                payload["body"] = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                payload["correlation_id"] = winner
                agent_event_add(SimpleNamespace(**{**vars(args), "payload_json": json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))}))
            return agent_event_add(args)

        journal = WorkflowJournal(
            event_writer=racing_writer,
            read_retry=lambda operation: operation(self.conn),
            ensure_schema=lambda: None,
            uuid_factory=self._workflow_uuid,
        )
        recorded = journal.record_external(session_id="session-1", agent_run_id="run-1", observation=observation)
        self.assertEqual(recorded["workflow_id"], winner)
        self.assertEqual(journal.page(session_id="session-1", agent_run_id="run-1")["workflows"][0]["workflow_id"], winner)
