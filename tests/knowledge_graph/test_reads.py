"""Reads over a store built from the scratch repository: the seed rule order, neighbourhood walks with their depth cut
and named hub skips, impact walks that never skip and mark each path, row limits with their omissions, return at the
newest and at an earlier revision, unresolved rows, the extraction facts and coverage every answer's snapshot and text
header carry, and freshness in its three states with its scope. Over two commits whose labels and kinds change, a read
at each commit's revision, found in the store by its sha, seeds, ranks and returns by the label and kind held there."""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from kaizen_components.graph.knowledge import reads, store  # noqa: E402
from tests.knowledge_graph import graph_fixture as fixture  # noqa: E402

HELPER = "pkg/core.py::helper"
RUN = "pkg/use.py::run"
CALLERS = {"pkg/core.py::alpha", "pkg/core.py::beta", "pkg/core.py::gamma", "pkg/core.py::delta", RUN, "tests/test_core.py::test_helper"}


class Reads(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if fixture.git_executable() is None:
            raise unittest.SkipTest("git is unavailable, so no scratch repository can be built")
        cls.repository = fixture.sample_repository()
        cls.out = Path(cls.repository.root.parent / (cls.repository.root.name + "-store"))
        cls.out.mkdir()
        cls.report, cls.registration = fixture.build_graph(cls.repository, cls.out)

    @classmethod
    def tearDownClass(cls):
        cls.repository.close()

    def setUp(self):
        self.conn = fixture.open_store(self.out)
        self.addCleanup(self.conn.close)

    def search(self, overrides=None, **arguments):
        return reads.search(self.conn, self.repository.root, {**fixture.SETTINGS, **(overrides or {})}, **arguments)

    def retrieve(self, anchor, **arguments):
        return reads.retrieve(self.conn, self.repository.root, fixture.SETTINGS, anchor, **arguments)

    def test_a_query_only_a_docstring_holds_seeds_its_node_by_full_text_match(self):
        seed = self.search(query="second text")["seed"]
        self.assertEqual((seed["rule"], seed["node"]["id"], seed["candidate_count"]), ("full-text match", HELPER, 1))

    def test_a_word_in_several_docstrings_answers_ranked_candidates_and_no_walk(self):
        several = self.search(query="helpers")
        self.assertEqual((several["seed"]["rule"], several["seed"]["node"]), ("full-text match", None))
        self.assertLessEqual({"pkg/core.py", "pkg/use.py"}, {row["id"] for row in several["seed"]["candidates"]})
        self.assertEqual(several["seed"]["candidate_count"], len(several["seed"]["candidates"]))
        self.assertEqual((several["nodes"], several["omissions"]["walked"]), ([], False))
        both = self.search(query="uses helpers")["seed"]
        self.assertEqual((both["rule"], both["node"]["id"]), ("full-text match", "pkg/use.py"))

    def test_a_store_without_the_full_text_index_is_refused_for_a_reconcile(self):
        older = Path(tempfile.mkdtemp(dir=self.out)) / "knowledge.db"
        older.write_bytes(fixture.store_path(self.out).read_bytes())
        with sqlite3.connect(str(older)) as conn:
            conn.execute("DROP TABLE graph_text")
        conn.close()
        conn = store.open_readonly(older)
        self.addCleanup(conn.close)
        self.assertEqual(store.contract_failures(conn), ["full-text index"])
        with self.assertRaises(store.ContractMismatch):
            reads.search(conn, self.repository.root, fixture.SETTINGS, query="second text")

    def test_seed_rule_order(self):
        expectations = ((HELPER, "exact id", HELPER), ("gamma", "unique label", "pkg/core.py::gamma"), ("core.py", "unique label", "pkg/core.py"),
                        ("core.py::alpha", "unique path suffix", "pkg/core.py::alpha"), ("gamm", "unique substring", "pkg/core.py::gamma"))
        for query, rule, node_id in expectations:
            with self.subTest(query=query):
                seed = self.search(query=query)["seed"]
                self.assertEqual((seed["rule"], seed["node"]["id"], seed["candidate_count"]), (rule, node_id, 0 if rule == "exact id" else 1))
        several = self.search(query="elp")
        self.assertEqual((several["seed"]["rule"], several["seed"]["node"], several["seed"]["candidate_count"]), ("unique substring", None, 2))
        self.assertEqual({row["id"] for row in several["seed"]["candidates"]}, {HELPER, "tests/test_core.py::test_helper"})
        self.assertEqual((several["nodes"], several["omissions"]["walked"]), ([], False))
        none = self.search(query="zzzz")
        self.assertEqual((none["seed"]["rule"], none["seed"]["node"], none["seed"]["candidates"]), (None, None, []))
        anchored = self.search(anchor=RUN)
        self.assertEqual((anchored["seed"]["rule"], anchored["seed"]["node"]["id"]), ("anchor", RUN))
        with self.assertRaises(reads.NodeAbsent):
            self.search(anchor="nope")

    def test_seed_sees_only_nodes_alive_at_the_revision(self):
        newest = self.search(query="gamma")["seed"]
        self.assertEqual((newest["rule"], newest["node"]["id"], newest["candidate_count"], newest["not_alive"]), ("unique label", "pkg/core.py::gamma", 1, 1))
        earlier = self.search(query="gamma", revision=2)
        self.assertEqual((earlier["seed"]["rule"], earlier["seed"]["node"], earlier["seed"]["candidate_count"], earlier["seed"]["not_alive"]), ("unique label", None, 2, 0))
        self.assertEqual([(row["id"], row["alive"]) for row in earlier["seed"]["candidates"]], [("pkg/core.py::gamma", True), ("pkg/legacy.py::gamma", True)])
        self.assertEqual((earlier["nodes"], earlier["omissions"]["walked"], earlier["snapshot"]["revision"]["rev"]), ([], False, 2))
        live = self.search(query="alpha")
        self.assertEqual((live["seed"]["rule"], live["seed"]["node"], live["seed"]["candidate_count"], live["seed"]["not_alive"]), ("unique label", None, 2, 0))
        self.assertEqual({row["id"] for row in live["seed"]["candidates"]}, {"pkg/core.py::alpha", "scratch.py::alpha"})
        self.assertFalse(live["omissions"]["walked"])
        dead_only = self.search(query="legacy.py")
        self.assertEqual((dead_only["seed"]["rule"], dead_only["seed"]["node"], dead_only["seed"]["candidates"], dead_only["seed"]["not_alive"]), (None, None, [], 2))
        self.assertIn("2 matches not alive at revision 3 excluded", dead_only["text"])
        historical = self.search(query="legacy.py", revision=2)
        self.assertEqual((historical["seed"]["rule"], historical["seed"]["node"]["id"], historical["seed"]["node"]["alive"]), ("unique label", "pkg/legacy.py", True))
        exact = self.search(query="pkg/legacy.py::gamma")
        self.assertEqual((exact["seed"]["rule"], exact["seed"]["node"]["alive"], exact["seed"]["not_alive"], exact["nodes"][0]["id"]),
                         ("exact id", False, 0, "pkg/legacy.py::gamma"))
        self.assertIn("(not present at this revision)", exact["text"])
        self.assertFalse(self.retrieve("pkg/legacy.py::gamma")["node"]["alive"])
        at_two = self.retrieve("pkg/legacy.py::gamma", revision=2)
        self.assertEqual((at_two["node"]["alive"], at_two["snapshot"]["revision"]["rev"]), (True, 2))
        with self.assertRaises(reads.RevisionAbsent):
            self.search(query="gamma", revision=9)

    def test_neighbourhood_walk_depth_hubs_and_cut(self):
        answer = self.search(query=RUN)
        listed = {row["id"]: row for row in answer["nodes"]}
        self.assertEqual(listed[RUN]["depth"], 0)
        self.assertEqual({node_id for node_id, row in listed.items() if row["depth"] == 1}, {"pkg/use.py::a", "pkg/use.py::b", HELPER})
        self.assertEqual({node_id for node_id, row in listed.items() if row["depth"] == 2}, CALLERS - {RUN})
        self.assertEqual((listed[HELPER]["hub"], listed[HELPER]["degree"]), (True, 6))
        self.assertEqual(set(answer["omissions"]["not_expanded"]), CALLERS - {RUN})
        self.assertEqual(answer["omissions"]["hubs_skipped"], [])
        self.assertEqual({(edge["s"], edge["t"], edge["st"]) for edge in answer["edges"] if edge["s"] == RUN},
                         {(RUN, "pkg/use.py::a", "candidate"), (RUN, "pkg/use.py::b", "candidate"), (RUN, HELPER, "resolved")})
        self.assertTrue(next(edge for edge in answer["edges"] if edge["s"] == "tests/test_core.py::test_helper")["ft"])
        skipping = self.search({"skip_hubs": True}, query=RUN)
        self.assertEqual(skipping["omissions"]["hubs_skipped"], [{"id": HELPER, "degree": 6}])
        self.assertEqual({row["id"] for row in skipping["nodes"]}, {RUN, "pkg/use.py::a", "pkg/use.py::b", HELPER})
        self.assertEqual((skipping["limits"]["skip_hubs"], skipping["omissions"]["not_expanded"]), (True, []))
        shallow = self.search({"walk_depth": 1}, query=RUN)
        self.assertEqual({row["id"] for row in shallow["nodes"]}, {RUN, "pkg/use.py::a", "pkg/use.py::b", HELPER})
        self.assertEqual(set(shallow["omissions"]["not_expanded"]), {"pkg/use.py::a", "pkg/use.py::b", HELPER})
        self.assertEqual(shallow["limits"]["depth"], 1)

    def test_impact_marks_path_status_and_never_skips_hubs(self):
        answer = self.search({"skip_hubs": True}, query=HELPER, mode="impact")
        self.assertEqual((answer["limits"]["skip_hubs"], answer["omissions"]["hubs_skipped"], answer["possible_effects"], answer["complete"]), (False, [], True, False))
        self.assertEqual({row["id"] for row in answer["nodes"] if row["depth"] == 1}, CALLERS)
        self.assertTrue(all(row["path_status"] == "resolved" for row in answer["nodes"]))
        through_candidate = self.search(query="pkg/use.py::a", mode="impact")
        self.assertEqual({row["id"]: row["path_status"] for row in through_candidate["nodes"]}, {"pkg/use.py::a": "resolved", RUN: "candidate"})
        file_impact = self.search(query="pkg/core.py", mode="impact")
        self.assertEqual({row["id"]: row["path_status"] for row in file_impact["nodes"]},
                         {"pkg/core.py": "resolved"})

    def test_row_limit_reports_omissions(self):
        answer = self.search(query=HELPER, limit=3)
        self.assertEqual((len(answer["nodes"]), answer["limits"]["rows"]), (3, 3))
        self.assertGreaterEqual(answer["omissions"]["nodes_beyond_rows"], 4)
        self.assertGreater(answer["omissions"]["edges_leaving"], 0)
        self.assertEqual(answer["nodes"][0]["id"], HELPER)

    def test_return_reads_text_and_edges_at_a_revision(self):
        newest = self.retrieve(HELPER)
        self.assertEqual((newest["node"]["text"]["doc"], newest["node"]["text"]["variants"], newest["node"]["alive"]), (fixture.HELPER_TWO, 2, True))
        self.assertEqual({(edge["s"], edge["direction"]) for edge in newest["edges"]}, {(caller, "in") for caller in CALLERS})
        self.assertTrue(all(edge["site_rows"] and all("l" in site and "st" in site for site in edge["site_rows"]) for edge in newest["edges"]))
        self.assertEqual((newest["snapshot"]["revision"]["rev"], newest["snapshot"]["revisions"]), (3, 3))
        first = self.retrieve(HELPER, revision=1)
        self.assertEqual((first["node"]["text"]["doc"], first["snapshot"]["revision"]["rev"]), (fixture.HELPER_ONE, 1))
        self.assertFalse(self.retrieve("pkg/extra.py::extra", revision=1)["node"]["alive"])
        self.assertEqual(self.retrieve("pkg/core.py")["node"]["children_alive"], 5)
        with self.assertRaises(reads.RevisionAbsent):
            self.retrieve(HELPER, revision=9)
        with self.assertRaises(reads.NodeAbsent):
            self.retrieve("nope")
        self.assertIn("Snapshot:", newest["text"])
        self.assertIn("Freshness:", newest["text"])

    def test_every_answer_carries_the_extraction_facts_and_the_freshness_scope(self):
        coverage = {"semantic": {"python": 7}, "pattern": {"javascript": 1, "markdown": 3}, "file_only": {"config": 1}, "unsupported": {"no extension": 1}, "skipped": {}}
        for answer, python in ((self.search(query=HELPER), 7), (self.retrieve(HELPER, revision=1), 5)):
            with self.subTest(kind=answer["kind"], revision=answer["snapshot"]["revision"]["rev"]):
                s = answer["snapshot"]
                self.assertEqual((s["coverage"], s["skipped"]), ({**coverage, "semantic": {"python": python}}, []))
                self.assertEqual(s["typescript"], {"compiled": 0, "regex": 0, "version": None, "configurations": []})
                self.assertEqual(s["extractor"], self.report["extractor"])
                self.assertEqual(answer["freshness"]["compared"], list(reads.FRESHNESS_FACTS))
                lines = answer["text"].splitlines()
                self.assertEqual([line.split(":")[0] for line in lines[:4]], ["Project", "Snapshot", "Extraction", "Freshness"])
                self.assertIn(f"Extraction: semantic python {python} · patterns javascript 1, markdown 3 · file node only config 1 · no support 1 files (no extension 1) · 0 skipped · extractor ",
                              lines[2])
                self.assertTrue(lines[3].endswith(" · covers the source tree only"), lines[3])

    def test_return_lists_unresolved_rows(self):
        answer = self.retrieve("pkg/use.py::outside")
        self.assertTrue(answer["unresolved"])
        self.assertEqual({row["kind"] for row in answer["unresolved"]}, {"calls"})
        self.assertTrue(all(row["reason"] for row in answer["unresolved"]))

    def test_freshness_states(self):
        facts = store.build_facts(self.conn)
        fresh = reads.freshness(self.repository.root, facts)
        self.assertEqual((fresh["state"], fresh["differences"], fresh["subjects"]), ("fresh", [], fixture.SUBJECTS))
        original = (self.repository.root / "pkg" / "core.py").read_text(encoding="utf-8")
        self.addCleanup(self.repository.write, {"pkg/core.py": original})
        self.repository.write({"pkg/core.py": original + "# edited\n"})
        stale = reads.freshness(self.repository.root, facts)
        self.assertEqual(stale["state"], "stale")
        self.assertTrue({"input_sha256", "source_sha256"} <= set(stale["differences"]))
        undetermined = reads.freshness(self.repository.root / "missing-root", facts)
        self.assertEqual(undetermined["state"], "undetermined")
        self.assertTrue(undetermined["reason"])
        answer = self.search(query=HELPER)
        self.assertEqual(answer["freshness"]["state"], "stale")
        self.assertEqual(answer["snapshot"]["head"], self.repository.head())


class HistoricalNodes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if fixture.git_executable() is None:
            raise unittest.SkipTest("git is unavailable, so no scratch repository can be built")
        cls.repository, cls.scratch = fixture.Repository(prefix="knowledge-history-"), tempfile.TemporaryDirectory(prefix="knowledge-history-store-")
        shas = []
        for files, message in zip(fixture.HISTORY, ("first", "second")):
            cls.repository.commit(files, message)
            shas.append(cls.repository.head())
        cls.out = Path(cls.scratch.name)
        fixture.build_graph(cls.repository, cls.out)
        conn = fixture.open_store(cls.out)
        try:
            cls.revs = [next(row["rev"] for row in reads.revision_rows(conn) if row["sha"] == sha) for sha in shas]
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        cls.repository.close()
        cls.scratch.cleanup()

    def setUp(self):
        self.conn = fixture.open_store(self.out)
        self.addCleanup(self.conn.close)

    def search(self, **arguments):
        return reads.search(self.conn, self.repository.root, fixture.SETTINGS, **arguments)

    def retrieve(self, anchor, **arguments):
        return reads.retrieve(self.conn, self.repository.root, fixture.SETTINGS, anchor, **arguments)

    def test_a_search_at_a_commit_finds_the_heading_that_commit_held(self):
        first, second = self.revs
        old = self.search(query="OldHeading", revision=first)["seed"]
        self.assertEqual((old["rule"], old["node"]["id"], old["node"]["label"]), ("unique label", "guide.md#1", "OldHeading"))
        new = self.search(query="NewHeading", revision=first)
        self.assertEqual((new["seed"]["node"], new["seed"]["candidates"], new["seed"]["not_alive"]), (None, [], 1))
        self.assertIn(f"1 match not alive at revision {first} excluded", new["text"])
        held = self.retrieve("guide.md#1", revision=first)["node"]
        self.assertEqual((held["label"], held["text"]["label"]), ("OldHeading", "OldHeading"))
        later = self.search(query="NewHeading", revision=second)["seed"]
        self.assertEqual((later["rule"], later["node"]["label"], self.search(query="OldHeading", revision=second)["seed"]["not_alive"]), ("unique label", "NewHeading", 1))

    def test_a_return_at_a_commit_reports_the_kind_that_commit_held(self):
        first, second = self.revs
        for rev, kind in ((first, "function"), (second, "class"), (None, "class")):
            with self.subTest(revision=rev):
                answer = self.retrieve("m.py::item", revision=rev)
                self.assertEqual((answer["node"]["kind"], answer["node"]["text"]["variants"]), (kind, 2))
                self.assertIn(f"Node: m.py::item [{kind}, python] · parent m.py · descendants 0 across all revisions", answer["text"])

    def test_candidates_rank_by_the_label_each_held_at_the_revision(self):
        first, second = self.revs
        for rev, order in ((first, [("notes.md#1", "Topic"), ("notes.md#2", "Topic notes")]), (second, [("notes.md#2", "Topic notes"), ("notes.md#1", "Topic overview")])):
            with self.subTest(revision=rev):
                seed = self.search(query="opic", revision=rev)["seed"]
                self.assertEqual((seed["rule"], [(row["id"], row["label"]) for row in seed["candidates"]]), ("unique substring", order))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": ["kaizen_components.graph.knowledge.reads", "kaizen_components.graph.knowledge.build", "kaizen_components.graph.knowledge.inputs"],
}


if __name__ == "__main__":
    unittest.main()
