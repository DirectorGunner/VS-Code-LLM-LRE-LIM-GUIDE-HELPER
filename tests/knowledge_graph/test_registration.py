"""The manage graph verbs over an in-memory control database and scratch checkouts, with the selected project's code
folder and Kaizen folder scratch folders too, so no graph reaches a real data root: an unregistered checkout denies by
name and points at select, select builds a missing graph and then loads it, every answer names the project, search and
return read the selected checkout's own store with --repository, two checkouts keep separate stores, pages and
registrations under one chooser, a publication failure names its files tool-root-relative, the selected project's own
folder keeps its store at db/graph/knowledge.db in the selected Kaizen folder and another folder's checkout at
db/graph/<checkout id>/knowledge.db there, with no Kaizen folder made for that folder, a chooser failure after
publication is reported in the OK answer, the harness entry passes its source root, and every flag denial is typed.
Select restores a missing or mismatched page from the verified store in the same call, validates a registration without
a page digest through the embedded payload, and refuses a store or registration of another checkout or build by the
checks it fails, as search and return do. A path holding a space is one quoted word in every suggested command, a
checkout on another volume, as simulated, is built, registered, loaded and read under DEVROOT, and a checkout under a
declared model root, which serves model use only, is refused. Plain folders' pages land under graph/knowledge in the
selected Kaizen folder, whose one chooser lists each of them, the folders themselves gain nothing, and two folders of
the same name keep separate graphs there."""
import hashlib
import json
import os
import shlex
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "records"))

from kaizen_components import db, paths  # noqa: E402
from kaizen_components.database_lifecycle import queries_and_integrity  # noqa: E402
from kaizen_components.denials import KaizenDenied  # noqa: E402
from kaizen_components.graph.knowledge import build
from kaizen_components.graph.knowledge import project
from kaizen_components.graph.knowledge import publish, store
from kaizen_components.manage import graph_service as service  # noqa: E402
from kaizen_components.manage import service as manage_service  # noqa: E402
from records_fixture import RecordsFixture  # noqa: E402
from tests.knowledge_graph import graph_fixture as fixture  # noqa: E402
from tests.knowledge_graph.registration_support import (  # noqa: E402
    REBUILD, RETURN, SEARCH, SELECT, IdentifierResolution, selected_project, sha256_of,
)


