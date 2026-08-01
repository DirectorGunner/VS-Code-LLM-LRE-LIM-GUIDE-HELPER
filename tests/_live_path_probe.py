"""Child probe launched by name via run_tests.py; swallows a live-path refusal so the probe's own test PASSES and only the runner-level hook can fail the run. Not standalone-meaningful.

Sibling of ``tests/_temp_guard_probe.py`` and named the same way so ``lane_manifest.root_test_modules``
(which globs ``test_*.py``) never owns it as a lane module.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests._fixture_isolation import (  # noqa: E402
    ENGINE_ROOT,
    LiveArtifactViolation,
    guard_path,
    temp_test_root,
)


class LivePathProbe(unittest.TestCase):
    def test_a_swallowed_live_path_refusal_leaves_the_run_looking_green(self) -> None:
        """Reach a live path, swallow the refusal, acknowledge nothing. unittest reports OK.

        This is the exact accident the runner hook exists for: the refusal is caught, the ledger is
        never cleared, and without a hook the child exits 0 and the lane reads green.
        """
        with temp_test_root(prefix="kaizen-live-path-probe-") as root:
            try:
                guard_path(ENGINE_ROOT / "AI" / "db" / "kaizen.db", test_root=root)
            except LiveArtifactViolation:
                pass
