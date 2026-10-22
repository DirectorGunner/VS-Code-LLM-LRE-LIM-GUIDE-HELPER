#!/usr/bin/env python3
"""Run the test lanes: allocate one run root under work/, run the selection in a child unittest process confined to it, and remove the root.

With no argument the core lane runs. A raw selector is a unittest name such as tests.records.test_answers.
A run that adds an entry at the repository root fails and names each added entry.
The child records its progress in the run root, where tests/lane_probe.py reports it while the run lasts.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parents[1]
TEST_ROOT = REPO_ROOT / "tests"
sys.path[:0] = [str(REPO_ROOT), str(TEST_ROOT)]

from kaizen_components.workspace_allocation import (  # noqa: E402
    cleanup_test_context,
    resolve_test_context,
    test_child_environment,
)
from lane_manifest import LANE_DESCRIPTIONS, lane_modules, manifest_findings  # noqa: E402


def parser() -> argparse.ArgumentParser:
    built = argparse.ArgumentParser(
        description="Run the core lane, explicit lanes, or raw unittest selectors under one run root.")
    built.add_argument("--lane", action="append", choices=tuple(LANE_DESCRIPTIONS),
                       help="a lane to run; repeat to combine lanes")
    built.add_argument("--list-lanes", action="store_true",
                       help="print each lane's selector count and description, then exit")
    built.add_argument("--verbose", action="store_true", help="pass -v to unittest")
    built.add_argument("selectors", nargs="*", help="raw unittest selectors such as tests.records.test_answers")
    return built


def selection(arguments: argparse.Namespace) -> list[str]:
    if arguments.lane and arguments.selectors:
        raise SystemExit("--lane and raw selectors do not combine; run one or the other")
    if arguments.selectors:
        return list(arguments.selectors)
    findings = manifest_findings()
    if findings:
        raise SystemExit("invalid test lane manifest:\n" + "\n".join(findings))
    lanes = arguments.lane or ["core"]
    return sorted({f"tests.{module}" for lane in lanes for module in lane_modules(lane)})


def child_environment(context) -> dict[str, str]:
    env = test_child_environment(context)
    leading = (str(REPO_ROOT), str(TEST_ROOT / "records"))
    env["PYTHONPATH"] = os.pathsep.join(part for part in (*leading, env.get("PYTHONPATH", "")) if part)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def main(argv: list[str]) -> int:
    arguments = parser().parse_args(argv)
    if arguments.list_lanes:
        findings = manifest_findings()
        if findings:
            raise SystemExit("invalid test lane manifest:\n" + "\n".join(findings))
        for name, description in LANE_DESCRIPTIONS.items():
            print(f"{name:9} {len(lane_modules(name)):3} selectors  {description}")
        return 0
    selectors = selection(arguments)
    context = resolve_test_context(REPO_ROOT)
    try:
        from kaizen_components.paths import DATA_ROOT

        command = [sys.executable, "-m", "tests.unittest_progress", *(["-v"] if arguments.verbose else []), *selectors]
        print(f"run root {context.root}")
        entries = set(os.listdir(REPO_ROOT))
        # The child starts in the selected project's data root, so its import selects the same project and an
        # inherited run root checks against that project's work folder; REPO_ROOT leads its import path.
        completed = subprocess.run(command, cwd=str(DATA_ROOT), env=child_environment(context))
        added = sorted(set(os.listdir(REPO_ROOT)) - entries)
        if added:
            print("the run added repository-root entries: " + ", ".join(added), file=sys.stderr)
            return completed.returncode or 1
        return completed.returncode
    finally:
        if context.outer:
            cleanup_test_context(context)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
