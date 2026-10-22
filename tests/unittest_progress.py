"""Run unittest as `python -m unittest` does, keep the run's progress in its run root for tests/lane_probe.py, and
print the seconds each selected module took.

tests/run_tests.py starts this module as its child. When the run starts, after a test at most once a second, and when
the run ends, the child rewrites logs/progress.json under the run root its environment names with the total, the tests
done, the failures, errors and skips so far, and whether the run has finished. A write refused because a reader holds
the record is left to a later write, and the finished record retries for up to a second. When a probe has marked the
run with logs/progress.watched, the child waits after its finished record, at most two seconds, until the probe has read
it and lifted the mark. A child without a run root records nothing.

Every selected module runs in this one process, so its time is measured here: the suite each selector loaded is
wrapped in one that times its own run with a monotonic clock, and after the run one line per selector goes to
stdout, `timing <selector> <seconds>`, which `verify test run` records against the module.
"""

from __future__ import annotations

import json
import os
import sys
import time
import unittest
from pathlib import Path

from kaizen_components.workspace_allocation import TEST_TEMP_ROOT_ENV

PROGRESS_FILE = Path("logs", "progress.json")
WATCH_FILE = Path("logs", "progress.watched")
FINAL_ATTEMPTS = 20
FINAL_WAIT_SECONDS = 2


class Progress:
    """One run's progress file, replaced whole on each write so a reader never sees half of it."""

    def __init__(self, path: Path):
        self.path = path
        self.total = 0
        self.written: float | None = None

    def record(self, result: unittest.TestResult, *, finished: bool = False) -> None:
        now = time.monotonic()
        if not finished and self.written is not None and now - self.written < 1:
            return
        state = {"total": self.total, "done": result.testsRun, "failures": len(result.failures),
                 "errors": len(result.errors), "skipped": len(result.skipped), "finished": finished}
        for attempt in range(FINAL_ATTEMPTS if finished else 1):
            if attempt:
                time.sleep(0.05)
            try:
                self._write(state)
            except OSError:
                # Windows refuses to replace a file a reader holds open; the next attempt or a later write gets through.
                continue
            self.written = now
            break
        if finished:
            self._hold_for_probe()

    def _write(self, state: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        staged = self.path.with_name(self.path.name + ".tmp")
        staged.write_text(json.dumps(state), encoding="utf-8")
        os.replace(staged, self.path)

    def _hold_for_probe(self) -> None:
        """Keep the run root while a probe's mark says it has not read the finished record, at most two seconds."""
        mark = self.path.with_name(WATCH_FILE.name)
        deadline = time.monotonic() + FINAL_WAIT_SECONDS
        while mark.exists() and time.monotonic() < deadline:
            time.sleep(0.02)


class ProgressResult(unittest.TextTestResult):
    """The text result of `python -m unittest`, recording the run's progress as tests finish."""

    progress: Progress | None = None

    def startTestRun(self) -> None:
        super().startTestRun()
        if self.progress is not None:
            self.progress.record(self)

    def stopTest(self, test: unittest.TestCase) -> None:
        super().stopTest(test)
        if self.progress is not None:
            self.progress.record(self)

    def stopTestRun(self) -> None:
        super().stopTestRun()
        if self.progress is not None:
            self.progress.record(self, finished=True)


class TimedSuite(unittest.TestSuite):
    """The suite one selector loaded, recording the seconds its run took under the selector's name."""

    def __init__(self, name: str, suite: unittest.TestSuite, seconds: dict[str, float]):
        super().__init__([suite])
        self.name = name
        self.seconds = seconds

    def run(self, result, debug=False):
        started = time.monotonic()
        try:
            return super().run(result, debug)
        finally:
            self.seconds[self.name] = time.monotonic() - started


def selectors(argv: list[str]) -> list[str]:
    """The selectors on the command line, in the order unittest loads their suites."""

    return [argument for argument in argv if not argument.startswith("-")]


def timed(test, names: list[str], seconds: dict[str, float]):
    """The loaded suite with each selector's suite wrapped for timing, or the suite as it is when the selectors and
    the suites it holds do not pair one to one."""

    suites = list(test) if isinstance(test, unittest.TestSuite) else [test]
    if len(suites) != len(names):
        return test
    return unittest.TestSuite(TimedSuite(name, suite, seconds) for name, suite in zip(names, suites))


class ProgressRunner(unittest.TextTestRunner):
    """The text runner of `python -m unittest`, whose result records into the progress file of the named run root
    and which prints the seconds each selector's suite took."""

    resultclass = ProgressResult

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        root = os.environ.get(TEST_TEMP_ROOT_ENV)
        self.progress = Progress(Path(root) / PROGRESS_FILE) if root else None
        self.seconds: dict[str, float] = {}

    def _makeResult(self) -> unittest.TextTestResult:
        result = super()._makeResult()
        result.progress = self.progress
        return result

    def run(self, test):
        if self.progress is not None:
            self.progress.total = test.countTestCases()
        result = super().run(timed(test, selectors(sys.argv[1:]), self.seconds))
        for name, seconds in self.seconds.items():
            print(f"timing {name} {seconds:.3f}", flush=True)
        return result


if __name__ == "__main__":
    unittest.main(module=None, argv=["python -m unittest", *sys.argv[1:]], testRunner=ProgressRunner)
