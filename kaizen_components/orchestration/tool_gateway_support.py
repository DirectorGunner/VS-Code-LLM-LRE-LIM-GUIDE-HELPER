"""Provider-neutral, workspace-bounded tools for driven model clients.

The gateway is deliberately independent of any vendor SDK.  A provider adapter supplies the frozen
policy decision function, durable approval broker, mutation guard, and (for approved file proposals)
the daemon-owned executor.  Model input is data: every argument is validated before policy, broker,
process, or filesystem mutation seams are reached.
"""

from __future__ import annotations

import fnmatch
import codecs
import hashlib
import json
import os
import re
import subprocess
import stat
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import children, policy
from .adapters import BrokerApprovalResult, check_mutation_guard, resolve_broker_result
from .apply_evidence import MAX_MISMATCHES, normalize_apply_evidence
from .proposal_executor import ProposalExecutionError, WorkspaceProposalExecutor


READ_MAX_BYTES = 256 * 1024
READ_MAX_LINES = 2_000
READ_CHUNK_BYTES = 64 * 1024
LIST_MAX_DEPTH = 8
LIST_MAX_ENTRIES = 500
LIST_MAX_SCANNED = 10_000
SEARCH_MAX_QUERY_BYTES = 4 * 1024
SEARCH_MAX_FILE_BYTES = 256 * 1024
SEARCH_MAX_TOTAL_BYTES = 8 * 1024 * 1024
SEARCH_MAX_RESULTS = 200
SEARCH_MAX_FILES = 2_000
SEARCH_MAX_PREVIEW_CODEPOINTS = 500
PROCESS_MAX_ARGS = 64
PROCESS_MAX_ARG_BYTES = 4 * 1024
PROCESS_MAX_COMMAND_BYTES = 32 * 1024
PROCESS_DEFAULT_TIMEOUT_MS = 120_000
PROCESS_MAX_TIMEOUT_MS = 1_800_000
PROCESS_MAX_OUTPUT_BYTES = 256 * 1024
STRUCTURED_OUTPUT_MAX_BYTES = 256 * 1024
PROPOSAL_MAX_CHANGES = 64
PROPOSAL_MAX_SIDE_BYTES = 8 * 1024 * 1024
PROPOSAL_MAX_TOTAL_BYTES = 64 * 1024 * 1024

READ_FILE = "kaizen_read_file"
LIST_FILES = "kaizen_list_files"
SEARCH_TEXT = "kaizen_search_text"
RUN_PROCESS = "kaizen_run_process"
PROPOSE_CHANGES = "kaizen_propose_changes"
TOOL_NAMES = (READ_FILE, LIST_FILES, SEARCH_TEXT, RUN_PROCESS, PROPOSE_CHANGES)

_FATAL_APPROVAL_CODES = frozenset({
    "DENIED_APPROVAL_BODY_INVALID",
    "DENIED_APPROVAL_SNAPSHOT_INVALID",
    "DENIED_APPROVAL_STALE_RERUN_REQUIRED",
    "DENIED_APPROVAL_TIMEOUT",
    "ERROR_TOOL_APPROVAL_TRANSPORT",
})
_CONTROL_OK = frozenset((9, 10, 13))
_APPLY_EXTENTS = frozenset(("none", "complete", "partial", "uncertain"))
_REGEX_TIMEOUT_SECONDS = 3.0
_REGEX_WORKER = """import json,re,sys
value=json.load(sys.stdin)
flags=0 if value['case_sensitive'] else re.IGNORECASE
expression=re.compile(value['query'],flags)
matches=[]
truncated=False
maximum=value['maximum']
for document in value['documents']:
    for line_number,line in enumerate(document['text'].splitlines(),start=1):
        match=expression.search(line)
        if match is None:
            continue
        matches.append({'path':document['path'],'line':line_number,'column':match.start()+1,'preview':line[:__PREVIEW_LIMIT__]})
        if len(matches)>=maximum:
            truncated=True
            break
    if len(matches)>=maximum:
        break
json.dump({'matches':matches,'truncated':truncated},sys.stdout,ensure_ascii=True,separators=(',',':'))
""".replace("__PREVIEW_LIMIT__", str(SEARCH_MAX_PREVIEW_CODEPOINTS))


PolicyDecider = Callable[[policy.RequestedAction, int], policy.Decision]
ApprovalBroker = Callable[[Mapping[str, Any]], Any]
# A plain apply callable, or the workspace executor whose prepare() answers an applier.
ProposalExecutor = Callable[[Mapping[str, Any]], Mapping[str, Any]] | WorkspaceProposalExecutor
OwnedSpawner = Callable[..., children.OwnedChild]


