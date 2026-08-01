"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
for _import_root in (_REPO_ROOT, _REPO_ROOT / "tests"):
    if str(_import_root) not in _sys.path:
        _sys.path.insert(0, str(_import_root))

import unittest
from tests._streaming_target_support import (
    os,
    unittest,
)
from tests.streaming_cases.local_delta import (
    DeltaRingTestPart1,
    LocalFinalStreamingTestPart1,
    SilentTransportCancellationTestPart1,
)
from tests.streaming_cases.openai import (
    OpenAIStreamingTestPart1,
)
from tests.streaming_cases.supervisor_ollama import (
    ClaudeStreamingTestPart1,
    LiveOllamaStreamingTestPart1,
    SupervisorDeltaTestPart1,
)


  # noqa: F401,F403 - preserve legacy test globals





class OpenAIStreamingTest(OpenAIStreamingTestPart1, unittest.TestCase):
    pass
class LocalFinalStreamingTest(LocalFinalStreamingTestPart1, unittest.TestCase):
    pass
class SilentTransportCancellationTest(SilentTransportCancellationTestPart1, unittest.TestCase):
    'F5 contract item 3: blocking stream reads poll cancellation on a bounded (<=1s) cadence.'
class DeltaRingTest(DeltaRingTestPart1, unittest.TestCase):
    pass
class SupervisorDeltaTest(SupervisorDeltaTestPart1, unittest.TestCase):
    pass
class ClaudeStreamingTest(ClaudeStreamingTestPart1, unittest.TestCase):
    pass
class LiveOllamaStreamingTest(LiveOllamaStreamingTestPart1, unittest.TestCase):
    pass
LiveOllamaStreamingTest = unittest.skipUnless(os.environ.get('KAIZEN_RUN_LIVE') == '1' and os.environ.get('KAIZEN_LLM_MODEL') and os.environ.get('KAIZEN_LLM_BASE_URL'), 'bounded real Ollama streaming acceptance')(LiveOllamaStreamingTest)




if __name__ == "__main__":
    unittest.main()
