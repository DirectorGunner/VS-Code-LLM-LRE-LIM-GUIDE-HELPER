"""Folder graphs without Git, optional history failures, preserved stored frames and versioned source freshness.

Every write is confined to the test runner's scratch root. No repository trust, installation, live graph store or
runtime state changes. Existing skill-link boundary coverage remains in test_inputs.
"""
import copy
import hashlib
import json
import sys
import stat
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "records"))

from kaizen_components import configuration_settings, db
from kaizen_components.denials import KaizenDenied
from kaizen_components.database_lifecycle import queries_and_integrity
from kaizen_components.graph.knowledge import build, folder_inputs, history, inputs, project, reads, retained_history, store
from kaizen_components.manage import graph_service as service
from records_fixture import RecordsFixture
from tests.knowledge_graph import graph_fixture as fixture

POLICY = {"respect_gitignore": True, "excluded_names": [".git"], "excluded_paths": []}
SETTINGS = {**fixture.SETTINGS, "source_policy": POLICY}


class FolderGraphs(unittest.TestCase):
    def setUp(self):
        self.scratch = fixture.scratch(self, "knowledge-folder-")
        self.root = self.scratch / "source"
        self.root.mkdir()
        (self.root / "plain.py").write_text('def helper():\n    return 1\n\ndef caller():\n    return helper()\n', encoding="utf-8")
        self.control = RecordsFixture(queries_and_integrity, db)
        self.addCleanup(self.control.close)
        self.plane = self.scratch / "plane"
        self.declared_settings = service.configuration.settings
        patches = [patch.object(service.configuration, "settings", lambda leaf: SETTINGS)]
        patches.append(patch.dict("os.environ", fixture.declared_environment(DEVROOT=str(self.scratch)), clear=True))
        patches.append(patch.object(project, "DATA_ROOT", self.scratch / "data"))
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def execute(self, verb, **options):
        leaf = SimpleNamespace(family="manage", area="graph", verb=verb)
        return service.execute(leaf, verb, {"--repository": str(self.root), **options}, self.plane)

    def test_plain_folder_build_read_edit_reconcile_without_any_git_call(self):
        with patch.object(inputs, "git", side_effect=AssertionError("folder scanning invoked Git")), \
                patch.object(history, "git", side_effect=AssertionError("plain folder history invoked Git")):
            first = self.execute("select")
            self.assertEqual((first["state"], first["snapshot"]["head"], first["snapshot"]["dirty"]), ("built", None, None))
            self.assertEqual(first["freshness"]["state"], "fresh")
            self.assertEqual(first["build"]["history"]["capability"]["reason"], "not_repository")
            found = self.execute("search", **{"--query": "helper"})
            self.assertEqual(found["seed"]["node"]["id"], "plain.py::helper")
            self.assertNotIn("clean working tree", found["text"])
            returned = self.execute("return", **{"--id": "plain.py::helper"})
            self.assertEqual(returned["freshness"]["state"], "fresh")
            (self.root / "extra.py").write_text("def added(): pass\n", encoding="utf-8")
            self.assertEqual(self.execute("select")["freshness"]["state"], "stale")
            refreshed = self.execute("reconcile")
            self.assertEqual((len(refreshed["revisions"]), refreshed["snapshot"]["dirty"]), (1, None))
            self.assertEqual(self.execute("select")["freshness"]["state"], "fresh")

    def test_history_failures_do_not_change_folder_identity(self):
        (self.root / ".git").mkdir()
        failures = ((inputs.GitProcessFailed("git could not run: missing executable"), "git_unavailable"),
                    (inputs.GitProcessFailed("git did not finish within 1 seconds"), "timeout"),
                    (inputs.GitUnavailable("fatal: detected dubious ownership; safe.directory"), "trust_refused"),
                    (inputs.GitUnavailable("fatal: access is denied"), "access_denied"))
        identities = []
        for error, reason in failures:
            with self.subTest(reason=reason), patch.object(history, "git", side_effect=error):
                identified = project.identify(self.root)
                self.assertEqual(history.probe(self.root)["reason"], reason)
                identities.append((identified["checkout_id"], identified["project_id"]))
                built = self.execute("rebuild")
                self.assertEqual((built["snapshot"]["dirty"], built["history"]["capability"]["reason"]), (None, reason))
                self.assertEqual(self.execute("select")["freshness"]["state"], "fresh")
        self.assertEqual(len(set(identities)), 1)

    def test_default_service_build_read_and_reconcile_work_without_git(self):
        with patch.object(service.configuration, "settings", self.declared_settings), \
                patch.object(inputs, "git", side_effect=AssertionError("default folder service invoked Git")), \
                patch.object(history, "git", side_effect=AssertionError("plain folder history invoked Git")):
            first = self.execute("select")
            self.assertEqual((first["state"], first["freshness"]["state"]), ("built", "fresh"))
            self.assertEqual(first["snapshot"]["source_policy"], self.declared_settings()["source_policy"])
            found = self.execute("search", **{"--query": "helper"})
            self.assertEqual(found["seed"]["node"]["id"], "plain.py::helper")
            self.assertEqual(self.execute("return", **{"--id": "plain.py::helper"})["freshness"]["state"], "fresh")
            self.assertEqual(len(self.execute("reconcile")["revisions"]), 1)

    def test_policy_change_reports_stale_then_reconcile_applies_the_new_scope(self):
        (self.root / "hidden.py").write_text("def hidden(): pass\n", encoding="utf-8")
        values = dict(configuration_settings.snapshot())
        changed = {**values, "knowledge_graph.source_policy.excluded_paths": values["knowledge_graph.source_policy.excluded_paths"] + "hidden.py\n"}
        with patch.object(service.configuration, "settings", self.declared_settings):
            self.execute("select")
            with patch.object(configuration_settings, "snapshot", return_value=changed):
                stale = self.execute("select")["freshness"]
                self.assertEqual((stale["state"], stale["differences"], stale["policy_changed"]), ("stale", ["source_policy"], True))
                self.assertIn("reconcile", stale["required_action"])
                searched = self.execute("search", **{"--query": "hidden"})
                self.assertIn("Source policy changed:", searched["text"])
                self.execute("reconcile")
                self.assertEqual(self.execute("select")["freshness"]["state"], "fresh")
                self.assertIsNone(self.execute("search", **{"--query": "hidden"})["seed"]["node"])

    def test_source_enumeration_errors_deny_without_replacing_a_good_graph(self):
        self.execute("select")
        selected = project.select(str(self.root), self.plane)
        paths = (selected.store_path, selected.page_path)
        before = [path.read_bytes() for path in paths], db.get_setting(selected.setting)
        before_staging = sorted(path.name for path in selected.staging.iterdir())
        original_stat, original_list = inputs.os.lstat, Path.iterdir

        def missing(path, *args, **kwargs):
            if Path(path) == self.root / "plain.py":
                raise FileNotFoundError(2, "file disappeared during enumeration", str(path))
            return original_stat(path, *args, **kwargs)

        def inaccessible(path):
            if path == self.root:
                raise PermissionError(13, "directory cannot be enumerated", str(path))
            return original_list(path)

        for patcher in (patch.object(inputs.os, "lstat", missing), patch.object(Path, "iterdir", inaccessible)):
            with patcher:
                with self.assertRaises(KaizenDenied) as raised:
                    self.execute("reconcile")
                self.assertEqual(raised.exception.code, "DENIED_GRAPH_SOURCE_UNAVAILABLE")
                self.assertIn("retry", raised.exception.fields["required_action"])
                self.assertEqual(self.execute("select")["freshness"]["state"], "undetermined")
            self.assertEqual(([path.read_bytes() for path in paths], db.get_setting(selected.setting)), before)
            self.assertEqual(sorted(path.name for path in selected.staging.iterdir()), before_staging)
            authority, lock = build.acquire_lock(selected.staging)
            self.assertEqual(build.release_lock(authority, lock), [])

    def test_unstable_source_membership_preserves_store_page_and_registration(self):
        self.execute("select")
        selected = project.select(str(self.root), self.plane)
        paths = (selected.store_path, selected.page_path)
        before = [path.read_bytes() for path in paths], db.get_setting(selected.setting)
        before_staging = sorted(path.name for path in selected.staging.iterdir())
        original = inputs.collect

        def adding(root, paths, boundary):
            result = original(root, paths, boundary)
            (root / "arrived.py").write_text("def arrived(): pass\n", encoding="utf-8")
            return result

        with patch.object(inputs, "collect", adding), self.assertRaises(KaizenDenied) as raised:
            self.execute("reconcile")
        self.assertEqual(raised.exception.code, "DENIED_GRAPH_SOURCE_UNSTABLE")
        self.assertEqual(raised.exception.fields["collection"], {"consistent": False, "changed": [{"path": "arrived.py", "reason": inputs.LISTED_AFTER}]})
        self.assertIn("retry", raised.exception.fields["required_action"])
        self.assertEqual(([path.read_bytes() for path in paths], db.get_setting(selected.setting)), before)
        self.assertEqual(sorted(path.name for path in selected.staging.iterdir()), before_staging)
        authority, lock = build.acquire_lock(selected.staging)
        self.assertEqual(build.release_lock(authority, lock), [])

    def test_old_fingerprint_requires_explicit_rebuild_without_touching_store(self):
        self.execute("select")
        selected = project.select(str(self.root), self.plane)
        conn = store.open_readonly(selected.store_path)
        try:
            facts = store.build_facts(conn)
        finally:
            conn.close()
        before = selected.store_path.read_bytes()
        old = {key: value for key, value in facts.items() if key not in ("input_version", "source_sha256")}
        result = reads.freshness(self.root, old)
        self.assertEqual((result["state"], result["migration_required"]), ("undetermined", True))
        self.assertEqual(selected.store_path.read_bytes(), before)


