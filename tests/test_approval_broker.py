"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
for _import_root in (_REPO_ROOT, _REPO_ROOT / "tests"):
    if str(_import_root) not in _sys.path:
        _sys.path.insert(0, str(_import_root))

import unittest
from tests.approval_broker.support import (
    IsolatedDBTest,
)
from tests.approval_broker.confirmation_release import (
    ApprovalBrokerTestPart1,
)
from tests.approval_broker.transaction_schema import (
    ApprovalBrokerTestPart2,
)


  # noqa: F401,F403 - preserve legacy test globals





class ApprovalBrokerTest(ApprovalBrokerTestPart1, ApprovalBrokerTestPart2, IsolatedDBTest):
    'In-process ApprovalBroker driven against a real isolated DB via _run subprocesses.'




if __name__ == "__main__":
    unittest.main()
