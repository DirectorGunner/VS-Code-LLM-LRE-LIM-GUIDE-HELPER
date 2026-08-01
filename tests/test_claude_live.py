"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_REPO_ROOT))

import unittest
from tests._claude_live_support import (
    _LIVE,
    unittest,
)
from tests.claude_live.harness_contract import (
    ClaudeLiveHarnessContractTestPart1,
    LiveClaudeV6AcceptanceTestPart1,
)


  # noqa: F401,F403 - preserve legacy test globals





class ClaudeLiveHarnessContractTest(ClaudeLiveHarnessContractTestPart1, unittest.TestCase):
    'Keep future P4B live success coupled to identity, lineage, cache, checkpoint, and safety evidence.'
class LiveClaudeV6AcceptanceTest(LiveClaudeV6AcceptanceTestPart1, unittest.TestCase):
    'One owner-present, bounded, retries-zero v6 acceptance leg with no provider-prose oracle.'
LiveClaudeV6AcceptanceTest = unittest.skipUnless(_LIVE, 'live Claude v6 acceptance -- set KAIZEN_RUN_LIVE=1 with the installed pinned SDK runtime and existing subscription')(LiveClaudeV6AcceptanceTest)




if __name__ == "__main__":
    unittest.main()