class Registration(unittest.TestCase):
    def setUp(self):
        if fixture.git_executable() is None:
            self.skipTest("git is unavailable, so no scratch repository can be built")
        self.control = RecordsFixture(queries_and_integrity, db)
        self.addCleanup(self.control.close)
        self.plane = fixture.scratch(self, "knowledge-plane-")
        with patch.object(tempfile, "tempdir", str(self.plane)):
            self.repository = fixture.sample_repository()
        self.addCleanup(self.repository.close)
        self.source, self.data = selected_project(self, self.plane)
        patcher = patch.dict(os.environ, fixture.declared_environment(DEVROOT=str(self.plane)), clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch.object(service.configuration, "settings", lambda leaf: fixture.SETTINGS)
        patcher.start()
        self.addCleanup(patcher.stop)

    def denial(self, call, *arguments):
        with self.assertRaises(KaizenDenied) as raised:
            call(*arguments)
        return raised.exception

    def execute(self, leaf, options, active=None):
        return service.execute(leaf, leaf.verb, options, active if active is not None else self.plane)

    def artifacts(self, *checkout_ids):
        """Every checkout's registration text and the digests of its store and page, so a comparison proves nothing moved."""
        found = []
        for checkout_id in checkout_ids:
            registration = db.get_setting(project.SETTING_PREFIX + checkout_id)
            store_file = self.data / "db" / "graph" / checkout_id / project.STORE_NAME
            page_file = self.data / "graph" / "knowledge" / checkout_id / project.PAGE_NAME
            found.append((registration, hashlib.sha256(store_file.read_bytes()).hexdigest(), hashlib.sha256(page_file.read_bytes()).hexdigest()))
        return found

    def test_an_unregistered_checkout_denies_and_names_select(self):
        absent = self.denial(self.execute, SEARCH, {"--repository": str(self.repository.root), "--query": "gamma"})
        self.assertEqual((absent.code, absent.exit_code, absent.fields["reason"]), ("DENIED_GRAPH_STORE_ABSENT", 2, "no registration for this checkout"))
        self.assertEqual(absent.fields["project"]["selection"], "explicit")
        self.assertEqual(absent.fields["required_action"], f"run `manage graph select --repository {project.command_word(self.repository.root.resolve())}` to build this checkout's graph")
        self.assertEqual(self.denial(self.execute, RETURN, {"--repository": str(self.repository.root), "--id": "pkg/core.py"}).code, "DENIED_GRAPH_STORE_ABSENT")
        self.assertEqual(self.denial(self.execute, SEARCH, {"--repository": str(self.plane / "absent"), "--query": "x"}).code, "DENIED_GRAPH_PROJECT_INVALID")

    def test_select_builds_a_missing_graph_then_loads_it_and_reads_follow(self):
        options = {"--repository": str(self.repository.root)}
        built = self.execute(SELECT, options)
        selected = project.select(str(self.repository.root), self.plane)
        registration = json.loads(db.get_setting(selected.setting))
        self.assertEqual((built["status"], built["state"], built["project"]["selection"], built["project"]["checkout_id"]), ("OK", "built", "explicit", selected.checkout_id))
        self.assertEqual((built["store"]["path"], built["page"]), (registration["store_path"], registration["page_path"]))
        self.assertEqual((registration["project"], registration["revisions"]), (selected.identity, 3))
        self.assertEqual((built["freshness"]["state"], built["snapshot"]["revisions"], built["snapshot"]["project"]), ("fresh", 3, selected.identity))
        self.assertEqual(built["refresh"], f"kaizen.py manage graph reconcile --repository {project.command_word(selected.root)}")
        self.assertEqual((built["snapshot"]["coverage"]["semantic"], built["snapshot"]["typescript"]["configurations"]), ({"python": 7}, []))
        self.assertEqual(built["freshness"]["compared"], ["source_sha256", "input_sha256", "source_policy"])
        self.assertTrue(selected.store_path.is_file() and selected.page_path.is_file())
        chooser = selected.chooser_path.read_text(encoding="utf-8")
        self.assertIn(f'href="{selected.checkout_id}/knowledge_graph.html"', chooser)
        self.assertEqual(built["chooser"], paths.stored_path(selected.chooser_path))
        store_bytes = selected.store_path.read_bytes()
        loaded = self.execute(SELECT, options)
        self.assertEqual((loaded["state"], "build" in loaded, selected.store_path.read_bytes() == store_bytes), ("loaded", False, True))
        answer = self.execute(SEARCH, {**options, "--query": "gamma", "--mode": "impact", "--limit": "5"})
        self.assertEqual((answer["status"], answer["kind"], answer["seed"]["rule"], answer["project"], answer["store"]["path"]),
                         ("OK", "search", "unique label", selected.facts(), registration["store_path"]))
        self.assertEqual((answer["freshness"]["state"], answer["snapshot"]["head"], answer["snapshot"]["project"]["checkout_id"]), ("fresh", self.repository.head(), selected.checkout_id))
        self.assertTrue(answer["text"].startswith(f"Project: {selected.identity['name']} · {selected.identity['root']} · main worktree · checkout {selected.checkout_id}"))
        returned = self.execute(RETURN, {**options, "--id": "pkg/core.py::helper", "--revision": "1"})
        self.assertEqual((returned["status"], returned["node"]["text"]["doc"], returned["snapshot"]["revision"]["rev"], returned["project"]["name"]),
                         ("OK", fixture.HELPER_ONE, 1, selected.identity["name"]))
        self.repository.write({"pkg/core.py": fixture.CORE.format(doc="Edited.")})
        stale = self.execute(SELECT, options)
        self.assertEqual((stale["state"], stale["freshness"]["state"], "input_sha256" in stale["freshness"]["differences"]), ("loaded", "stale", True))

    def orphan(self, checkout_id="0123456789abcdef"):
        """An unregistered checkout's store, page and staging folders, the staging folder holding its lock and a candidate."""
        folders = (self.data / "db" / "graph" / checkout_id, self.data / "graph" / "knowledge" / checkout_id,
                   self.data / "runtime" / "graph" / "knowledge" / checkout_id)
        for folder, name, content in zip(folders, (project.STORE_NAME, project.PAGE_NAME, build.LOCK_NAME), (b"store", b"page", b"\0")):
            folder.mkdir(parents=True)
            (folder / name).write_bytes(content)
        (folders[2] / build.CANDIDATE_NAME).write_bytes(b"candidate")
        return folders

    def test_select_removes_unregistered_checkout_folders_and_keeps_registered_ones(self):
        options = {"--repository": str(self.repository.root)}
        self.execute(SELECT, options)
        folders = self.orphan()
        stray = self.data / "runtime" / "graph" / "knowledge" / build.LOCK_NAME
        stray.write_bytes(b"\0")
        selected = project.select(str(self.repository.root), self.plane)
        before = self.artifacts(selected.checkout_id)
        loaded = self.execute(SELECT, options)
        self.assertEqual(loaded["orphans"], {"removed": [project.shown(path) for path in (*folders, stray)], "kept": []})
        self.assertFalse(any(path.exists() for path in (*folders, stray)))
        self.assertEqual(self.artifacts(selected.checkout_id), before)
        self.assertEqual(self.execute(SELECT, options)["orphans"], {"removed": [], "kept": []})

    def test_a_held_build_lock_keeps_an_unregistered_checkout_until_released(self):
        options = {"--repository": str(self.repository.root)}
        self.execute(SELECT, options)
        folders = self.orphan()
        authority, lock = build.acquire_lock(folders[2])
        try:
            kept = self.execute(SELECT, options)["orphans"]
        finally:
            build.release_lock(authority, lock)
        self.assertEqual(kept, {"removed": [], "kept": [{"path": project.shown(folders[2]), "reason": "DENIED_GRAPH_BUILD_RUNNING"}]})
        self.assertTrue(all(folder.is_dir() for folder in folders))
        self.assertEqual(self.execute(SELECT, options)["orphans"]["removed"], [project.shown(folder) for folder in folders])
        self.assertFalse(any(folder.exists() for folder in folders))

    def test_source_build_does_not_open_control_records(self):
        selected = project.select(str(self.repository.root), self.plane)
        with patch.object(db, "connect_readonly", side_effect=AssertionError("source graphs do not read control records")):
            result = service.derive("reconcile", fixture.SETTINGS, selected, self.repository.root)
        self.assertEqual((result["status"], result["mode"], result["project"]), ("OK", "reconcile", selected.facts()))

    def test_relationship_contract_blocks_reads_restore_and_chooser_until_reconcile(self):
        options = {"--repository": str(self.repository.root)}
        self.execute(SELECT, options)
        selected = project.select(str(self.repository.root), self.plane)
        registration = json.loads(db.get_setting(selected.setting))
        conn = store.open_writable(selected.store_path)
        try:
            snapshot = json.loads(conn.execute("SELECT snapshot_json FROM graph_build").fetchone()[0])
            snapshot.pop("relationship_version")
            conn.execute("UPDATE graph_build SET snapshot_json = ?", (json.dumps(snapshot),))
        finally:
            conn.close()
        registration.pop("relationship_version")
        registration["store_sha256"] = sha256_of(selected.store_path)
        db.set_setting(selected.setting, json.dumps(registration))
        selected.page_path.unlink()
        before = (selected.store_path.read_bytes(), db.get_setting(selected.setting))
        for leaf, extra in ((SELECT, {}), (SEARCH, {"--query": "helper"}), (RETURN, {"--id": "pkg/core.py"})):
            with self.subTest(verb=leaf.verb):
                denied = self.denial(self.execute, leaf, {**options, **extra})
                self.assertEqual((denied.code, denied.fields["failed"]), ("DENIED_GRAPH_INCOMPLETE", ["relationship contract"]))
                self.assertIn("manage graph reconcile", denied.fields["required_action"])
        self.assertFalse(selected.page_path.exists())
        self.assertEqual((selected.store_path.read_bytes(), db.get_setting(selected.setting)), before)
        self.assertNotIn("<a ", service.chooser.render([registration]))
        with self.assertRaises(store.ContractMismatch):
            conn = store.open_readonly(selected.store_path)
            try:
                service.reads.retrieve(conn, selected.root, fixture.SETTINGS, "pkg/core.py")
            finally:
                conn.close()
        service.derive("reconcile", fixture.SETTINGS, selected, self.plane)
        self.assertEqual(self.execute(RETURN, {**options, "--id": "pkg/core.py"})["status"], "OK")
        self.assertTrue(selected.page_path.is_file())

    def test_two_checkouts_keep_separate_graphs(self):
        other = fixture.Repository(at=self.plane / "other")
        self.addCleanup(other.close)
        other.commit({"pkg/core.py": "def helper():\n    return 2\n", "pkg/use.py": "from pkg.core import helper\n\n\ndef run():\n    return helper()\n"}, "first")
        first = self.execute(SELECT, {"--repository": str(self.repository.root)})
        second = self.execute(SELECT, {"--repository": str(other.root)})
        self.assertEqual((first["project"]["name"], second["project"]["name"]), (self.repository.root.name, "other"))
        self.assertNotEqual(first["project"]["checkout_id"], second["project"]["checkout_id"])
        self.assertNotEqual(first["store"]["path"], second["store"]["path"])
        registrations = service.registrations()
        self.assertEqual(sorted(entry["project"]["checkout_id"] for entry in registrations), sorted((first["project"]["checkout_id"], second["project"]["checkout_id"])))
        ours = self.execute(SEARCH, {"--repository": str(self.repository.root), "--id": "pkg/core.py::gamma"})
        theirs = self.denial(self.execute, SEARCH, {"--repository": str(other.root), "--id": "pkg/core.py::gamma"})
        self.assertEqual((ours["seed"]["node"]["id"], theirs.code, theirs.fields["project"]["checkout_id"]), ("pkg/core.py::gamma", "DENIED_RECORD_NOT_FOUND", second["project"]["checkout_id"]))
        chooser = project.select(str(self.repository.root), self.plane).chooser_path.read_text(encoding="utf-8")
        self.assertEqual(chooser.count("/knowledge_graph.html"), 2)
        for answer in (first, second):
            self.assertIn(f'href="{answer["project"]["checkout_id"]}/knowledge_graph.html"', chooser)

    def test_a_failed_update_of_one_checkout_leaves_both_graphs_and_registrations(self):
        other = fixture.Repository(at=self.plane / "other")
        self.addCleanup(other.close)
        other.commit({"pkg/core.py": "def helper():\n    return 2\n"}, "first")
        first = self.execute(SELECT, {"--repository": str(self.repository.root)})
        second = self.execute(SELECT, {"--repository": str(other.root)})
        before = self.artifacts(first["project"]["checkout_id"], second["project"]["checkout_id"])
        self.repository.commit({"pkg/core.py": fixture.CORE.format(doc="Third helper text.") + "\n\ndef added():\n    return helper()\n"}, "third")

        def failing_render(data, out_path):
            raise RuntimeError("injected rendering failure")

        with patch.object(service.page, "render_page", failing_render):
            denial = self.denial(self.execute, REBUILD, {"--repository": str(self.repository.root)})
        self.assertEqual((denial.code, denial.fields["step"], denial.fields["outcome"], denial.fields["project"]["checkout_id"]),
                         ("DENIED_GRAPH_PUBLICATION_FAILED", "page rendering", "no live artifact was touched", first["project"]["checkout_id"]))
        self.assertEqual((denial.fields["reason"], denial.fields["required_action"]),
                         ("RuntimeError: injected rendering failure", f"resolve the named failure and run `manage graph rebuild --repository {project.command_word(self.repository.root.resolve())}` again"))
        self.assertEqual(self.artifacts(first["project"]["checkout_id"], second["project"]["checkout_id"]), before)
        ours = self.execute(SELECT, {"--repository": str(self.repository.root)})
        theirs = self.execute(SELECT, {"--repository": str(other.root)})
        self.assertEqual((ours["state"], ours["snapshot"]["head"], ours["freshness"]["state"]), ("loaded", first["snapshot"]["head"], "stale"))
        self.assertEqual((theirs["state"], theirs["snapshot"]["head"], theirs["freshness"]["state"]), ("loaded", second["snapshot"]["head"], "fresh"))
        self.assertEqual(self.artifacts(first["project"]["checkout_id"], second["project"]["checkout_id"]), before)

    def test_a_page_replacement_failure_names_its_files_by_their_shown_form(self):
        """A page rename refused with the file names the operating system reports denies as a publication failure at page
        replacement whose reason, cut at its length bound, names the staged candidate and the live page tool-root-relative,
        with the earlier store restored, the earlier page untouched and no absolute path in the reason or the outcome."""
        first = self.execute(SELECT, {"--repository": str(self.repository.root)})
        selected = project.select(str(self.repository.root), self.plane)
        before = self.artifacts(first["project"]["checkout_id"])
        original = publish.os.replace

        def replace(source, target):
            if Path(target) == selected.page_path:
                raise PermissionError(13, "Access is denied", str(source), None, str(target))
            return original(source, target)

        with patch.object(publish.os, "replace", replace):
            denial = self.denial(self.execute, REBUILD, {"--repository": str(self.repository.root)})
        candidate = selected.staging / build.PAGE_CANDIDATE_NAME
        self.assertEqual((denial.code, denial.fields["step"], denial.fields["outcome"], denial.fields["consistent"], denial.fields["recovery"]),
                         ("DENIED_GRAPH_PUBLICATION_FAILED", "page replacement", "the store is restored and checked; the registration was not written", True, []))
        reason = f"PermissionError: [Errno 13] Access is denied: {project.shown(candidate)} -> {project.shown(selected.page_path)}"
        self.assertEqual(denial.fields["reason"], reason[:project.ERROR_TEXT])
        for text in (denial.fields["reason"], denial.fields["outcome"]):
            self.assertFalse(str(project.TOOL_ROOT) in text or project.TOOL_ROOT.as_posix() in text, text)
        self.assertEqual(self.artifacts(first["project"]["checkout_id"]), before)

    def test_select_restores_a_missing_page_from_the_verified_store(self):
        """Select over a registered graph whose page was moved aside renders the page again from the verified store in
        the same call: the state says so, the page is the bytes the build published, the registration is unchanged, the
        moved file is untouched and staging and recovery hold nothing more; the next select loads. A registration naming
        the page at an earlier viewer location is served the same way without a rebuild: the page is rendered again under
        the checkout's viewer root, registered there and listed by its chooser, and the earlier file is left untouched."""
        options = {"--repository": str(self.repository.root)}
        self.execute(SELECT, options)
        selected = project.select(str(self.repository.root), self.plane)
        registration, published = db.get_setting(selected.setting), selected.page_path.read_bytes()
        aside = selected.page_path.with_name("moved_aside.html")
        selected.page_path.rename(aside)
        restored = self.execute(SELECT, options)
        self.assertEqual((restored["status"], restored["state"], restored["page"], restored["failures_after_publication"]),
                         ("OK", "page restored", json.loads(registration)["page_path"], []))
        self.assertEqual((selected.page_path.read_bytes(), aside.read_bytes(), db.get_setting(selected.setting)), (published, published, registration))
        self.assertEqual(([entry.name for entry in selected.staging.iterdir()], (selected.store_path.parent / publish.RECOVERY_DIR).exists()), ([build.LOCK_NAME], False))
        self.assertEqual(self.execute(SELECT, options)["state"], "loaded")

        store_digest = sha256_of(selected.store_path)
        earlier = self.plane / "earlier_viewer" / selected.checkout_id / project.PAGE_NAME
        earlier.parent.mkdir(parents=True)
        selected.page_path.rename(earlier)
        db.set_setting(selected.setting, json.dumps({**json.loads(registration), "page_path": paths.stored_path(earlier)}, ensure_ascii=True, sort_keys=True))
        with patch.object(build, "run", side_effect=AssertionError("page relocation must not rebuild")):
            restored = self.execute(SELECT, options)
        self.assertEqual((restored["state"], restored["page"], json.loads(db.get_setting(selected.setting))),
                         ("page restored", paths.stored_path(selected.page_path), json.loads(registration)))
        self.assertEqual((sha256_of(selected.store_path), selected.page_path.read_bytes(), earlier.read_bytes()), (store_digest, published, published))
        self.assertIn(f'href="{selected.checkout_id}/{project.PAGE_NAME}"', selected.chooser_path.read_text(encoding="utf-8"))
        self.assertEqual(self.execute(SELECT, options)["state"], "loaded")

    def test_a_registration_store_or_page_of_another_checkout_or_build_is_refused_by_name(self):
        """Two checkouts' graphs: our page replaced by theirs is restored from our store; our store replaced by theirs or
        by an earlier build of ours, and our registration replaced by theirs, are each refused by select, search and
        return, naming the failed checks and the rebuild command, with select alone hashing the store; with ours put
        back, select loads, and their graph is never touched."""
        other = fixture.Repository(at=self.plane / "other")
        self.addCleanup(other.close)
        other.commit({"pkg/core.py": "def helper():\n    return 2\n"}, "first")
        ours, theirs = (project.select(str(root), self.plane) for root in (self.repository.root, other.root))
        options = {"--repository": str(self.repository.root)}
        self.execute(SELECT, options)
        earlier = ours.store_path.read_bytes()
        self.repository.commit({"pkg/core.py": fixture.CORE.format(doc="Third helper text.")}, "third")
        self.execute(REBUILD, options)
        self.execute(SELECT, {"--repository": str(other.root)})
        mine, before = ours.store_path.read_bytes(), self.artifacts(ours.checkout_id, theirs.checkout_id)
        ours.page_path.write_bytes(theirs.page_path.read_bytes())
        self.assertEqual(self.execute(SELECT, options)["state"], "page restored")
        self.assertEqual(self.artifacts(ours.checkout_id, theirs.checkout_id), before)
        swaps = (("their store", lambda: ours.store_path.write_bytes(theirs.store_path.read_bytes()), lambda: ours.store_path.write_bytes(mine),
                  ["store project", "store build"]),
                 ("our earlier store", lambda: ours.store_path.write_bytes(earlier), lambda: ours.store_path.write_bytes(mine), ["store build"]),
                 ("their registration", lambda: db.set_setting(ours.setting, db.get_setting(theirs.setting)), lambda: db.set_setting(ours.setting, before[0][0]),
                  ["registration checkout", "registration paths", "store project", "store build"]))
        for label, swap, undo, failed in swaps:
            with self.subTest(swap=label):
                swap()
                try:
                    for leaf, extra in ((SELECT, {}), (SEARCH, {"--query": "helper"}), (RETURN, {"--id": "pkg/core.py"})):
                        denial = self.denial(self.execute, leaf, {**options, **extra})
                        self.assertEqual((denial.code, denial.exit_code, denial.fields["leaf"], denial.fields["failed"]),
                                         ("DENIED_GRAPH_INCOMPLETE", 2, service.leaf_name(leaf), failed + (["store digest"] if leaf is SELECT else [])))
                        self.assertEqual(denial.fields["required_action"], f"run `manage graph rebuild --repository {project.command_word(ours.root)}` to rebuild this checkout's graph")
                finally:
                    undo()
        self.assertEqual(self.execute(SELECT, options)["state"], "loaded")
        self.assertEqual(self.artifacts(ours.checkout_id, theirs.checkout_id), before)

    def test_a_registration_without_a_page_digest_is_validated_through_the_embedded_payload(self):
        """A registration written before page digests were registered loads while the page embeds the store's payload; a
        page embedding another payload is rendered again from the store, and the registration then carries its digest."""
        options = {"--repository": str(self.repository.root)}
        self.execute(SELECT, options)
        selected = project.select(str(self.repository.root), self.plane)
        registration = json.loads(db.get_setting(selected.setting))
        page_sha256 = registration.pop("page_sha256")
        db.set_setting(selected.setting, json.dumps(registration, ensure_ascii=True, sort_keys=True))
        self.assertEqual(self.execute(SELECT, options)["state"], "loaded")
        published = selected.page_path.read_bytes()
        self.assertIn(b'"built":"', published)
        selected.page_path.write_bytes(published.replace(b'"built":"', b'"built":"1'))
        restored = self.execute(SELECT, options)
        self.assertEqual((restored["state"], selected.page_path.read_bytes(), json.loads(db.get_setting(selected.setting))), ("page restored", published,
                         {**registration, "page_sha256": page_sha256}))

    def test_a_failed_page_restore_touches_nothing_and_names_its_step(self):
        options = {"--repository": str(self.repository.root)}
        self.execute(SELECT, options)
        selected = project.select(str(self.repository.root), self.plane)
        registration, store_sha256 = db.get_setting(selected.setting), sha256_of(selected.store_path)
        selected.page_path.unlink()

        def failing_render(data, out_path):
            raise RuntimeError("injected rendering failure")

        with patch.object(service.page, "render_page", failing_render):
            denial = self.denial(self.execute, SELECT, options)
        self.assertEqual((denial.code, denial.fields["step"], denial.fields["reason"], denial.fields["outcome"]),
                         ("DENIED_GRAPH_PUBLICATION_FAILED", "page rendering", "RuntimeError: injected rendering failure", "no live artifact was touched"))
        self.assertEqual((db.get_setting(selected.setting), sha256_of(selected.store_path), selected.page_path.exists()), (registration, store_sha256, False))
        self.assertEqual([entry.name for entry in selected.staging.iterdir()], [build.LOCK_NAME])

    def suggested(self, command):
        """The checkout a suggested command names: split as a POSIX shell splits it, its --repository value expanded and
        taken from the tool root."""
        words = shlex.split(command)
        return project.select(os.path.expandvars(words[words.index("--repository") + 1]), self.plane).checkout_id

    def test_a_repository_path_with_spaces_is_one_word_in_every_suggested_command(self):
        """A checkout whose path holds a space: the select command a search denial suggests, the reconcile command select
        answers and the search command a return denial suggests each carry its location as one quoted word that names it
        again, and search and return read it."""
        spaced = fixture.Repository(at=self.plane / "spaced dir" / "my repo")
        spaced.commit(fixture.FIRST, "first")
        own, options = project.select(str(spaced.root), self.plane), {"--repository": str(spaced.root)}
        absent = self.denial(self.execute, SEARCH, {**options, "--query": "helper"})
        answer = self.execute(SELECT, options, spaced.root)
        missing = self.denial(self.execute, RETURN, {**options, "--id": "pkg/absent.py"})
        commands = {"select": absent.fields["required_action"].split("`")[1], "reconcile": answer["refresh"], "search": missing.fields["required_action"].split("`")[1]}
        for verb, command in commands.items():
            with self.subTest(verb=verb):
                self.assertIn(f'manage graph {verb} --repository "{own.identity["root"]}"', command)
                self.assertEqual(self.suggested(command), own.checkout_id)
        read = (self.execute(SEARCH, {**options, "--query": "helper"}), self.execute(RETURN, {**options, "--id": "pkg/core.py"}))
        self.assertEqual([(found["status"], found["project"]["root"]) for found in read], [("OK", own.identity["root"])] * 2)

    def test_a_checkout_under_a_model_root_is_refused(self):
        """A declared model root serves model use only: select refuses a checkout under it as one under no declared root,
        naming the declared roots by variable, and builds, registers and writes nothing."""
        models = self.plane / "models"
        held = fixture.Repository(at=models / "held repo")
        held.commit(fixture.FIRST, "first")
        patcher = patch.dict(os.environ, fixture.declared_environment(DEVROOT=str(self.plane / "dev"), DEVMODELS1=str(models)), clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        before = sorted(path.relative_to(self.plane).as_posix() for path in self.plane.rglob("*"))
        denial = self.denial(self.execute, SELECT, {"--repository": str(held.root)})
        self.assertEqual((denial.code, denial.fields["reason"], denial.fields["roots"]),
                         ("DENIED_GRAPH_PROJECT_UNSUPPORTED", "the repository lies under no declared root", ["DEVROOT"]))
        self.assertEqual(sorted(path.relative_to(self.plane).as_posix() for path in self.plane.rglob("*")), before)

    def test_a_checkout_on_another_volume_is_built_registered_loaded_and_read(self):
        """Simulated through an os.path.relpath that raises for DEVROOT against the tool root, as across drives: select
        builds and registers the checkout under it as $DEVROOT/<path> while its store and page paths, in the selected
        Kaizen folder, stay tool-root-relative, then loads it fresh, search and return read it, and the refresh command,
        split and expanded, names it again."""
        away = self.plane / "away"
        far = fixture.Repository(at=away / "far repo")
        far.commit(fixture.FIRST, "first")
        for patcher in (patch.dict(os.environ, fixture.declared_environment(DEVROOT=str(away)), clear=True),
                        patch.object(os.path, "relpath", fixture.other_volume(away, project.TOOL_ROOT))):
            patcher.start()
            self.addCleanup(patcher.stop)
        options = {"--repository": str(far.root)}
        built = self.execute(SELECT, options, far.root)
        selected = project.select(str(far.root), self.plane)
        registration = json.loads(db.get_setting(selected.setting))
        self.assertEqual((built["state"], built["project"]["root"], registration["project"]["root"], built["refresh"]),
                         ("built", "$DEVROOT/far repo", "$DEVROOT/far repo", 'kaizen.py manage graph reconcile --repository "$DEVROOT/far repo"'))
        self.assertEqual((registration["store_path"], registration["page_path"]), (paths.stored_path(selected.store_path), paths.stored_path(selected.page_path)))
        self.assertEqual(self.suggested(built["refresh"]), selected.checkout_id)
        loaded = self.execute(SELECT, options)
        self.assertEqual((loaded["state"], loaded["freshness"]["state"]), ("loaded", "fresh"))
        read = [self.execute(leaf, {**options, **extra})["status"] for leaf, extra in ((SEARCH, {"--query": "helper"}), (RETURN, {"--id": "pkg/core.py"}))]
        self.assertEqual(read, ["OK", "OK"])

    def test_another_folders_checkout_is_kept_in_the_selected_kaizen_folder(self):
        """A checkout of a folder other than the selected project's builds its store at db/graph/<checkout id>/knowledge.db
        in the selected project's Kaizen folder, registers that path with the store's sha256, writes no store into its own
        folder, and no Kaizen folder is made for it."""
        built = self.execute(SELECT, {"--repository": str(self.repository.root)})
        checkout = built["project"]["checkout_id"]
        store_file = self.data / "db" / "graph" / checkout / project.STORE_NAME
        registration = json.loads(db.get_setting(project.SETTING_PREFIX + checkout))
        self.assertEqual((built["state"], built["project"]["kaizen"], built["store"]["path"], registration["store_path"], registration["store_sha256"]),
                         ("built", False, paths.stored_path(store_file), paths.stored_path(store_file), sha256_of(store_file)))
        self.assertEqual([path.relative_to(self.plane).as_posix() for path in self.plane.rglob(project.STORE_NAME)],
                         [f"PROJECTS/Kaizen_app/db/graph/{checkout}/{project.STORE_NAME}"])
        self.assertEqual([path.name for path in self.plane.rglob("Kaizen_*")], ["Kaizen_app"])

    def test_the_selected_projects_own_folder_keeps_the_kaizen_folders_one_store(self):
        """Run with no --repository from the selected project's code folder, select labels it the active project and
        builds its store at db/graph/knowledge.db in that project's Kaizen folder."""
        with patch.object(project, "SOURCE_ROOT", self.repository.root):
            built = self.execute(SELECT, {}, self.repository.root)
        store_file = self.data / "db" / "graph" / project.STORE_NAME
        self.assertEqual((built["state"], built["project"]["selection"], built["store"]["path"]),
                         ("built", "active project", paths.stored_path(store_file)))
        self.assertEqual(sha256_of(store_file), json.loads(db.get_setting(project.SETTING_PREFIX + built["project"]["checkout_id"]))["store_sha256"])

    def test_a_chooser_failure_after_publication_is_reported_in_the_ok_answer(self):
        options = {"--repository": str(self.repository.root)}
        with patch.object(service.chooser, "write", side_effect=OSError("the chooser could not be written")):
            built = self.execute(SELECT, options)
            rebuilt = self.execute(REBUILD, options)
        failure = ["the chooser was not rewritten after publication: OSError: the chooser could not be written"]
        self.assertEqual((built["status"], built["state"], built["chooser"], built["build"]["failures_after_publication"]), ("OK", "built", None, failure))
        self.assertEqual((rebuilt["status"], rebuilt["chooser"], rebuilt["failures_after_publication"]), ("OK", None, failure))
        selected = project.select(str(self.repository.root), self.plane)
        self.assertEqual((selected.store_path.is_file(), json.loads(db.get_setting(selected.setting))["store_path"]), (True, rebuilt["store"]["path"]))

    def test_a_chooser_failure_after_a_page_restore_is_reported_in_the_ok_answer(self):
        """A select that restored a page has published it, so a chooser write that fails afterwards joins the OK answer's
        failures after publication, as after a build, and the restored page and the registration stay."""
        options = {"--repository": str(self.repository.root)}
        self.execute(SELECT, options)
        selected = project.select(str(self.repository.root), self.plane)
        registration, published = db.get_setting(selected.setting), selected.page_path.read_bytes()
        selected.page_path.unlink()
        with patch.object(service.chooser, "write", side_effect=OSError("the chooser could not be written")):
            restored = self.execute(SELECT, options)
        failure = ["the chooser was not rewritten after publication: OSError: the chooser could not be written"]
        self.assertEqual((restored["status"], restored["state"], restored["chooser"], restored["failures_after_publication"]), ("OK", "page restored", None, failure))
        self.assertEqual((selected.page_path.read_bytes(), db.get_setting(selected.setting)), (published, registration))

    def test_the_harness_entry_passes_its_source_root(self):
        seen = []
        with patch("kaizen_components.manage.graph_service.execute", lambda leaf, verb, options, active: seen.append((leaf, verb, options, active)) or {"status": "OK"}):
            self.assertEqual(manage_service._graph(SEARCH, "search", {"--query": "x"}), {"status": "OK"})
        self.assertEqual(seen, [(SEARCH, "search", {"--query": "x"}, paths.SOURCE_ROOT)])

    def test_flag_denials_are_typed(self):
        options = {"--repository": str(self.repository.root)}
        self.assertEqual(self.denial(self.execute, SEARCH, options).code, "DENIED_USAGE")
        self.assertEqual(self.denial(self.execute, SEARCH, {**options, "--query": "x", "--id": "y"}).code, "DENIED_ARGUMENT_CONFLICT")
        mode = self.denial(self.execute, SEARCH, {**options, "--query": "x", "--mode": "sideways"})
        self.assertEqual((mode.code, mode.fields["flag"], mode.fields["allowed"]), ("DENIED_FLAG_VALUE_INVALID", "--mode", ["neighbourhood", "impact"]))
        for value in ("0", "-1", "x", "201"):
            with self.subTest(limit=value):
                limit = self.denial(self.execute, SEARCH, {**options, "--query": "x", "--limit": value})
                self.assertEqual((limit.code, limit.fields["flag"], limit.fields["value"]), ("DENIED_FLAG_VALUE_INVALID", "--limit", value))
        self.assertEqual(self.denial(self.execute, RETURN, options).code, "DENIED_ID_REQUIRED")
        self.assertEqual(self.denial(self.execute, RETURN, {**options, "--id": "x", "--revision": "two"}).code, "DENIED_FLAG_VALUE_INVALID")
        self.assertEqual(self.denial(self.execute, SimpleNamespace(family="manage", area="graph", verb="other"), options).code, "DENIED_USAGE")
        self.execute(SELECT, options)
        absent = self.denial(self.execute, SEARCH, {**options, "--id": "nope"})
        self.assertEqual((absent.code, absent.exit_code, absent.fields["id"], absent.fields["project"]["selection"]), ("DENIED_RECORD_NOT_FOUND", 1, "nope", "explicit"))
        revision = self.denial(self.execute, RETURN, {**options, "--id": "pkg/core.py", "--revision": "9"})
        self.assertEqual((revision.code, revision.fields["flag"], revision.fields["value"]), ("DENIED_FLAG_VALUE_INVALID", "--revision", 9))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.manage.graph_service", "kaizen_components.graph.knowledge.project", "kaizen_components.graph.knowledge.chooser",
                 "kaizen_components.graph.knowledge.orphans",
                 'kaizen_components.manage.service', 'kaizen_components.savmi.service_errors', "kaizen_components.db"],
}


if __name__ == "__main__":
    unittest.main()
