"""The Pyrefly check runs the real checker over scratch Python files and returns each error as a lint finding."""

import os
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest.mock import patch

from kaizen_components.verify.code_audit import pyrefly_check
from kaizen_components.verify.code_audit.checks import evaluate_records
from kaizen_components.verify.code_audit.settings import load_audit_limits
from kaizen_components.verify.code_line_audit_scan import audit_file

UNKNOWN = '''"""A module annotating with a name it never imports."""
from __future__ import annotations


def first(entry: Missing) -> None:
    return None
'''
STEP = '''"""One step of a package whose modules import from the folder the package sits in."""
from __future__ import annotations

from support import Entry


def show(entry: Entry) -> str:
    return repr(entry)
'''


class PyreflyCheckTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=os.environ.get("KAIZEN_TEST_FIXTURE_ROOT"), prefix="pyrefly-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

    def write(self, relative, source):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(textwrap.dedent(source).encode("utf-8"))
        return audit_file(path, workspace=self.root, checked_at="2026-10-10T00:00:00Z")

    def findings(self, *records):
        return pyrefly_check.python_findings(records, workspace=self.root)

    def test_an_unknown_annotation_name_is_one_finding_at_its_line(self):
        findings = self.findings(self.write("module.py", UNKNOWN))
        self.assertEqual([(item.finding_type, item.severity, item.path, item.line, item.observed) for item in findings],
                         [("module-independence", "MUST", "module.py", 5, "unknown-name")])
        self.assertIn("Missing", findings[0].message)

    def test_a_script_imports_its_sibling_by_bare_name(self):
        self.write("runners/__init__.py", '"""Runners started by path."""\n')
        self.write("runners/answer.py", '"""The answer."""\nVALUE = 1\n')
        script = self.write("runners/call.py", '"""A runner."""\nfrom answer import VALUE\n\nTOTAL = VALUE + 1\n')
        self.assertEqual(self.findings(script), ())

    def test_a_package_module_imports_from_the_folder_its_package_sits_in(self):
        self.write("scripts/support.py", '"""Shared names."""\n\n\nclass Entry:\n    """One entry."""\n')
        self.write("scripts/workflow/__init__.py", '"""The workflow package."""\n')
        step = self.write("scripts/workflow/step.py", STEP)
        self.assertEqual(self.findings(step), ())

    def test_a_clean_module_gives_none(self):
        self.assertEqual(self.findings(self.write("clean.py", '"""A clean module."""\n\nVALUE = 1\n')), ())

    def test_files_past_one_call_still_get_their_findings(self):
        first = self.write("first.py", UNKNOWN)
        second = self.write("second.py", UNKNOWN)
        with patch.object(pyrefly_check, "_COMMAND_BOUND", 1), \
                patch.object(pyrefly_check, "_run", wraps=pyrefly_check._run) as run:
            findings = self.findings(first, second)
        self.assertEqual(run.call_count, 2)
        self.assertEqual(sorted(item.path for item in findings), ["first.py", "second.py"])

    def test_a_missing_checker_gives_pyrefly_unavailable_for_each_python_file(self):
        records = (self.write("one.py", UNKNOWN), self.write("two.py", '"""Two."""\n'), self.write("three.ts", "1;\n"))
        with patch.object(pyrefly_check, "_checker", return_value=None):
            findings = self.findings(*records)
        self.assertEqual(sorted((item.path, item.observed, item.severity) for item in findings),
                         [("one.py", "pyrefly-unavailable", "MUST"), ("two.py", "pyrefly-unavailable", "MUST")])

    def test_a_call_pyrefly_cannot_answer_is_one_finding(self):
        records = (self.write("one.py", UNKNOWN), self.write("two.py", '"""Two."""\n'))
        with patch.object(pyrefly_check, "_run", return_value=([], "exit 3: no answer")):
            findings = self.findings(*records)
        self.assertEqual([(item.path, item.observed) for item in findings], [("one.py", "pyrefly-failed")])
        self.assertIn("exit 3: no answer", findings[0].message)

    def test_files_that_are_not_python_start_no_call(self):
        with patch.object(pyrefly_check.subprocess, "run") as run:
            self.assertEqual(self.findings(self.write("script.ts", "1;\n")), ())
        run.assert_not_called()

    def test_a_lint_evaluation_carries_the_pyrefly_findings(self):
        record = self.write("module.py", UNKNOWN)
        findings, _ = evaluate_records((record,), workspace=self.root, limits=load_audit_limits(), token_counter=None)
        self.assertIn(("module.py", 5, "unknown-name"), [(item.path, item.line, item.observed) for item in findings])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.verify.code_audit.pyrefly_check", "kaizen_components.verify.code_audit.checks"],
}


if __name__ == "__main__":
    unittest.main()
