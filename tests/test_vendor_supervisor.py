"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
for _import_root in (_REPO_ROOT, _REPO_ROOT / "tests"):
    if str(_import_root) not in _sys.path:
        _sys.path.insert(0, str(_import_root))

import unittest
from tests.vendor_supervisor.support import (
    _DrivenSubprocess,
    unittest,
)
from tests.vendor_supervisor.cache_ttl import (
    AdapterConstructionBranchTestPart1,
    CapabilityCacheTtlTestPart1,
)
from tests.vendor_supervisor.capability import (
    CapabilityIntegrationTestPart1,
)
from tests.vendor_supervisor.lifecycle import (
    FutureVendorLifecycleTestPart1,
    RealClaudeAdapterDrivenLifecycleTestPart1,
)


  # noqa: F401,F403 - preserve legacy test globals





class CapabilityIntegrationTest(CapabilityIntegrationTestPart1, unittest.TestCase):
    pass
class CapabilityCacheTtlTest(CapabilityCacheTtlTestPart1, unittest.TestCase):
    pass
class AdapterConstructionBranchTest(AdapterConstructionBranchTestPart1, unittest.TestCase):
    pass
class FutureVendorLifecycleTest(FutureVendorLifecycleTestPart1, _DrivenSubprocess):
    pass
class RealClaudeAdapterDrivenLifecycleTest(RealClaudeAdapterDrivenLifecycleTestPart1, unittest.TestCase):
    'Supervisor multi-turn coverage through the real SDK-worker adapter and hermetic JSONL worker.'




if __name__ == "__main__":
    unittest.main()
