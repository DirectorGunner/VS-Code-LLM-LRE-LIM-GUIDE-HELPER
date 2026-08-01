"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
for _import_root in (_REPO_ROOT, _REPO_ROOT / "tests"):
    if str(_import_root) not in _sys.path:
        _sys.path.insert(0, str(_import_root))

import unittest
from tests._skill_context_target_support import (
    IsolatedDBTest,
)
from tests.skill_context.routing_stopwords import (
    SkillContextTestPart3,
)
from tests.skill_context.package_drift import (
    SkillContextTestPart2,
)
from tests.skill_context.lifecycle import (
    SkillContextTestPart1,
)


  # noqa: F401,F403 - preserve legacy test globals





class SkillContextTest(SkillContextTestPart1, SkillContextTestPart2, SkillContextTestPart3, IsolatedDBTest):
    pass




if __name__ == "__main__":
    unittest.main()
