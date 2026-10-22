"""Declaration-derived test registry projection.

Registry rows are derived from ``KAIZEN_TEST_DECLARATIONS`` literals inside the
test modules (tooling never asserts a subject a test does not declare), and
lane membership cross-checks the lane manifest. A lane member without a
declaration is a finding, not a silent pass. Storage is this deterministic
projection until the owner-gated ``test_registry`` table lands.

A module's runtime class is measured, never declared. The owner, 2026-10-08: "So two test categories, fast and
verbose." A module is verbose when the seconds of its last recorded run, the test_timing row `verify test run`
writes after each run, exceed `tests.verbose_threshold_seconds` in configuration.toml, and fast otherwise; a module
with no recorded run is fast, and one that runs faster after a refactor is fast again on its next run. The caller
supplies the recorded timings, so the projection itself reads no database.
"""

from __future__ import annotations

import ast
import importlib.util
from pathlib import Path
from typing import Any, Mapping

from kaizen_components.paths import ENGINE_ROOT

# The test tree ships with the package, so it is found beside the engine rather than
# beneath a declared tool root, which holds records and no code.
TESTS_ROOT = ENGINE_ROOT / "tests"
LANES = ("core", "platform")
EFFECT_CLASSES = ("pure", "filesystem", "subprocess", "database", "network")
RUNTIME_CLASSES = ("fast", "verbose")
THRESHOLD_KEY = "tests.verbose_threshold_seconds"


def _lane_manifest() -> Any:
    spec = importlib.util.spec_from_file_location(
        "kaizen_lane_manifest", TESTS_ROOT / "lane_manifest.py"
    )
    assert spec is not None and spec.loader is not None  # a .py file always has a source loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_declaration(path: Path) -> dict | None:
    """Read a module's literal KAIZEN_TEST_DECLARATIONS without importing it."""
    tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "KAIZEN_TEST_DECLARATIONS"
            for target in node.targets
        ):
            return ast.literal_eval(node.value)
    return None


def validate_declaration(module: str, declared: dict) -> list[str]:
    findings = []
    if declared.get("lane") not in LANES:
        findings.append(f"{module}: declared lane must be one of {LANES}")
    subjects = declared.get("subjects")
    if not isinstance(subjects, (list, tuple)) or not subjects or not all(
        isinstance(subject, str) and subject.strip() for subject in subjects
    ):
        findings.append(f"{module}: at least one nonblank declared subject is required")
    if declared.get("effect") not in EFFECT_CLASSES:
        findings.append(f"{module}: effect class must be one of {EFFECT_CLASSES}")
    return findings


def runtime_class(seconds: float | None, threshold: int) -> str:
    """fast or verbose from the seconds of a module's last recorded run; no recorded run is fast."""

    return "verbose" if seconds is not None and seconds > threshold else "fast"


def threshold() -> int:
    """The verbose threshold in seconds the owner declares in configuration.toml."""

    from kaizen_components import configuration_settings

    return configuration_settings.integer(THRESHOLD_KEY, leaf="verify test")


def build_registry(timings: Mapping[str, Mapping[str, Any]] | None = None) -> dict[str, Any]:
    """Project every lane-member module's declaration into registry rows, each with the runtime class its recorded
    timing derives; timings maps a module to its test_timing row, and a module without one is fast."""
    manifest = _lane_manifest()
    recorded = timings or {}
    verbose_threshold = threshold()
    lane_members: dict[str, list[str]] = {}
    for lane in LANES:
        for module in manifest.lane_modules(lane):
            lanes = lane_members.setdefault(module, [])
            if lane not in lanes:
                lanes.append(lane)
    rows, findings = [], manifest.manifest_findings()
    for module, lanes in sorted(lane_members.items()):
        path = TESTS_ROOT.joinpath(*module.split(".")).with_suffix(".py")
        if not path.is_file():
            findings.append(f"{module}: lane member without a file")
            continue
        declared = read_declaration(path)
        if declared is None:
            findings.append(f"{module}: lane member without KAIZEN_TEST_DECLARATIONS")
            continue
        findings += validate_declaration(module, declared)
        identity = declared.get("identity") or module
        timing = recorded.get(module) or {}
        rows.append({
            "identity": identity,
            "module": module,
            "selector": f"tests.{module}",
            "declared_lane": declared.get("lane"),
            "manifest_lanes": sorted(lanes),
            "subjects": sorted(declared.get("subjects") or ()),
            "effect": declared.get("effect"),
            "runtime": runtime_class(timing.get("last_seconds"), verbose_threshold),
            "last_seconds": timing.get("last_seconds"),
        })
        if declared.get("lane") not in lanes:
            findings.append(
                f"{module}: declared lane {declared.get('lane')!r} disagrees with "
                f"manifest lanes {sorted(lanes)}"
            )
    identities = [row["identity"] for row in rows]
    for duplicate in sorted({name for name in identities if identities.count(name) > 1}):
        findings.append(f"duplicate registry identity: {duplicate}")
    return {
        "schema": "test-registry/v1",
        "registered_count": len(rows),
        "verbose_threshold_seconds": verbose_threshold,
        "findings": sorted(findings),
        "rows": rows,
    }


def resolve_target(target: str, timings: Mapping[str, Mapping[str, Any]] | None = None) -> dict[str, Any] | None:
    """Resolve a registry identity, subject, or module selector to its row."""
    registry = build_registry(timings)
    for row in registry["rows"]:
        if target in (row["identity"], row["selector"], row["module"]):
            return row
    matches = [row for row in registry["rows"] if target in row["subjects"]]
    if len(matches) == 1:
        return matches[0]
    return None
