"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_REPO_ROOT))

import unittest
from tests.provider_transport.support import (
    unittest,
)
from tests.provider_transport.commands import (
    ClaudeCliAdapterTestsPart3,
    CodexExplicitCommandTestsPart1,
)
from tests.provider_transport.probe_catalogs import (
    ClaudeCliAdapterTestsPart1,
)
from tests.provider_transport.stdout_limits import (
    ClaudeCliAdapterTestsPart2,
)


  # noqa: F401,F403 - preserve legacy test globals





class ClaudeCliAdapterTests(ClaudeCliAdapterTestsPart1, ClaudeCliAdapterTestsPart2, ClaudeCliAdapterTestsPart3, unittest.TestCase):
    pass
class CodexExplicitCommandTests(CodexExplicitCommandTestsPart1, unittest.TestCase):
    pass




if __name__ == "__main__":
    unittest.main()
