"""Bounded WorkflowJournal implementation fragment."""

from __future__ import annotations

from ..workflow_history_support import (
    MAX_WORKFLOW_HISTORY_EVENTS,
    MAX_WORKFLOW_HISTORY_ROWS,
    _EVENT_PREFIX,
    _EXTERNAL_EVENT_PREFIX,
    _OPTIONAL_BODY_KEYS,
    _RELAUNCH_BODY_KEYS,
    _RELAUNCH_REQUIRED_BODY_KEYS,
    _REVISION_BODY_KEYS,
    _TERMINAL_STATES,
    _TRANSITIONS,
    _deny,
    _validate_landed_event,
)


class WorkflowJournalFoldingPart:

    def _read_projection_events(self, agent_run_id: str) -> list[tuple[Any, ...]]:
        """Read at most one more than the bounded workflow fold ceiling."""

        return self._read_retry(lambda conn: list(conn.execute(
            "SELECT id,sequence_no,source_event_id,correlation_id,event_kind,marker,summary,body "
            "FROM agent_events WHERE agent_run_id = ? AND (source_event_id GLOB ? OR source_event_id GLOB ?) "
            "AND EXISTS (SELECT 1 FROM agent_runs r "
            "WHERE r.id = agent_events.agent_run_id AND r.is_test = 0) "
            "ORDER BY sequence_no,id LIMIT ?",
            (agent_run_id, f"{_EVENT_PREFIX}*", f"{_EXTERNAL_EVENT_PREFIX}*", MAX_WORKFLOW_HISTORY_EVENTS + 1),
        ).fetchall()))

    def _fold(
        self,
        events: list[tuple[Any, ...]],
        *,
        session_id: str,
        agent_run_id: str,
    ) -> list[dict[str, Any]]:
        """Fold validated snapshots in sequence order while freezing the first terminal state."""

        workflows: dict[str, dict[str, Any]] = {}
        by_tool_use: dict[str, str] = {}
        by_provider_task: dict[str, str] = {}
        original_source_by_workflow: dict[str, str] = {}
        for raw_event in events:
            event_id, sequence_no, body = _validate_landed_event(raw_event)
            if body["session_id"] != session_id or body["agent_run_id"] != agent_run_id:
                _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "scope", "projection body is outside the requested session/run")
            source_sequence = self._validate_model_io_source(body)
            if source_sequence >= sequence_no:
                _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "sequence_no", "projection precedes its model-I/O source")
            workflow_id = body["workflow_id"]
            current = workflows.get(workflow_id)
            if body["source_kind"] == "launching":
                if current is not None:
                    _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "workflow_id", "workflow has multiple creation events")
                if _RELAUNCH_REQUIRED_BODY_KEYS.issubset(body):
                    predecessor_sequence = self._validate_relaunch_creation(body, workflows, source_sequence)
                    if predecessor_sequence >= sequence_no:
                        _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "predecessor_workflow_id", "successor precedes its predecessor")
                tool_use_id = body["tool_use_id"]
                if tool_use_id in by_tool_use:
                    _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "tool_use_id", "tool identity maps to multiple workflows")
                by_tool_use[tool_use_id] = workflow_id
                original_source_by_workflow[workflow_id] = body["source_model_io_id"]
                workflows[workflow_id] = {
                    **body,
                    "original_source_model_io_id": body["source_model_io_id"],
                    "event_id": event_id,
                    "sequence_no": sequence_no,
                }
                if len(workflows) > MAX_WORKFLOW_HISTORY_ROWS:
                    _deny("DENIED_WORKFLOW_HISTORY_LIMIT", "workflows", "workflow history exceeds 1024 identities")
                continue
            if current is None:
                _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "workflow_id", "workflow update precedes its creation")
            if body["source_kind"] == "revision_recorded":
                revision_sequence, calculated_sha256 = self._validate_revision_source(body)
                if body["source_model_io_id"] != original_source_by_workflow[workflow_id]:
                    _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "source_model_io_id", "revision changed the workflow callback identity")
                if revision_sequence >= sequence_no or revision_sequence <= current["sequence_no"]:
                    _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "source_revision_id", "revision projection is stale or precedes its source")
                if calculated_sha256 != body["revision_input_sha256"]:
                    _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "revision_input_sha256", "revision input digest changed")
                if any(body[field] != current[field] for field in ("state", "control_confidence", "stop_state")):
                    _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "revision", "revision projection changed workflow state")
                current_optional = {key: current[key] for key in _OPTIONAL_BODY_KEYS if key in current}
                body_optional = {key: body[key] for key in _OPTIONAL_BODY_KEYS if key in body}
                if body_optional != current_optional:
                    _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "revision", "revision projection changed workflow identity")
                current.update(body)
                current.update({"event_id": event_id, "sequence_no": sequence_no})
                continue
            if "tool_use_id" in body and body["tool_use_id"] != current.get("tool_use_id"):
                _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "tool_use_id", "workflow tool identity changed")
            provider_task_id = body.get("provider_task_id")
            if provider_task_id is not None:
                owner = by_provider_task.get(provider_task_id)
                if owner is not None and owner != workflow_id:
                    _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "provider_task_id", "provider task maps to multiple workflows")
                if current.get("provider_task_id") not in (None, provider_task_id):
                    _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "provider_task_id", "workflow provider task identity changed")
            provider_run_id = body.get("provider_run_id")
            if provider_run_id is not None and current.get("provider_run_id") not in (None, provider_run_id):
                _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "provider_run_id", "workflow provider run identity changed")
            if current["state"] in _TERMINAL_STATES:
                continue
            if body["state"] not in _TRANSITIONS[current["state"]]:
                _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "state", "workflow state transition is invalid")
            if current["control_confidence"] == "lost" and body["control_confidence"] != "lost":
                _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "control_confidence", "lost workflow control cannot be regained from history")
            if current["stop_state"] != "not_requested" and body["stop_state"] != current["stop_state"]:
                _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "stop_state", "committed Stop state regressed or changed")
            preserved = {
                key: value for key, value in current.items()
                if key in (_OPTIONAL_BODY_KEYS | _REVISION_BODY_KEYS | _RELAUNCH_BODY_KEYS)
            }
            current.update(body)
            for key, value in preserved.items():
                current.setdefault(key, value)
            current.update({"event_id": event_id, "sequence_no": sequence_no})
            if provider_task_id is not None:
                by_provider_task[provider_task_id] = workflow_id
        return sorted(workflows.values(), key=lambda row: (row["sequence_no"], row["workflow_id"]))

    @staticmethod
    def _historical_view(row: Mapping[str, Any]) -> dict[str, Any]:
        """Return a detached historical projection that never exposes live controls or owning-query confidence."""

        view = dict(row)
        authoritative_state = view["state"]
        if authoritative_state not in _TERMINAL_STATES:
            view["last_authoritative_state"] = authoritative_state
            view["state"] = "control_lost"
        view.update({
            "control_confidence": "lost",
            "authority": "owned",
            "freshness": "historical",
            "controls": {},
        })
        return view
