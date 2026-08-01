"""Static contracts for repository CI workflows."""

from __future__ import annotations

import re
import unittest
from pathlib import Path


WORKFLOW = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "tests.yml"
_MAPPING_KEY_RE = re.compile(r"^  ([A-Za-z0-9_-]+):\s*$")


def _trigger_keys(text: str) -> list[str]:
    """Return the event names under the workflow's top-level ``on:`` mapping, in file order.

    Hand-rolled for the same reason as :func:`_job_blocks`: CI installs no YAML parser.
    """
    marker = "\non:\n"
    if marker not in text:
        raise AssertionError("tests.yml has no top-level on mapping")
    names: list[str] = []
    for line in text.split(marker, 1)[1].splitlines():
        if not line.strip():
            continue
        if not line.startswith("  "):
            break
        key = _MAPPING_KEY_RE.match(line)
        if key:
            names.append(key.group(1))
    return names


def _job_blocks(text: str) -> dict[str, str]:
    """Split the workflow's ``jobs:`` mapping into per-job source blocks, keyed by job id.

    Hand-rolled rather than parsed: CI installs only ``requirements-kaizen.txt``, which carries no
    YAML parser, so a static contract over this file must read it as text.
    """
    marker = "\njobs:\n"
    if marker not in text:
        raise AssertionError("tests.yml has no top-level jobs mapping")
    blocks: dict[str, str] = {}
    name = ""
    lines: list[str] = []
    for line in text.split(marker, 1)[1].splitlines():
        header = _MAPPING_KEY_RE.match(line)
        if header:
            if name:
                blocks[name] = "\n".join(lines)
            name, lines = header.group(1), []
            continue
        lines.append(line)
    if name:
        blocks[name] = "\n".join(lines)
    return blocks


class DependencyAuditWorkflowTest(unittest.TestCase):
    def test_pip_audit_scans_every_pinned_requirement_set_once(self) -> None:
        text = WORKFLOW.read_text(encoding="utf-8")
        invocations = re.findall(r"(?m)^\s*pip-audit\b([^\r\n]*)$", text)
        self.assertEqual(len(invocations), 1, "tests.yml must have one auditable pip-audit invocation")
        requirements = re.findall(r"(?:^|\s)-r\s+(\S+)", invocations[0])
        self.assertEqual(
            requirements,
            ["requirements-kaizen.txt", "requirements-docs.txt", "requirements-pytorch.txt"],
        )

    def test_node_extension_job_compiles_and_tests_on_both_operating_systems(self) -> None:
        jobs = _job_blocks(WORKFLOW.read_text(encoding="utf-8"))
        self.assertIn("node-extension", jobs, "the extension visibility job must exist")
        block = jobs["node-extension"]
        self.assertRegex(block, r"os:\s*\[windows-latest,\s*ubuntu-latest\]")
        self.assertIn("run: npm ci", block)
        self.assertIn("run: npm test", block)
        self.assertRegex(block, r"(?m)^\s+working-directory: extension$")

    def test_unreleased_extension_is_not_a_public_ci_gate(self) -> None:
        text = WORKFLOW.read_text(encoding="utf-8")
        jobs = _job_blocks(text)
        # Promotion to a gate is an owner declaration, so the job carries that declaration itself.
        self.assertIn("not a public CI gate", jobs.get("node-extension", ""))
        for name, block in jobs.items():
            if name == "node-extension":
                continue
            self.assertNotIn("actions/setup-node@", block, f"{name} must stay node-free")
            self.assertNotRegex(block, r"(?i)working-directory\s*:\s*['\"]?\.?[/\\]?extension\b", f"{name} must stay node-free")
            self.assertNotRegex(block, r"(?i)\b(?:npm|npx)(?:\.cmd)?\b", f"{name} must stay node-free")
            self.assertNotIn("tests/extension", block, f"{name} must stay node-free")
        self.assertNotRegex(text, r"(?m)^\s*needs:[^\n]*node-extension", "no job may block on the advisory job")
        self.assertNotRegex(text, r"--lane(?:=|\s+)extension\b")
        self.assertNotIn("tests/run_" + "test_" + "extension.py", text)

    def test_required_ci_uses_only_core_and_bounded_platform_lanes(self) -> None:
        # Both required jobs run BOTH lanes as of 2026-08-01. The core lane was previously run only on
        # the POSIX job, on the stated assumption that it was portable; it is not -- it carries
        # OS-conditional cases (the POSIX/Windows split in tests/claude_sdk/read_card.py among them),
        # so running it on one operating system left the other's branch permanently unexecuted.
        text = WORKFLOW.read_text(encoding="utf-8")
        lane_args = re.findall(r"(?m)^\s+lane_args:\s*(.+)$", text)
        self.assertEqual(lane_args, ["--lane core --lane platform", "--lane core --lane platform"])
        # The guarantee this test is named for, asserted directly rather than implied by the literal
        # above: an owner-run lane must never become a required check by being added to the matrix.
        for entry in lane_args:
            self.assertNotRegex(entry, r"--lane(?:=|\s+)(?:slow|live|extension)\b", entry)
        self.assertIn("run: python tests/run_tests.py ${{ matrix.lane_args }}", text)
        self.assertNotIn("run: python tests/run_tests.py\n", text)

    def test_ci_has_no_scheduled_trigger(self) -> None:
        # The slow lane and the recovery drills are owner-run on demand, not timer-run: a `schedule:`
        # trigger would run every ungated job on a clock, and promotion to a required check is an
        # owner declaration rather than an elapsed interval. Adding a trigger is an owner decision,
        # so it has to be a deliberate edit here and not a quiet one in the workflow alone.
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertEqual(_trigger_keys(text), ["push", "pull_request", "workflow_dispatch"])
        self.assertNotIn("cron", text)

    def test_slow_lane_requires_an_explicit_manual_dispatch(self) -> None:
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", text)
        self.assertIn("run_slow:", text)
        self.assertIn("if: github.event_name == 'workflow_dispatch' && inputs.run_slow", text)
        self.assertEqual(text.count("run: python tests/run_tests.py --lane slow"), 1)
        self.assertNotIn("--lane live", text)
        self.assertNotIn("--lane extension", text)


if __name__ == "__main__":
    unittest.main()