@dataclass(frozen=True)
class ToolContext:
    actor: policy.Actor
    current_epoch: int
    tool_call_id: str


@dataclass(frozen=True)
class _BrokerOutcome:
    result: BrokerApprovalResult
    code: str | None = None
    fatal: bool = False


@dataclass
class _ActiveProcess:
    child: children.OwnedChild
    owner_thread_id: int
    canceled: threading.Event = field(default_factory=threading.Event)
    done: threading.Event = field(default_factory=threading.Event)


class _BoundedOutput:
    """Drain both pipes completely while retaining one shared bounded prefix."""

    def __init__(self, maximum: int) -> None:
        self._maximum = maximum
        self._remaining = maximum
        self._lock = threading.Lock()
        self._chunks: dict[str, list[bytes]] = {"stdout": [], "stderr": []}
        self.truncated = False
        self.failed = False

    def drain(self, stream: Any, channel: str) -> None:
        if stream is None:
            return
        try:
            while True:
                chunk = stream.read(8 * 1024)
                if not chunk:
                    break
                encoded = str(chunk).encode("utf-8", errors="replace")
                with self._lock:
                    retained = encoded[:self._remaining]
                    if retained:
                        self._chunks[channel].append(retained)
                        self._remaining -= len(retained)
                    if len(retained) != len(encoded):
                        self.truncated = True
        except Exception:  # noqa: BLE001 (pipe errors are reported without provider-facing details)
            self.failed = True

    def text(self, channel: str) -> str:
        with self._lock:
            return b"".join(self._chunks[channel]).decode("utf-8", errors="ignore")


class ToolGatewayError(ValueError):
    """A safe structured tool denial; exception text is never a result surface."""

    def __init__(
        self,
        code: str,
        *,
        fatal: bool = False,
        status: str = "DENIED",
        retryable: bool = False,
        required_action: str = "correct the tool request and retry",
        details: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(code)
        self.code = code
        self.fatal = fatal
        self.status = status
        self.retryable = retryable
        self.required_action = required_action
        self.details = dict(details or {})

    def payload(self, tool_name: str) -> dict[str, Any]:
        payload = {
            "status": self.status,
            "tool": tool_name,
            "code": self.code,
            "fatal": self.fatal,
            "retryable": self.retryable,
            "required_action": self.required_action,
        }
        payload.update(self.details)
        return payload



__all__ = [
    "ApprovalBroker",
    "BrokerApprovalResult",
    "LIST_FILES",
    "LIST_MAX_DEPTH",
    "LIST_MAX_ENTRIES",
    "LIST_MAX_SCANNED",
    "MAX_MISMATCHES",
    "Mapping",
    "OwnedSpawner",
    "PROCESS_DEFAULT_TIMEOUT_MS",
    "PROCESS_MAX_ARGS",
    "PROCESS_MAX_ARG_BYTES",
    "PROCESS_MAX_COMMAND_BYTES",
    "PROCESS_MAX_OUTPUT_BYTES",
    "PROCESS_MAX_TIMEOUT_MS",
    "PROPOSAL_MAX_CHANGES",
    "PROPOSAL_MAX_SIDE_BYTES",
    "PROPOSAL_MAX_TOTAL_BYTES",
    "PROPOSE_CHANGES",
    "Path",
    "PolicyDecider",
    "ProposalExecutionError",
    "ProposalExecutor",
    "READ_CHUNK_BYTES",
    "READ_FILE",
    "READ_MAX_BYTES",
    "READ_MAX_LINES",
    "RUN_PROCESS",
    "SEARCH_MAX_FILES",
    "SEARCH_MAX_FILE_BYTES",
    "SEARCH_MAX_PREVIEW_CODEPOINTS",
    "SEARCH_MAX_QUERY_BYTES",
    "SEARCH_MAX_RESULTS",
    "SEARCH_MAX_TOTAL_BYTES",
    "SEARCH_TEXT",
    "STRUCTURED_OUTPUT_MAX_BYTES",
    "TOOL_NAMES",
    "ToolContext",
    "ToolGatewayError",
    "_APPLY_EXTENTS",
    "_ActiveProcess",
    "_BoundedOutput",
    "_BrokerOutcome",
    "_CONTROL_OK",
    "_FATAL_APPROVAL_CODES",
    "_REGEX_TIMEOUT_SECONDS",
    "_REGEX_WORKER",
    "check_mutation_guard",
    "children",
    "codecs",
    "deque",
    "fnmatch",
    "hashlib",
    "json",
    "normalize_apply_evidence",
    "os",
    "policy",
    "re",
    "resolve_broker_result",
    "stat",
    "subprocess",
    "sys",
    "threading",
    "time",
]
