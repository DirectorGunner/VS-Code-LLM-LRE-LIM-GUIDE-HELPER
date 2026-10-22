"""Kaizen's data folders are left out of the code audit by where they lie, never by their name."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kaizen_components import paths
from kaizen_components import code_classification as classification
from kaizen_components.verify.code_line_audit_scan import discover_code_files


class AuditDataFolderTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="audit-data-folders-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

    def write(self, root, relative):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("value = 1\n", encoding="utf-8")

    def audited(self, workspace):
        return [path.relative_to(workspace).as_posix() for path in discover_code_files(workspace)]

    def test_a_file_inside_a_kaizen_data_folder_is_classified_by_its_folder(self):
        for relative, folder in (
            ("db/private.py", "db"),
            ("work/scratch.py", "work"),
            ("graph/knowledge/0123456789abcdef/knowledge_graph.html", "graph"),
            ("runtime/live.py", "runtime"),
            ("setup/logs/run.py", "setup/logs"),
            ("generation/transcriptor/YT_transcripts/channel/video.py", "generation"),
        ):
            with self.subTest(relative=relative):
                verdict = classification.classify_file(paths.TOOL_ROOT / relative, paths.TOOL_ROOT)
                self.assertEqual((verdict.is_code, verdict.role, verdict.reason),
                                 (False, "private-or-runtime", f"{folder}/ is always excluded"))
        verdict = classification.classify_file(paths.TOOL_ROOT / "kaizen_components" / "paths.py", paths.TOOL_ROOT)
        self.assertEqual(verdict.role, "authored-source")

    def test_every_listed_folder_inside_kaizens_tree_is_left_out(self):
        kaizen = self.root / "kaizen"
        folders = tuple(kaizen / folder.relative_to(paths.TOOL_ROOT) for folder in paths.DATA_FOLDERS)
        for folder in folders:
            self.write(folder, "inside.py")
        self.write(kaizen, "kaizen.py")
        self.write(kaizen, "setup/install.py")
        with mock.patch.object(classification, "DATA_FOLDERS", folders):
            self.assertEqual(self.audited(kaizen), ["kaizen.py", "setup/install.py"])

    def test_another_projects_own_db_and_work_source_folders_are_audited(self):
        project = self.root / "project"
        for relative in ("db/schema.py", "work/queue.py", "main.py"):
            self.write(project, relative)
        self.assertEqual(self.audited(project), ["db/schema.py", "main.py", "work/queue.py"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.paths",
        "kaizen_components.code_classification",
        "kaizen_components.verify.code_line_audit_scan",
    ],
    "effect": "filesystem",
}


if __name__ == "__main__":
    unittest.main()
