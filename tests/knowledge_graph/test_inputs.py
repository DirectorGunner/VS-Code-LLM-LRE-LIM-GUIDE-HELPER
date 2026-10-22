"""Git runs inert and within time limits. Over a fixture repository whose own configuration names sentinel programs, a
core.fsmonitor hook and a gpg.program with log.showSignature true over a head commit carrying a gpgsig header, each
appending to a marker under .git, with an inherited GIT_TRACE naming a trace file and an inherited GIT_DIR naming no
repository: positive controls run plain git in the fixture and show each sentinel run and the trace written, then select,
rebuild, reconcile, search and return through the service answer with the freshness they report fresh and no marker and
no trace written. A stub that sleeps past the time limit in place of Git leaves folder selection, build and source
freshness available under an explicit filesystem policy. Reconcile retains stored commit frames and reports their
history refresh unavailable with the command named; in place of node's version probe the stub leaves
the compiler unavailable with the reason, and in place of the compiler run it is kept as the revision's failure.
Over a fixture whose configuration names a clean filter that marks a file and always prints pass, a plain git
hash-object runs the filter as the positive control, then a build and a freshness read never run it, the identity
follows the bytes read and the read reports the store stale. The status rows compare the bytes read with HEAD's blobs,
a SHA-256 repository compares by its own object format, and a file that grows while read and a listing that gains or
loses a path across the read are named with their reasons in the identity, the build's snapshot and accounting, and a
freshness read left undetermined. Over a fixture beside a sibling directory of audit-only functions, a committed link
entry and its working-tree entry are skipped alike with the link gap, counted by reason and named in a read. A randomly
selected existing skill link and its SKILL.md descendant are refused without reading target contents or changing link
metadata, independently of Git; a host without an available skill link skips that case. A directory junction is never
followed, a directory resolving outside the root is refused, and every name-surrogate reparse tag counts as a link;
a platform that cannot construct another reparse tag names the case it skips."""
import hashlib
import json
import os
import random
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "records"))

from kaizen_components import db, paths  # noqa: E402
from kaizen_components.database_lifecycle import queries_and_integrity  # noqa: E402
from kaizen_components.denials import KaizenDenied  # noqa: E402
from kaizen_components.graph.knowledge import build
from kaizen_components.graph.knowledge import inputs
from kaizen_components.graph.knowledge import project
from kaizen_components.graph.knowledge import reads
from kaizen_components.manage import graph_service as service
from kaizen_components.graph.knowledge import store
from kaizen_components.graph.knowledge import typescript  # noqa: E402
from records_fixture import RecordsFixture  # noqa: E402
from tests.knowledge_graph import graph_fixture as fixture  # noqa: E402

SENTINEL = '#!/bin/sh\necho "$0" >> "{marker}"\nexit {code}\n'
SIGNATURE = "gpgsig -----BEGIN PGP SIGNATURE-----\n \n iQEzBAABCAAdFiEE\n =AAAA\n -----END PGP SIGNATURE-----\n"
STALL = "import time\n\ntime.sleep(60)\n"
FILTER = ("import sys\nfrom pathlib import Path\n\nsys.stdin.buffer.read()\nwith open(Path(__file__).with_name(\"audit_marker\"), \"a\", encoding=\"utf-8\") as marker:\n"
          "    marker.write(\"ran\\n\")\nsys.stdout.buffer.write(b\"pass\\n\")\n")
OUTSIDE = "def audit_only_outside():\n    pass\n"
TARGET = "../outside/outside.py"
LIMIT = 2
SELECT, REBUILD, RECONCILE, SEARCH, RETURN = (SimpleNamespace(family="manage", area="graph", verb=verb) for verb in ("select", "rebuild", "reconcile", "search", "return"))
HARNESS = typescript.compiler_status(paths.ENGINE_ROOT)


def git_arguments(command):
    """The arguments of a git command line after the wrapper's options, or None for any other command line."""
    if command[0] != "git":
        return None
    return list(command[1 + len(inputs.GIT_OPTIONS):])


