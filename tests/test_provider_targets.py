"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_REPO_ROOT))

import unittest
from tests._provider_targets_support import (
    unittest,
)
from tests.provider_targets.catalog_isolation import (
    ProviderTargetCatalogTestPart2,
)
from tests.provider_targets.devroot_catalog import (
    ProviderTargetCatalogTestPart3,
)
from tests.provider_targets.target_snapshot import (
    ProviderTargetCatalogTestPart1,
)


  # noqa: F401,F403 - preserve legacy test globals





class ProviderTargetCatalogTest(ProviderTargetCatalogTestPart1, ProviderTargetCatalogTestPart2, ProviderTargetCatalogTestPart3, unittest.TestCase):
    pass




if __name__ == "__main__":
    unittest.main()
