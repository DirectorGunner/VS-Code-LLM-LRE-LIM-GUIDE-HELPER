"""Docs that cannot rot: every kaizen.py example in the public docs is executed.

Extracts fenced ``powershell``/``sh`` blocks from README.md, setup/SETUP.md, and
evals/README.md, runs each ``kaizen.py`` command in document order against one fresh
isolated data plane per document, threads placeholder ids (``TASK_ID_FROM_W1`` etc.)
from earlier outputs, and asserts every example succeeds. A DENIED example is a doc
bug. Also pins the CLAUDE.md/AGENTS.md whole-file byte-identity invariant.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path

from tests._harness import REPO_ROOT, run

DOC_FILES = ["README.md", "setup/SETUP.md", "evals/README.md"]

_FENCE_RE = re.compile(r"^[ \t]*```(?:powershell|sh)\b[^\n]*$(.*?)^[ \t]*```\s*$", re.MULTILINE | re.DOTALL)
_PLACEHOLDER_RE = re.compile(r"^[A-Z][A-Z_]*_FROM_([A-Z]+\d+)$")
# Interpreter prefixes docs legitimately use; everything up to and including kaizen.py is
# replaced by the harness runner (sys.executable + the repo's kaizen.py).
_KAIZEN_TOKEN_RE = re.compile(r"(^|[\\/])kaizen\.py$")

_EVIDENCE_FUNNEL_FIXTURE = r"""
import json, os, time
from pathlib import Path
from kaizen_components import vector_store

ready = Path(os.environ["KAIZEN_DOC_FUNNEL_READY"])
stop = Path(os.environ["KAIZEN_DOC_FUNNEL_STOP"])
lifecycle = {}
with vector_store.funnel_lifecycle("evidence") as lifecycle:
    vector_store.status("evidence")
    ready.write_text("ready\n", encoding="utf-8")
    deadline = time.monotonic() + 120.0
    while not stop.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
