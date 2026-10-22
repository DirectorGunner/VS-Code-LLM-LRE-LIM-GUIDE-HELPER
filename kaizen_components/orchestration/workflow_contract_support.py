"""Workflow input, capability, probe, and immutable relaunch contracts."""

from __future__ import annotations

import copy
import hashlib
import json
import re
from collections.abc import Mapping
from typing import Any, NoReturn

PINNED_CLAUDE_SDK_VERSION = "0.3.207"
WORKFLOW_PROBE_NAME = "kaizen-readonly-probe"
WORKFLOW_PROBE_AGENT_PROMPT = "Use only kaizen_read_file with path README.md, start_line 1, end_line 1, and max_bytes 4096. Repeat that exact read until the host stops this workflow. Do not call any other tool or start another Workflow."
WORKFLOW_PROBE_SCRIPT = f"""export const meta = {{
  name: 'kaizen-readonly-probe',
  description: 'Run one bounded read-only nested agent until the host stops it',
  phases: [{{ title: 'Read' }}],
}}
phase('Read')
return await agent('{WORKFLOW_PROBE_AGENT_PROMPT}', {{ label: 'bounded README line-one reader', phase: 'Read' }})"""
_IDENTIFIER = re.compile(r"^[A-Za-z0-9._:-]{1,256}$")
_WORKFLOW_RUN_ID = re.compile(r"^wf_[a-z0-9-]{6,256}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_TERMINAL_STATES = frozenset({"failed_to_start", "completed", "failed", "killed"})
_TASK_PATCH_STATES = frozenset({"pending", "running", "completed", "failed", "killed", "paused"})
_ROUTES = (
    "launch", "status", "stop", "pause", "resume", "restart", "save", "rerun", "edit",
    "external_discovery", "private_transcript_scan",
)
_NONCALLABLE_CONTROL_ROUTES = {
    "pause": (
        "DENIED_WORKFLOW_PAUSE_UNSUPPORTED",
        "the pinned Query has no pause or checkpoint primitive; Stop is not pause",
    ),
}
_MODEL_MEDIATED_CONTROL_ROUTES = {
    "resume": (
        "DENIED_WORKFLOW_RESUME_MODEL_MEDIATION_REQUIRED",
        "resume requires an exact model-mediated Workflow relaunch with the stopped provider run",
    ),
    "restart": (
        "DENIED_WORKFLOW_RESTART_MODEL_MEDIATION_REQUIRED",
        "restart requires an exact model-mediated Workflow relaunch from immutable source",
    ),
    "rerun": (
        "DENIED_WORKFLOW_RERUN_MODEL_MEDIATION_REQUIRED",
        "rerun requires an exact model-mediated Workflow relaunch with the prior provider run cache",
    ),
}
_RELAUNCH_ROUTES = frozenset(_MODEL_MEDIATED_CONTROL_ROUTES)
_RELAUNCH_PROOF_COMMON = {
    "status", "sdk_version", "route", "probe_id", "exact_input_replayed", "no_unauthorized_effects",
    "source_workflow_id", "predecessor_workflow_id", "source_model_io_id", "predecessor_provider_task_id",
    "predecessor_provider_run_id", "predecessor_state", "predecessor_terminal_source_model_io_id",
    "successor_workflow_id", "successor_source_model_io_id",
    "successor_provider_task_id", "successor_provider_run_id", "relaunch_intent_model_io_id",
    "relaunch_intent_sha256", "source_input_sha256", "expected_input_sha256", "replayed_input_sha256",
    "callback_input_sha256", "callback_source_model_io_id", "terminal_source_model_io_id",
    "successor_terminal_state", "successor_terminal_success", "workflow_tool_call_count",
    "unauthorized_effect_count", "source_model_io_sequence_no", "predecessor_terminal_sequence_no",
    "relaunch_intent_sequence_no", "successor_callback_sequence_no", "successor_terminal_sequence_no",
}
_RELAUNCH_PROOF_ROUTE_FIELDS = {
    "resume": {
        "expected_resume_from_run_id", "checkpoint_fidelity", "cached_results_preserved",
        "predecessor_checkpoint_sha256", "successor_checkpoint_sha256", "predecessor_cached_result_count",
        "successor_cached_result_count",
    },
    "restart": {
        "immutable_source_replayed", "fresh_execution", "resume_from_run_id_absent",
        "predecessor_execution_sha256", "successor_execution_sha256", "resume_run_reference_count",
    },
    "rerun": {
        "expected_resume_from_run_id", "immutable_source_replayed", "cached_results_preserved",
        "predecessor_cached_results_sha256", "successor_cached_results_sha256",
        "predecessor_cached_result_count", "successor_cached_result_count",
    },
}
_REVISION_PROOF_COMMON = {
    "status", "sdk_version", "route", "probe_id", "session_id", "agent_run_id", "workflow_id",
    "source_model_io_id", "source_revision_id", "source_revision_event_id",
    "source_revision_event_sequence_no", "source_revision_event_sha256", "source_revision_payload_sha256",
    "revision_input_sha256", "lineage_event_id", "lineage_event_sequence_no", "lineage_event_sha256",
}
_REVISION_PROOF_ROUTE_FIELDS = {
    "save": set(),
    "edit": {"expected_source_revision_id"},
}

class WorkflowServiceError(ValueError):
    """Fail-closed workflow denial carrying a stable code and field without provider text."""

    def __init__(self, code: str, field: str) -> None:
        """Store one stable denial code/field pair and expose no provider content."""

        super().__init__(f"{code}: {field}")
        self.code = code
        self.field = field

_DURABLE_REVISION_PROOF_TOKEN = object()

class _DurableRevisionRouteProof(dict[str, Any]):
    """In-memory proof value issued only by the durable WorkflowJournal reread path."""

    def __init__(self, value: Mapping[str, Any], token: object) -> None:
        """Reject public construction without the module-local journal binding token."""

        if token is not _DURABLE_REVISION_PROOF_TOKEN:
            raise WorkflowServiceError("DENIED_WORKFLOW_ROUTE_UNPROVEN", "revision_lineage")
        super().__init__(value)
        self._durable_revision_proof_token = token

    def __deepcopy__(self, memo: dict[int, Any]) -> _DurableRevisionRouteProof:
        """Preserve journal provenance while the owning adapter stores immutable probe state."""

        return _DurableRevisionRouteProof(copy.deepcopy(dict(self), memo), _DURABLE_REVISION_PROOF_TOKEN)

    def _deny_mutation(self, *_args: Any, **_kwargs: Any) -> NoReturn:
        """Keep issued durable evidence immutable between journal reread and adapter storage."""

        raise TypeError("durable revision route proof is immutable")

    __setitem__ = _deny_mutation
    __delitem__ = _deny_mutation
    clear = _deny_mutation
    pop = _deny_mutation
    popitem = _deny_mutation
    __ior__ = _deny_mutation

    def setdefault(self, *_args: Any, **_kwargs: Any) -> NoReturn:
        """Refuse like every other mutation, declared in full because the base method is overloaded."""

        self._deny_mutation()

    def update(self, *_args: Any, **_kwargs: Any) -> NoReturn:
        """Refuse like every other mutation, declared in full because the base method is overloaded."""

        self._deny_mutation()
