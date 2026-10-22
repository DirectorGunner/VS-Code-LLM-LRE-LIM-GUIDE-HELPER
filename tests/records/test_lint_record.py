"""Focused checks for the lint record: a lint of a path or paths records each checked file's hash, finding count and
time, path beside paths is refused, and adapt task complete completes a run task on a code file only on a clean lint
of the file as it stands since the task was created, while kaizen.py and a document pass unchecked."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from records_fixture import RecordsFixture
from kaizen_components.adapt import task_completion_check
from kaizen_components.adapt.task_completion_check import check_completion
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi.contract import LEAVES
from kaizen_components.verify import service
from kaizen_components.verify.code_audit import command, lint_record

LINT = LEAVES[("verify", "audit", "lint")]
CLEAN = '"""A clean module."""\n\nVALUE = 1\n'
LONG = '"""A module with one line past every bound."""\n\nVALUE = "' + "x" * 900 + '"\n'
BEFORE, AFTER = "2000-01-01T00:00:00+00:00", "2999-01-01T00:00:00+00:00"


class LintRecordChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(lint_record)
        self.addCleanup(self.fixture.close)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(
            dir=os.environ.get("KAIZEN_TEST_FIXTURE_ROOT"), prefix="lint-"))).resolve()
        for module in (command, lint_record, task_completion_check):
            self.enterContext(patch.object(module, "SOURCE_ROOT", self.root))
        (self.root / "pkg").mkdir()
        self.clean = self.write("pkg/clean.py", CLEAN)
        self.long = self.write("pkg/long.py", LONG)
        self.document = self.write("pkg/notes.md", "Notes.\n")

    def write(self, name, text):
        path = self.root / name
        path.write_bytes(text.encode("utf-8"))
        return path

    def lint(self, payload):
        request = self.root / "request.json"
        request.write_bytes(json.dumps(payload).encode("utf-8"))
        return service.execute(LINT, {"--input_json": str(request)})

    def rows(self):
        return {row[0]: row[1:] for row in self.fixture.execute(
            "SELECT path, finding_count, checked_at FROM verification_code_lint_record ORDER BY path").fetchall()}

    def task(self, path, created_at="2026-10-09T00:00:00+00:00"):
        return {"id": "t_lint", "action": "run", "target": str(path), "created_at": created_at}

    def refused(self, task):
        with self.assertRaises(KaizenDenied) as denied:
            check_completion(task, self.fixture)
        self.assertEqual(denied.exception.code, "DENIED_TASK_LINT_UNRECORDED")
        return denied.exception.fields["found"]

    def test_a_path_lint_records_each_checked_file(self):
        answer = self.lint({"path": str(self.root / "pkg")})
        self.assertEqual(answer["recorded"], 2)
        rows = self.rows()
        self.assertEqual(sorted(rows), ["pkg/clean.py", "pkg/long.py"])
        self.assertEqual(rows["pkg/clean.py"][0], 0)
        self.assertGreater(rows["pkg/long.py"][0], 0)

    def test_paths_lint_many_targets_in_one_call(self):
        answer = self.lint({"paths": [str(self.clean), str(self.long)]})
        self.assertEqual((answer["code_files"], answer["recorded"]), (2, 2))
        self.assertEqual(sorted(self.rows()), ["pkg/clean.py", "pkg/long.py"])

    def test_path_beside_paths_is_refused(self):
        for payload in ({"path": str(self.clean), "paths": [str(self.long)]}, {"paths": []}, {"paths": [""]}):
            with self.subTest(payload=payload), self.assertRaises(KaizenDenied) as denied:
                self.lint(payload)
            self.assertEqual(denied.exception.code, "DENIED_AUDIT_ARGUMENT_CONFLICT")
        self.assertEqual(self.rows(), {})

    def test_a_lint_task_completes_only_on_a_clean_lint_of_the_file_as_it_stands(self):
        self.assertEqual(self.refused(self.task(self.clean)), "unrecorded")
        self.lint({"path": str(self.clean)})
        self.assertEqual(self.refused(self.task(self.clean, created_at=AFTER)), "unrecorded")
        answer = check_completion(self.task(self.clean, created_at=BEFORE), self.fixture)
        self.assertEqual((answer["checked"], answer["lint"]), ("run", "pkg/clean.py"))
        self.write("pkg/clean.py", CLEAN + "OTHER = 2\n")
        self.assertEqual(self.refused(self.task(self.clean, created_at=BEFORE)), "changed")
        self.lint({"path": str(self.long)})
        self.assertEqual(self.refused(self.task(self.long, created_at=BEFORE)), "findings")

    def test_kaizen_py_and_a_document_pass_unchecked(self):
        self.assertEqual(check_completion(self.task(self.document), self.fixture),
                         {"checked": "run", "target": str(self.document)})
        with patch.object(task_completion_check, "SOURCE_ROOT", task_completion_check.ENGINE_ROOT):
            self.assertEqual(check_completion(self.task("kaizen.py"), self.fixture),
                             {"checked": "run", "target": "kaizen.py"})


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.verify.code_audit.lint_record", "kaizen_components.adapt.task_completion_check",
                 "kaizen_components.verify.service"],
}


if __name__ == "__main__":
    unittest.main()
