"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
for _import_root in (_REPO_ROOT, _REPO_ROOT / "tests"):
    if str(_import_root) not in _sys.path:
        _sys.path.insert(0, str(_import_root))

import unittest
from tests.workflow_service.support import (
    unittest,
)
from tests.workflow_service.capability import (
    WorkflowCapabilityTestPart1,
)
from tests.workflow_service.projection_scan import (
    ExternalWorkflowScanTestPart1,
    WorkflowProjectionTestPart1,
)


  # noqa: F401,F403 - preserve legacy test globals





class WorkflowCapabilityTest(WorkflowCapabilityTestPart1, unittest.TestCase):
    pass
class WorkflowProjectionTest(WorkflowProjectionTestPart1, unittest.TestCase):
    pass
class ExternalWorkflowScanTest(ExternalWorkflowScanTestPart1, unittest.TestCase):
    pass




if __name__ == "__main__":
    unittest.main()
