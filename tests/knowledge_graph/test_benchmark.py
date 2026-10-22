"""Independent source semantics and actual graph reads over one shared owned folder/store."""
import ast
import copy
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tests.benchmarks.graph.knowledge import evaluate, sources, validate
from kaizen_components import db
from kaizen_components.denials import KaizenDenied
from kaizen_components.graph.knowledge import build, history, inputs, reads, store
from kaizen_components.savmi.contract import LEAVES
from tests.knowledge_graph import graph_fixture as fixture

CORE = '''def helper():
    return 1

def direct():
    return helper()

class Panel:
    def method(self):
        return helper()

def outer():
    def inner():
        return 2
    return inner()

callback = helper

def shadow(helper):
    return helper()

def spare():
    return 3

async def async_worker():
    return helper()
'''
CONSUMER = '''from pkg.core import helper as imported
import pkg.core as module

def through_alias():
    return imported()

def through_module():
    return module.helper()

def duplicate():
    return 0
'''
GUIDE = "# Guide Entry\n```python\n# Fence example\n```\n## Second section\n"
FILES = {"pkg/__init__.py": "", "pkg/core.py": CORE, "pkg/consumer.py": CONSUMER,
         "other.py": "def duplicate():\n    return 1\n", "nested/docs/guide.md": GUIDE}
POLICY = {"respect_gitignore": True, "excluded_names": [".git"], "excluded_paths": []}


class SourceAdmissibility(unittest.TestCase):
    def test_missing_unparsed_and_nonfunction_targets_are_refused(self):
        evidence = SimpleNamespace(modules={"module": "module.py"}, python=["module.py"], trees={"module.py": ast.parse("def target(): pass\n")})
        for target in ("missing.py::target", "module.py::absent", "module.py", "module.py::Class::method"):
            with self.subTest(target=target), self.assertRaises(sources.InadmissibleCase):
                validate.expected_of({"type": "callers", "id": target}, evidence)
        evidence.trees["module.py"] = None
        with self.assertRaises(sources.InadmissibleCase):
            validate.expected_of({"type": "callers", "id": "module.py::target"}, evidence)
        with self.assertRaises(sources.InadmissibleCase):
            validate.expected_of({"type": "unknown"}, evidence)

    def test_current_selection_shares_policy_excludes_links_and_never_uses_git(self):
        path = "kaizen_components/graph/knowledge/configuration.py"
        with patch.object(sources.folder_inputs, "listing", return_value={path: None, "linked.py": inputs.LINK_MODE}) as listing, \
                patch.object(inputs, "git", side_effect=AssertionError("current source evidence invoked Git")):
            evidence = sources.Sources(ROOT, POLICY)
        listing.assert_called_once_with(ROOT, POLICY)
        self.assertEqual(evidence.subjects, [path])
        self.assertIsNotNone(evidence.trees[path])


