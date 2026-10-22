"""Session-list projection facade.

The facade carries only the shared session/list projection.
"""

from __future__ import annotations

from .history_service_support import (
    Any,
    Callable,
    Mapping,
    TURN_IDLE,
    TURN_TERMINAL,
    _CLAUDE_CAPABILITY_PROBE_SUMMARY,
    __all__,
    annotations,
    canonical_snippet,
    json,
)
from .history_queries.session_list import (
    _response_bytes,
    build_session_list,
)

__all__ = [
    "Any",
    "Callable",
    "Mapping",
    "TURN_IDLE",
    "TURN_TERMINAL",
    "annotations",
    "build_session_list",
    "canonical_snippet",
    "json",
]
