"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_REPO_ROOT))

import unittest
from tests._workflow_control_support import (
    unittest,
)
from tests.workflow_control.project_controls import (
    WorkflowControlTestPart1,
)
from tests.workflow_control.relaunch_lineage import (
    WorkflowControlTestPart4,
)
from tests.workflow_control.relaunch_rollback import (
    WorkflowControlTestPart2,
)
from tests.workflow_control.revision_edit import (
    WorkflowControlTestPart3,
)


  # noqa: F401,F403 - preserve legacy test globals





class WorkflowControlTest(WorkflowControlTestPart1, WorkflowControlTestPart2, WorkflowControlTestPart3, WorkflowControlTestPart4, unittest.TestCase):
    pass




if __name__ == "__main__":
    unittest.main()
