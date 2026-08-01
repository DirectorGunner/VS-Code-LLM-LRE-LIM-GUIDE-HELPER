"""Runner-installed child hook: an unacknowledged live-path refusal aborts the whole run (CODEX G-04).

``tests/run_tests.py`` does not import the tests. It builds an environment and runs them in a CHILD
process (``run_tests.py:239-243``), so the fixture guard's refusal ledger only ever exists there;
calling ``assert_no_violations()`` from the runner would inspect the parent, where no test ran, and
pass unconditionally. This module is the counterpart that lives where the ledger does: ``site``
imports it at child startup because the runner puts ``tests/`` first on the child's ``PYTHONPATH``
(``run_tests.py:236``), before any test module loads.

Failing at exit rather than at the refusal is deliberate. The refusal itself already raises
``LiveArtifactViolation`` (a ``BaseException``), which fails the test on its own; the ledger exists
for the case where something *swallowed* it, and only a run-scoped check can see that. Non-zero exit
propagates through ``subprocess.run(...).returncode`` with no side channel and no ordering race
against the runner's ``finally`` cleanup.

``clear_violations()`` is the acknowledgement: a test that refuses deliberately (the guard's own
suite) clears its ledger, so only an *unacknowledged* refusal survives to be seen here.

Inert by construction. It reads nothing unless ``tests._fixture_isolation`` was actually imported in
this process, so the CLI subprocesses that ``tests/_harness.py:31`` spawns with a copied environment
are unaffected, and a raw ``python -m unittest`` from the repository root never even imports it
(``tests/`` is not on ``sys.path`` there).
"""

from __future__ import annotations

import atexit
import os
import sys

# Distinct from unittest's own 1 so a lane failure and a live-path abort are told apart in a log.
LIVE_PATH_EXIT_CODE = 91


def _abort_on_unacknowledged_live_paths() -> None:
    """Registered first, so it runs last: every other atexit handler has already completed."""
    module = sys.modules.get("tests._fixture_isolation") or sys.modules.get("_fixture_isolation")
    if module is None:
        return
    recorded = tuple(module.violations())
    if not recorded:
        return
    print(
        f"FATAL: a test reached a live artifact path; aborting the run (exit {LIVE_PATH_EXIT_CODE}).",
        *(f"  unacknowledged refusal: {entry}" for entry in recorded),
        "  A test that refuses deliberately must call tests._fixture_isolation.clear_violations().",
        sep="\n",
        file=sys.stderr,
    )
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(LIVE_PATH_EXIT_CODE)


atexit.register(_abort_on_unacknowledged_live_paths)
