"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_REPO_ROOT))

import unittest
from tests._claude_sdk_adapter_support import (
    unittest,
)
from tests.claude_sdk.capability_env import (
    CapabilityAndEnvironmentTestPart1,
)
from tests.claude_sdk.workflow_probe import (
    ClaudeSdkAdapterTestPart3,
)
from tests.claude_sdk.legacy_constructor import (
    ClaudeSdkAdapterTestPart1,
)
from tests.claude_sdk.stdout_limits import (
    ClaudeSdkAdapterTestPart2,
)
from tests.claude_sdk.read_card import (
    ClaudeSdkAdapterTestPart5,
)
from tests.claude_sdk.workflow_capabilities import (
    ClaudeSdkAdapterTestPart4,
)


  # noqa: F401,F403 - preserve legacy test globals





class ClaudeSdkAdapterTest(ClaudeSdkAdapterTestPart1, ClaudeSdkAdapterTestPart2, ClaudeSdkAdapterTestPart3, ClaudeSdkAdapterTestPart4, ClaudeSdkAdapterTestPart5, unittest.TestCase):
    pass
class CapabilityAndEnvironmentTest(CapabilityAndEnvironmentTestPart1, unittest.TestCase):
    pass




if __name__ == "__main__":
    unittest.main()
