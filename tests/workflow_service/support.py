"""Verify conservative Workflow capabilities, owned occurrence races, and bounded read-only observations."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from tests._fixture_isolation import inherited_test_root

from kaizen_components.orchestration.adapters.claude_sdk import ClaudeSdkAdapter, ClaudeSdkAdapterError
from kaizen_components.orchestration import workflow_service as workflow_module
from kaizen_components.orchestration.workflow_contract import _bind_durable_revision_route_proof
from kaizen_components.orchestration.workflow_service import (
    PINNED_CLAUDE_SDK_VERSION,
    WORKFLOW_PROBE_AGENT_PROMPT,
    WORKFLOW_PROBE_SCRIPT,
    WorkflowProjection,
    WorkflowServiceError,
    build_workflow_relaunch_intent,
    canonical_workflow_probe_input,
    discover_external_workflow_events,
    observation_route_proofs,
    revision_route_proofs,
    scan_external_claude_transcripts,
    validate_canonical_workflow_probe_input,
    validate_workflow_input,
    validate_workflow_probe,
    validate_workflow_relaunch_intent,
    validate_workflow_route_probe,
    workflow_input_sha256,
    workflow_probe_input_sha256,
    workflow_relaunch_intent_sha256,
    workflow_relaunch_prompt,
    workflow_capabilities,
)

AI_WORK = inherited_test_root()

def workflow_probe() -> dict[str, object]:
    return {
        "status": "proven",
        "sdk_version": PINNED_CLAUDE_SDK_VERSION,
        "probe_id": "workflow-probe-1",
        "enable_workflows": True,
        "workflow_tool_reported": True,
        "task_id_mapped": True,
        "stop_task_mapped": True,
        "terminal_event_seen": True,
        "nested_gateway_mediated": True,
        "bounded_read_only": True,
        "no_unauthorized_effects": True,
        "workflow_id": "workflow-probe-1",
        "tool_use_id": "tool-probe-1",
        "task_id": "task-probe-1",
        "input_sha256": workflow_probe_input_sha256("workflow-probe-1"),
    }

def revision_route_probe(route: str) -> dict[str, object]:
    """Return one concrete identity/sequence/hash-bound Save/Edit evidence fixture."""

    proof: dict[str, object] = {
        "status": "proven",
        "sdk_version": PINNED_CLAUDE_SDK_VERSION,
        "route": route,
        "probe_id": f"lineage-event-{route}",
        "session_id": "session-revision",
        "agent_run_id": "run-revision",
        "workflow_id": "workflow-revision",
        "source_model_io_id": "source-callback-revision",
        "source_revision_id": f"source-revision-{route}",
        "source_revision_event_id": f"source-revision-event-{route}",
        "source_revision_event_sequence_no": 10,
        "source_revision_event_sha256": "a" * 64,
        "source_revision_payload_sha256": "b" * 64,
        "revision_input_sha256": "c" * 64,
        "lineage_event_id": f"lineage-event-{route}",
        "lineage_event_sequence_no": 11,
        "lineage_event_sha256": "d" * 64,
    }
    if route == "edit":
        proof["expected_source_revision_id"] = "source-revision-prior"
    return proof

def relaunch_route_probe(route: str, *, revised: bool = False) -> dict[str, object]:
    """Return one internally consistent identity/hash-bound relaunch proof fixture."""

    source_sha256 = "a" * 64
    expected_sha256 = source_sha256 if route == "restart" else "b" * 64
    proof: dict[str, object] = {
        "status": "proven",
        "sdk_version": PINNED_CLAUDE_SDK_VERSION,
        "route": route,
        "probe_id": f"{route}-proof-1",
        "exact_input_replayed": True,
        "no_unauthorized_effects": True,
        "source_workflow_id": "workflow-predecessor",
        "predecessor_workflow_id": "workflow-predecessor",
        "source_model_io_id": "mi-predecessor-source",
        "predecessor_provider_task_id": "task-predecessor",
        "predecessor_provider_run_id": "wf_predecessor-1",
        "predecessor_state": "killed" if route == "resume" else "completed",
        "predecessor_terminal_source_model_io_id": "mi-predecessor-terminal",
        "successor_workflow_id": f"workflow-successor-{route}",
        "successor_source_model_io_id": f"mi-successor-callback-{route}",
        "successor_provider_task_id": f"task-successor-{route}",
        "successor_provider_run_id": f"wf_successor-{route}",
        "relaunch_intent_model_io_id": f"mi-relaunch-intent-{route}",
        "relaunch_intent_sha256": "c" * 64,
        "source_input_sha256": source_sha256,
        "expected_input_sha256": expected_sha256,
        "replayed_input_sha256": expected_sha256,
        "callback_input_sha256": expected_sha256,
        "callback_source_model_io_id": f"mi-successor-callback-{route}",
        "terminal_source_model_io_id": f"mi-successor-terminal-{route}",
        "successor_terminal_state": "completed",
        "successor_terminal_success": True,
        "workflow_tool_call_count": 1,
        "unauthorized_effect_count": 0,
        "source_model_io_sequence_no": 10,
        "predecessor_terminal_sequence_no": 20,
        "relaunch_intent_sequence_no": 30,
        "successor_callback_sequence_no": 40,
        "successor_terminal_sequence_no": 50,
    }
    if revised:
        proof.update({"source_revision_id": "mi-source-revision", "source_revision_input_sha256": source_sha256})
    if route == "resume":
        proof.update({
            "expected_resume_from_run_id": "wf_predecessor-1",
            "checkpoint_fidelity": True,
            "cached_results_preserved": True,
            "predecessor_checkpoint_sha256": "d" * 64,
            "successor_checkpoint_sha256": "d" * 64,
            "predecessor_cached_result_count": 2,
            "successor_cached_result_count": 2,
        })
    elif route == "restart":
        proof.update({
            "immutable_source_replayed": True,
            "fresh_execution": True,
            "resume_from_run_id_absent": True,
            "predecessor_execution_sha256": "d" * 64,
            "successor_execution_sha256": "e" * 64,
            "resume_run_reference_count": 0,
        })
    else:
        proof.update({
            "expected_resume_from_run_id": "wf_predecessor-1",
            "immutable_source_replayed": True,
            "cached_results_preserved": True,
            "predecessor_cached_results_sha256": "d" * 64,
            "successor_cached_results_sha256": "d" * 64,
            "predecessor_cached_result_count": 2,
            "successor_cached_result_count": 2,
        })
    return proof

__all__ = tuple(name for name in globals() if not name.startswith('__'))
