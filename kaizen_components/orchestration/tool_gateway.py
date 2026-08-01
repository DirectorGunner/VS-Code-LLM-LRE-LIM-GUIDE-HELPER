"""Public ToolGateway facade with ordinary static mixins."""

from __future__ import annotations

from .tool_gateway_operations.core_files import ToolGatewayCoreFilesPart
from .tool_gateway_operations.proposals import ToolGatewayProposalsPart
from .tool_gateway_operations.search_process import ToolGatewaySearchProcessPart
from .tool_gateway_support import (
    LIST_FILES,
    LIST_MAX_DEPTH,
    LIST_MAX_ENTRIES,
    LIST_MAX_SCANNED,
    PROCESS_DEFAULT_TIMEOUT_MS,
    PROCESS_MAX_ARGS,
    PROCESS_MAX_ARG_BYTES,
    PROCESS_MAX_COMMAND_BYTES,
    PROCESS_MAX_OUTPUT_BYTES,
    PROCESS_MAX_TIMEOUT_MS,
    PROPOSAL_MAX_CHANGES,
    PROPOSAL_MAX_SIDE_BYTES,
    PROPOSAL_MAX_TOTAL_BYTES,
    PROPOSE_CHANGES,
    READ_CHUNK_BYTES,
    READ_FILE,
    READ_MAX_BYTES,
    READ_MAX_LINES,
    RUN_PROCESS,
    SEARCH_MAX_FILES,
    SEARCH_MAX_FILE_BYTES,
    SEARCH_MAX_PREVIEW_CODEPOINTS,
    SEARCH_MAX_QUERY_BYTES,
    SEARCH_MAX_RESULTS,
    SEARCH_MAX_TOTAL_BYTES,
    SEARCH_TEXT,
    STRUCTURED_OUTPUT_MAX_BYTES,
    TOOL_NAMES,
    ToolContext,
    ToolGatewayError,
)


class ToolGateway(
    ToolGatewayCoreFilesPart,
    ToolGatewaySearchProcessPart,
    ToolGatewayProposalsPart,
):
    """Bounded read, search, process, and governed proposal gateway."""


__all__ = [
    "LIST_FILES",
    "PROPOSE_CHANGES",
    "READ_FILE",
    "RUN_PROCESS",
    "SEARCH_TEXT",
    "TOOL_NAMES",
    "ToolContext",
    "ToolGateway",
    "ToolGatewayError",
]
