"""Shared vocabulary for the session/list projection.

The small supervisor-free helper surface build_session_list needs.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from typing import Any

from ..session_protocol import canonical_snippet
from .session_drive import TURN_IDLE, TURN_TERMINAL


_CLAUDE_CAPABILITY_PROBE_SUMMARY = "Claude capability probe."

__all__ = [
    "Any",
    "Callable",
    "Mapping",
    "TURN_IDLE",
    "TURN_TERMINAL",
    "_CLAUDE_CAPABILITY_PROBE_SUMMARY",
    "__all__",
    "annotations",
    "canonical_snippet",
    "json",
]
