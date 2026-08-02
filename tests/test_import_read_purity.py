"""Imports and public read surfaces leave missing and warm data planes byte-identical."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from tests._fixture_isolation import (
    allocate_test_component,
    cleanup_test_component,
    cleanup_test_context,
    resolve_test_context,
)
from tests._harness import REPO_ROOT, kaizen


_PURITY_PROBE = r"""
import contextlib
import hashlib
import importlib
import io
import json
import os
from pathlib import Path

root = Path(os.environ["KAIZEN_REPO_ROOT"])


def snapshot():
    entries = {}
    for path in sorted(root.rglob("*"), key=lambda item: item.relative_to(root).as_posix()):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            entries[relative] = "link:" + os.readlink(path)
        elif path.is_dir():
            entries[relative] = "directory"
        elif path.is_file():
            entries[relative] = "file:" + hashlib.sha256(path.read_bytes()).hexdigest()
        else:
            entries[relative] = "other"
    return entries


baseline_files = snapshot()
baseline_environment = dict(os.environ)
checks = []


def record(label):
    checks.append({
        "label": label,
        "files_equal": snapshot() == baseline_files,
        "environment_equal": dict(os.environ) == baseline_environment,
    })


args = importlib.import_module("kaizen_components.args")
record("import")
args.build_parser()
record("parser")


def invoke(label, argv):
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        try:
            code = args.main(argv)
        except SystemExit as error:
            code = error.code
    record(label)
    return {
        "label": label,
        "code": code,
        "stdout": stdout.getvalue(),
        "stderr": stderr.getvalue(),
    }


results = [
    invoke("help", []),
    invoke("version", ["--version", "--json"]),
    invoke("invalid", ["--not-a-kaizen-option"]),
    invoke("K2", ["K2", "--json"]),
    invoke("status", ["daemon", "status", "--json"]),
    invoke("history-list", ["C7", "--json"]),
    invoke("history-model-io", ["C8", "--agent-run-id", "ar_missing", "--json"]),
    invoke("history-events", ["C10", "--agent-run-id", "ar_missing", "--json"]),
]
print(json.dumps({"checks": checks, "results": results}, sort_keys=True))
"""

_WRITER_PROBE = r"""
import json
from kaizen_components import db
from kaizen_components.code_line_audit_reports import write_reports
from kaizen_components.code_line_audit_scan import AuditLimits
from kaizen_components.paths import REPO_ROOT
from support_scripts.skill_management.policy import _record_path

limits = AuditLimits(
    target_lines=500,
    maximum_lines=800,
    target_characters=500,
    maximum_characters=800,
    source="test",
    rule_text="test",
    architecture_sha256="0" * 64,
)
reports = write_reports(
    REPO_ROOT,
    (),
    limits,
    checked_at="2026-08-01T00:00:00+00:00",
    timestamp_stem="ignored",
    excluded=(),
)
policy_path = _record_path("a" * 64)
rows = db.fetch_all(
    'SELECT run_id,subject,relative_path FROM "temp" '
    "WHERE subject IN ('code_audit','skill_management') ORDER BY run_id"
)
print(json.dumps({"reports": reports, "policy_path": str(policy_path), "rows": rows}, sort_keys=True))
"""


class ImportReadPurityTest(unittest.TestCase):
    def setUp(self) -> None:
        context = resolve_test_context(REPO_ROOT)
        self._test_context = context
        if context.outer:
            self.addCleanup(cleanup_test_context, context)
        self.root = allocate_test_component(context, "purity", "plane-")
        self.addCleanup(cleanup_test_component, context, self.root)

    def _probe(self) -> dict[str, object]:
        environment = dict(os.environ)
        environment["KAIZEN_REPO_ROOT"] = str(self.root)
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        completed = subprocess.run(
            [sys.executable, "-c", _PURITY_PROBE],
            cwd=REPO_ROOT,
            env=environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        return json.loads(completed.stdout)

    def _assert_pure_matrix(self, payload: dict[str, object]) -> None:
        checks = payload["checks"]
        self.assertEqual(
            [entry["label"] for entry in checks],
            [
                "import", "parser", "help", "version", "invalid", "K2", "status",
                "history-list", "history-model-io", "history-events",
            ],
        )
        self.assertTrue(all(entry["files_equal"] for entry in checks), checks)
        self.assertTrue(all(entry["environment_equal"] for entry in checks), checks)
        results = {entry["label"]: entry for entry in payload["results"]}
        self.assertEqual(results["help"]["code"], 0)
        self.assertEqual(results["version"]["code"], 0)
        self.assertEqual(results["invalid"]["code"], 2)
        self.assertEqual(results["K2"]["code"], 0)
        self.assertEqual(results["status"]["code"], 0)
        self.assertEqual(results["history-list"]["code"], 0)
        self.assertEqual(results["history-model-io"]["code"], 0)
        self.assertEqual(results["history-events"]["code"], 0)

    def test_missing_plane_import_parser_and_reads_are_pure(self) -> None:
        self._assert_pure_matrix(self._probe())

    def test_warm_plane_import_parser_and_reads_are_pure(self) -> None:
        code, payload = kaizen(self.root, "K1")
        self.assertEqual(code, 0, payload)
        self._assert_pure_matrix(self._probe())

    def test_builtin_work_writers_retain_exact_temp_ownership(self) -> None:
        code, payload = kaizen(self.root, "K1")
        self.assertEqual(code, 0, payload)
        (self.root / "AI" / "work").mkdir()
        environment = dict(os.environ)
        environment["KAIZEN_REPO_ROOT"] = str(self.root)
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        completed = subprocess.run(
            [sys.executable, "-c", _WRITER_PROBE],
            cwd=REPO_ROOT,
            env=environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        result = json.loads(completed.stdout)
        rows = {row[1]: row for row in result["rows"]}
        self.assertEqual(set(rows), {"code_audit", "skill_management"})
        for subject, row in rows.items():
            self.assertEqual(row[2], f"AI/work/{row[0]}/{subject}")
        report_root = self.root / rows["code_audit"][2]
        self.assertEqual(result["reports"]["output_directory"], str(report_root))
        self.assertTrue((report_root / "violations.md").is_file())
        self.assertTrue((report_root / "all_code_files.md").is_file())
        policy_path = self.root / rows["skill_management"][2]
        self.assertEqual(Path(result["policy_path"]).parent, policy_path)


if __name__ == "__main__":
    unittest.main()