def at_revision(data, rev):
    """Semantic historical frame, excluding positions and interval encoding which belong to the whole union."""
    nodes = {}
    for row in data["nodes"]:
        if not reads.alive(row, rev):
            continue
        text = reads.text_at(row, rev)
        nodes[row["id"]] = {key: text[key] for key in ("label", "doc", "names")}
        nodes[row["id"]]["kind"] = reads.node_brief(row, rev)["kind"]
        nodes[row["id"]]["unresolved"] = sorted(tuple(str(value) for index, value in enumerate(item) if index != 4)
                                                for item in row.get("un", []) if any(start <= rev and (end is None or rev < end) for start, end in item[4]))
    edges = {}
    for row in data["edges"]:
        if reads.alive(row, rev):
            edges[row["s"], row["t"], row["type"]] = [{key: value for key, value in item.items() if key != "i"} for item in reads.site_rows(row, rev)]
    return nodes, edges


class RetainedGitHistory(unittest.TestCase):
    def setUp(self):
        if fixture.git_executable() is None:
            self.skipTest("Git unavailable; real history transition requires Git")
        self.repository = fixture.sample_repository()
        self.addCleanup(self.repository.close)
        self.out = fixture.scratch(self, "knowledge-retained-")

    def test_git_loss_retains_exact_commit_frames_and_restoration_reconciles(self):
        first, registration = fixture.build_graph(self.repository, self.out, settings=SETTINGS)
        original = retained_history.load(fixture.store_path(self.out))
        conn = store.open_writable(fixture.store_path(self.out))
        try:
            snapshot = json.loads(conn.execute("SELECT snapshot_json FROM graph_build").fetchone()[0])
            snapshot.pop("relationship_version")
            conn.execute("UPDATE graph_build SET snapshot_json = ?", (json.dumps(snapshot),))
            conn.execute("INSERT INTO graph_edge SELECT source, target, 'depends', intervals_json, ev, st, ft, sites_json "
                         "FROM graph_edge WHERE type = 'calls' LIMIT 1")
            row = list(conn.execute(f"SELECT {', '.join(store.NODE_COLUMNS)} FROM graph_node WHERE kind = 'file' LIMIT 1").fetchone())
            row[0], row[1], row[4] = "record_fixture", "record", None
            conn.execute(f"INSERT INTO graph_node VALUES ({', '.join('?' for _ in row)})", row)
            for rev, page_text, full_text in conn.execute("SELECT rev, row_json, accounting_json FROM graph_revision").fetchall():
                page_row, full_row = json.loads(page_text), json.loads(full_text)
                for saved in (page_row, full_row):
                    saved["edges"]["depends"] = 1
                    saved["unresolved_sites"]["imports"] = 1
                full_row["sites"]["depends"] = 1
                full_row["nodes"]["record"] = 1
                full_row["unresolved_reasons"]["record_field_null"] = 1
                conn.execute("UPDATE graph_revision SET row_json = ?, accounting_json = ? WHERE rev = ?",
                             (json.dumps(page_row), json.dumps(full_row), rev))
            conn.execute("UPDATE graph_node SET unresolved_json = ? WHERE id = ?",
                         (json.dumps([["imports", "outside", "third_party", [1], [[1, None]], [], 1]]), "pkg/core.py"))
            conn.execute("UPDATE graph_node SET un_more = 7 WHERE id = 'pkg/core.py'")
        finally:
            conn.close()
        self.repository.write({"pkg/core.py": fixture.CORE.format(doc="Current content after Git becomes unavailable.")})
        with patch.object(history, "git", side_effect=inputs.GitProcessFailed("git could not run: absent")), \
                patch.object(inputs, "git", side_effect=inputs.GitProcessFailed("git could not run: absent")):
            refreshed, current_registration = fixture.build_graph(self.repository, self.out, mode="reconcile", settings=SETTINGS)
            current = retained_history.load(fixture.store_path(self.out))
            self.assertEqual(refreshed["history"]["retained"], 2)
            self.assertFalse(refreshed["history"]["refreshed"])
            self.assertEqual(current[0]["project"]["project_id"], original[0]["project"]["project_id"])
            self.assertEqual(current_registration["revisions"], registration["revisions"])
            self.assertEqual(current[1][:-1], original[1][:-1])
            self.assertEqual({edge["type"] for edge in current[0]["edges"]}, {"calls"})
            self.assertNotIn("record", {node["kind"] for node in current[0]["nodes"]})
            self.assertTrue(current[0]["snapshot"]["history"]["unresolved_omission_bound"])
            self.assertEqual(next(node for node in current[0]["nodes"] if node["id"] == "pkg/core.py")["un_more"], 7)
            for rev in (1, 2):
                self.assertEqual(at_revision(current[0], rev), at_revision(original[0], rev))
            self.assertEqual(current[0]["snapshot"]["dirty"], None)
        with patch.object(build, "git", side_effect=inputs.GitUnavailable("not a valid object")):
            missing, _ = fixture.build_graph(self.repository, self.out, mode="reconcile", settings={**SETTINGS, "history_commits": 1})
        preserved = retained_history.load(fixture.store_path(self.out))
        self.assertFalse(missing["history"]["refreshed"])
        self.assertIn("retained commit", missing["history"]["capability"]["detail"])
        self.assertEqual(preserved[1][:-1], original[1][:-1])
        for rev in (1, 2):
            self.assertEqual(at_revision(preserved[0], rev), at_revision(original[0], rev))
        recovered, _ = fixture.build_graph(self.repository, self.out, mode="reconcile", settings=SETTINGS)
        self.assertTrue(recovered["history"]["refreshed"])
        self.assertEqual(recovered["project"]["project_id"], original[0]["project"]["project_id"])
        self.assertEqual(recovered["history"]["retained"], 2)

    def test_no_commits_still_builds_current_folder(self):
        empty = fixture.Repository(at=self.out / "unborn")
        empty.write({"file.py": "def ready(): pass\n"})
        result, _ = fixture.build_graph(empty, self.out / "graph", settings=SETTINGS)
        self.assertEqual((result["history"]["capability"]["reason"], result["snapshot"]["dirty"], len(result["revisions"])), ("no_commits", None, 1))

    def test_existing_project_id_is_kept_by_explicit_versioned_migration(self):
        current = project.identify(self.repository.root)
        prior = {key: value for key, value in current.items() if key not in ("history", "identity_version", "project_id_origin")}
        prior["project_id"] = "original-history-id"
        migrated = project.retain_identity(current, prior)
        self.assertEqual((migrated["project_id"], migrated["identity_version"], migrated["retained_identity_version"]), ("original-history-id", 2, 1))
        self.assertEqual(project.retain_identity(current, {**prior, "checkout_id": "another"}), current)

    def test_version_one_store_is_readable_and_preserves_commit_identities_on_migration(self):
        fixture.build_graph(self.repository, self.out, settings=SETTINGS)
        data, accounting = copy.deepcopy(retained_history.load(fixture.store_path(self.out)))
        data["project"].pop("identity_version")
        data["project"].pop("project_id_origin")
        data["project"]["project_id"] = history.probe(self.repository.root)["project_id"]
        for key in ("input_version", "source_sha256", "source_policy", "history_status"):
            data["snapshot"].pop(key, None)
        blobs = inputs.worktree_revision(self.repository.root, source_policy=POLICY)[1]
        folder_identity = inputs.input_identity((path, inputs.blob_id(content, "sha1")) for path, content in blobs.items())
        data["snapshot"]["input_sha256"] = folder_identity
        for row in [*data["revisions"], *accounting]:
            for key in ("input_version", "source_sha256", "source_policy", "history"):
                row.pop(key, None)
            if row["kind"] == "commit":
                row["input_sha256"] = inputs.input_identity((path, blob) for path, mode, blob in inputs.commit_entries(self.repository.root, row["sha"])
                                                          if inputs.included(path) and mode != inputs.LINK_MODE)
            else:
                row["input_sha256"] = folder_identity
        candidate = self.out / "version_one.db"
        store.write_candidate(candidate, data, accounting)
        candidate.replace(fixture.store_path(self.out))
        conn = fixture.open_store(self.out)
        try:
            facts = store.build_facts(conn)
            with patch.object(inputs, "git", side_effect=AssertionError("old fingerprint should not need Git")):
                self.assertTrue(reads.freshness(self.repository.root, facts)["migration_required"])
                self.assertEqual(reads.retrieve(conn, self.repository.root, fixture.SETTINGS, "pkg/core.py::helper", revision=1)["node"]["text"]["doc"], fixture.HELPER_ONE)
        finally:
            conn.close()
        with patch.object(history, "git", side_effect=inputs.GitProcessFailed("git could not run: absent")), \
                patch.object(inputs, "git", side_effect=inputs.GitProcessFailed("git could not run: absent")):
            result, registration = fixture.build_graph(self.repository, self.out, mode="reconcile", settings=SETTINGS)
        migrated = retained_history.load(fixture.store_path(self.out))
        self.assertEqual(migrated[1][:-1], accounting[:-1])
        self.assertEqual((result["project"]["project_id"], registration["project"]["retained_identity_version"]), (data["project"]["project_id"], 1))
        self.assertEqual(migrated[0]["snapshot"]["input_version"], 2)

    def test_regular_index_link_stub_is_file_content_and_never_a_traversal_instruction(self):
        target = self.out / "external.py"
        target.write_text("def external_sentinel(): pass\n", encoding="utf-8")
        stub = self.repository.root / "linked.py"
        content = target.as_posix().encode("utf-8")
        stub.write_bytes(content)
        blob = self.repository.git("hash-object", "-w", "--no-filters", str(stub)).strip()
        self.repository.git("update-index", "--add", "--cacheinfo", f"120000,{blob},linked.py")
        self.repository.git("commit", "--quiet", "-m", "link metadata")
        head = self.repository.head()
        committed = inputs.commit_revision(self.repository.root, head, head[:7], None)
        self.assertEqual(committed[3]["linked.py"], inputs.LINK_GAP)
        self.assertNotIn("linked.py", committed[1])
        original_read = Path.read_bytes

        def read(path):
            self.assertNotEqual(path, target, "link-stub text was followed as a path")
            return original_read(path)

        with patch.object(inputs, "git", side_effect=AssertionError("filesystem scanning called Git")), \
                patch.object(history, "probe", return_value=history.absent("git_unavailable", "Git stopped")), patch.object(Path, "read_bytes", read):
            listing = folder_inputs.listing(self.repository.root, POLICY)
            paths, blobs, identity, gaps = inputs.worktree_revision(self.repository.root, source_policy=POLICY)
        self.assertIsNone(listing["linked.py"])
        self.assertIn("linked.py", paths)
        self.assertEqual(blobs["linked.py"], content)
        self.assertNotIn("linked.py", gaps)
        self.assertIsNone(identity["dirty"])


