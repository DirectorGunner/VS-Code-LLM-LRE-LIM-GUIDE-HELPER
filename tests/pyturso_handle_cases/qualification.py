"""Mountable cases for the pyturso closed-handle reproduction (plan task 9.3).

Three criteria, and a qualification of any candidate pyturso build reads all three:

``PyTursoDetectorPart``       control. Not gated, not expected to fail. If this goes red the witnesses are
                              unsound on this machine and no verdict about pyturso can be drawn from the run.
``PyTursoHandleReleasePart``  the acceptance criterion. Strict, and **failing under the pinned 0.6.1**.
``PyTursoRenameSwapPart``     the workaround's own precondition. Green today, and it must stay green for as
                              long as the pin holds, because ``vector_funnel._swap`` depends on it.

Why the acceptance test carries ``expectedFailure`` rather than being softened, skipped, or deleted: the
assertion is the strict one and it genuinely fails today, so recording that is accurate rather than green-tuned.
The mechanism earns its place — ``unittest.TestResult.wasSuccessful()`` is False when ``unexpectedSuccesses``
is non-empty, verified on CPython 3.12.10, so the day a pyturso build releases the handle the runner reports
``FAILED (unexpected successes=1)`` on exactly this test. Ruling P-04 requires a future qualification to be
decided by an in-repo reproduction rather than a version number; this makes that criterion machine-enforced.

Exactly one test carries it. The other four — the detector control, the two premise guards, and the
driver-substitution case that proves the criterion goes green against a driver which *does* release at
``close()`` — are ordinary tests. That split is load-bearing: ``expectedFailure`` absorbs any exception, so a
broken environment or a broken probe could otherwise hide inside the acceptance case, and these four exercise
the same probe machinery and go loudly red instead.
"""

from __future__ import annotations

import io
import os
import sqlite3
import sys
import unittest
from contextlib import redirect_stdout
from unittest import mock

from tests._fixture_isolation import temp_test_root
from tests.pyturso_handle_cases import probe


def _unavailable() -> str:
    """Why this fixture cannot render a verdict here, or an empty string when it can."""
    if os.name != "nt":
        return "Windows-only: POSIX permits rename over an open file, so the criterion has no meaning there"
    try:
        import turso  # noqa: F401
    except ImportError as error:
        return f"pyturso is not importable: {error}"
    return ""


class _HandleFixture:
    """A throwaway test root per case, removed on teardown; skips rather than guesses when unusable."""

    def setUp(self) -> None:
        reason = _unavailable()
        if reason:
            self.skipTest(reason)
        self.root = self.enterContext(temp_test_root(prefix="pyturso-handle-"))


class PyTursoDetectorPart(_HandleFixture):
    """Control: an ordinary Python file handle, proving both witnesses discriminate on this filesystem."""

    def test_an_open_handle_is_observable_and_closing_releases_it(self) -> None:
        facts = probe.probe_detector(self.root)
        self.assertTrue(facts["handle_open_while_held"], "an exclusive open succeeded against a held file")
        self.assertEqual(probe.ERROR_SHARING_VIOLATION, facts["handle_winerror_while_held"])
        self.assertEqual(probe.ERROR_ACCESS_DENIED, facts["replace_winerror_while_held"])
        # An ordinary handle refuses rename-away too. This is what makes PyTursoRenameSwapPart a statement
        # about pyturso's share mode rather than about Windows being permissive.
        self.assertEqual(probe.ERROR_SHARING_VIOLATION, facts["rename_winerror_while_held"])
        self.assertFalse(facts["handle_open_after_close"], "a closed Python file handle still held the file")
        self.assertIsNone(facts["replace_winerror_after_close"], "replace was refused with nothing holding it")


