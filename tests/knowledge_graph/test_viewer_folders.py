"""Plain folders under a scratch DEVROOT selected through manage graph select: every page lands under graph/knowledge in the selected Kaizen folder, whose one chooser lists each graph, the folders themselves gain nothing, and two folders of the same name keep separate graphs there."""
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "records"))

from kaizen_components import db, paths  # noqa: E402
from kaizen_components.database_lifecycle import queries_and_integrity  # noqa: E402
from kaizen_components.graph.knowledge import project  # noqa: E402
from kaizen_components.manage import graph_service as service  # noqa: E402
from records_fixture import RecordsFixture  # noqa: E402
from tests.knowledge_graph import graph_fixture as fixture  # noqa: E402
from tests.knowledge_graph.registration_support import SELECT, entries, selected_project, sha256_of  # noqa: E402

VIEWER_SETTINGS = {**fixture.SETTINGS, "source_policy": {"respect_gitignore": True, "excluded_names": [".git"], "excluded_paths": []}}
APP_SOURCE = '''def helper():
    return 1


def caller():
    return helper()
'''


class ViewerFolders(unittest.TestCase):
    """Plain folders in a DEVROOT made in the run's fixture root, with the selected project's code folder app and its
    Kaizen folder PROJECTS/Kaizen_app there: every folder's page lands under graph/knowledge in that Kaizen folder,
    whose one chooser lists each graph, the folders gain nothing and no other Kaizen folder is made; two folders of the
    same name keep separate graphs there."""

    def setUp(self):
        self.control = RecordsFixture(queries_and_integrity, db)
        self.addCleanup(self.control.close)
        temporary = tempfile.TemporaryDirectory(dir=os.environ["KAIZEN_TEST_FIXTURE_ROOT"], prefix="knowledge-viewer-")
        self.addCleanup(temporary.cleanup)
        self.devroot = Path(temporary.name).resolve()
        self.assertTrue(paths.path_in_root(paths.WORK_ROOT, self.devroot), self.devroot)
        self.source, self.data = selected_project(self, self.devroot)
        for patcher in (patch.dict(os.environ, fixture.declared_environment(DEVROOT=str(self.devroot)), clear=True),
                        patch.object(service.configuration, "settings", lambda leaf: VIEWER_SETTINGS)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def folder(self, relative):
        """A plain project folder under the fixture DEVROOT holding one source file."""
        root = self.devroot / relative
        root.mkdir(parents=True)
        (root / "app.py").write_text(APP_SOURCE, encoding="utf-8")
        return root

    def select(self, root):
        return service.execute(SELECT, SELECT.verb, {"--repository": str(root)}, root)

    def test_every_page_lands_in_the_selected_kaizen_folder_and_its_chooser_lists_each(self):
        roots = {name: self.folder(name) for name in ("app", "other")}
        before = {name: entries(root) for name, root in roots.items()}
        answers = {"other": self.select(roots["other"]), "app": self.select(roots["app"])}
        again = self.select(roots["other"])
        self.assertEqual((answers["other"]["state"], answers["app"]["state"], again["state"], again["chooser"]),
                         ("built", "built", "loaded", answers["other"]["chooser"]))
        viewer = self.data / "graph" / "knowledge"
        selections = {name: project.select(str(root), root) for name, root in roots.items()}
        stores = {"app": self.data / "db" / "graph" / project.STORE_NAME,
                  "other": self.data / "db" / "graph" / selections["other"].checkout_id / project.STORE_NAME}
        for name, selected in selections.items():
            with self.subTest(project=name):
                self.assertEqual((selected.page_path, selected.chooser_path, selected.store_path),
                                 (viewer / selected.checkout_id / project.PAGE_NAME, viewer / project.CHOOSER_NAME, stores[name]))
                self.assertEqual((answers[name]["page"], answers[name]["chooser"]),
                                 (paths.stored_path(selected.page_path), paths.stored_path(selected.chooser_path)))
                self.assertEqual(sha256_of(selected.page_path), json.loads(db.get_setting(selected.setting))["page_sha256"])
                self.assertFalse((paths.TOOL_ROOT / "graph" / "knowledge" / selected.checkout_id).exists())
                self.assertEqual(entries(roots[name]), before[name])
        listed = re.findall('href="([^"]*)"', (viewer / project.CHOOSER_NAME).read_text(encoding="utf-8"))
        self.assertEqual(sorted(listed), sorted(f"{selected.checkout_id}/{project.PAGE_NAME}" for selected in selections.values()))
        self.assertEqual(len(service.registrations()), 2)
        self.assertEqual(sorted(entry.name for entry in self.devroot.iterdir()), ["PROJECTS", "app", "other"])
        self.assertEqual([entry.name for entry in (self.devroot / "PROJECTS").iterdir()], ["Kaizen_app"])

    def test_two_folders_of_the_same_name_keep_separate_graphs_in_the_selected_kaizen_folder(self):
        first, second = self.folder("one/app"), self.folder("two/app")
        answers = [self.select(root) for root in (first, second)]
        self.assertEqual([answer["state"] for answer in answers], ["built", "built"])
        selections = [project.select(str(root), root) for root in (first, second)]
        self.assertNotEqual(selections[0].checkout_id, selections[1].checkout_id)
        for selected in selections:
            with self.subTest(checkout=selected.checkout_id):
                self.assertEqual(selected.store_path, self.data / "db" / "graph" / selected.checkout_id / project.STORE_NAME)
                self.assertEqual(sha256_of(selected.store_path), json.loads(db.get_setting(selected.setting))["store_sha256"])
        self.assertEqual(self.select(first)["state"], "loaded")
        self.assertEqual([entry.name for entry in (self.devroot / "PROJECTS").iterdir()], ["Kaizen_app"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.manage.graph_service", "kaizen_components.graph.knowledge.project",
                 "kaizen_components.graph.knowledge.chooser", "kaizen_components.db"],
}


if __name__ == "__main__":
    unittest.main()
