#!/usr/bin/env python3
"""Run explicit Python test lanes with every artifact confined beneath AI/work."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parents[1]
TEST_ROOT = REPO_ROOT / "tests"
sys.path.insert(0, str(REPO_ROOT))

from kaizen_components.workspace_allocation import (  # noqa: E402 - repo root must lead sys.path
    cleanup_test_context,
    resolve_test_context,
    test_child_environment,
)
from lane_manifest import EXTENSION_MODULES, LANE_DESCRIPTIONS, lane_modules  # noqa: E402
# The live-path abort (CODEX G-04) has to run where the guard's ledger lives, which is the CHILD --
# this process never imports a test, so its own violations()/assert_no_violations() would always be
# empty. TEST_ROOT leads the child's PYTHONPATH below, so `site` imports this module before any test
# module loads; it fails the child, and the child's returncode is already what main() returns.
LIVE_PATH_HOOK = TEST_ROOT / "sitecustomize.py"


def _lane_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run the fast core lane by default or an explicit bounded test lane.",
        epilog="Targeted unittest selectors remain supported without --lane, for example: tests.test_schema.",
    )
    parser.add_argument(
        "--lane",
        action="append",
        choices=tuple(LANE_DESCRIPTIONS),
        help="explicit lane; repeat to combine lanes (slow/live/extension are never implicit)",
    )
    parser.add_argument("--list-lanes", action="store_true", help="list lane ownership and exit")
    return parser


def _resolve_test_selection(args: list[str]) -> tuple[list[str], str] | None:
    parser = _lane_parser()
    parsed, unittest_args = parser.parse_known_args(args)
    if parsed.list_lanes:
        if parsed.lane or unittest_args:
            parser.error("--list-lanes cannot be combined with a lane or unittest arguments")
        for name, description in LANE_DESCRIPTIONS.items():
            print(f"{name:9} {len(lane_modules(name)):3} selectors  {description}")
        return None
    if parsed.lane:
        if unittest_args:
            parser.error("--lane cannot be combined with raw unittest arguments; run a target directly instead")
        selected = sorted({module for name in parsed.lane for module in lane_modules(name)})
        return selected, "+".join(dict.fromkeys(parsed.lane))
    if unittest_args:
        return unittest_args, "explicit unittest selection"
    return list(lane_modules("core")), "core"


def _child_environment(selection_name: str) -> dict[str, str]:
    """Copy the host environment and honor live gates only for an explicit live lane."""
    env = dict(os.environ)
    if "live" not in selection_name.split("+"):
        env.pop("KAIZEN_RUN_LIVE", None)
    return env


def main(argv: list[str] | None = None) -> int:
    if sys.version_info < (3, 12):
        raise RuntimeError("tests/run_tests.py requires Python 3.12+ for safe shutil.rmtree(onexc=...) cleanup")
    args = list(sys.argv[1:] if argv is None else argv)
    selection = _resolve_test_selection(args)
    if selection is None:
        return 0
    test_args, selection_name = selection
    if not LIVE_PATH_HOOK.is_file():
        raise RuntimeError(f"the child live-path abort hook is missing: {LIVE_PATH_HOOK}")
    context = resolve_test_context(REPO_ROOT)
    try:
        env = test_child_environment(context, base=_child_environment(selection_name))
        env.update(
            {
            # Hermetic pointer root: the ARC-021 runtime-pointer reads must never observe the real
            # machine's $DEVROOT/{Ollama,llama.cpp}/active.json during a test run. This scoped
            # override deliberately leaves DEVROOT itself visible — hiding it silently collapsed
            # the 24 CompiledFakeWorkerTest cases that need the warm DEVROOT Node toolchain.
                "KAIZEN_LOCAL_RUNTIME_DEVROOT": str(context.root / "local-runtime"),
                "PYTHONPATH": os.pathsep.join(filter(None, (str(TEST_ROOT), os.environ.get("PYTHONPATH", "")))),
            }
        )
        print(f"test selection: {selection_name} ({len(test_args)} selectors)", flush=True)
        extension_selected = "extension" in selection_name.split("+")
        python_args = [selector for selector in test_args if not (extension_selected and selector in EXTENSION_MODULES)]
        if python_args:
            command = [sys.executable, "-m", "unittest", *python_args]
            code = subprocess.run(command, cwd=REPO_ROOT, env=env, check=False).returncode
            if code != 0:
                return code
        if extension_selected:
            node = shutil.which("node", path=env.get("PATH"))
            if node is None:
                raise RuntimeError("extension lane requires the Node executable")
            runner = TEST_ROOT / "extension" / "run-tests.mjs"
            return subprocess.run([node, str(runner)], cwd=REPO_ROOT, env=env, check=False).returncode
        return 0
    finally:
        if context.outer:
            cleanup_test_context(context)


if __name__ == "__main__":
    raise SystemExit(main())
