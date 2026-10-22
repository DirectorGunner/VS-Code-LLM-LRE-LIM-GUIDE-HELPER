"""Store builds over a scratch repository: a rebuild writes the store, the page and the registration and leaves only the
lock anchor in staging, a reconcile keeps the commits beyond a narrowed window and reports the limit while carrying the
retained test rows over, a failed or blocked build leaves the last store and page untouched, and the store and the page
keep each revision's label and kind of a node whose label or kind changed between two commits."""
import hashlib
import copy
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from kaizen_components.denials import KaizenDenied  # noqa: E402
from kaizen_components.graph.knowledge import build, project, store  # noqa: E402
from kaizen_components.orchestration.workspace_path_authority import WorkspacePathAuthority  # noqa: E402
from kaizen_components.retained_test_rows import append_control_test_row  # noqa: E402
from kaizen_components.workspace_allocation import format_stamp_run_id  # noqa: E402
from tests.knowledge_graph import graph_fixture as fixture  # noqa: E402


def sha256_of(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class StoreBuilds(unittest.TestCase):
    def setUp(self):
        if fixture.git_executable() is None:
            self.skipTest("git is unavailable, so no scratch repository can be built")
        self.repository = fixture.sample_repository()
        self.addCleanup(self.repository.close)
        self.out = fixture.scratch(self, "knowledge-store-")

    def test_rebuild_writes_store_page_registration_and_cleans_staging(self):
        report, registration = fixture.build_graph(self.repository, self.out)
        self.assertEqual((report["status"], report["mode"]), ("OK", "rebuild"))
        history = report["history"]
        self.assertEqual({key: history[key] for key in ("window", "available", "retained", "kept_beyond_window", "dropped", "older_not_indexed", "limit_reached")},
                         {"window": 3, "available": 2, "retained": 2, "kept_beyond_window": [], "dropped": [], "older_not_indexed": 0, "limit_reached": False})
        self.assertEqual((history["oldest"], history["newest"]), tuple(self.repository.shorts))
        self.assertEqual([row["label"] for row in report["revisions"]], [f"commit {short}" for short in self.repository.shorts] + ["working tree"])
        self.assertEqual(report["snapshot"]["subjects"], fixture.SUBJECTS)
        self.assertTrue(report["snapshot"]["dirty"])
        path = fixture.store_path(self.out)
        self.assertEqual(store.verify(path), "ok")
        conn = fixture.open_store(self.out)
        try:
            counts = store.counts(conn)
            data = store.load_payload(conn)
        finally:
            conn.close()
        self.assertEqual((counts["graph_build"], counts["graph_revision"], counts["tests"]), (1, 3, 0))
        ids = {node["id"] for node in data["nodes"]}
        self.assertTrue({"pkg/core.py::helper", "pkg/extra.py::extra", "scratch.py", "docs/guide.md#1", "notes.md#1", "tool.js", "config.toml"} <= ids)
        self.assertNotIn("ignored.py", ids)
        self.assertNotIn(".gitignore", ids)
        self.assertNotIn("docs/guide.md#2", ids, "a hash line inside fenced code opened a section")
        page = fixture.page_path(self.out)
        self.assertEqual(report["page"]["bytes"], page.stat().st_size)
        self.assertEqual(registration["store_sha256"], sha256_of(path))
        self.assertEqual((registration["revisions"], registration["dirty"], registration["head"]), (3, True, self.repository.head()))
        self.assertTrue({"store_path", "page_path", "built", "input_sha256"} <= set(registration))
        self.assertEqual((registration["project"], data["project"], report["project"]["worktree"]), (report["project"], report["project"], "main"))
        self.assertEqual((report["project"]["name"], report["project"]["root"]), (self.repository.root.name, project.shown(self.repository.root)))
        self.assertEqual(report["staging_remaining"], [])
        self.assertEqual([entry.name for entry in fixture.staging_path(self.out).iterdir()], [build.LOCK_NAME])
        self.assertEqual(report["snapshot"]["relationship_version"], 1)
        original = path.read_bytes()
        for damage in (lambda payload: payload["nodes"][0].update(text=[{"kind": "record"}]),
                       lambda payload: payload["edges"][0].update(sites=[]),
                       lambda payload: payload["edges"][0]["sites"][0].update(st="reference")):
            with self.subTest(damage=damage):
                invalid = copy.deepcopy(data)
                damage(invalid)
                with self.assertRaises(store.ContractMismatch):
                    store.write_candidate(path, invalid, [])
                self.assertEqual(path.read_bytes(), original)

    def test_reconcile_keeps_commits_beyond_the_window_and_carries_test_rows(self):
        fixture.build_graph(self.repository, self.out)
        conn = store.open_writable(fixture.store_path(self.out))
        try:
            append_control_test_row(conn, run_id=format_stamp_run_id(datetime.now(timezone.utc)), sequence_no=1, record_kind="datum", datum_kind="graph_check",
                                    datum_key="retained", producer="tests.knowledge_graph", payload_json={"kept": True})
        finally:
            conn.close()
        third = self.repository.commit({"pkg/core.py": fixture.CORE.format(doc="Third helper text.")}, "third")
        self.repository.write({"docs/guide.md": fixture.GUIDE + "Edited after the third commit.\n"})
        report, registration = fixture.build_graph(self.repository, self.out, mode="reconcile", settings={**fixture.SETTINGS, "history_commits": 1})
        history = report["history"]
        self.assertEqual({key: history[key] for key in ("window", "available", "retained", "kept_beyond_window", "older_not_indexed", "limit_reached", "oldest", "newest")},
                         {"window": 1, "available": 3, "retained": 3, "kept_beyond_window": self.repository.shorts[:2], "older_not_indexed": 2, "limit_reached": True,
                          "oldest": self.repository.shorts[0], "newest": third})
        self.assertEqual(len(report["revisions"]), 4)
        self.assertEqual(registration["revisions"], 4)
        self.assertEqual(report["retained_tests"]["count"], 2)
        conn = fixture.open_store(self.out)
        try:
            self.assertEqual(store.counts(conn)["tests"], 2)
            self.assertEqual([row["short"] for row in store.revisions(conn)][:3], self.repository.shorts)
        finally:
            conn.close()

    def test_a_build_with_missing_source_leaves_the_last_store_and_page(self):
        fixture.build_graph(self.repository, self.out)
        store_sha, page_sha = sha256_of(fixture.store_path(self.out)), sha256_of(fixture.page_path(self.out))
        missing = self.out / "missing-root"
        with self.assertRaises(KaizenDenied) as raised:
            build.run(missing, "rebuild", fixture.SETTINGS, fixture.store_path(self.out), fixture.page_path(self.out), fixture.staging_path(self.out))
        self.assertEqual((raised.exception.code, raised.exception.exit_code), ("DENIED_GRAPH_PROJECT_INVALID", 2))
        self.assertIn("required_action", raised.exception.fields)
        self.assertEqual((sha256_of(fixture.store_path(self.out)), sha256_of(fixture.page_path(self.out))), (store_sha, page_sha))
        self.assertEqual([entry.name for entry in fixture.staging_path(self.out).iterdir()], [build.LOCK_NAME])

    def test_a_running_build_denies_a_second_one(self):
        staging = fixture.staging_path(self.out)
        staging.mkdir(parents=True)
        authority = WorkspacePathAuthority(staging)
        lock = authority.acquire_process_lock(build.LOCK_NAME)
        try:
            with self.assertRaises(KaizenDenied) as raised:
                build.run(self.repository.root, "rebuild", fixture.SETTINGS, fixture.store_path(self.out), fixture.page_path(self.out), staging)
        finally:
            lock.close()
            authority.close()
        self.assertEqual(raised.exception.code, "DENIED_GRAPH_BUILD_RUNNING")
        self.assertFalse(fixture.store_path(self.out).exists())

    def test_a_corrupt_candidate_never_replaces_the_store(self):
        fixture.build_graph(self.repository, self.out)
        path = fixture.store_path(self.out)
        before = sha256_of(path)
        candidate = fixture.staging_path(self.out) / build.CANDIDATE_NAME
        candidate.write_bytes(b"not a database")
        with self.assertRaises(Exception):
            store.prepare(candidate, path)
        self.assertEqual(sha256_of(path), before)
        self.assertEqual(store.verify(path), "ok")


class HistoricalRoundTrip(unittest.TestCase):
    def test_the_store_and_the_page_keep_each_revisions_label_and_kind(self):
        if fixture.git_executable() is None:
            self.skipTest("git is unavailable, so no scratch repository can be built")
        repository = fixture.Repository(prefix="knowledge-history-")
        self.addCleanup(repository.close)
        for files, message in zip(fixture.HISTORY, ("first", "second")):
            repository.commit(files, message)
        out = fixture.scratch(self, "knowledge-history-store-")
        fixture.build_graph(repository, out)
        conn = fixture.open_store(out)
        try:
            data = store.load_payload(conn)
        finally:
            conn.close()
        self.assertEqual(json.loads(fixture.embedded_payload(fixture.page_path(out).read_text(encoding="utf-8"))), data)
        nodes = {node["id"]: node for node in data["nodes"]}
        self.assertEqual([(variant["i"], variant["label"], variant["kind"]) for variant in nodes["m.py::item"]["text"]],
                         [([[1, 2]], "item", "function"), ([[2, None]], "item", "class")])
        self.assertEqual([(variant["i"], variant["label"], variant["kind"]) for variant in nodes["guide.md#1"]["text"]],
                         [([[1, 2]], "OldHeading", "section"), ([[2, None]], "NewHeading", "section")])
        self.assertEqual((nodes["m.py::item"]["kind"], nodes["guide.md#1"]["label"], nodes["m.py"].get("text")), ("class", "NewHeading", None))


class AncestryOrder(unittest.TestCase):
    """Commit times set only in the fixture repository's git environment contradict the ancestry: every build orders the
    revisions by parents, keeps HEAD last as the newest and takes HEAD's time as the head time."""

    def setUp(self):
        if fixture.git_executable() is None:
            self.skipTest("git is unavailable, so no scratch repository can be built")
        self.repository = fixture.Repository(prefix="knowledge-ancestry-")
        self.addCleanup(self.repository.close)
        self.out = fixture.scratch(self, "knowledge-ancestry-store-")

    def build(self, mode, window):
        report, _ = fixture.build_graph(self.repository, self.out, mode=mode, settings={**fixture.SETTINGS, "history_commits": window})
        self.assertEqual(report["status"], "OK")
        return [row["label"] for row in report["revisions"]], report["history"], report["snapshot"]["head_time"]

    def time_of(self, commit):
        return self.repository.git("log", "-1", "--format=%cI", commit).strip()

    def test_a_child_committed_before_its_parent_is_the_newest(self):
        parent = self.repository.commit({"m.py": "def parent(): pass\n"}, "parent", when="2020-01-02T00:00:00+00:00")
        child = self.repository.commit({"m.py": "def parent(): pass\n\n\ndef child(): pass\n"}, "child", when="2020-01-01T00:00:00+00:00")
        for mode, window, kept in (("rebuild", 3, []), ("reconcile", 1, [parent])):
            order, history, head_time = self.build(mode, window)
            self.assertEqual(order, [f"commit {parent}", f"commit {child}", "working tree"])
            self.assertEqual((history["kept_beyond_window"], history["oldest"], history["newest"], head_time), (kept, parent, child, self.time_of(child)))

    def test_a_merge_follows_both_parents_and_the_window_holds_them(self):
        base = self.repository.commit({"m.py": "def base(): pass\n"}, "base", when="2020-01-10T00:00:00+00:00")
        main = self.repository.commit({"m.py": "def base(): pass\n\n\ndef main(): pass\n"}, "main", when="2020-01-11T00:00:00+00:00")
        side = self.repository.commit_tree(base, [base], "side", when="2020-01-03T00:00:00+00:00")
        merge = self.repository.commit_tree(main, [main, side], "merge", when="2020-01-02T00:00:00+00:00")
        self.repository.git("update-ref", "refs/heads/main", merge)
        order, history, head_time = self.build("rebuild", 3)
        self.assertEqual((sorted(order[:2]), order[2:]), (sorted([f"commit {main}", f"commit {side}"]), [f"commit {merge}", "working tree"]))
        self.assertEqual((history["newest"], head_time), (merge, self.time_of(merge)))

    def test_a_kept_commit_off_heads_history_follows_its_parent_before_head(self):
        first = self.repository.commit({"m.py": "def first(): pass\n"}, "first", when="2020-01-01T00:00:00+00:00")
        abandoned = self.repository.commit({"m.py": "def first(): pass\n\n\ndef abandoned(): pass\n"}, "abandoned", when="2020-01-04T00:00:00+00:00")
        self.build("rebuild", 3)
        moved = self.repository.commit_tree(first, [first], "moved", when="2020-01-03T00:00:00+00:00")
        self.repository.git("update-ref", "refs/heads/main", moved)
        order, history, head_time = self.build("reconcile", 3)
        self.assertEqual(order, [f"commit {first}", f"commit {abandoned}", f"commit {moved}", "working tree"])
        self.assertEqual((history["kept_beyond_window"], history["newest"], head_time), ([abandoned], moved, self.time_of(moved)))

    def test_kept_descendants_of_a_head_moved_back_precede_head(self):
        first = self.repository.commit({"m.py": "def first(): pass\n"}, "first", when="2020-01-01T00:00:00+00:00")
        second = self.repository.commit({"m.py": "def second(): pass\n"}, "second", when="2020-01-02T00:00:00+00:00")
        third = self.repository.commit({"m.py": "def third(): pass\n"}, "third", when="2020-01-03T00:00:00+00:00")
        self.build("rebuild", 3)
        self.repository.git("update-ref", "refs/heads/main", first)
        order, history, head_time = self.build("reconcile", 3)
        self.assertEqual(order, [f"commit {second}", f"commit {third}", f"commit {first}", "working tree"])
        self.assertEqual((history["kept_beyond_window"], history["oldest"], history["newest"], head_time), ([second, third], second, first, self.time_of(first)))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": ["kaizen_components.graph.knowledge.build", "kaizen_components.graph.knowledge.store", "kaizen_components.graph.knowledge.inputs"],
}


if __name__ == "__main__":
    unittest.main()
