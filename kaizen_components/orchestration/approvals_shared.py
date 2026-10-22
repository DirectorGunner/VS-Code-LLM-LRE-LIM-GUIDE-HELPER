"""The members the ApprovalBroker parts share, declared once so a type checker can follow them from part to part.

Each part imports these declarations only under TYPE_CHECKING and has object as its base while the code
runs, so nothing here ever runs.
"""

from __future__ import annotations

from typing import Any, Callable


class ApprovalBrokerShared:
    _pre_release_validator: Callable[[dict[str, Any]], dict[str, Any] | None] | None

    def _release(self, session_id: str, agent_run_id: str, correlation_id: str, decision: Any) -> bool: ...
    def check_accept(
        self,
        approval_id: str,
        agent_run_id: str,
        *,
        expected_revision: int | None,
        snapshot_set_sha256: str | None,
        metadata_confirmed: bool,
    ) -> dict[str, Any]: ...
    def deny_invalid(
        self,
        *,
        session_id: str,
        agent_run_id: str,
        correlation_id: str,
        denial_code: str=...,
        approval_id: str | None=...,
        request_type: str=...,
        session_fence: Any=...,
    ) -> dict[str, Any]: ...
    def get(self, approval_id: str) -> dict[str, Any] | None: ...
