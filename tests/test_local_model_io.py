"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
for _import_root in (_REPO_ROOT, _REPO_ROOT / "tests"):
    if str(_import_root) not in _sys.path:
        _sys.path.insert(0, str(_import_root))

import unittest
from tests.local_model_io.support import (
    _BoundAdapterTest,
    unittest,
)
from tests.local_model_io.turn_boundaries import (
    FailureBoundariesTestPart1,
    FlatTurnBoundariesTestPart1,
)
from tests.local_model_io.replay_streaming import (
    ReplayAndStreamingTestPart1,
)
from tests.local_model_io.partial_stream import (
    NonInterferenceTestPart1,
    RecordPartialSeamTestPart1,
    StreamPartialTestPart1,
)


  # noqa: F401,F403 - preserve legacy test globals





class FlatTurnBoundariesTest(FlatTurnBoundariesTestPart1, _BoundAdapterTest):
    pass
class FailureBoundariesTest(FailureBoundariesTestPart1, _BoundAdapterTest):
    pass
class ReplayAndStreamingTest(ReplayAndStreamingTestPart1, _BoundAdapterTest):
    pass
class StreamPartialTest(StreamPartialTestPart1, _BoundAdapterTest):
    'ARC-033: mid-generation stop, durable partials, and coalesced stream-chunk persistence.'
class RecordPartialSeamTest(RecordPartialSeamTestPart1, unittest.TestCase):
    'run_driven_turn persists partials only for non-OK results that carry streamed content.'
class NonInterferenceTest(NonInterferenceTestPart1, _BoundAdapterTest):
    pass




if __name__ == "__main__":
    unittest.main()