class ExplicitFolderPolicy(unittest.TestCase):
    def setUp(self):
        self.root = fixture.scratch(self, "knowledge-enumeration-")

    def write(self, files):
        for relative, body in files.items():
            path = self.root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")

    def test_ignore_anchoring_negation_nested_rules_and_double_star(self):
        self.write({".gitignore": "/root.py\n*.tmp\ncache/\n!cache/keep.py\n**/gone.py\ninside/**/omit.py\n!keep.tmp\n",
                    "root.py": "", "nested/root.py": "", "nested/.gitignore": "local.py\n!keep.tmp\n",
                    "nested/local.py": "", "keep.tmp": "", "nested/keep.tmp": "", "nested/discard.tmp": "",
                    "cache/keep.py": "", "gone.py": "", "nested/gone.py": "", "inside/omit.py": "",
                    "inside/deep/omit.py": "", "inside/deep/keep.py": ""})
        result = folder_inputs.listing(self.root, POLICY)
        self.assertEqual(set(result), {".gitignore", "nested/.gitignore", "nested/root.py", "keep.tmp", "nested/keep.tmp", "inside/deep/keep.py"})

    def test_explicit_policy_paths_and_names_work_without_ignore_files(self):
        self.write({"generated/a.py": "", "generated2/keep.py": "", "nested/.git/metadata.py": "", "source/a.py": ""})
        policy = {"respect_gitignore": False, "excluded_names": [".git"], "excluded_paths": ["generated"]}
        with patch.object(folder_inputs, "ignore_rules", side_effect=AssertionError("disabled ignore files were read")):
            result = folder_inputs.listing(self.root, policy)
        self.assertEqual(set(result), {"generated2/keep.py", "source/a.py"})

    def test_escaped_markers_and_spaces_are_literal_patterns(self):
        self.write({".gitignore": "\\#private.py\n\\!private.py\nspace\\ \nordinary.py   \n",
                    "#private.py": "", "!private.py": "", "ordinary.py": "", "kept.py": ""})
        self.assertEqual(set(folder_inputs.listing(self.root, POLICY)), {".gitignore", "kept.py"})
        rules = folder_inputs.ignore_rules(self.root, "")
        self.assertTrue(folder_inputs.ignored("space ", False, rules))
        self.assertFalse(folder_inputs.ignored("space", False, rules))

    def test_source_identity_changes_for_unsupported_file_presence(self):
        self.write({"source.py": "def source(): pass\n"})
        first = inputs.worktree_identity(self.root, source_policy=POLICY)
        self.write({"opaque.custom": "not analyzed"})
        second = inputs.worktree_identity(self.root, source_policy=POLICY)
        self.assertEqual(first["input_sha256"], second["input_sha256"])
        self.assertNotEqual(first["source_sha256"], second["source_sha256"])

    def test_ignore_selection_matches_git_on_an_untracked_explicit_fixture(self):
        if fixture.git_executable() is None:
            self.skipTest("Git unavailable; independent ignore oracle cannot run")
        repository = fixture.Repository(at=self.root / "oracle")
        patterns = ("/top.py\n*.tmp\n!keep.tmp\nfolder/\n!folder/keep.py\na/**/gone.py\npart*name.py\n"
                    "[0-9].py\n[[:digit:]]file.py\n[z-a].py\n\\#hide.py\n\\!hide.py\nonlydir/\n")
        files = {".gitignore": patterns, "top.py": "", "nested/top.py": "", "drop.tmp": "", "keep.tmp": "",
                 "nested/drop.tmp": "", "nested/keep.tmp": "", "folder/keep.py": "", "a/gone.py": "",
                 "a/b/gone.py": "", "a/kept.py": "", "partname.py": "", "part/name.py": "", "7.py": "",
                 "7file.py": "", "afile.py": "", "a.py": "", "z.py": "", "#hide.py": "", "!hide.py": "",
                 "onlydir": "", "nested/onlydir/hidden.py": "", "nested/.gitignore": "top.py\n!drop.tmp\n"}
        repository.write(files)
        expected = set(inputs.git(["ls-files", "--others", "--exclude-standard", "-z"], repository.root).decode().split("\0")) - {""}
        actual = set(folder_inputs.listing(repository.root, POLICY))
        self.assertEqual(actual, expected)

    def test_link_metadata_blocks_ignore_reads_and_directory_traversal(self):
        self.write({".gitignore": "*.py\n", "linked/hidden.py": "def outside(): pass\n", "kept.py": ""})
        original_stat, original_read, original_list = folder_inputs.os.lstat, Path.read_text, Path.iterdir
        targets = {self.root / ".gitignore", self.root / "linked"}

        def lstat(path, *args, **kwargs):
            if Path(path) in targets:
                return SimpleNamespace(st_mode=stat.S_IFLNK)
            return original_stat(path, *args, **kwargs)

        def read(path, *args, **kwargs):
            self.assertNotIn(path, targets, "scanner followed linked ignore metadata")
            return original_read(path, *args, **kwargs)

        def listing(path):
            self.assertNotIn(path, targets, "scanner traversed a linked directory")
            return original_list(path)

        with patch.object(folder_inputs.os, "lstat", lstat), patch.object(Path, "read_text", read), patch.object(Path, "iterdir", listing):
            result = folder_inputs.listing(self.root, POLICY)
        self.assertEqual(result, {".gitignore": inputs.LINK_MODE, "kept.py": None, "linked": inputs.LINK_MODE})

    def test_individual_wildcards_and_character_classes_match_git(self):
        if fixture.git_executable() is None:
            self.skipTest("Git unavailable; independent pattern oracle cannot run")
        repository = fixture.Repository(at=self.root / "patterns")
        names = ("a.py", "b.py", "z.py", "-.py", "].py", "[.py", "7.py", "A.py", "q.py", "!.py", "^.py", "name.py", "nested/name.py")
        repository.write({name: "" for name in names})
        for pattern in ("[a-z].py", "[z-a].py", "[!a].py", "[^a].py", r"[a\-z].py", r"[\]].py", "[[]*.py",
                        "[[:digit:]].py", "[[:upper:]].py", "[[:punct:]].py", "n?me.py", "n*me.py", "**/name.py", "*.py"):
            with self.subTest(pattern=pattern):
                repository.write({".gitignore": pattern + "\n"})
                expected = set(inputs.git(["ls-files", "--others", "--exclude-standard", "-z"], repository.root).decode().split("\0")) - {""}
                self.assertEqual(set(folder_inputs.listing(repository.root, POLICY)), expected)

    def test_tracked_exclusions_do_not_become_false_deletions(self):
        if fixture.git_executable() is None:
            self.skipTest("Git unavailable; tracked status comparison requires Git")
        for respect in (False, True):
            with self.subTest(respect_gitignore=respect):
                repository = fixture.Repository(at=self.root / str(respect))
                repository.commit({"keep.py": "keep = 1\n", "ignored.py": "ignored = 1\n", "generated/output.py": "generated = 1\n",
                                   "cache/cached.py": "cached = 1\n", "deleted.py": "delete = 1\n", "removed/child.py": "child = 1\n"}, "files")
                repository.commit({".gitignore": "ignored.py\n"}, "ignore policy")
                policy = {"respect_gitignore": respect, "excluded_names": [".git", "cache"], "excluded_paths": ["generated"]}
                first = inputs.worktree_identity(repository.root, source_policy=policy)
                self.assertEqual((first["dirty"], first["status_rows"]), (False, 0))
                repository.write({"ignored.py": "ignored = 2\n", "generated/output.py": "generated = 2\n", "cache/cached.py": "cached = 2\n"})
                edited = inputs.worktree_identity(repository.root, source_policy=policy)
                expected = [] if respect else ["M ignored.py"]
                self.assertEqual(edited["status_rows"], len(expected))
                self.assertEqual(edited["status_sha256"], hashlib.sha256("\n".join(expected).encode()).hexdigest())
                if respect:
                    self.assertEqual((edited["source_sha256"], edited["input_sha256"]), (first["source_sha256"], first["input_sha256"]))
                repository.remove(["deleted.py", "removed/child.py"])
                (repository.root / "removed").rmdir()
                deleted = inputs.worktree_identity(repository.root, source_policy=policy)
                expected = sorted([*expected, "D deleted.py", "D removed/child.py"], key=lambda row: row[2:])
                self.assertEqual((deleted["dirty"], deleted["status_rows"]), (True, len(expected)))
                self.assertEqual(deleted["status_sha256"], hashlib.sha256("\n".join(expected).encode()).hexdigest())


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": ["kaizen_components.graph.knowledge.history", "kaizen_components.graph.knowledge.retained_history",
                 "kaizen_components.graph.knowledge.project", "kaizen_components.graph.knowledge.inputs", "kaizen_components.graph.knowledge.reads",
                 "kaizen_components.graph.knowledge.folder_inputs"],
}


if __name__ == "__main__":
    unittest.main()
