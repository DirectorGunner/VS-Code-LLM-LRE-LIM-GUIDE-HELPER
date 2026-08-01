"""Shared fail-closed denial contract for the Claude provider adapter and its composed helpers."""

from __future__ import annotations

from typing import Any


DENIED_SDK_UNAVAILABLE = "DENIED_SDK_UNAVAILABLE"
DENIED_AUTH_UNAVAILABLE = "DENIED_AUTH_UNAVAILABLE"
DENIED_AUTH_MODE_MISMATCH = "DENIED_AUTH_MODE_MISMATCH"
DENIED_MODEL_UNAVAILABLE = "DENIED_MODEL_UNAVAILABLE"
DENIED_EFFORT_UNSUPPORTED = "DENIED_EFFORT_UNSUPPORTED"
DENIED_WORKER_PROTOCOL = "DENIED_WORKER_PROTOCOL"
DENIED_WORKER_OVERSIZE = "DENIED_WORKER_OVERSIZE"
DENIED_TOOL_UNSUPPORTED = "DENIED_TOOL_UNSUPPORTED"
DENIED_MODEL_REQUIRED = "DENIED_MODEL_REQUIRED"
DENIED_MODEL_IO_PERSISTENCE = "DENIED_MODEL_IO_PERSISTENCE"
DENIED_MODEL_IO_ACK_TIMEOUT = "DENIED_MODEL_IO_ACK_TIMEOUT"
DENIED_MODEL_IO_REPLAY_MISMATCH = "DENIED_MODEL_IO_REPLAY_MISMATCH"
DENIED_WORKFLOW_UNAVAILABLE = "DENIED_WORKFLOW_UNAVAILABLE"
DENIED_WORKFLOW_CONTROL_LOST = "DENIED_WORKFLOW_CONTROL_LOST"
DENIED_APPROVAL_STALE_RERUN_REQUIRED = "DENIED_APPROVAL_STALE_RERUN_REQUIRED"
DENIED_WORKSPACE_RECOVERY_REQUIRED = "DENIED_WORKSPACE_RECOVERY_REQUIRED"
MODEL_CALL_BUDGET_EXHAUSTED = "MODEL_CALL_BUDGET_EXHAUSTED"
WORKER_DIED = "WORKER_DIED"


def safe_worker_error_field(value: Any) -> str | None:
    """Return only bounded protocol-field text that is safe to expose across the host boundary."""

    if not isinstance(value, str) or not 1 <= len(value) <= 128:
        return None
    return value if all(character.isalnum() or character in "._[]:-" for character in value) else None


class ClaudeSdkAdapterError(RuntimeError):
    """Carry a stable denial code, retry instruction, and optional sanitized protocol field."""

    def __init__(
        self,
        code: str,
        *,
        required_action: str,
        retryable: bool = False,
        field: str | None = None,
    ) -> None:
        """Initialize one adapter denial without retaining unsafe worker-provided detail."""

        super().__init__(code)
        self.code = code
        self.required_action = required_action
        self.retryable = retryable
        self.field = safe_worker_error_field(field)

    def payload(self) -> dict[str, Any]:
        """Return the stable public denial body without internal diagnostics."""

        return {
            "status": "DENIED",
            "code": self.code,
            "retryable": self.retryable,
            "required_action": self.required_action,
        }


__all__ = [
    "ClaudeSdkAdapterError",
    "DENIED_APPROVAL_STALE_RERUN_REQUIRED",
    "DENIED_AUTH_MODE_MISMATCH",
    "DENIED_AUTH_UNAVAILABLE",
    "DENIED_EFFORT_UNSUPPORTED",
    "DENIED_MODEL_IO_ACK_TIMEOUT",
    "DENIED_MODEL_IO_PERSISTENCE",
    "DENIED_MODEL_IO_REPLAY_MISMATCH",
    "DENIED_MODEL_REQUIRED",
    "DENIED_MODEL_UNAVAILABLE",
    "DENIED_SDK_UNAVAILABLE",
    "DENIED_TOOL_UNSUPPORTED",
    "DENIED_WORKER_OVERSIZE",
    "DENIED_WORKER_PROTOCOL",
    "DENIED_WORKFLOW_CONTROL_LOST",
    "DENIED_WORKFLOW_UNAVAILABLE",
    "DENIED_WORKSPACE_RECOVERY_REQUIRED",
    "MODEL_CALL_BUDGET_EXHAUSTED",
    "WORKER_DIED",
    "safe_worker_error_field",
]
