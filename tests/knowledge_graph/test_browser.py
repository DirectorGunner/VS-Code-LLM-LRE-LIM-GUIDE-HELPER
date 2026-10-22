"""The assembled page initializes in the installed Edge and Chrome under headless Playwright: the page built from the
scratch repository, whose extracted text carries `<!--`, `<script` and `</script>`, reaches its node-count status with
no page error and no console error, and the page built from two commits in which a heading was renamed and a function
became a class names and draws each of them at each revision as it stood there. The checks skip with their gap named
when git, node, the shared Playwright installation or every browser channel is absent."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tests.knowledge_graph import graph_fixture as fixture  # noqa: E402

CHANNELS = ("msedge", "chrome")
PROBE = fixture.SUPPORT / "page_probe.js"


def playwright_or_skip():
    """The shared Playwright node_modules directory, or SkipTest naming the first prerequisite that is absent."""
    if fixture.git_executable() is None:
        raise unittest.SkipTest("git is unavailable, so no scratch repository can be built")
    if fixture.node_executable() is None:
        raise unittest.SkipTest("no node executable on the PATH, so the browser check cannot run")
    modules, gap = fixture.playwright_modules()
    if modules is None:
        raise unittest.SkipTest(gap)
    return modules


class BrowserInitialization(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.modules = playwright_or_skip()
        cls.repository = fixture.sample_repository()
        cls.out = cls.repository.root.parent / (cls.repository.root.name + "-browser")
        cls.out.mkdir()
        fixture.build_graph(cls.repository, cls.out)

    @classmethod
    def tearDownClass(cls):
        cls.repository.close()

    def test_page_initializes_in_each_installed_browser(self):
        launched, gaps = 0, []
        for channel in CHANNELS:
            with self.subTest(channel=channel):
                completed = fixture.run_node([str(PROBE), str(self.modules / "playwright"), channel, str(fixture.page_path(self.out))], self.out)
                self.assertEqual(completed.returncode, 0, completed.stderr)
                result = json.loads(completed.stdout.strip().splitlines()[-1])
                if not result["launched"]:
                    gaps.append(f"{channel}: {result['launch_error']}")
                    self.skipTest(f"{channel} did not launch: {result['launch_error']}")
                launched += 1
                self.assertTrue(result["initialized"], result)
                self.assertIn(" nodes", result["status"])
                self.assertEqual((result["errors"], result["console_errors"]), ([], []))
        if not launched:
            self.skipTest("no installed browser channel launched: " + "; ".join(gaps))


class HistoricalNodesOnThePage(unittest.TestCase):
    def test_each_revision_names_and_draws_a_node_as_it_stood_there(self):
        modules = playwright_or_skip()
        repository = fixture.Repository(prefix="knowledge-history-")
        self.addCleanup(repository.close)
        shas = []
        for files, message in zip(fixture.HISTORY, ("first", "second")):
            repository.commit(files, message)
            shas.append(repository.head())
        out = fixture.scratch(self, "knowledge-history-browser-")
        fixture.build_graph(repository, out)
        data = json.loads(fixture.embedded_payload(fixture.page_path(out).read_text(encoding="utf-8")))
        first, second = (next(row["rev"] for row in data["revisions"] if row.get("sha") == sha) for sha in shas)
        expected = [{"id": "m.py::item", "rev": first, "kind": "function", "label": "item", "glyph": "gear"},
                    {"id": "guide.md#1", "rev": first, "kind": "section", "label": "OldHeading", "glyph": "ribbon"},
                    {"id": "m.py::item", "rev": second, "kind": "class", "label": "item", "glyph": "clock"},
                    {"id": "guide.md#1", "rev": second, "kind": "section", "label": "NewHeading", "glyph": "ribbon"}]
        checks = out / "checks.json"
        checks.write_text(json.dumps([{"id": row["id"], "rev": row["rev"]} for row in expected]) + "\n", encoding="utf-8", newline="\n")
        launched, gaps = 0, []
        for channel in CHANNELS:
            with self.subTest(channel=channel):
                completed = fixture.run_node([str(PROBE), str(modules / "playwright"), channel, str(fixture.page_path(out)), "80", "250", str(checks)], out)
                self.assertEqual(completed.returncode, 0, completed.stderr)
                result = json.loads(completed.stdout.strip().splitlines()[-1])
                if not result["launched"]:
                    gaps.append(f"{channel}: {result['launch_error']}")
                    self.skipTest(f"{channel} did not launch: {result['launch_error']}")
                launched += 1
                self.assertTrue(result["initialized"], result)
                self.assertEqual((result["errors"], result["console_errors"]), ([], []))
                found = [{key: row[key] for key in ("id", "rev", "kind", "label", "glyph")} for row in result["checks"]]
                self.assertEqual(found, expected)
                for row, want in zip(result["checks"], expected):
                    self.assertEqual(row["shown_rev"], want["rev"])
                    self.assertTrue(row["title"].startswith(f"{want['label']}  [{want['kind']}"), row["title"])
        if not launched:
            self.skipTest("no installed browser channel launched: " + "; ".join(gaps))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "platform", "effect": "subprocess",
    "subjects": ["kaizen_components.graph.knowledge.page", "kaizen_components.graph.knowledge.build"],
}


if __name__ == "__main__":
    unittest.main()
