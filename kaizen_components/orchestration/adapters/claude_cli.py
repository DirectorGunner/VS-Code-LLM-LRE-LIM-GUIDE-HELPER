"""Public ClaudeCliAdapter facade with ordinary static mixins."""

from __future__ import annotations

from .claude_cli_runtime.control import ClaudeCliAdapterControlPart
from .claude_cli_runtime.session import ClaudeCliAdapterSessionPart
from .claude_cli_runtime.stream import ClaudeCliAdapterStreamPart
from .claude_cli_support import (
    CLAUDE_CLI_CANCELED,
    CLAUDE_CLI_CHILD_EXITED,
    DENIED_AUTH_MODE_MISMATCH,
    DENIED_CAPABILITY_PROBE_TIMEOUT,
    DENIED_EFFORT_UNSUPPORTED,
    DENIED_MODEL_REQUIRED,
    DENIED_PROVIDER_IO_PERSISTENCE,
    DENIED_TOOL_UNSUPPORTED,
    DENIED_WORKER_OVERSIZE,
    DENIED_WORKER_PROTOCOL,
    MAX_LINE_BYTES,
    MAX_PROBE_STREAM_BYTES,
    MAX_PROMPT_BYTES,
    MAX_STDERR_PAYLOAD_BYTES,
    MAX_TURN_PAYLOAD_BYTES,
    ClaudeCliAdapterError,
    probe_exact_capability,
)


class ClaudeCliAdapter(
    ClaudeCliAdapterSessionPart,
    ClaudeCliAdapterStreamPart,
    ClaudeCliAdapterControlPart,
):
    """Governed adapter for the installed Claude CLI worker protocol."""


__all__ = ["ClaudeCliAdapter", "ClaudeCliAdapterError", "probe_exact_capability"]
