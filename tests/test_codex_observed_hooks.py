"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
for _import_root in (_REPO_ROOT, _REPO_ROOT / "tests"):
    if str(_import_root) not in _sys.path:
        _sys.path.insert(0, str(_import_root))

import unittest
from tests.codex_hooks.support import (
    unittest,
)
from tests.codex_hooks.config import (
    CodexHookChunkIntegrationTestPart1,
    CodexHookConfigTestPart1,
    CodexHookRecordTestPart1,
)
from tests.codex_hooks.shim import (
    CodexObserveShimTestPart1,
)
from tests.codex_containment_cases.measured_capability import (
    CodexContainmentTestPart1,
)
from tests.codex_containment_cases.post_attestation import (
    CodexPostAttestationTestPart1,
)
from tests.codex_containment_cases.recovery_required import (
    CodexRecoveryRequiredTestPart1,
)


  # noqa: F401,F403 - preserve legacy test globals





class CodexObserveShimTest(CodexObserveShimTestPart1, unittest.TestCase):
    pass
class CodexHookConfigTest(CodexHookConfigTestPart1, unittest.TestCase):
    pass
class CodexHookRecordTest(CodexHookRecordTestPart1, unittest.TestCase):
    pass
class CodexHookChunkIntegrationTest(CodexHookChunkIntegrationTestPart1, unittest.TestCase):
    pass
class CodexContainmentTest(CodexContainmentTestPart1, unittest.TestCase):
    'ARC-065 (task 8.1): containment status is MEASURED runtime state, never an inferred label, and a\n    containment control that is unmeasured or measured-failed makes the mutation-capable path unavailable.'
class CodexPostAttestationTest(CodexPostAttestationTestPart1, unittest.TestCase):
    'ARC-065 (task 8.2): PostToolUse support and registration are MEASURED, their absence closes the\n    mutation-capable path, and missing hook, timeout, path escape, unexpected path, and hash or policy\n    mismatch are each detected by the bounded post-action attestation.'
class CodexRecoveryRequiredTest(CodexRecoveryRequiredTestPart1, unittest.TestCase):
    'ARC-065 (task 8.3): a post-action attestation mismatch records a durable recovery event, marks the\n    run recovery-required, and blocks every following mutation until owner reconciliation, while the\n    attestation history and the durable recovery evidence both stay readable.'




if __name__ == "__main__":
    unittest.main()
