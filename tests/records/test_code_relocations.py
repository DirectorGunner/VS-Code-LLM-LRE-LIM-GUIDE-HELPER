"""Focused checks for the codebase lint's relocations. Without the field, simultaneous unmatched deletions and
additions are refused. A declared list, even empty, records them as deletions and additions, a declared pair
records a move, and a same-content ambiguity is refused either way. The lint leaf refuses a malformed list and
relocations with a path, and its help declares the field. A file at the workspace root is filed in the root
directory, which no stored directory moves into."""

import hashlib
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from records_fixture import RecordsFixture
from kaizen_components.verify import code_line_audit_store as store
from kaizen_components.verify.code_audit.command import _relocations
from kaizen_components.verify.code_line_audit_scan import AuditedFile
from kaizen_components.verify.code_line_audit_scan import AuditError
from kaizen_components.verify.code_line_audit_scan import CodeLine
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi import help_text
from kaizen_components.verify import service as verify_service

WORKSPACE = Path("workspace")
MOVED = "gamma = 3"


def _file(name, text, directory="pkg"):
    """One audited single-line code file in a workspace directory, pkg unless named; empty is the workspace root."""

    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    line = CodeLine(1, text, digest, len(text), False, False, True)
    return AuditedFile(WORKSPACE / directory / name, directory, name, 1, 0, 1, 0, len(text),
                       digest, "2026-09-11T00:00:00+00:00", (line,), len(text.split()))


class CodeRelocationChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(store)
        self.addCleanup(self.fixture.close)
        self._reconcile([_file("a.py", "alpha = 1"), _file("b.py", "beta = 2")], None)
        self.before = self._files()

    def _reconcile(self, files, relocations):
        answer = store.reconcile_inventory(tuple(files), full_scan=True,
                                           checked_at="2026-09-11T00:00:00+00:00", relocations=relocations)
        return {key: answer[key] for key in ("added", "changed", "moved", "deleted")}

    def _files(self):
        return dict(self.fixture.execute("SELECT filename, file_id FROM verification_code_files").fetchall())

    def test_unmatched_deletions_and_additions_are_refused_without_the_field(self):
        with self.assertRaises(AuditError) as refused:
            self._reconcile([_file("a.py", "alpha = 1"), _file("c.py", MOVED)], None)
        self.assertIn("relocations", str(refused.exception))
        self.assertEqual(self._files(), self.before)

    def test_a_declared_empty_list_records_a_deletion_and_an_addition(self):
        counts = self._reconcile([_file("a.py", "alpha = 1"), _file("c.py", MOVED)], {})
        self.assertEqual(counts, {"added": 1, "changed": 0, "moved": 0, "deleted": 1})
        self.assertEqual(set(self._files()), {"a.py", "c.py"})
        deleted = self.fixture.execute(
            "SELECT former_file_id FROM verification_code_file_history WHERE change_kind='deleted'").fetchall()
        self.assertEqual(deleted, [(self.before["b.py"],)])

    def test_a_declared_pair_records_a_move(self):
        counts = self._reconcile([_file("a.py", "alpha = 1"), _file("c.py", MOVED)],
                                 {"pkg/b.py": "pkg/c.py"})
        self.assertEqual(counts, {"added": 0, "changed": 1, "moved": 1, "deleted": 0})
        self.assertEqual(self._files(), {"a.py": self.before["a.py"], "c.py": self.before["b.py"]})

    def test_a_same_content_ambiguity_is_refused_either_way(self):
        for relocations in (None, {}):
            with self.assertRaises(AuditError) as refused:
                self._reconcile([_file("c.py", "alpha = 1"), _file("d.py", "alpha = 1")], relocations)
            self.assertIn("ambiguous content relocation", str(refused.exception))

    def test_a_move_to_the_workspace_root_retires_the_emptied_directory(self):
        counts = self._reconcile([_file("a.py", "alpha = 1", ""), _file("b.py", "beta = 2", "")], None)
        self.assertEqual(counts, {"added": 0, "changed": 0, "moved": 2, "deleted": 0})
        self.assertEqual(self._files(), self.before)
        directories = self.fixture.execute("SELECT directory_id, path FROM verification_code_directories").fetchall()
        self.assertEqual(directories, [(1, "")])

    def test_relocations_parse_only_when_declared(self):
        self.assertIsNone(_relocations(SimpleNamespace(relocate=None)))
        self.assertEqual(_relocations(SimpleNamespace(relocate=[])), {})
        self.assertEqual(_relocations(SimpleNamespace(relocate=["pkg/b.py=pkg/c.py"])),
                         {"pkg/b.py": "pkg/c.py"})

    def test_the_lint_leaf_refuses_a_malformed_list_and_relocations_with_a_path(self):
        leaf = SimpleNamespace(family="verify", area="audit", verb="lint")
        for payload, code in (({"relocations": "pkg/b.py=pkg/c.py"}, "DENIED_FIELD_VALUE"),
                              ({"relocations": [7]}, "DENIED_FIELD_VALUE"),
                              ({"path": "kaizen.py", "relocations": []}, "DENIED_AUDIT_ARGUMENT_CONFLICT")):
            with patch.object(verify_service, '_payload', return_value=payload), \
                    self.assertRaises(KaizenDenied) as denied:
                verify_service._audit(leaf, "lint", {})
            self.assertEqual(denied.exception.code, code)
            self.assertIn("required_action", denied.exception.fields)

    def test_the_lint_help_declares_relocations(self):
        text = " ".join(help_text.render_leaf("verify", "audit", "lint").split())
        self.assertIn("relocations only with no path", text)
        self.assertIn("Passing the list, even empty, records every other file", text)


class WorkspaceRootChecks(unittest.TestCase):
    def test_a_fresh_inventory_files_a_workspace_root_file_in_the_root_directory(self):
        fixture = RecordsFixture(store)
        self.addCleanup(fixture.close)
        answer = store.reconcile_inventory((_file("kaizen.py", "alpha = 1", ""),), full_scan=True,
                                           checked_at="2026-09-11T00:00:00+00:00")
        self.assertEqual(answer["added"], 1)
        rows = fixture.execute(
            "SELECT d.directory_id, d.path, f.filename FROM verification_code_files f "
            "JOIN verification_code_directories d ON d.directory_id = f.directory_id").fetchall()
        self.assertEqual(rows, [(1, "", "kaizen.py")])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.verify.code_audit.command",
        "kaizen_components.verify.code_line_audit_scan",
        "kaizen_components.verify.code_line_audit_store",
        "kaizen_components.denials",
        "kaizen_components.savmi.help_text",
        "kaizen_components.verify.service",
    ],
    "effect": "database",
}



if __name__ == "__main__":
    unittest.main()
