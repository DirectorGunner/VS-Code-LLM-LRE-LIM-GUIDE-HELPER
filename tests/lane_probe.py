#!/usr/bin/env python3
"""Report the progress of the test runs under the work folder while they last, for a monitor to show.

Each run root tests/run_tests.py allocates holds logs/progress.json while its child runs (tests/unittest_progress.py).
Five times a second the probe reads those records and prints a run's line when the run first appears, at every further
five percent of its tests, at each new failure or error, and when it ends: finished when its record says so, ended when
its root is removed first, or stalled when its record has not changed for ten minutes. It exits 0 once every run it saw
has ended, or 1 after ten minutes in which no run appeared. Its only write is an empty logs/progress.watched in each run
root it follows, which asks that run's child to keep the root, at most two seconds, until the probe has read the
finished record; the probe lifts it once that run ends for it.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO_ROOT)]

from kaizen_components.paths import WORK_ROOT  # noqa: E402
from kaizen_components.workspace_allocation import TEST_RUN_SUBJECT  # noqa: E402
from tests.unittest_progress import PROGRESS_FILE, WATCH_FILE  # noqa: E402

STEP_PERCENT = 5
QUIET_SECONDS = 600
POLL_SECONDS = 0.2
FIELDS = ("total", "done", "failures", "errors", "skipped", "finished")


class Watch:
    """What the probe last reported for one run."""

    def __init__(self, name: str, now: float):
        self.name = name
        self.state: dict = {}
        self.changed = now
        self.step = -1
        self.problems = 0
        self.ended = False

    def line(self, end: str = "") -> str:
        state = self.state
        percent = state["done"] * 100 // max(state["total"], 1)
        return (f"{self.name} {state['done']}/{state['total']} {percent}% failures={state['failures']} "
                f"errors={state['errors']} skipped={state['skipped']}{end}")

    def update(self, state: dict | None, now: float) -> str | None:
        """The line a reading prints, or None when nothing worth reading changed; a None state means the root is gone."""
        if self.ended:
            return None
        if state is None:
            self.ended = True
            return self.line(" ended")
        if state != self.state:
            self.state, self.changed = state, now
        elif now - self.changed >= QUIET_SECONDS:
            self.ended = True
            return self.line(" stalled")
        if state["finished"]:
            self.ended = True
            return self.line(" finished")
        step = state["done"] * 100 // max(state["total"], 1) // STEP_PERCENT
        problems = state["failures"] + state["errors"]
        if step > self.step or problems > self.problems:
            self.step, self.problems = step, problems
            return self.line()
        return None


def _read(path: Path) -> dict | None:
    """A run's progress record, or None while it is absent, being replaced, or not a record."""
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return state if isinstance(state, dict) and all(field in state for field in FIELDS) else None


def poll(work_root: Path, watches: dict[str, Watch], now: float) -> list[str]:
    """One pass over the work folder: the lines its runs print, with a watch and a mark kept for each run followed."""
    lines = []
    for root in sorted(work_root.glob("*_" + TEST_RUN_SUBJECT)):
        state = _read(root / PROGRESS_FILE)
        if state is None:
            continue
        if root.name not in watches:
            watches[root.name] = Watch(root.name, now)
            _mark(root, present=True)
        watch = watches[root.name]
        lines.append(watch.update(state, now))
        if watch.ended:
            _mark(root, present=False)
    for name, watch in watches.items():
        if not watch.ended and not (work_root / name).is_dir():
            lines.append(watch.update(None, now))
    return [line for line in lines if line]


def _mark(root: Path, *, present: bool) -> None:
    """Set or lift the mark that asks a run's child to keep its root until the probe reads its finished record; the
    run's cleanup removes a mark this cannot."""
    try:
        if present:
            (root / WATCH_FILE).touch()
        else:
            (root / WATCH_FILE).unlink(missing_ok=True)
    except OSError:
        pass


def main() -> int:
    watches: dict[str, Watch] = {}
    started = time.monotonic()
    while True:
        now = time.monotonic()
        for line in poll(WORK_ROOT, watches, now):
            print(line, flush=True)
        if watches and all(watch.ended for watch in watches.values()):
            return 0
        if not watches and now - started >= QUIET_SECONDS:
            print(f"no test run appeared in {QUIET_SECONDS // 60} minutes", flush=True)
            return 1
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    sys.exit(main())
