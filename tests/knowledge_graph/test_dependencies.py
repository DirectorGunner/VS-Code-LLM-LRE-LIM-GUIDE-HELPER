"""The optional dependencies and TypeScript discovery exercised without uninstalling anything: a node name the PATH does
not resolve, a scratch root without the tracked compiler, a build over the fixture's TypeScript project with the bridge
absent, a child process whose PATH holds no node, and a root-level project with a nested package outside the extension
layout built through the harness's compiler and through the line patterns, and rebuild and search through kaizen.py
started in a scratch project's code folder, under a scratch tool root, with a PATH without node. Each checks that the component stays usable, names the language
coverage gap it carries in the build report, in a read's snapshot and in its text header, and reports every TypeScript
configuration, and the discovery builds check that no file of the analyzed project, its git directory and ignored
node_modules included, is written."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from kaizen_components import paths  # noqa: E402
from kaizen_components.graph.knowledge import reads, typescript  # noqa: E402
from tests.knowledge_graph import graph_fixture as fixture  # noqa: E402
from tests.project_fixture import ScratchRoots, scratch_base  # noqa: E402

ABSENT_NODE = "kaizen-no-such-node"
NODE_GAP = f"no {ABSENT_NODE} executable on the PATH"
COMPILER_GAP = f"no compiler at {typescript.TYPESCRIPT_DIR} of the harness; install the harness extension's declared node packages"
PROBE = Path(__file__).resolve().with_name("dependency_probe.py")
HARNESS = typescript.compiler_status(paths.ENGINE_ROOT)


def row(config, status, files, reason):
    return {"config": config, "status": status, "files": files, "failures": 0, "reason": reason}


def fallback(reason):
    """The working tree's TypeScript accounting of the fixture's extension project extracted without the bridge."""
    return {"compiled": 0, "regex": 2, "version": None, "configurations": [row("extension/tsconfig.json", "not run", None, reason)]}


def holds_node(entry):
    return any((Path(entry) / name).is_file() for name in ("node", "node.exe", "node.cmd"))


def path_without_node():
    """The PATH with every entry holding a node executable removed."""
    entries = [entry for entry in os.environ.get("PATH", "").split(os.pathsep) if entry]
    return os.pathsep.join(entry for entry in entries if not holds_node(entry))


def tree_state(root):
    """Every file under the root, the git directory and ignored files included, with its size, modification time and
    content hash, and git's status with ignored files listed, read without taking git's optional locks."""
    files = {}
    for path in sorted(Path(root).rglob("*")):
        if path.is_file():
            stat = path.stat()
            files[path.relative_to(root).as_posix()] = (stat.st_size, stat.st_mtime_ns, hashlib.sha256(path.read_bytes()).hexdigest())
    status = subprocess.run([fixture.git_executable(), "--no-optional-locks", "-C", str(root), "status", "--porcelain=v1", "--ignored", "--untracked-files=all"],
                            capture_output=True, check=True).stdout
    return files, status


def out_edges(answer, kind):
    return {(edge["t"], edge["st"]) for edge in answer["edges"] if edge["type"] == kind and edge["direction"] == "out"}


class DependencyGaps(unittest.TestCase):
    def setUp(self):
        self.repository = fixture.sample_repository()
        self.addCleanup(self.repository.close)
        self.repository.write(fixture.TYPESCRIPT_PROJECT)
        self.out = fixture.scratch(self, "knowledge-dependencies-")

    def test_missing_node_is_named(self):
        status = typescript.compiler_status(self.repository.root, node=ABSENT_NODE)
        self.assertEqual(status, {"available": False, "node": None, "compiler_dir": None, "reason": f"{NODE_GAP}; {COMPILER_GAP}"})

    def test_missing_compiler_is_named(self):
        status = typescript.compiler_status(self.repository.root)
        self.assertFalse(status["available"])
        if shutil.which("node"):
            self.assertEqual((status["node"], status["reason"]), ("node", COMPILER_GAP))
        else:
            self.assertEqual(status["reason"], f"no node executable on the PATH; {COMPILER_GAP}")

    def test_build_without_the_bridge_falls_back_and_names_the_gap(self):
        report, _ = fixture.build_graph(self.repository, self.out, render=None, node=ABSENT_NODE)
        self.assertEqual(report["status"], "OK")
        self.assertEqual(report["typescript"], typescript.compiler_status(paths.ENGINE_ROOT, node=ABSENT_NODE))
        gap = report["typescript"]["reason"]
        self.assertTrue(gap.startswith(NODE_GAP), gap)
        self.assertEqual(report["revisions"][-1]["typescript"], fallback(gap))
        self.assertEqual((report["extractor"]["typescript"], report["extractor"]["node"], report["extractor"]["typescript_gap"]), (None, None, gap))
        conn = fixture.open_store(self.out)
        self.addCleanup(conn.close)
        snapshot = json.loads(conn.execute("SELECT snapshot_json FROM graph_build WHERE id = 1").fetchone()[0])
        self.assertEqual(snapshot["extractor"]["typescript_gap"], gap)
        answer = reads.search(conn, self.repository.root, fixture.SETTINGS, query="greet")
        self.assertEqual((answer["seed"]["rule"], answer["seed"]["node"]["id"]), ("unique label", "extension/src/main.ts::greet"))
        self.assertEqual(reads.search(conn, self.repository.root, fixture.SETTINGS, query="helper")["seed"]["candidate_count"], 2)
        node = reads.retrieve(conn, self.repository.root, fixture.SETTINGS, "extension/src/main.ts")["node"]
        self.assertEqual(node["method"], "regex")
        s = answer["snapshot"]
        self.assertEqual((s["extractor"]["typescript_gap"], s["typescript"]), (gap, fallback(gap)))
        self.assertEqual((s["coverage"]["semantic"]["typescript"], s["coverage"]["pattern"]["typescript"]), (0, 2))
        self.assertIn(f"typescript not run: {gap}", answer["text"])
        self.assertIn("TypeScript: 0 compiled, 2 by line patterns · configurations: extension/tsconfig.json not run\n", answer["text"])

    def test_child_without_node_on_the_path_names_the_gap(self):
        environment = dict(os.environ, PATH=path_without_node())
        completed = subprocess.run([sys.executable, str(PROBE), str(self.out / "child")], capture_output=True, text=True, encoding="utf-8", errors="replace",
                                   env=environment, timeout=600)
        self.assertEqual(completed.returncode, 0, completed.stderr[-2000:])
        probe = json.loads(completed.stdout.strip().splitlines()[-1])
        self.assertIsNone(probe["which_node"])
        gap = probe["status"]["reason"]
        self.assertTrue(gap.startswith("no node executable on the PATH"), gap)
        self.assertEqual((probe["build_status"], probe["typescript"]["available"], probe["revision_typescript"]), ("OK", False, fallback(gap)))
        self.assertEqual(probe["extractor"]["typescript_gap"], gap)
        self.assertEqual(probe["seed"], {"rule": "unique label", "node": "extension/src/main.ts::greet"})
        self.assertEqual(probe["file_method"], "regex")


class TypeScriptDiscovery(unittest.TestCase):
    """A root-level tsconfig.json and a nested package's own, outside the extension layout, in a repository whose ignored
    node_modules holds a compiler of the project's own that throws if run."""

    FILES = ("src/app.ts", "src/util.ts", "packages/lib/src/index.ts", "packages/lib/test/extra.ts")

    @classmethod
    def setUpClass(cls):
        if fixture.git_executable() is None:
            raise unittest.SkipTest("git is unavailable, so no scratch repository can be built")

    def setUp(self):
        self.repository = fixture.Repository(prefix="knowledge-packages-")
        self.addCleanup(self.repository.close)
        self.repository.commit(fixture.PACKAGES_PROJECT, "packages")
        self.repository.write(fixture.PACKAGES_COMPILER)
        self.out = fixture.scratch(self, "knowledge-discovery-")
        self.before = tree_state(self.repository.root)

    def build(self, node):
        report, _ = fixture.build_graph(self.repository, self.out, render=None, node=node)
        self.assertEqual(report["status"], "OK")
        self.assertEqual(tree_state(self.repository.root), self.before, "the build wrote a file of the analyzed project")
        conn = fixture.open_store(self.out)
        self.addCleanup(conn.close)
        return report, conn

    def retrieve(self, conn, anchor):
        return reads.retrieve(conn, self.repository.root, fixture.SETTINGS, anchor)

    def test_the_root_project_and_the_nested_package_extract_through_the_harness_compiler(self):
        if not HARNESS["available"]:
            self.skipTest(f"compiler path skipped: {HARNESS['reason']}")
        report, conn = self.build("node")
        version = json.loads((paths.ENGINE_ROOT / typescript.TYPESCRIPT_DIR / "package.json").read_text(encoding="utf-8"))["version"]
        configurations = [row("packages/lib/tsconfig.json", "extracted", 1, None), row("tsconfig.json", "extracted", 3, None),
                          row("tsconfig.build.json", "not discovered", None, typescript.UNREAD_TSCONFIG)]
        for accounting in report["revisions"]:
            self.assertEqual(accounting["typescript"], {"compiled": 4, "regex": 0, "version": version, "configurations": configurations})
        self.assertEqual(report["extractor"]["typescript"], version)
        run = self.retrieve(conn, "src/app.ts::run")
        self.assertEqual(out_edges(run, "calls"), {("src/util.ts::helper", "resolved"), ("packages/lib/src/index.ts::shout", "resolved")})
        self.assertEqual({site["k"] for edge in run["edges"] if edge["type"] == "calls" for site in edge["site_rows"]}, {"compiler binding"})
        self.assertEqual(out_edges(self.retrieve(conn, "packages/lib/test/extra.ts::check"), "calls"), {("packages/lib/src/index.ts::shout", "resolved")})
        self.assertEqual(self.retrieve(conn, "src/app.ts")["edges"], [])
        self.assertEqual([self.retrieve(conn, path)["node"]["method"] for path in self.FILES], [None] * len(self.FILES))

    def test_without_node_every_configuration_is_not_run_and_the_files_fall_back(self):
        report, conn = self.build(ABSENT_NODE)
        gap = report["typescript"]["reason"]
        self.assertTrue(gap.startswith(NODE_GAP), gap)
        self.assertEqual(report["revisions"][-1]["typescript"], {"compiled": 0, "regex": 4, "version": None, "configurations": [
            row("packages/lib/tsconfig.json", "not run", None, gap), row("tsconfig.json", "not run", None, gap),
            row("tsconfig.build.json", "not discovered", None, typescript.UNREAD_TSCONFIG)]})
        self.assertEqual(report["extractor"]["typescript_gap"], gap)
        self.assertEqual([self.retrieve(conn, path)["node"]["method"] for path in self.FILES], ["regex"] * len(self.FILES))


