"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
for _import_root in (_REPO_ROOT, _REPO_ROOT / "tests"):
    if str(_import_root) not in _sys.path:
        _sys.path.insert(0, str(_import_root))

import unittest
from tests.capability_snapshot.support import (
    unittest,
)
from tests.capability_snapshot.persist_read import (
    CapabilitySnapshotReadTestPart2,
)
from tests.capability_snapshot.workspace_key import (
    CapabilitySnapshotReadTestPart1,
)


  # noqa: F401,F403 - preserve legacy test globals





class CapabilitySnapshotReadTest(CapabilitySnapshotReadTestPart1, CapabilitySnapshotReadTestPart2, unittest.TestCase):
    'C9 emits the session/capabilities wire shape from persisted snapshots with zero daemon artifacts.'




if __name__ == "__main__":
    unittest.main()
