"""The codebase wiki: pages for exactly the folders whose tree holds code, routed from the root page, each with its purpose,
files and first sentences, reaching command areas and calls by folder; check and regenerate against the files; and a
build that leaves the wiki folder out of every revision."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from kaizen_components.graph.knowledge import build, store, wiki  # noqa: E402
from kaizen_components.graph.knowledge.inputs import left_out  # noqa: E402
from kaizen_components.language_text import word  # noqa: E402
from tests.knowledge_graph import graph_fixture as fixture  # noqa: E402

AREAS = [{"label": "kaizen.py manage graph", "page": "docs/CLI/MANAGE/graph/CLI_MANAGE_graph.md", "handler": "pkg/use.py::run"},
         {"label": "kaizen.py manage cli", "page": "docs/CLI/MANAGE/cli/CLI_MANAGE_cli.md", "handler": "absent.py::handler"}]


class WikiPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if fixture.git_executable() is None:
            raise unittest.SkipTest("git is unavailable, so no scratch repository can be built")
        cls.repository = fixture.sample_repository()
        cls.out = Path(cls.repository.root.parent / (cls.repository.root.name + "-store"))
        cls.out.mkdir()
        fixture.build_graph(cls.repository, cls.out)
        conn = fixture.open_store(cls.out)
        try:
            cls.pages = wiki.pages(conn, AREAS, "kaizen.py manage graph wiki --regenerate")
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        cls.repository.close()

    def test_the_root_page_routes_to_every_folder_holding_code_and_no_other(self):
        self.assertEqual(set(self.pages), {"CODEBASE_WIKI.md", "pkg.md", "tests.md"})
        root = self.pages["CODEBASE_WIKI.md"]
        self.assertTrue(root.startswith(f"# {word('runtime.manage.graph.wiki.title')}\n"))
        self.assertIn("kaizen.py manage graph wiki --regenerate", root)
        self.assertIn("- [`pkg`](pkg.md)", root)
        self.assertIn("- [`tests`](tests.md)", root)
        self.assertNotIn("`docs`", root)
        self.assertIn("- `scratch.py`", root)
        self.assertIn("- `tool.js`", root)

    def test_a_folder_page_states_purpose_files_and_first_sentences(self):
        page = self.pages["pkg.md"]
        self.assertTrue(page.startswith("# `pkg`\n\n"))
        self.assertIn(f"[{word('runtime.manage.graph.wiki.title')}](CODEBASE_WIKI.md)", page)
        self.assertIn(word('runtime.manage.graph.wiki.no_purpose'), page)
        self.assertIn("- `core.py`: Core helpers.", page)
        self.assertIn("- `use.py`: Uses the core helpers.", page)
        self.assertIn("- `escapes.py`: Docstring holding &lt;!-- and &lt;script and &lt;/script> markers.", page)
        self.assertNotIn("<", page)
        self.assertNotIn("legacy.py", page)

    def test_calls_are_counted_by_folder_both_ways(self):
        calls, callers = word('runtime.manage.graph.wiki.calls'), word('runtime.manage.graph.wiki.callers')
        self.assertIn(f"## {callers}\n\n- [`tests`](tests.md): 1\n", self.pages["pkg.md"])
        self.assertIn(f"## {calls}\n\n- [`pkg`](pkg.md): 1\n", self.pages["tests.md"])
        self.assertNotIn(calls, self.pages["pkg.md"])

    def test_a_command_area_appears_where_its_handler_reaches_and_links_its_page(self):
        areas = word('runtime.manage.graph.wiki.areas')
        self.assertIn(f"## {areas}\n\n- [`kaizen.py manage graph`](../CLI/MANAGE/graph/CLI_MANAGE_graph.md)\n", self.pages["pkg.md"])
        self.assertNotIn(areas, self.pages["tests.md"])
        self.assertNotIn("manage cli", "".join(self.pages.values()))

    def test_check_names_drift_and_regenerate_removes_stray_files(self):
        root = fixture.scratch(self, "graph-wiki-")
        missing = wiki.report(root, self.pages)
        self.assertEqual((missing["drift"], missing["missing"]), (True, sorted(self.pages)))
        stray = root / wiki.FOLDER / "old" / "nested.md"
        stray.parent.mkdir(parents=True)
        stray.write_bytes(b"old\n")
        written = wiki.write(root, self.pages)
        self.assertEqual((written["drift"], written["written"], written["changed"], written["removed"]), (False, 3, 3, 1))
        self.assertFalse((root / wiki.FOLDER / "old").exists())
        self.assertEqual((root / wiki.FOLDER / "pkg.md").read_bytes(), self.pages["pkg.md"].encode("utf-8"))
        (root / wiki.FOLDER / "pkg.md").write_bytes(b"# edited\n")
        self.assertEqual(wiki.report(root, self.pages)["drifted"], ["pkg.md"])

    def test_first_sentences_join_wrapped_lines_and_keep_dotted_names(self):
        self.assertEqual(wiki.first_sentence("Reads the\nstore. Then more."), "Reads the store.")
        self.assertEqual(wiki.first_sentence("Runs kaizen.py once. Then more."), "Runs kaizen.py once.")
        self.assertEqual(wiki.first_sentence("No full stop here\n\nSecond paragraph."), "No full stop here")
        self.assertIsNone(wiki.first_sentence(None))
        self.assertEqual(wiki.first_sentence('<p align="center">\n<img src="a.png">\n</p>\n\n# Title text', markup=True), "# Title text")
        self.assertEqual(wiki.first_sentence("Holds <b> tags."), "Holds &lt;b> tags.")


class WikiLeftOut(unittest.TestCase):
    def test_an_excluded_folder_covers_everything_beneath_it_and_nothing_beside_it(self):
        self.assertTrue(left_out("docs/codebase_wiki", ("docs/codebase_wiki",)))
        self.assertTrue(left_out("docs/codebase_wiki/pkg/core.md", ("docs/codebase_wiki",)))
        self.assertFalse(left_out("docs/codebase_wiki_notes.md", ("docs/codebase_wiki",)))
        root = fixture.scratch(self, "graph-wiki-root-")
        self.assertEqual(wiki.excluded(root, root), ("docs/codebase_wiki",))
        self.assertEqual(wiki.excluded(root / "project", root / "data"), ())

    def test_a_build_reads_no_wiki_page_from_a_commit_or_the_working_tree(self):
        if fixture.git_executable() is None:
            self.skipTest("git is unavailable, so no scratch repository can be built")
        repository = fixture.sample_repository()
        self.addCleanup(repository.close)
        repository.commit({"docs/codebase_wiki/pkg.md": "# `pkg`\n\nCore helpers.\n"}, "wiki")
        repository.write({"docs/codebase_wiki/tests.md": "# `tests`\n"})
        out = fixture.scratch(self, "graph-wiki-store-")
        build.run(repository.root, "rebuild", fixture.SETTINGS, fixture.store_path(out), fixture.page_path(out), fixture.staging_path(out),
                  register=lambda text: None, exclude=wiki.excluded(repository.root, repository.root))
        conn = fixture.open_store(out)
        self.addCleanup(conn.close)
        self.assertEqual(conn.execute("SELECT count(*) FROM graph_node WHERE id LIKE 'docs/codebase_wiki%'").fetchone()[0], 0)
        self.assertEqual(store.build_facts(conn)["excluded"], ["docs/codebase_wiki"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": ["kaizen_components.graph.knowledge.wiki", "kaizen_components.graph.knowledge.inputs"],
}
