"""Contract tests for bounded read/list/search/process/proposal lanes, policy and approval ordering, cancellation, exact apply extent, and stale-race handling."""
from __future__ import annotations

import os
import io
import hashlib
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from tests._fixture_isolation import inherited_test_root

from kaizen_components.orchestration import children, policy
from kaizen_components.orchestration.adapters import BrokerApprovalResult
from kaizen_components.orchestration.proposal_executor import WorkspaceProposalExecutor
from kaizen_components.orchestration.tool_gateway import (
    LIST_FILES,
    PROPOSE_CHANGES,
    READ_FILE,
    RUN_PROCESS,
    SEARCH_TEXT,
    ToolContext,
    ToolGateway,
)

WORK_ROOT = inherited_test_root() / "tool-gateway-tests"

def _decision(result: str, *, invariant_id: str | None = None) -> policy.Decision:
    return policy.Decision(
        result=result,
        reason=f"test {result}",
        dedupe_key=f"test-{result}",
        invariant_id=invariant_id,
    )

__all__ = tuple(name for name in globals() if not name.startswith('__'))
