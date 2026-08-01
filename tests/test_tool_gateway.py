"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_REPO_ROOT))

import unittest
from tests._tool_gateway_support import (
    unittest,
)
from tests.tool_gateway.read_policy import (
    ToolGatewayTestPart1,
)
from tests.tool_gateway.partial_audit import (
    ToolGatewayTestPart3,
)
from tests.tool_gateway.apply_uncertain import (
    ToolGatewayTestPart4,
)
from tests.tool_gateway.process_kill import (
    ToolGatewayTestPart2,
)


  # noqa: F401,F403 - preserve legacy test globals





class ToolGatewayTest(ToolGatewayTestPart1, ToolGatewayTestPart2, ToolGatewayTestPart3, ToolGatewayTestPart4, unittest.TestCase):
    'Uses an isolated workspace plane and closes gateways in reverse creation order after each tool-policy scenario.'




if __name__ == "__main__":
    unittest.main()
