"""The ported node checks of the view over the derived store's payload: the pure-function checks and the offscreen
smoke test load the component's view files in the page's declared order through an ordered file list passed as a
JSON file. Both Node processes read one class-scoped payload captured from a scratch copy of the retained store. These repository integration
checks exercise its multiple historical frames, call candidates and paginated lists; small-folder behavior is covered by
the folder and browser tests. The checks skip with the gap named when the store or node is absent."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from kaizen_components import paths  # noqa: E402
from kaizen_components.graph.knowledge import page, project, store  # noqa: E402
from tests.knowledge_graph import graph_fixture as fixture  # noqa: E402



def registered_store():
    """The store of the engine's own checkout, where `manage graph select` builds it."""
    return project.select(None, paths.TOOL_ROOT).store_path


class ViewChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if fixture.node_executable() is None:
            raise unittest.SkipTest("no node executable on the PATH, so the view checks cannot run")
        cls.store = registered_store()
        if not cls.store.is_file():
            raise unittest.SkipTest(f"no derived store at {paths.stored_path(cls.store)}; run `manage graph select` first")
        temporary = tempfile.TemporaryDirectory(prefix="knowledge-view-")
        cls.addClassCleanup(temporary.cleanup)
        cls.work = Path(temporary.name).resolve()
        copied = cls.work / cls.store.name
        shutil.copyfile(cls.store, copied)
        conn = store.open_readonly(copied)
        try:
            data = store.load_payload(conn)
        finally:
            conn.close()
        cls.data_path = cls.work / "graph_data.json"
        cls.data_path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
        cls.order_path = cls.work / "view_order.json"
        cls.order_path.write_text(json.dumps({"dir": str(page.VIEW_DIR), "files": list(page.VIEW_FILES)}) + "\n", encoding="utf-8", newline="\n")

    def run_checks(self, script):
        completed = fixture.run_node([str(fixture.SUPPORT / script), str(self.data_path), str(self.order_path)], self.work)
        failed = [line for line in completed.stdout.splitlines() if line.startswith("FAIL")]
        self.assertEqual(completed.returncode, 0, "\n".join(failed) + completed.stderr)
        self.assertEqual(failed, [])
        self.assertTrue(any(line.startswith("OK") for line in completed.stdout.splitlines()), completed.stdout)

    def test_pure_function_checks(self):
        self.run_checks("test_graph_view.js")

    def test_offscreen_smoke(self):
        self.run_checks("test_init_smoke.js")

    def test_offscreen_panels_and_camera(self):
        self.run_checks("test_init_smoke_panels.js")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "platform", "effect": "subprocess",
    "subjects": ["kaizen_components.graph.knowledge.page", "kaizen_components.graph.knowledge.store"],
}


if __name__ == "__main__":
    unittest.main()