class PyTursoHandleReleasePart(_HandleFixture):
    """The P-04 acceptance criterion: does ``Connection.close()`` release the Windows file handle?"""

    def test_the_reproduction_holds_its_reference_and_the_handle_frees_on_deallocation(self) -> None:
        """Guards the acceptance case's premises, loudly, outside the ``expectedFailure`` that would eat them.

        ``released_after_deallocation`` is the fact that makes the strict form necessary: the handle *is*
        released, just at object deallocation rather than at ``close()``. A version of this fixture that
        dropped the connection before asserting would therefore be green under 0.6.1 and prove nothing.
        """
        facts = probe.probe_closed_release(self.root)
        self.assertTrue(facts["reference_held_during_assertion"],
                        "the closed connection was not referenced across the assertion, so the probe is vacuous")
        self.assertTrue(facts["released_after_deallocation"],
                        "the handle survived deallocation as well as close(); the swap path cannot recover")

    def test_the_criterion_passes_against_a_driver_that_releases_at_close(self) -> None:
        """The other half of the claim: this fixture goes green on a build that does not leak the handle.

        Substituting ``sqlite3`` for ``turso`` is a fair stand-in and not a mock of the thing under test. It is
        the same SQLite C library family reached through the same ``connect(path, isolation_level=None)`` /
        ``execute`` / ``close`` surface, driving a real database file on the same volume, and its ``close()``
        releases the Windows handle immediately with the connection still referenced. Every step of the probe
        is the real one; only the driver changes.

        Without this, "fails today" would be the only demonstrated behaviour, and a probe that simply always
        reported a held handle would look identical. This is what makes the expected failure meaningful.
        """
        readout = io.StringIO()
        with mock.patch.dict(sys.modules, {"turso": sqlite3}):
            facts = probe.probe_closed_release(self.root)
            with redirect_stdout(readout):
                verdict = probe.main([str(self.root / "verdict")])
        self.assertFalse(facts["handle_open_after_close"],
                         "a driver that releases at close() still reported a held handle; the probe is broken")
        self.assertIsNone(facts["replace_winerror_after_close"],
                          "the in-place replace was refused against a driver that releases at close()")
        self.assertEqual(0, verdict, f"the standalone verdict did not report the defect absent:\n{readout.getvalue()}")

    @unittest.expectedFailure
    def test_close_releases_the_windows_file_handle(self) -> None:
        """FAILS under pyturso 0.6.1. Passing is the signal that a candidate build has fixed the defect."""
        facts = probe.probe_closed_release(self.root)
        self.assertFalse(
            facts["handle_open_after_close"],
            "close() left an OS handle open on the shard (winerror "
            f"{facts['handle_winerror_after_close']}) while the Connection was still referenced",
        )
        self.assertIsNone(
            facts["replace_winerror_after_close"],
            f"an in-place replace of the shard was refused with winerror {facts['replace_winerror_after_close']}",
        )


class PyTursoRenameSwapPart(_HandleFixture):
    """The second criterion: the leaked handle must keep permitting share-delete, or ``_swap`` breaks."""

    def test_the_rename_swap_workaround_remains_available(self) -> None:
        """Green on both a leaking and a fixed build, and red only in the case that would break ``_swap``.

        Nothing here asserts that the handle leaked. That belongs to ``PyTursoHandleReleasePart``, and
        asserting it twice would turn a *fixed* build red here instead of surfacing it as the single
        unexpected success that is the qualification signal. What this pins is the swap path's own
        requirement: whatever handle state the runtime leaves behind, the rename chain must still complete.
        The dangerous build is one that leaks the handle *and* drops ``FILE_SHARE_DELETE`` — that build fails
        the first rename here, and no version number would have revealed it.

        ``handle_open_on_shard`` is reported in the failure text rather than asserted, so a reader can see
        which of the two worlds the run was in.
        """
        facts = probe.probe_rename_available(self.root)
        state = f"(handle open on the shard during the swap: {facts['handle_open_on_shard']})"
        self.assertIsNone(facts["rename_winerror_shard_to_retired"],
                          f"the live shard name could not be renamed away, so _swap cannot cut over {state}")
        self.assertIsNone(facts["rename_winerror_candidate_to_shard"],
                          f"the replacement could not take the freed shard name {state}")
        self.assertIsNone(facts["unlink_winerror_retired"], f"the retired shard could not be unlinked {state}")
        self.assertTrue(facts["retired_name_gone"], f"the retired name outlived its unlink {state}")
        self.assertTrue(facts["shard_name_present"], f"the shard name did not survive the swap {state}")


# Lane home: the ``...Part`` mixins above are mounted into ``tests/test_workspace_path_authority.py``, which
# ``lane_manifest.PLATFORM_MODULES`` owns, so CI runs these five cases on windows-latest on every push and
# pull request. The subpackage itself stays lane-invisible on purpose — a new root ``test_*.py`` would trip
# ``lane_manifest.validate_manifest`` — and the host mount does not double-collect the bindings below,
# because ``TestLoader`` only sees names present in the module it is loading.
#
# These local bindings remain because a qualification is run against a *candidate* build directly, without
# waiting for a lane:
#
#     python tests/run_tests.py tests.pyturso_handle_cases.qualification

class PyTursoDetectorTest(PyTursoDetectorPart, unittest.TestCase):
    """Control. Red here means the run cannot speak about pyturso at all."""


class PyTursoHandleReleaseTest(PyTursoHandleReleasePart, unittest.TestCase):
    """The acceptance criterion. Expected-failure under 0.6.1; an unexpected success is the upgrade signal."""


class PyTursoRenameSwapTest(PyTursoRenameSwapPart, unittest.TestCase):
    """The swap path's own precondition, which must hold for as long as the workaround is in the tree."""


if __name__ == "__main__":
    unittest.main()
