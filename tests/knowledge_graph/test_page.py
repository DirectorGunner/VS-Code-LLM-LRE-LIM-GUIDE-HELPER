"""Page assembly: the payload's `<` is embedded as \\u003c so `<!--`, `<script` and `</script>` in extracted text
survive the round trip through the page's data script, the view script closes no script element early, the four markers
are filled once each, the title names the project, and a stray view file is a defect."""
import html
import json
import shutil
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from kaizen_components.graph.knowledge import page, store  # noqa: E402
from tests.knowledge_graph import graph_fixture as fixture  # noqa: E402


class PageAssembly(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if fixture.git_executable() is None:
            raise unittest.SkipTest("git is unavailable, so no scratch repository can be built")
        cls.repository = fixture.sample_repository()
        cls.out = cls.repository.root.parent / (cls.repository.root.name + "-page")
        cls.out.mkdir()
        cls.report, _ = fixture.build_graph(cls.repository, cls.out)
        cls.page_text = fixture.page_path(cls.out).read_text(encoding="utf-8")
        conn = fixture.open_store(cls.out)
        try:
            cls.data = store.load_payload(conn)
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        cls.repository.close()

    def test_extracted_markers_round_trip_through_the_escaped_payload(self):
        docs = {node["id"]: node.get("doc", "") for node in self.data["nodes"]}
        for marker in fixture.ESCAPES:
            with self.subTest(marker=marker):
                self.assertIn(marker, docs["notes.md#1"])
        self.assertIn("<!--", docs["pkg/escapes.py"])
        self.assertIn("</script>", docs["pkg/escapes.py::marked"])
        payload = fixture.embedded_payload(self.page_text)
        self.assertNotIn("<", payload)
        self.assertIn("\\u003c!--", payload)
        self.assertIn("\\u003c/script>", payload)
        self.assertEqual(json.loads(payload), self.data)
        self.assertEqual(self.page_text.count("</script>"), page.TEMPLATE.read_text(encoding="utf-8").count("</script>"))
        self.assertEqual(self.page_text.count("<script"), page.TEMPLATE.read_text(encoding="utf-8").count("<script"))

    def test_fenced_code_stays_textual(self):
        ids = {node["id"] for node in self.data["nodes"]}
        self.assertIn("docs/fenced.md#1", ids)
        self.assertNotIn("docs/fenced.md#2", ids, "a hash line inside fenced code opened a section")
        edges = [edge for edge in self.data["edges"] if edge["s"] in ("docs/fenced.md", "docs/fenced.md#1")]
        self.assertEqual(edges, [])
        section = next(node for node in self.data["nodes"] if node["id"] == "docs/fenced.md#1")
        self.assertIn("open('pkg/core.py', 'w').write(read('config.toml'))", section["doc"])
        self.assertEqual(section["parent"], "docs/fenced.md")

    def test_the_title_names_the_project(self):
        name = self.data["project"]["name"]
        self.assertIn(f"<title>{html.escape(name)} · repository graph</title>", self.page_text)
        self.assertEqual(page.page_title({**self.data["project"], "worktree": "linked"}), f"{name} (linked worktree) · repository graph")
        self.assertEqual(page.page_title({"name": "a<b", "worktree": "main"}), "a<b · repository graph")

    def test_the_view_script_closes_no_element_early(self):
        script = page.view_script()
        self.assertIn(script.splitlines()[0], self.page_text)
        embedded = page.embed_script(script)
        self.assertNotIn("</", embedded)
        self.assertIn(embedded, self.page_text)
        outside = self.page_text.replace(fixture.embedded_payload(self.page_text), "").replace(embedded, "")
        for marker in page.MARKERS:
            with self.subTest(marker=marker):
                self.assertNotIn(marker, outside)

    def test_render_fills_the_logo_or_its_fallback(self):
        out = fixture.scratch(self, "knowledge-render-")
        with patch.object(page, "LOGO", out / "absent.svg"):
            length = page.render_page(self.data, out / "plain.html")
        plain = (out / "plain.html").read_bytes()
        self.assertEqual(length, len(plain))
        self.assertIn(page.FALLBACK_MARK.encode("utf-8"), plain)
        logo = out / "kaizen.svg"
        logo.write_text("<svg><title>mark</title></svg>\n", encoding="utf-8", newline="\n")
        with patch.object(page, "LOGO", logo):
            page.render_page(self.data, out / "marked.html")
        self.assertIn("<svg><title>mark</title></svg>", (out / "marked.html").read_text(encoding="utf-8"))

    def test_a_stray_view_file_is_a_defect(self):
        copy = fixture.scratch(self, "knowledge-view-") / "view"
        shutil.copytree(page.VIEW_DIR, copy)
        (copy / "stray.js").write_text("// stray\n", encoding="utf-8", newline="\n")
        with patch.object(page, "VIEW_DIR", copy):
            with self.assertRaises(RuntimeError):
                page.view_script()


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": ["kaizen_components.graph.knowledge.page", "kaizen_components.graph.knowledge.assemble", "kaizen_components.graph.knowledge.scripts_md"],
}


if __name__ == "__main__":
    unittest.main()
