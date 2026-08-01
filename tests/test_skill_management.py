"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_REPO_ROOT))

import unittest
from tests._skill_management_support import (
    ScratchTest,
    unittest,
)
from tests._skill_management_index_cases import (
    IndexTestPart1,
)
from tests.skill_management.policy_cli import (
    PolicyTestPart1,
    StandaloneCliTestPart1,
)
from tests.skill_management.validation_links import (
    DiscoveryAndLinksTestPart1,
    ValidationTestPart1,
)


  # noqa: F401,F403 - preserve legacy test globals





class ValidationTest(ValidationTestPart1, ScratchTest):
    pass
class DiscoveryAndLinksTest(DiscoveryAndLinksTestPart1, ScratchTest):
    pass
class IndexTest(IndexTestPart1, ScratchTest):
    pass
class PolicyTest(PolicyTestPart1, ScratchTest):
    pass
class StandaloneCliTest(StandaloneCliTestPart1, ScratchTest):
    pass




if __name__ == "__main__":
    unittest.main()