class PublicCommandsWithoutNode(unittest.TestCase):
    """manage graph rebuild and search through kaizen.py in children started in the repository, a code folder of a
    scratch DEVROOT given its Kaizen folder by manage projects initialize, with KAIZEN naming a scratch tool root that
    manage database reconcile initializes, DEVROOT in place of any root the host declares, and a PATH without node:
    both answer OK and name the gap, and the store lies in the project's Kaizen folder."""

    @classmethod
    def setUpClass(cls):
        if fixture.git_executable() is None:
            raise unittest.SkipTest("git is unavailable, so no scratch repository can be built")

    def test_rebuild_and_search_answer_ok_and_name_the_gap(self):
        roots = ScratchRoots(scratch_base(self, "knowledge-cli-"))
        roots.reconcile()
        repository = fixture.Repository(at=roots.devroot / "repo")
        repository.commit({**fixture.TYPESCRIPT_PROJECT, "pkg/core.py": "def greet_py():\n    return 1\n"}, "first")
        environment = dict(fixture.declared_environment(DEVROOT=str(roots.devroot)), KAIZEN=str(roots.tool), PATH=path_without_node(), PYTHONIOENCODING="utf-8")

        def kaizen(*arguments):
            answer, code = roots.run(repository.root, *arguments, environment=environment)
            self.assertEqual(code, 0, answer)
            return answer

        self.assertEqual(kaizen("manage", "projects", "initialize")["data_root"], "Kaizen_repo")
        built = kaizen("manage", "graph", "rebuild", "--repository", str(repository.root))
        gap = built["typescript"]["reason"]
        self.assertTrue(gap.startswith("no node executable on the PATH"), gap)
        self.assertEqual((built["status"], built["extractor"]["typescript_gap"], built["project"]["root"]), ("OK", gap, "$SOURCE_ROOT"))
        answer = kaizen("manage", "graph", "search", "--repository", str(repository.root), "--query", "greet")
        self.assertEqual((answer["status"], answer["seed"]["node"]["id"]), ("OK", "extension/src/main.ts::greet"))
        s = answer["snapshot"]
        self.assertEqual((s["extractor"]["typescript_gap"], s["typescript"]["configurations"]), (gap, [row("extension/tsconfig.json", "not run", None, gap)]))
        self.assertIn(f"typescript not run: {gap}", answer["text"])
        self.assertTrue((roots.projects / "Kaizen_repo" / "db" / "graph" / "knowledge.db").is_file())


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": ["kaizen_components.graph.knowledge.typescript", "kaizen_components.graph.knowledge.build", "kaizen_components.graph.knowledge.revision",
                 "kaizen_components.graph.knowledge.assemble"],
}


if __name__ == "__main__":
    unittest.main()
