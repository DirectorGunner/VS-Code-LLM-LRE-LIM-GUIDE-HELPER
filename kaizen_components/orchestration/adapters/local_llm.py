"""Public LocalLLMAdapter facade with ordinary static mixins."""

from __future__ import annotations

from .local_llm_final_delta import _FinalDeltaExtractor
from .local_llm_runtime.control import LocalLLMAdapterControlPart
from .local_llm_runtime.session import LocalLLMAdapterSessionPart
from .local_llm_runtime.tools import LocalLLMAdapterToolsPart
from .local_llm_runtime.turns import LocalLLMAdapterTurnsPart
from .local_llm_support import (
    BACKEND_ERROR,
    CANONICAL_TOOL_NAMES,
    DECISION_APPROVED,
    DECISION_DENIED,
    DENIED_ATTACHMENT_INVALID,
    DENIED_ATTACHMENT_UNSUPPORTED,
    DENIED_BACKEND_OFF,
    DENIED_CLOSED,
    DENIED_KILLED,
    DENIED_MODEL_CAPABILITY_UNAVAILABLE,
    DENIED_MODEL_MISMATCH,
    DENIED_NO_ACTIVE_TURN,
    DENIED_NO_RESUME,
    DENIED_PARTIAL_APPLY,
    DENIED_SESSION_NOT_IDLE,
    DENIED_TOOL_GATEWAY_UNAVAILABLE,
    EVENT_VOCABULARY,
    MAX_TURNS_EXHAUSTED,
    LocalLLMAdapterError,
    ToolSpec,
    WorkspaceProposalExecutor,
    build_default_tools,
    default_chat_provider,
    json,
    parse_tool_intent,
)


class LocalLLMAdapter(
    LocalLLMAdapterSessionPart,
    LocalLLMAdapterTurnsPart,
    LocalLLMAdapterToolsPart,
    LocalLLMAdapterControlPart,
):
    """Governed local-model adapter with a bounded tool loop."""


__all__ = [
    "CANONICAL_TOOL_NAMES",
    "LocalLLMAdapter",
    "LocalLLMAdapterError",
    "ToolSpec",
    "WorkspaceProposalExecutor",
    "build_default_tools",
    "default_chat_provider",
    "parse_tool_intent",
]
