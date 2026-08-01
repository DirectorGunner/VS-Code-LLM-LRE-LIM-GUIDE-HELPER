"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_REPO_ROOT))

import unittest
from tests._claude_runtime_support import (
    RuntimeFixture,
    unittest,
)
from tests.claude_runtime.catalog_tool_turn import (
    CompiledFakeWorkerTestPart3,
)
from tests.claude_runtime.install import (
    ClaudeRuntimeInstallTestPart2,
    ClaudeWorkerSourceContractTestPart1,
)
from tests.claude_runtime.fake_worker import (
    CompiledFakeWorkerTestPart2,
)
from tests.claude_runtime.install_rerun import (
    ClaudeRuntimeInstallTestPart1,
)
from tests.claude_runtime.large_tool_result import (
    CompiledFakeWorkerTestPart5,
)
from tests.claude_runtime.profile_denials import (
    CompiledFakeWorkerTestPart4,
)
from tests.claude_runtime.workflow_proof import (
    CompiledFakeWorkerTestPart1,
)


  # noqa: F401,F403 - preserve legacy test globals





class ClaudeRuntimeInstallTest(ClaudeRuntimeInstallTestPart1, ClaudeRuntimeInstallTestPart2, RuntimeFixture):
    pass
class ClaudeWorkerSourceContractTest(ClaudeWorkerSourceContractTestPart1, unittest.TestCase):
    pass
class CompiledFakeWorkerTest(CompiledFakeWorkerTestPart1, CompiledFakeWorkerTestPart2, CompiledFakeWorkerTestPart3, CompiledFakeWorkerTestPart4, CompiledFakeWorkerTestPart5, unittest.TestCase):
    'Compile worker.ts against fake SDK/zod modules and drive its offline stdio protocol.'




if __name__ == "__main__":
    unittest.main()
