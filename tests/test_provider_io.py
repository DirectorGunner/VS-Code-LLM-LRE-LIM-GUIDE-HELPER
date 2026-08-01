"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
for _import_root in (_REPO_ROOT, _REPO_ROOT / "tests"):
    if str(_import_root) not in _sys.path:
        _sys.path.insert(0, str(_import_root))

import unittest
from tests._provider_io_target_support import (
    unittest,
)
from tests.provider_io.capture_settlement import (
    ProviderCaptureSettlementTestPart1,
    ProviderIOSchemaMigrationTestPart1,
)
from tests.provider_io.protocol import (
    ProviderIOProtocolTestPart1,
)
from tests.provider_io.store import (
    ProviderIOStoreTestPart1,
)


  # noqa: F401,F403 - preserve legacy test globals





class ProviderIOProtocolTest(ProviderIOProtocolTestPart1, unittest.TestCase):
    pass
class ProviderIOStoreTest(ProviderIOStoreTestPart1, unittest.TestCase):
    pass
class ProviderCaptureSettlementTest(ProviderCaptureSettlementTestPart1, unittest.TestCase):
    pass
class ProviderIOSchemaMigrationTest(ProviderIOSchemaMigrationTestPart1, unittest.TestCase):
    pass




if __name__ == "__main__":
    unittest.main()