class SourceSemantics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="graph-source-semantics-")
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.work = Path(cls.temporary.name)
        cls.root, cls.out = cls.work / "source", cls.work / "graph"
        for name, text in FILES.items():
            path = cls.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        cls.settings = {**fixture.SETTINGS, "source_policy": POLICY}
        cls.enterClassContext(patch.dict("os.environ", fixture.declared_environment(DEVROOT=str(cls.work)), clear=True))
        cls.enterClassContext(patch.object(history, "probe", return_value=history.absent("not_repository", "owned source fixture")))
        cls.enterClassContext(patch.object(inputs, "git", side_effect=AssertionError("source baseline invoked Git")))
        cls.enterClassContext(patch.object(build, "compiler_status", return_value={"available": False, "reason": "Python-only source baseline"}))
        cls.enterClassContext(patch.object(evaluate.configuration, "settings", return_value=cls.settings))
        cls.enterClassContext(patch.object(db, "get_setting", side_effect=AssertionError("source baseline accessed live registration")))
        build.run(cls.root, "rebuild", cls.settings, fixture.store_path(cls.out), fixture.page_path(cls.out), fixture.staging_path(cls.out))
        cls.evidence = sources.Sources(cls.root, POLICY)

    def cases(self, selectors):
        cases = []
        for case in selectors:
            expected, proof = validate.expected_of(case, self.evidence)
            cases.append({**case, "expected": expected, "source_evidence": proof})
        return cases

    def evaluate(self, cases):
        return evaluate.evaluate(cases, fixture.store_path(self.out), self.root)

    def test_independent_readers_match_fixed_source_facts(self):
        definitions = {identity: kind for identity, kind, _, _ in sources.definitions("pkg/core.py", self.evidence.trees["pkg/core.py"])}
        self.assertEqual({name: definitions[name] for name in ("pkg/core.py::Panel", "pkg/core.py::Panel::method", "pkg/core.py::outer::inner",
                                                              "pkg/core.py::async_worker")},
                         {"pkg/core.py::Panel": "class", "pkg/core.py::Panel::method": "function", "pkg/core.py::outer::inner": "function",
                          "pkg/core.py::async_worker": "function"})
        self.assertEqual(sources.headings("nested/docs/guide.md", GUIDE),
                         [("nested/docs/guide.md#1", "Guide Entry", 1), ("nested/docs/guide.md#2", "Second section", 5)])
        expected, proof = validate.expected_of({"type": "callers", "id": "pkg/core.py::helper"}, self.evidence)
        self.assertEqual(expected["sources"], ["pkg/consumer.py::through_alias", "pkg/consumer.py::through_module", "pkg/core.py::Panel::method",
                                              "pkg/core.py::async_worker", "pkg/core.py::direct"])
        self.assertEqual(proof["unclassified_references"], 2)
        unsupported = SimpleNamespace(subjects=[], python=[], markdown=[], code_files_with_word=lambda word: ["unknown.ts"])
        with self.assertRaises(sources.InadmissibleCase):
            validate.selection(unsupported, "possible_symbol")

    def test_selection_of_symbols_headings_paths_and_ambiguity(self):
        queries = ("helper", "Panel", "inner", "async_worker", "Guide Entry", "pkg/core.py", "docs/guide.md", "pkg", "duplicate", "helpe",
                   "absent_identifier")
        cases = self.cases([{"type": "selection", "query": query, "description": f"Source selection for {query}"} for query in queries])
        report = self.evaluate(cases)
        self.assertEqual((report["cases"], report["hits"], evaluate.exit_code(report), report["freshness"]["state"]), (11, 11, 0, "fresh"))
        results = {query: row for query, row in zip(queries, report["results"], strict=True)}
        self.assertEqual({query: results[query]["selected_kind"] for query in ("Panel", "helper", "inner", "async_worker", "Guide Entry", "pkg/core.py")},
                         {"Panel": "class", "helper": "function", "inner": "function", "async_worker": "function", "Guide Entry": "section", "pkg/core.py": "file"})
        self.assertEqual(results["duplicate"]["found"]["candidates"], ["other.py::duplicate", "pkg/consumer.py::duplicate"])
        self.assertEqual(results["docs/guide.md"]["found"]["rule"], "unique path suffix")
        self.assertEqual(results["helpe"]["found"]["rule"], "unique substring")
        for query in ("duplicate", "absent_identifier"):
            self.assertFalse(results[query]["omissions"]["walked"])

    def test_a_fenced_line_is_no_heading_and_seeds_its_section_by_full_text_match(self):
        with self.assertRaises(sources.InadmissibleCase):
            validate.selection(self.evidence, "Fence example")
        conn = store.open_readonly(fixture.store_path(self.out))
        self.addCleanup(conn.close)
        seed = reads.search(conn, self.root, self.settings, query="Fence example")["seed"]
        self.assertEqual((seed["rule"], seed["node"]["id"]), ("full-text match", "nested/docs/guide.md#1"))

    def test_resolved_callers_and_valid_empty_result(self):
        cases = self.cases([{"type": "callers", "id": f"pkg/core.py::{name}", "description": f"Resolved callers of {name}"} for name in ("helper", "spare")])
        report = self.evaluate(cases)
        self.assertEqual((report["cases"], report["hits"]), (2, 2))
        self.assertEqual(report["results"][1]["found"], {"sources": []})
        for case, row in zip(cases, report["results"], strict=True):
            self.assertEqual(row["omissions"]["edges_beyond_rows"], 0)
            self.assertEqual(row["expected"], case["expected"])
        for case in [*cases, {"type": "selection", "query": "Panel"}]:
            verb = "search" if case["type"] == "selection" else "return"
            self.assertLessEqual(set(evaluate.options_of(case, 200)), set(LEAVES[("manage", "graph", verb)].flags))

    def test_wrong_expected_node_missing_id_and_empty_run_cannot_pass(self):
        cases = self.cases([{"type": "selection", "query": "helper", "description": "Deliberately wrong expected node"},
                            {"type": "callers", "id": "pkg/core.py::spare", "description": "Deliberately missing source ID"}])
        cases[0]["expected"]["node"] = "wrong.py::helper"
        cases[1]["id"] = "absent.py::missing"
        before = copy.deepcopy(cases)
        report = self.evaluate(cases)
        self.assertEqual((report["hits"], evaluate.exit_code(report)), (0, 1))
        self.assertEqual(report["results"][0]["found"]["node"], "pkg/core.py::helper")
        self.assertEqual(report["results"][1]["denied"], "DENIED_RECORD_NOT_FOUND")
        self.assertIn("required_action", report["results"][1]["denial_fields"])
        self.assertEqual(cases, before)
        self.assertEqual(evaluate.exit_code(self.evaluate([])), 1)

    def test_store_from_another_folder_is_refused(self):
        with self.assertRaises(KaizenDenied) as denied:
            evaluate.evaluate([], fixture.store_path(self.out), self.work)
        self.assertEqual(denied.exception.code, "DENIED_GRAPH_PROJECT_MISMATCH")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["tests.benchmarks.graph.knowledge.sources", "tests.benchmarks.graph.knowledge.validate", "tests.benchmarks.graph.knowledge.evaluate"],
}


if __name__ == "__main__":
    unittest.main()
