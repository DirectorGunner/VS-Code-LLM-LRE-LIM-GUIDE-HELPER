"""Owned Workflow occurrence state machine and idempotent Stop projection."""

from __future__ import annotations

import copy
import uuid
from collections.abc import Mapping
from typing import Any

from .workflow_contract import (
    _TASK_PATCH_STATES,
    _TERMINAL_STATES,
    WorkflowServiceError,
    _bounded_integer,
    _bounded_text,
    _copy_digest_metadata,
    _identifier,
    _sha256,
)


class WorkflowProjection:
    """Normalize committed Workflow/tool/task evidence into stable Kaizen workflow occurrences and idempotent Stop decisions."""

    def __init__(self) -> None:
        """Create empty occurrence and provider-identity indexes for one owning query."""

        self._by_id: dict[str, dict[str, Any]] = {}
        self._by_tool_use: dict[str, str] = {}
        self._by_provider_task: dict[str, str] = {}

    def apply(
        self,
        event: Mapping[str, Any],
        *,
        session_id: str,
        agent_run_id: str,
        turn_id: str | None = None,
    ) -> dict[str, Any]:
        """Apply one already-committed normalized event and return the changed occurrence or an explicit denial."""

        kind = event.get("kind")
        if kind == "launching":
            return self._launching(event, session_id=session_id, agent_run_id=agent_run_id, turn_id=turn_id)
        if kind == "workflow_output":
            return self._workflow_output(event)
        if kind in {"task_started", "task_progress", "task_updated", "task_notification"}:
            return self._task_event(kind, event)
        raise WorkflowServiceError("DENIED_WORKFLOW_EVENT_INVALID", "kind")

    def _launching(
        self,
        event: Mapping[str, Any],
        *,
        session_id: str,
        agent_run_id: str,
        turn_id: str | None,
    ) -> dict[str, Any]:
        """Create one random occurrence for a committed Workflow tool use and replay it idempotently by tool-use ID."""

        tool_use_id = _identifier(event.get("tool_use_id"), "tool_use_id")
        existing_id = self._by_tool_use.get(tool_use_id)
        if existing_id is not None:
            return copy.deepcopy(self._by_id[existing_id])
        if "input" in event:
            raise WorkflowServiceError("DENIED_WORKFLOW_EVENT_INVALID", "input")
        workflow_id = str(uuid.uuid4())
        source_model_io_id = _identifier(event.get("source_model_io_id"), "source_model_io_id")
        occurrence = {
            "workflow_id": workflow_id,
            "session_id": _identifier(session_id, "session_id"),
            "agent_run_id": _identifier(agent_run_id, "agent_run_id"),
            "turn_id": _identifier(turn_id, "turn_id") if turn_id is not None else None,
            "tool_use_id": tool_use_id,
            "source_model_io_id": source_model_io_id,
            "last_event_model_io_id": source_model_io_id,
            "state": "launching",
            "stop_issued": False,
            "control_confidence": "owning_query",
            "input_sha256": _sha256(event.get("input_sha256"), "input_sha256"),
            "input_bytes": _bounded_integer(event.get("input_bytes"), "input_bytes"),
            "source_kind": _bounded_text(event.get("source_kind"), "source_kind", 32),
        }
        for field in ("workflow_name", "title"):
            if field in event:
                occurrence[field] = _bounded_text(event.get(field), field)
        self._by_id[workflow_id] = occurrence
        self._by_tool_use[tool_use_id] = workflow_id
        return copy.deepcopy(occurrence)

    def _workflow_output(self, event: Mapping[str, Any]) -> dict[str, Any]:
        """Bind a successful WorkflowOutput to provider IDs or terminalize a nonempty provider error."""

        tool_use_id = _identifier(event.get("tool_use_id"), "tool_use_id")
        workflow_id = self._by_tool_use.get(tool_use_id)
        if workflow_id is None:
            raise WorkflowServiceError("DENIED_WORKFLOW_UNKNOWN_TASK", "tool_use_id")
        occurrence = self._by_id[workflow_id]
        occurrence["last_event_model_io_id"] = _identifier(
            event.get("source_model_io_id"), "source_model_io_id",
        )
        error_code = event.get("error_code")
        if error_code is not None:
            occurrence.update({
                "state": "failed_to_start",
                "error_code": _bounded_text(error_code, "error_code", 128),
            })
            _copy_digest_metadata(occurrence, event, "error")
            return copy.deepcopy(occurrence)
        task_id = _identifier(event.get("task_id"), "task_id")
        collision = self._by_provider_task.get(task_id)
        if collision is not None and collision != workflow_id:
            raise WorkflowServiceError("DENIED_WORKFLOW_EVENT_INVALID", "task_id")
        occurrence.update({"provider_task_id": task_id, "state": "launching"})
        for source, target, maximum in (("run_id", "provider_run_id", 256), ("workflow_name", "workflow_name", 256)):
            if source in event:
                occurrence[target] = _bounded_text(event.get(source), source, maximum)
        _copy_digest_metadata(occurrence, event, "summary")
        self._by_provider_task[task_id] = workflow_id
        return copy.deepcopy(occurrence)

    def _task_event(self, kind: str, event: Mapping[str, Any]) -> dict[str, Any]:
        """Merge one committed task event by provider task ID while preserving terminal race winners."""

        task_id = _identifier(event.get("task_id"), "task_id")
        workflow_id = self._by_provider_task.get(task_id)
        if workflow_id is None:
            raise WorkflowServiceError("DENIED_WORKFLOW_UNKNOWN_TASK", "task_id")
        occurrence = self._by_id[workflow_id]
        if occurrence["state"] in _TERMINAL_STATES:
            ignored = copy.deepcopy(occurrence)
            ignored["_projection_ignored"] = True
            return ignored
        occurrence["last_event_model_io_id"] = _identifier(
            event.get("source_model_io_id"), "source_model_io_id",
        )
        if kind == "task_started":
            if occurrence["state"] != "stopping":
                occurrence["state"] = "running"
            for field, maximum in (("workflow_name", 256), ("task_type", 128)):
                if field in event:
                    occurrence[field] = _bounded_text(event.get(field), field, maximum)
            _copy_digest_metadata(occurrence, event, "description")
        elif kind == "task_progress":
            if "last_tool_name" in event:
                occurrence["last_tool_name"] = _bounded_text(event.get("last_tool_name"), "last_tool_name")
            for field in ("description", "summary", "usage"):
                _copy_digest_metadata(occurrence, event, field)
        elif kind == "task_updated":
            patch = event.get("patch")
            allowed = {
                "status", "end_time", "total_paused_ms", "is_backgrounded",
                "description_sha256", "description_bytes", "error_sha256", "error_bytes",
            }
            if not isinstance(patch, Mapping) or set(patch) - allowed:
                raise WorkflowServiceError("DENIED_WORKFLOW_EVENT_INVALID", "patch")
            status_value = patch.get("status")
            if status_value is not None and status_value not in _TASK_PATCH_STATES:
                raise WorkflowServiceError("DENIED_WORKFLOW_EVENT_INVALID", "patch.status")
            if "end_time" in patch:
                occurrence["end_time"] = _bounded_text(patch.get("end_time"), "patch.end_time", 128)
            if "total_paused_ms" in patch:
                occurrence["total_paused_ms"] = _bounded_integer(
                    patch.get("total_paused_ms"), "patch.total_paused_ms", 2**53 - 1,
                )
            if "is_backgrounded" in patch:
                if not isinstance(patch.get("is_backgrounded"), bool):
                    raise WorkflowServiceError("DENIED_WORKFLOW_EVENT_INVALID", "patch.is_backgrounded")
                occurrence["is_backgrounded"] = patch["is_backgrounded"]
            for field in ("description", "error"):
                _copy_digest_metadata(occurrence, patch, field)
            if isinstance(status_value, str):
                if occurrence["state"] != "stopping" or status_value in _TERMINAL_STATES:
                    occurrence["state"] = status_value
        else:
            status_value = event.get("status")
            terminal = {"completed": "completed", "failed": "failed", "stopped": "killed"}.get(status_value) \
                if isinstance(status_value, str) else None
            if terminal is None:
                raise WorkflowServiceError("DENIED_WORKFLOW_EVENT_INVALID", "status")
            occurrence["state"] = terminal
            for field in ("summary", "usage"):
                _copy_digest_metadata(occurrence, event, field)
        return copy.deepcopy(occurrence)

    def request_stop(self, workflow_id: str, *, session_id: str) -> dict[str, Any]:
        """Latch one Stop for an owned nonterminal task and return whether Query.stopTask must be invoked."""

        occurrence = self._by_id.get(_identifier(workflow_id, "workflow_id"))
        if occurrence is None or occurrence.get("session_id") != session_id:
            raise WorkflowServiceError("DENIED_WORKFLOW_UNKNOWN_TASK", "workflow_id")
        if occurrence.get("state") == "control_lost" or occurrence.get("control_confidence") == "lost":
            raise WorkflowServiceError("DENIED_WORKFLOW_CONTROL_LOST", "provider_task_id")
        if occurrence["state"] in _TERMINAL_STATES:
            return {"invoke": False, "terminal": True, "workflow": copy.deepcopy(occurrence)}
        if occurrence.get("stop_issued") is True:
            return {"invoke": False, "idempotent": True, "workflow": copy.deepcopy(occurrence)}
        task_id = occurrence.get("provider_task_id")
        if not isinstance(task_id, str):
            raise WorkflowServiceError("DENIED_WORKFLOW_CONTROL_LOST", "provider_task_id")
        occurrence.update({"state": "stopping", "stop_issued": True})
        return {"invoke": True, "provider_task_id": task_id, "workflow": copy.deepcopy(occurrence)}

    def stop_failed(self, workflow_id: str, *, session_id: str) -> dict[str, Any]:
        """Mark a requested Stop uncertain when request delivery, ACK, or transition proof fails."""

        occurrence = self._by_id.get(_identifier(workflow_id, "workflow_id"))
        if occurrence is None or occurrence.get("session_id") != session_id:
            raise WorkflowServiceError("DENIED_WORKFLOW_UNKNOWN_TASK", "workflow_id")
        if occurrence["state"] not in _TERMINAL_STATES:
            occurrence.update({
                "state": "control_lost",
                "control_confidence": "lost",
                "stop_issued": True,
                "stop_uncertain": True,
            })
        return copy.deepcopy(occurrence)

    def record_stop_result(
        self,
        workflow_id: str,
        *,
        session_id: str,
        source_model_io_id: str,
    ) -> dict[str, Any]:
        """Bind the exact committed Query.stopTask control_result occurrence to the Stop state."""

        occurrence = self._by_id.get(_identifier(workflow_id, "workflow_id"))
        if occurrence is None or occurrence.get("session_id") != session_id:
            raise WorkflowServiceError("DENIED_WORKFLOW_UNKNOWN_TASK", "workflow_id")
        source = _identifier(source_model_io_id, "source_model_io_id")
        occurrence["stop_control_model_io_id"] = source
        occurrence["last_event_model_io_id"] = source
        return copy.deepcopy(occurrence)

    def disconnect(self) -> list[dict[str, Any]]:
        """Mark every nonterminal owned occurrence control-lost without changing readable provider history."""

        changed: list[dict[str, Any]] = []
        for occurrence in self._by_id.values():
            if occurrence["state"] not in _TERMINAL_STATES and occurrence["state"] != "control_lost":
                occurrence.update({"state": "control_lost", "control_confidence": "lost"})
                if occurrence.get("stop_issued") is True:
                    occurrence["stop_uncertain"] = True
                changed.append(copy.deepcopy(occurrence))
        return changed

    def snapshot(self) -> list[dict[str, Any]]:
        """Return detached occurrence snapshots in insertion order for safe caller projection."""

        return copy.deepcopy(list(self._by_id.values()))

    def remap_workflow(self, workflow_id: str, persisted_workflow_id: str) -> dict[str, Any]:
        """Replace a provisional launch UUID with the UUID already committed by the durable journal."""

        current = _identifier(workflow_id, "workflow_id")
        persisted = _identifier(persisted_workflow_id, "persisted_workflow_id")
        occurrence = self._by_id.get(current)
        if occurrence is None:
            raise WorkflowServiceError("DENIED_WORKFLOW_UNKNOWN_TASK", "workflow_id")
        if current == persisted:
            return copy.deepcopy(occurrence)
        if persisted in self._by_id:
            raise WorkflowServiceError("DENIED_WORKFLOW_EVENT_INVALID", "persisted_workflow_id")
        self._by_id.pop(current)
        occurrence["workflow_id"] = persisted
        self._by_id[persisted] = occurrence
        for index in (self._by_tool_use, self._by_provider_task):
            for key, owner in tuple(index.items()):
                if owner == current:
                    index[key] = persisted
        return copy.deepcopy(occurrence)