print(json.dumps(lifecycle, ensure_ascii=True, sort_keys=True))
"""


def _doc_commands(text: str) -> tuple[list[list[str]], int, int]:
    """Return ([argv-after-kaizen.py, ...] in document order, skipped_placeholder_lines,
    skipped_service_lines). A foreground service example (``daemon run`` without the
    ``--exit-after-boot`` seam) never returns, so executing it deadlocks the suite -- it is
    documented for humans and skipped here by design (hung the full suite twice 2026-07-10)."""
    commands: list[list[str]] = []
    skipped = 0
    service_skipped = 0
    for block in _FENCE_RE.findall(text):
        for line in block.splitlines():
            line = line.strip()
            if "kaizen.py" not in line or line.startswith("#"):
                continue
            if "<" in line:
                skipped += 1  # template placeholder like <operation>; not runnable by design
                continue
            tokens = shlex.split(line, posix=True)
            starts = [i for i, tok in enumerate(tokens) if _KAIZEN_TOKEN_RE.search(tok)]
            if not starts:
                continue
            argv = tokens[starts[0] + 1 :]
            if not argv:
                continue
            if argv[:2] == ["daemon", "run"] and "--exit-after-boot" not in argv:
                service_skipped += 1  # forever-running foreground service; see docstring
                continue
            commands.append(argv)
    return commands, skipped, service_skipped


class DocExamplesTest(unittest.TestCase):
    maxDiff = None

    @contextmanager
    def _owned_evidence_funnel(self, root: Path):
        """Hold one explicitly owned test funnel while a documented E5 read executes."""

        fixture = root / "AI" / "runtime" / "doc-example-funnel"
        fixture.mkdir(parents=True)
        ready = fixture / "ready"
        stop = fixture / "stop"
        environment = dict(os.environ)
        environment.update({
            "KAIZEN_REPO_ROOT": str(root),
            "KAIZEN_DOC_FUNNEL_READY": str(ready),
            "KAIZEN_DOC_FUNNEL_STOP": str(stop),
        })
        process = subprocess.Popen(
            [sys.executable, "-c", _EVIDENCE_FUNNEL_FIXTURE],
            cwd=str(REPO_ROOT),
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        deadline = time.monotonic() + 20.0
        while not ready.is_file() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        if not ready.is_file():
            stdout, stderr = process.communicate(timeout=5)
            self.fail(f"explicit evidence-funnel fixture did not become ready: {stderr or stdout}")
        try:
            yield
        finally:
            stop.write_text("stop\n", encoding="utf-8")
            try:
                stdout, stderr = process.communicate(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill()
                stdout, stderr = process.communicate()
                self.fail(f"explicit evidence-funnel fixture did not retire: {stderr or stdout}")
            self.assertEqual(process.returncode, 0, stderr or stdout)
            lifecycle = json.loads(stdout.strip().splitlines()[-1])
            self.assertIs(lifecycle.get("started"), True, lifecycle)
            self.assertIs(lifecycle.get("verified"), True, lifecycle)

    def _run_document(self, rel_path: str) -> None:
        text = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
        commands, skipped, service_skipped = _doc_commands(text)
        self.assertTrue(commands, f"{rel_path}: no kaizen.py examples extracted (extractor broken?)")
        # Placeholder-skips should stay rare and deliberate; growth here means examples
        # are drifting toward unrunnable templates.
        self.assertLessEqual(skipped, 3, f"{rel_path}: too many <placeholder> example lines skipped")
        self.assertLessEqual(service_skipped, 1, f"{rel_path}: more than one foreground service example")

        root = Path(tempfile.mkdtemp(prefix="kaizen-docs-"))
        self.addCleanup(shutil.rmtree, root)
        # Fixture for the evidence walkthrough: E1 resolves relative --path against the
        # isolated repo root, and E4's example queries the phrase "retry budget".
        spec = root / "docs" / "spec.md"
        spec.parent.mkdir(parents=True, exist_ok=True)
        spec.write_text(
            "# Widget spec\n\nThe retry budget is four seconds total.\n\nSecond paragraph for chunking.\n",
            encoding="utf-8",
        )

        # Creating a database is K1's deliberate job, so a documented example that reads or writes
        # records needs the plane initialized first -- exactly as a reader following setup would.
        init = run(root, "K1", "--json", timeout=120)
        self.assertEqual(init.returncode, 0, f"{rel_path}: K1 init failed: {init.stderr or init.stdout}")

        captured_ids: dict[str, str] = {}
        for argv in commands:
            op = argv[0] if argv else ""
            resolved = []
            for token in argv:
                match = _PLACEHOLDER_RE.match(token)
                if match:
                    source_op = match.group(1)
                    self.assertIn(
                        source_op,
                        captured_ids,
                        f"{rel_path}: placeholder {token} appears before any {source_op} example ran",
                    )
                    token = captured_ids[source_op]
                resolved.append(token)
            if "--help" in resolved:
                proc = run(root, *resolved, timeout=120)
                self.assertEqual(proc.returncode, 0, f"{rel_path}: {' '.join(resolved)} -> {proc.stderr}")
                continue
            if "--json" not in resolved:
                resolved.append("--json")
            # Bounded: a doc example that outlives the budget is a hang (loud TimeoutExpired), never a
            # silent suite deadlock.
            if op == "E5":
                with self._owned_evidence_funnel(root):
                    proc = run(root, *resolved, timeout=120)
            else:
                proc = run(root, *resolved, timeout=120)
            raw = proc.stdout.strip() or proc.stderr.strip()
            self.assertEqual(
                proc.returncode, 0, f"{rel_path}: documented example failed: {' '.join(resolved)} -> {raw}"
            )
            self.assertTrue(raw, f"{rel_path}: documented example emitted no JSON: {' '.join(resolved)}")
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError as error:
                self.fail(f"{rel_path}: documented example emitted non-JSON output: {' '.join(resolved)} -> {raw!r}: {error}")
            self.assertEqual(payload.get("status"), "OK", f"{rel_path}: {' '.join(resolved)} -> {payload}")
            if isinstance(payload.get("id"), str):
                captured_ids[op] = payload["id"]

    def test_readme_examples_run_green(self):
        self._run_document("README.md")

    def test_setup_examples_run_green(self):
        self._run_document("setup/SETUP.md")

    def test_evals_readme_examples_run_green(self):
        self._run_document("evals/README.md")


class AgentDocParityTest(unittest.TestCase):
    def test_claude_and_agents_docs_are_byte_identical(self):
        """ARC-009 requires exact whole-file identity."""
        claude = (REPO_ROOT / "CLAUDE.md").read_bytes()
        agents = (REPO_ROOT / "AGENTS.md").read_bytes()
        self.assertEqual(claude, agents, "CLAUDE.md and AGENTS.md drifted")


if __name__ == "__main__":
    unittest.main()
