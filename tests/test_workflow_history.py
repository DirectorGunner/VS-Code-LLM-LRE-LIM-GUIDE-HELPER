"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_REPO_ROOT))

import unittest
from tests._workflow_history_support import (
    unittest,
)
from tests.workflow_history.replay_identity import (
    WorkflowJournalTestPart1,
)
from tests.workflow_history.external_observation import (
    WorkflowJournalTestPart4,
)
from tests.workflow_history.committed_boundary import (
    WorkflowJournalTestPart2,
)
from tests.workflow_history.revision_proof import (
    WorkflowJournalTestPart3,
)


  # noqa: F401,F403 - preserve legacy test globals





class WorkflowJournalTest(WorkflowJournalTestPart1, WorkflowJournalTestPart2, WorkflowJournalTestPart3, WorkflowJournalTestPart4, unittest.TestCase):
    'Exercise the production T6 writer and D15 store against one deterministic in-memory data plane.'




if __name__ == "__main__":
    unittest.main()