def sha256_of(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class ServicePlane(unittest.TestCase):
    """The graph verbs over a scratch plane: an in-memory control database, store, page and staging roots under a
    scratch directory and the fixture's settings."""

    def setUp(self):
        if fixture.git_executable() is None:
            self.skipTest("git is unavailable, so no scratch repository can be built")
        self.control = RecordsFixture(queries_and_integrity, db)
        self.addCleanup(self.control.close)
        self.scratch = fixture.scratch(self, "knowledge-inputs-")
        self.plane = self.scratch / "plane"
        patches = [patch.object(service.configuration, "settings", lambda leaf: {**fixture.SETTINGS, "source_policy": {
            "respect_gitignore": True, "excluded_names": [".git"], "excluded_paths": []}})]
        patches.append(patch.dict(os.environ, fixture.declared_environment(DEVROOT=str(self.scratch)), clear=True))
        patches.append(patch.object(project, "DATA_ROOT", self.scratch / "data"))
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def execute(self, leaf, options=None):
        return service.execute(leaf, leaf.verb, {"--repository": str(self.repository.root), **(options or {})}, self.plane)

    def denial(self, leaf, options=None):
        with self.assertRaises(KaizenDenied) as raised:
            self.execute(leaf, options)
        return raised.exception


class InertGit(ServicePlane):
    def setUp(self):
        super().setUp()
        self.repository = fixture.Repository(at=self.scratch / "repo")
        self.repository.commit(fixture.FIRST, "first")
        self.git_dir = self.repository.root / ".git"
        self.trace = self.scratch / "trace.txt"
        scripts = {name: self.sentinel(name, code) for name, code in (("fsmonitor", 0), ("gpg", 1))}
        self.sign_head()
        for key, value in (("core.fsmonitor", scripts["fsmonitor"]), ("gpg.program", scripts["gpg"]), ("log.showSignature", "true")):
            self.repository.git("config", key, value)
        self.repository.write(fixture.WORKTREE)

    def sentinel(self, name, code):
        script = self.git_dir / f"sentinel_{name}.sh"
        script.write_text(SENTINEL.format(marker=(self.git_dir / f"marker_{name}").as_posix(), code=code), encoding="utf-8", newline="\n")
        return script.as_posix()

    def sign_head(self):
        """Put a commit carrying a gpgsig header over the first commit on main."""
        head = self.repository.head()
        tree = self.repository.git("rev-parse", "HEAD^{tree}").strip()
        body = self.scratch / "signed_commit.txt"
        body.write_text(f"tree {tree}\nparent {head}\nauthor Kaizen tests <tests@example.invalid> 1700000000 +0000\n"
                        f"committer Kaizen tests <tests@example.invalid> 1700000000 +0000\n{SIGNATURE}\nsigned\n", encoding="utf-8", newline="\n")
        self.repository.git("update-ref", "refs/heads/main", self.repository.git("hash-object", "-t", "commit", "-w", str(body)).strip())

    def written(self):
        return sorted(path.name for path in self.git_dir.glob("marker_*")), self.trace.exists()

    def clear(self):
        for path in self.git_dir.glob("marker_*"):
            path.unlink()
        self.trace.unlink(missing_ok=True)

    def plain(self, *arguments):
        """git as the wrapper ran it before it was made inert: optional locks off and the inherited environment."""
        self.clear()
        subprocess.run([fixture.git_executable(), "--no-optional-locks", *arguments], cwd=str(self.repository.root), capture_output=True,
                       env=dict(os.environ, GIT_TRACE=str(self.trace)))
        return self.written()

    def test_the_verbs_run_no_configured_program_and_no_inherited_setting(self):
        self.assertEqual((self.plain("log", "-n", "1", "--format=%H"), self.plain("ls-files", "-z")), ((["marker_gpg"], True), (["marker_fsmonitor"], True)))
        self.clear()
        verbs = ((SELECT, {}), (REBUILD, {}), (RECONCILE, {}), (SEARCH, {"--query": "gamma"}), (RETURN, {"--id": "pkg/core.py::helper"}), (SELECT, {}))
        with patch.dict(os.environ, {"GIT_TRACE": str(self.trace), "GIT_DIR": str(self.scratch / "no-repository")}):
            for leaf, options in verbs:
                answer = self.execute(leaf, options)
                self.assertEqual((answer["status"], self.written()), ("OK", ([], False)), leaf.verb)
                if "freshness" in answer:
                    self.assertEqual(answer["freshness"]["state"], "fresh", leaf.verb)
        self.assertEqual(answer["state"], "loaded")


class TimeLimits(ServicePlane):
    def setUp(self):
        super().setUp()
        with patch.object(tempfile, "tempdir", str(self.scratch)):
            self.repository = fixture.sample_repository()
        self.addCleanup(self.repository.close)
        self.stub = self.scratch / "stall.py"
        self.stub.write_text(STALL, encoding="utf-8", newline="\n")

    def stalled(self, picked):
        """subprocess.run with every command line ``picked`` selects run as the stub, which sleeps past the limit; the time
        limit and every other argument pass through unchanged."""
        original = subprocess.run

        def run(command, *args, **kwargs):
            return original([sys.executable, str(self.stub)] if picked(command) else command, *args, **kwargs)

        return patch.object(subprocess, "run", run)

    @contextmanager
    def git_stalls(self, picked):
        with patch.object(inputs, "GIT_SECONDS", LIMIT), self.stalled(lambda command: git_arguments(command) is not None and picked(git_arguments(command))):
            yield

    def published(self):
        selected = project.select(str(self.repository.root), self.plane)
        return [sha256_of(path) if path.is_file() else None for path in (selected.store_path, selected.page_path)] + [db.get_setting(selected.setting)]

    def test_a_stalled_git_leaves_select_available_with_history_reason(self):
        with self.git_stalls(lambda arguments: True):
            answer = self.execute(SELECT)
        self.assertEqual((answer["status"], answer["build"]["history"]["capability"]["reason"]), ("OK", "timeout"))
        self.assertEqual((answer["snapshot"]["dirty"], answer["freshness"]["state"]), (None, "fresh"))

    def test_a_stalled_history_listing_builds_the_current_folder(self):
        with self.git_stalls(lambda arguments: arguments[:2] == ["rev-list", "--count"]):
            answer = self.execute(REBUILD)
        self.assertEqual((answer["status"], answer["history"]["capability"]["reason"], len(answer["revisions"])), ("OK", "timeout", 1))
        self.assertTrue(all(self.published()))

    def test_a_stalled_commit_check_preserves_stored_frames_during_reconcile(self):
        before = self.execute(SELECT)
        self.repository.commit({"pkg/third.py": "def third():\n    return 3\n"}, "third")
        self.repository.commit({"pkg/fourth.py": "def fourth():\n    return 4\n"}, "fourth")
        with self.git_stalls(lambda arguments: arguments[:2] == ["cat-file", "-e"]):
            answer = self.execute(RECONCILE)
        self.assertEqual((answer["status"], answer["history"]["capability"]["reason"], answer["history"]["dropped"]), ("OK", "timeout", []))
        self.assertEqual(len(answer["revisions"]), before["snapshot"]["revisions"])
        self.assertFalse(answer["history"]["refreshed"])

    def test_source_freshness_does_not_call_git_file_listing(self):
        self.execute(SELECT)
        with self.git_stalls(lambda arguments: arguments[:1] == ["ls-files"]):
            answer = self.execute(SEARCH, {"--query": "gamma"})
        self.assertEqual((answer["status"], answer["freshness"]["state"]), ("OK", "fresh"))


    def test_a_stalled_node_version_probe_names_the_limit(self):
        with patch.object(build, "NODE_SECONDS", LIMIT), self.stalled(lambda command: list(command[1:]) == ["--version"]):
            self.assertEqual(build.node_version("node"), (None, f"node --version did not finish within {LIMIT} seconds"))

    def test_a_stalled_node_version_probe_leaves_the_compiler_unavailable_with_the_reason(self):
        if not HARNESS["available"]:
            self.skipTest(f"compiler path skipped: {HARNESS['reason']}")
        gap = f"node --version did not finish within {LIMIT} seconds"
        with patch.object(build, "NODE_SECONDS", LIMIT), self.stalled(lambda command: list(command[1:]) == ["--version"]):
            report, _ = fixture.build_graph(self.repository, self.scratch / "out")
        self.assertEqual((report["typescript"]["available"], report["typescript"]["reason"], report["extractor"]["typescript_gap"]), (False, gap, gap))

    def test_a_stalled_compiler_run_is_kept_as_the_revision_failure(self):
        if not HARNESS["available"]:
            self.skipTest(f"compiler path skipped: {HARNESS['reason']}")
        self.repository.write(fixture.TYPESCRIPT_PROJECT)
        with patch.object(typescript, "EXTRACT_SECONDS", LIMIT), self.stalled(lambda command: any(str(part).endswith("ts_extract.js") for part in command)):
            report, _ = fixture.build_graph(self.repository, self.scratch / "out")
        newest = report["revisions"][-1]
        self.assertEqual(([row["status"] for row in newest["typescript"]["configurations"]], newest["failures"]), (["failed"], 1))
        conn = fixture.open_store(self.scratch / "out")
        try:
            accounting = json.loads(conn.execute("SELECT accounting_json FROM graph_revision WHERE rev = ?", (newest["rev"],)).fetchone()[0])
        finally:
            conn.close()
        self.assertEqual(accounting["failures"], [{"path": "extension/tsconfig.json", "error": f"ts_extract.js did not finish within {LIMIT} seconds"}])


class ExactBytes(unittest.TestCase):
    """The working tree's identity, status and freshness over the bytes extraction reads, with no program the repository
    configures run over the files, and a tree that moves while it is read named in the collection."""

    def setUp(self):
        if fixture.git_executable() is None:
            self.skipTest("git is unavailable, so no scratch repository can be built")
        self.scratch = fixture.scratch(self, "knowledge-bytes-")

    def sample(self):
        repository = fixture.sample_repository()
        self.addCleanup(repository.close)
        return repository

    def filtered(self):
        """The owner's filter fixture: subject.py and a .gitattributes naming the audit filter committed, then a clean
        filter in the local configuration that marks .git/audit_marker and always prints pass."""
        repository = fixture.Repository(at=self.scratch / "filtered")
        repository.commit({"subject.py": "def initial(): pass\n", ".gitattributes": "*.py filter=audit\n"}, "first")
        script = repository.root / ".git" / "audit_filter.py"
        script.write_text(FILTER, encoding="utf-8", newline="\n")
        repository.git("config", "filter.audit.clean", f'"{Path(sys.executable).as_posix()}" "{script.as_posix()}"')
        return repository, repository.root / ".git" / "audit_marker"

    def moving(self, target, move):
        """Path.read_bytes with ``move`` applied to the target file right after its bytes are read; every other read,
        the component's own sources among them, passes through untouched."""
        original = Path.read_bytes

        def read_bytes(path):
            data = original(path)
            if path == target:
                move(path)
            return data

        return patch.object(Path, "read_bytes", read_bytes)

    def test_the_identity_covers_the_bytes_read_and_no_filter_runs(self):
        repository, marker = self.filtered()
        repository.write({"subject.py": "def before_change(): pass\n"})
        subprocess.run([fixture.git_executable(), "hash-object", "--stdin-paths"], cwd=str(repository.root), input=b"subject.py\n", capture_output=True,
                       env=repository.environment)
        self.assertTrue(marker.exists(), "the positive control runs the filter")
        marker.unlink()
        out = self.scratch / "out"
        report, _ = fixture.build_graph(repository, out)
        repository.write({"subject.py": "def after_change(): pass\n"})
        after = inputs.worktree_identity(repository.root)
        conn = fixture.open_store(out)
        try:
            facts = store.build_facts(conn)
        finally:
            conn.close()
        freshness = reads.freshness(repository.root, facts)
        self.assertFalse(marker.exists())
        self.assertEqual(report["snapshot"]["input_sha256"], inputs.input_identity([("subject.py", inputs.sha256_hex(b"def before_change(): pass\n"))]))
        self.assertEqual(after["input_sha256"], inputs.input_identity([("subject.py", inputs.sha256_hex(b"def after_change(): pass\n"))]))
        self.assertEqual((report["snapshot"]["status_rows"], after["status_rows"], report["snapshot"]["status_sha256"]), (1, 1, after["status_sha256"]))
        self.assertEqual((freshness["state"], freshness["differences"]), ("stale", ["source_sha256", "input_sha256"]))

    def test_the_status_rows_compare_the_bytes_read_with_head(self):
        repository = self.sample()
        identity = inputs.worktree_identity(repository.root)
        rows = "M docs/guide.md\nD pkg/legacy.py\nA scratch.py"
        self.assertEqual((identity["dirty"], identity["status_rows"], identity["status_sha256"], identity["subjects"]),
                         (True, 3, hashlib.sha256(rows.encode()).hexdigest(), fixture.SUBJECTS))
        repository.commit({}, "everything")
        head = repository.head()
        clean = inputs.worktree_identity(repository.root)
        commit = inputs.commit_revision(repository.root, head, head[:7], None)[2]
        self.assertEqual((clean["dirty"], clean["status_rows"], clean["input_sha256"], clean["collection"]),
                         (False, 0, commit["input_sha256"], {"consistent": True, "changed": []}))

    def test_a_sha256_repository_compares_by_its_own_object_format(self):
        repository = fixture.Repository(at=self.scratch / "sha256", object_format="sha256")
        repository.commit({"a.py": "def a():\n    return 1\n"}, "first")
        head = repository.head()
        identity = inputs.worktree_identity(repository.root)
        commit = inputs.commit_revision(repository.root, head, head[:7], None)[2]
        self.assertEqual((len(head), identity["dirty"], identity["input_sha256"]), (64, False, commit["input_sha256"]))

    def test_a_file_that_moves_while_read_preserves_the_build_and_makes_freshness_undetermined(self):
        repository = self.sample()

        def grow(path):
            with open(path, "ab") as handle:
                handle.write(b"# grown\n")

        core, changed = repository.root / "pkg" / "core.py", [{"path": "pkg/core.py", "reason": inputs.READ_MOVED}]
        with self.moving(core, grow):
            _, blobs, identity, _ = inputs.worktree_revision(repository.root)
        self.assertEqual((identity["collection"], blobs["pkg/core.py"].endswith(b"# grown\n")), ({"consistent": False, "changed": changed}, False))
        out = self.scratch / "out"
        fixture.build_graph(repository, out)
        before = [path.read_bytes() for path in (fixture.store_path(out), fixture.page_path(out))]
        with self.moving(core, grow), self.assertRaises(KaizenDenied) as raised:
            fixture.build_graph(repository, out)
        self.assertEqual((raised.exception.code, raised.exception.fields["collection"]),
                         ("DENIED_GRAPH_SOURCE_UNSTABLE", {"consistent": False, "changed": changed}))
        self.assertEqual([path.read_bytes() for path in (fixture.store_path(out), fixture.page_path(out))], before)
        conn = fixture.open_store(out)
        try:
            facts = store.build_facts(conn)
        finally:
            conn.close()
        with self.moving(core, grow):
            freshness = reads.freshness(repository.root, facts)
        self.assertEqual((freshness["state"], freshness["reason"]),
                         ("undetermined", f"the working tree changed while it was read: pkg/core.py ({inputs.READ_MOVED})"))

    def test_a_listing_that_changes_across_the_read_is_named(self):
        repository = self.sample()
        original = inputs.collect

        def adding(root, paths, boundary):
            result = original(root, paths, boundary)
            (root / "late.py").write_text("def late():\n    return 1\n", encoding="utf-8", newline="\n")
            return result

        def removing(root, paths, boundary):
            (root / "scratch.py").unlink()
            return original(root, paths, boundary)

        with patch.object(inputs, "collect", adding):
            added = inputs.worktree_identity(repository.root)["collection"]
        self.assertEqual(added, {"consistent": False, "changed": [{"path": "late.py", "reason": inputs.LISTED_AFTER}]})
        with patch.object(inputs, "collect", removing):
            _, blobs, identity, _ = inputs.worktree_revision(repository.root)
        (unread, gone), subjects = identity["collection"]["changed"], identity["subjects"]
        self.assertEqual((unread["path"], unread["reason"].split(":")[:2], gone), ("scratch.py", ["not read", " FileNotFoundError"],
                                                                                   {"path": "scratch.py", "reason": inputs.LISTED_BEFORE}))
        self.assertEqual((identity["collection"]["consistent"], "scratch.py" in blobs, subjects), (False, False, len(blobs)))


class LinkPolicy(unittest.TestCase):
    """Link boundaries over commits and current files, with a sibling directory holding audit-only functions:
    committed link metadata is skipped, an ordinary working-tree stub is parsed only as its own bytes, a directory
    junction is never followed, a directory resolving outside the root is refused, and nothing the
    links name becomes a node."""

    def setUp(self):
        if fixture.git_executable() is None:
            self.skipTest("git is unavailable, so no scratch repository can be built")
        self.scratch = fixture.scratch(self, "knowledge-links-")
        self.outside = self.scratch / "outside"
        self.outside.mkdir()
        (self.outside / "outside.py").write_text(OUTSIDE, encoding="utf-8", newline="\n")
        (self.outside / "vendored.py").write_text("def audit_only_vendored():\n    pass\n", encoding="utf-8", newline="\n")
        self.repository = fixture.Repository(at=self.scratch / "repo")
        self.repository.commit({"inside.py": "def inside():\n    return 1\n", "vendor/vendored.py": "def vendored():\n    return 2\n"}, "first")

    def commit_link(self, path, target):
        """Commit a mode 120000 entry naming the target, as a platform with symbolic links records one."""
        text = self.scratch / "link_target.txt"
        text.write_bytes(target.encode())
        blob = self.repository.git("hash-object", "-w", "--no-filters", str(text)).strip()
        self.repository.git("update-index", "--add", "--cacheinfo", f"120000,{blob},{path}")
        self.repository.git("commit", "--quiet", "-m", "link")

    def built(self):
        out = self.scratch / "out"
        report, _ = fixture.build_graph(self.repository, out)
        return report, json.loads(fixture.embedded_payload(fixture.page_path(out).read_text(encoding="utf-8")))

    def assert_nothing_outside(self, payload):
        self.assertEqual([row["id"] for row in payload["nodes"] if "audit_only" in row["id"]], [])

    def test_commit_link_metadata_is_skipped_while_a_regular_stub_is_read_without_following(self):
        self.commit_link("linked.py", TARGET)
        (self.repository.root / "linked.py").write_bytes(TARGET.encode())
        report, payload = self.built()
        gap = [{"path": "linked.py", "reason": inputs.LINK_GAP}]
        self.assertEqual([[row for row in revision["skipped_rows"] if row["path"] == "linked.py"] for revision in payload["revisions"]], [[], gap, []])
        self.assertEqual([revision["coverage"]["skipped"] for revision in payload["revisions"]], [{}, {inputs.LINK_GAP: 1}, {}])
        self.assertEqual([row["id"] for row in payload["nodes"] if row["id"].startswith("linked.py")], ["linked.py"])
        failures = payload["revisions"][-1]["failure_rows"]
        self.assertEqual([row["path"] for row in failures], ["linked.py"])
        self.assertTrue(failures[0]["error"].startswith("SyntaxError:"))
        self.assert_nothing_outside(payload)
        head = self.repository.head()
        self.assertFalse(report["snapshot"]["dirty"])
        self.assertNotEqual(report["snapshot"]["input_sha256"], inputs.commit_revision(self.repository.root, head, head[:7], None)[2]["input_sha256"])
        conn = fixture.open_store(self.scratch / "out")
        try:
            held = store.revisions(conn)
            snapshot = reads.snapshot(conn, held[-1], len(held))
            stored_failures = store.load_payload(conn)["revisions"][-1]["failure_rows"]
        finally:
            conn.close()
        self.assertEqual(snapshot["skipped"], [])
        self.assertEqual(stored_failures, failures)

    def test_a_directory_junction_is_never_followed(self):
        if sys.platform != "win32":
            self.skipTest("directory junctions exist only on Windows")
        import _winapi

        vendor = self.repository.root / "vendor"
        shutil.rmtree(vendor)
        _winapi.CreateJunction(str(self.outside), str(vendor))
        self.addCleanup(os.rmdir, vendor)
        listing = inputs.worktree_listing(self.repository.root)
        _, blobs, _, _ = inputs.worktree_revision(self.repository.root)
        self.assertEqual(listing["vendor"], inputs.LINK_MODE)
        self.assertNotIn("vendor/vendored.py", listing)
        self.assertFalse(any(path.startswith("vendor/") for path in blobs))
        self.assertEqual(inputs.Boundary(self.repository.root).gap("vendor/vendored.py"), inputs.LINK_GAP)
        self.assert_nothing_outside(self.built()[1])

    def test_a_directory_resolving_outside_the_root_is_refused(self):
        boundary = inputs.Boundary(self.repository.root)
        boundary.resolved = self.outside
        self.assertEqual((boundary.gap("vendor/vendored.py"), boundary.gap("inside.py")), (inputs.OUTSIDE_GAP, None))


class ReparseClassification(unittest.TestCase):
    def test_every_name_surrogate_is_a_link_and_no_other_reparse_point_is(self):
        def reparse(tag):
            return SimpleNamespace(st_mode=stat.S_IFREG, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT, st_reparse_tag=tag)

        symbolic, junction, deduplicated, cloud = 0xA000000C, 0xA0000003, 0x80000013, 0x9000001A
        self.assertEqual([inputs.is_link(reparse(tag)) for tag in (symbolic, junction, deduplicated, cloud)], [True, True, False, False])
        self.assertEqual((inputs.is_link(SimpleNamespace(st_mode=stat.S_IFLNK | 0o777)), inputs.is_link(SimpleNamespace(st_mode=stat.S_IFREG))), (True, False))

class InstalledSkillLink(unittest.TestCase):
    """Inspect one installed skill link without Git, scratch files, or target content acquisition."""

    def test_installed_skill_link_is_not_followed(self):
        root = Path(__file__).resolve().parents[2]
        candidates = []
        for surface in (root / ".agents" / "skills", root / ".claude" / "skills"):
            if not surface.is_dir():
                continue
            for child in sorted(surface.iterdir()):
                try:
                    details = child.lstat()
                    linked = stat.S_ISLNK(details.st_mode) or getattr(details, "st_reparse_tag", 0) in (0xA000000C, 0xA0000003)
                    if linked and child.is_dir() and (child / "SKILL.md").is_file():
                        candidates.append(child)
                except OSError:
                    continue
        if not candidates:
            self.skipTest("no available existing skill symlink or junction with SKILL.md under .agents/skills or .claude/skills")
        selected = random.choice(candidates)
        relative = selected.relative_to(root).as_posix()
        descendant = relative + "/SKILL.md"
        print(f"Existing skill link: {relative}", file=sys.stderr, flush=True)
        fields = ("st_dev", "st_ino", "st_mode", "st_size", "st_mtime_ns", "st_ctime_ns", "st_file_attributes", "st_reparse_tag")

        def metadata():
            records = (selected.lstat(), selected.stat(), (selected / "SKILL.md").stat())
            return os.readlink(selected), tuple(tuple(getattr(record, field, None) for field in fields) for record in records)

        before = metadata()
        try:
            with patch.object(Path, "read_bytes", side_effect=AssertionError("linked skill contents must not be read")) as reader:
                boundary = inputs.Boundary(root)
                self.assertEqual(boundary.gap(relative), inputs.LINK_GAP)
                self.assertEqual(boundary.gap(descendant), inputs.LINK_GAP)
                blobs, changed, gaps = inputs.collect(root, [relative, descendant], inputs.Boundary(root))
                self.assertEqual((blobs, changed, gaps), ({}, [], {relative: inputs.LINK_GAP, descendant: inputs.LINK_GAP}))
                reader.assert_not_called()
        finally:
            self.assertEqual(metadata(), before, "the installed skill link or target metadata changed")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": ["kaizen_components.graph.knowledge.inputs", "kaizen_components.graph.knowledge.project", "kaizen_components.graph.knowledge.build",
                 "kaizen_components.graph.knowledge.typescript", "kaizen_components.manage.graph_service", "kaizen_components.graph.knowledge.reads",
                 "kaizen_components.graph.knowledge.assemble", "kaizen_components.graph.knowledge.revision", "kaizen_components.graph.knowledge.store"],
}


if __name__ == "__main__":
    unittest.main()
