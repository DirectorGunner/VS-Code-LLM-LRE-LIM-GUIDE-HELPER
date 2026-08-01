"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_REPO_ROOT))

import unittest
from tests.installer_repairs.support import (
    POWERSHELL,
    platform,
    unittest,
)
from tests.installer_repairs.repo_update import (
    InstallerRepairBehaviorTestPart5,
)
from tests.installer_repairs.source_tools import (
    InstallerRepairBehaviorTestPart4,
)
from tests.installer_repairs.master_config import (
    InstallerRepairStaticTestPart2,
)
from tests.installer_repairs.native_exit_codes import (
    InstallerRepairBehaviorTestPart1,
)
from tests.installer_repairs.extension_copy import (
    InstallerRepairBehaviorTestPart2,
)
from tests.installer_repairs.plan_only import (
    InstallerRepairBehaviorTestPart3,
)
from tests.installer_repairs.pyturso_package import (
    InstallerRepairStaticTestPart1,
)


  # noqa: F401,F403 - preserve legacy test globals





class InstallerRepairStaticTest(InstallerRepairStaticTestPart1, InstallerRepairStaticTestPart2, unittest.TestCase):
    pass
class InstallerRepairBehaviorTest(InstallerRepairBehaviorTestPart1, InstallerRepairBehaviorTestPart2, InstallerRepairBehaviorTestPart3, InstallerRepairBehaviorTestPart4, InstallerRepairBehaviorTestPart5, unittest.TestCase):
    pass
InstallerRepairBehaviorTest = unittest.skipUnless(platform.system() == 'Windows' and POWERSHELL, 'Windows PowerShell required')(InstallerRepairBehaviorTest)




if __name__ == "__main__":
    unittest.main()
