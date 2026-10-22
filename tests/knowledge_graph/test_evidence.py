"""Call evidence at each revision: preserve resolution status, candidates, sites and unresolved line movement through assembly and storage. Pattern extraction retains source definitions while ignoring comments and literal interiors; Markdown sections retain fenced source text without emitting edges."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from kaizen_components.graph.knowledge import assemble, reads, store  # noqa: E402
from kaizen_components.graph.knowledge.revision import Revision  # noqa: E402
from tests.knowledge_graph import graph_fixture as fixture  # noqa: E402

REBOUND = "def a(): pass\ndef b(): pass\nalias = a\nalias = b\ndef caller(): alias()\n"
STEADY = "def a(): pass\ndef b(): pass\nalias = a\n# alias stays a\ndef caller(): alias()\n"
MOVED_FROM = "import os\ndef caller():\n    return os.getcwd()\n"
MOVED_TO = "import os\n\n\ndef caller():\n    return os.getcwd()\n"
KEY = ("m.py::caller", "m.py::a", "calls")
CANDIDATE = {"l": 5, "x": "def caller(): alias()", "k": "rebound to several definitions", "st": "candidate", "f": "alias", "c": ["m.py::b"]}
RESOLVED = {"l": 5, "x": "def caller(): alias()", "k": "module definition", "st": "resolved", "f": "alias"}
BESIDE = {"fs.js": "export function helper() {\n  return 1;\n}\n", "y.js": "import x from \"./fs\";\n", "y.ts": "import x from \"./fs\";\n",
          "run.sh": "source lib.sh\n", "lib.sh": "helper() { echo 1; }\n", "run.ps1": ". helper.ps1\n", "helper.ps1": "function Get-Help1 { 1 }\n"}
SPELLED = ('const text = "function quoted() {}";\nconst shown = `class Templated {}`;\n'
           '/*\nfunction ghost() {}\n*/\n// class Commented {}\n')
CODED = "const re = /`/;\nexport function afterRegex() {}\nconst shown = `${(() => {\nfunction inside() {}\n})()}`;\n"


def extract(files):
    blobs = {path: text.encode("utf-8") for path, text in files.items()}
    return Revision(sorted(blobs), blobs).extract()


def edge(rows, key=KEY):
    return next(row for row in rows if (row["s"], row["t"], row["type"]) == key)


class AssembledEvidence(unittest.TestCase):
    def test_an_unchanged_call_site_keeps_each_revisions_rule_status_and_candidates(self):
        rebound, steady = extract({"m.py": REBOUND}), extract({"m.py": STEADY})
        forward = edge(assemble.edge_rows([rebound, steady]))
        self.assertEqual(forward["sites"], [{"i": [[1, 2]], **CANDIDATE}, {"i": [[2, None]], **RESOLVED}])
        self.assertEqual((forward["st"], assemble.status_at(forward["sites"], 1), assemble.status_at(forward["sites"], 2)), ("resolved", "candidate", "resolved"))
        backward = edge(assemble.edge_rows([steady, rebound]))
        self.assertEqual(backward["sites"], [{"i": [[1, 2]], **RESOLVED}, {"i": [[2, None]], **CANDIDATE}])
        self.assertEqual((backward["st"], assemble.status_at(backward["sites"], 1), assemble.status_at(backward["sites"], 2)), ("candidate", "resolved", "candidate"))

    def test_an_unresolved_site_that_moves_keeps_each_revisions_lines_and_count(self):
        rows = assemble.unresolved_rows([extract({"n.py": MOVED_FROM}), extract({"n.py": MOVED_TO})], "n.py::caller")
        self.assertEqual([(row[3], row[4], row[6]) for row in rows], [([3], [[1, 2]], 1), ([5], [[2, None]], 1)])
        self.assertEqual((rows[0][0], len({(row[0], row[1], row[2]) for row in rows})), ("calls", 1))

    def test_the_pattern_extraction_marker_follows_the_revision(self):
        nodes = [{"id": "a.ts", "m": [[1, 2]], "intervals": [[1, None]]}, {"id": "b.ts", "intervals": [[1, None]]}]
        self.assertEqual([reads.method_at(node, rev) for node in nodes for rev in (1, 2)], ["regex", None, None, None])


class StoredEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if fixture.git_executable() is None:
            raise unittest.SkipTest("git is unavailable, so no scratch repository can be built")

    def build(self, *commits):
        repository = fixture.Repository()
        self.addCleanup(repository.close)
        for files, message in zip(commits, ("first", "second")):
            repository.commit(files, message)
        self.out = fixture.scratch(self, "knowledge-evidence-")
        fixture.build_graph(repository, self.out)
        conn = fixture.open_store(self.out)
        self.addCleanup(conn.close)
        return repository, conn

    def caller_edge(self, conn, root, revision):
        answer = reads.retrieve(conn, root, fixture.SETTINGS, "m.py::caller", revision=revision)
        found = next(row for row in answer["edges"] if row["t"] == "m.py::a" and row["type"] == "calls")
        return found["st"], found["sites"], found["site_rows"], answer["text"]

    def path_status(self, conn, root, revision):
        answer = reads.search(conn, root, fixture.SETTINGS, query="m.py::a", mode="impact", revision=revision)
        return {row["id"]: row["path_status"] for row in answer["nodes"]}["m.py::caller"]

    def test_candidate_then_resolved_reads_each_revision_through_the_store(self):
        repository, conn = self.build({"m.py": REBOUND, "n.py": MOVED_FROM}, {"m.py": STEADY, "n.py": MOVED_TO})
        self.assertEqual(edge(store.load_payload(conn)["edges"])["sites"], [{"i": [[1, 2]], **CANDIDATE}, {"i": [[2, None]], **RESOLVED}])
        status, count, site_rows, text = self.caller_edge(conn, repository.root, 1)
        self.assertEqual((status, count, site_rows), ("candidate", 1, [{"i": [[1, 2]], **CANDIDATE}]))
        self.assertIn("m.py::caller → m.py::a · calls · candidate · static analysis of the source · 1 site", text)
        status, count, site_rows, _ = self.caller_edge(conn, repository.root, 2)
        self.assertEqual((status, count, site_rows), ("resolved", 1, [{"i": [[2, None]], **RESOLVED}]))
        self.assertEqual(self.caller_edge(conn, repository.root, None)[:2], ("resolved", 1))
        self.assertEqual([self.path_status(conn, repository.root, rev) for rev in (1, 2, None)], ["candidate", "resolved", "resolved"])
        moved = [reads.retrieve(conn, repository.root, fixture.SETTINGS, "n.py::caller", revision=rev)["unresolved"] for rev in (1, 2, None)]
        self.assertEqual([[(row["lines"], row["sites"]) for row in rows] for rows in moved], [[([3], 1)], [([5], 1)], [([5], 1)]])

    def test_resolved_then_candidate_reads_each_revision_through_the_store(self):
        repository, conn = self.build({"m.py": STEADY}, {"m.py": REBOUND})
        self.assertEqual(edge(store.load_payload(conn)["edges"])["sites"], [{"i": [[1, 2]], **RESOLVED}, {"i": [[2, None]], **CANDIDATE}])
        self.assertEqual([self.caller_edge(conn, repository.root, rev)[:2] for rev in (1, 2, None)], [("resolved", 1), ("candidate", 1), ("candidate", 1)])
        self.assertEqual(self.caller_edge(conn, repository.root, 2)[2], [{"i": [[2, None]], **CANDIDATE}])
        self.assertEqual([self.path_status(conn, repository.root, rev) for rev in (1, 2)], ["resolved", "candidate"])


class SourceDefinitions(unittest.TestCase):
    def test_script_nodes_and_containment_survive_without_edges(self):
        revision = extract(BESIDE)
        self.assertEqual(revision.methods, {"y.ts": "regex"})
        expected = {"fs.js::helper": "fs.js", "lib.sh::helper": "lib.sh", "helper.ps1::Get-Help1": "helper.ps1"}
        self.assertEqual({key: value["parent"] for key, value in revision.nodes.items() if value["kind"] == "function"}, expected)
        self.assertEqual(revision.edges, {})
        self.assertEqual(revision.unresolved, {})

    def test_literal_and_comment_definitions_are_excluded(self):
        revision = extract({"z.js": SPELLED, "z.ts": SPELLED})
        self.assertEqual({key for key, node in revision.nodes.items() if node["kind"] in ("class", "function")}, set())
        self.assertEqual(revision.edges, {})

    def test_definitions_after_regex_and_inside_template_expressions_remain(self):
        revision = extract({"c.js": CODED, "c.ts": CODED})
        self.assertEqual({key for key, node in revision.nodes.items() if node["kind"] == "function"},
                         {"c.js::afterRegex", "c.js::inside", "c.ts::afterRegex", "c.ts::inside"})

    def test_sections_keep_fenced_text_and_parent_identity_without_edges(self):
        text = "intro\n# Topic\n[link](other.md)\n```python\n# not a heading\nopen('other.md')\n```\n## Next\nbody\n"
        revision = extract({"guide.md": text, "other.md": "plain text"})
        sections = {key: node for key, node in revision.nodes.items() if node["kind"] == "section"}
        self.assertEqual(set(sections), {"guide.md#1", "guide.md#2"})
        self.assertEqual([(sections[key]["label"], sections[key]["parent"]) for key in sorted(sections)],
                         [("Topic", "guide.md"), ("Next", "guide.md")])
        self.assertIn("# not a heading\nopen('other.md')", sections["guide.md#1"]["doc"])
        self.assertEqual(revision.edges, {})
        self.assertEqual(revision.unresolved, {})


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": ["kaizen_components.graph.knowledge.assemble", "kaizen_components.graph.knowledge.reads", "kaizen_components.graph.knowledge.store",
                 "kaizen_components.graph.knowledge.scripts_md"],
}


if __name__ == "__main__":
    unittest.main()
