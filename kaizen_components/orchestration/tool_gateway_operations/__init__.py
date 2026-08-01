"""Static ToolGateway mixins."""

from .core_files import ToolGatewayCoreFilesPart
from .search_process import ToolGatewaySearchProcessPart
from .proposals import ToolGatewayProposalsPart

__all__ = [
    "ToolGatewayCoreFilesPart",
    "ToolGatewayProposalsPart",
    "ToolGatewaySearchProcessPart",
]
