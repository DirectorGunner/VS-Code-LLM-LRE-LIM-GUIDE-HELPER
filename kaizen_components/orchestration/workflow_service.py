"""Compatibility facade for bounded Workflow contracts, state, and observations."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .workflow_contract import (
    PINNED_CLAUDE_SDK_VERSION,
    WORKFLOW_PROBE_AGENT_PROMPT,
    WORKFLOW_PROBE_NAME,
    WORKFLOW_PROBE_SCRIPT,
    WorkflowServiceError,
    build_workflow_relaunch_intent,
    canonical_workflow_probe_input,
    observation_route_proofs,
    revision_route_proofs,
    unsupported_workflow_control,
    validate_canonical_workflow_probe_input,
    validate_workflow_input,
    validate_workflow_probe,
    validate_workflow_relaunch_intent,
    validate_workflow_route_probe,
    workflow_capabilities,
    workflow_input_sha256,
    workflow_probe_input_sha256,
    workflow_relaunch_intent_sha256,
    workflow_relaunch_prompt,
)
from .workflow_observation import (
    MAX_EXTERNAL_DEPTH,
    MAX_EXTERNAL_EVENTS,
    MAX_EXTERNAL_FILE_BYTES,
    MAX_EXTERNAL_FILES,
    MAX_EXTERNAL_RESULT_BYTES,
    MAX_EXTERNAL_TOTAL_BYTES,
    _open_external_file,
    discover_external_workflow_events as _discover_external_workflow_events,
    scan_external_claude_transcripts as _scan_external_claude_transcripts,
)
from .workflow_occurrence import WorkflowProjection


def scan_external_claude_transcripts(
    root: str | Path,
    *,
    sdk_version: str,
    max_files: int = MAX_EXTERNAL_FILES,
    max_file_bytes: int = MAX_EXTERNAL_FILE_BYTES,
) -> dict[str, Any]:
    """Scan capped private transcripts through the bounded observation implementation."""

    return _scan_external_claude_transcripts(
        root,
        sdk_version=sdk_version,
        max_files=max_files,
        max_file_bytes=max_file_bytes,
        max_total_bytes=MAX_EXTERNAL_TOTAL_BYTES,
        max_result_bytes=MAX_EXTERNAL_RESULT_BYTES,
        max_events=MAX_EXTERNAL_EVENTS,
        max_depth=MAX_EXTERNAL_DEPTH,
        open_external_file=_open_external_file,
    )


def discover_external_workflow_events(scan: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Project one bounded scan through the observational Workflow implementation."""

    return _discover_external_workflow_events(scan)


__all__ = [
    "MAX_EXTERNAL_EVENTS", "MAX_EXTERNAL_FILE_BYTES", "MAX_EXTERNAL_FILES", "MAX_EXTERNAL_RESULT_BYTES",
    "MAX_EXTERNAL_TOTAL_BYTES", "PINNED_CLAUDE_SDK_VERSION", "WORKFLOW_PROBE_AGENT_PROMPT",
    "WORKFLOW_PROBE_NAME", "WORKFLOW_PROBE_SCRIPT", "WorkflowProjection", "WorkflowServiceError",
    "build_workflow_relaunch_intent", "canonical_workflow_probe_input", "discover_external_workflow_events", "observation_route_proofs",
    "revision_route_proofs", "scan_external_claude_transcripts", "validate_canonical_workflow_probe_input",
    "validate_workflow_input", "validate_workflow_probe", "validate_workflow_relaunch_intent",
    "validate_workflow_route_probe", "unsupported_workflow_control", "workflow_capabilities", "workflow_input_sha256",
    "workflow_probe_input_sha256", "workflow_relaunch_intent_sha256", "workflow_relaunch_prompt",
]
