"""Publication of a build over scratch repositories. A successful update publishes a store, a page embedding that store's
payload and a registration naming both digests, and leaves no recovery copy. A failure before the first live change
touches nothing. A failure after it puts the earlier store and page back from their recovery copies and checks them, as
in the owner's case A where the installed store's digest check raises; when a restoration fails, as in the owner's case
B where the page replacement and the store's restoration are both refused, the failure reports an inconsistent state
and the earlier store's copy stays in the recovery directory through the build's cleanup and a later successful build.
A registration call that raises is read back: written means the publication is complete, unchanged means the artifacts
are put back, unreadable means they are put back and the registration is reported unknown. A first publication that
fails at any live step removes what it installed. Cleanup failures are reported beside the outcome and never hide it. A
refused store rename denies as store busy with nothing changed, and one checkout's failure never touches another's. A
page restored from the store publishes the page alone, the same bytes the build published, puts the earlier page back
when its registration fails, and publishes nothing when nothing is left to restore."""
import hashlib
import json
import sys
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from kaizen_components.denials import KaizenDenied  # noqa: E402
from kaizen_components.graph.knowledge import build, project, publish, store  # noqa: E402
from tests.knowledge_graph import graph_fixture as fixture  # noqa: E402

ADDED = fixture.CORE.format(doc="Third helper text.") + "\n\ndef added():\n    return helper()\n"


def sha256_of(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def failing_render(data, out_path):
    raise RuntimeError("injected rendering failure")


def garbage_render(data, out_path):
    Path(out_path).write_bytes(b"<html>not the page</html>")
    return 25


class Registry:
    """The registration setting the build writes through ``register`` and reads through ``read_back``, with injected failures."""

    def __init__(self):
        self.text = None
        self.fail_before = self.fail_after = False

    def register(self, text):
        if self.fail_before:
            raise RuntimeError("injected registration failure before writing")
        self.text = text
        if self.fail_after:
            raise RuntimeError("injected registration failure after writing")

    def read_back(self):
        return self.text


class Scratch:
    """One repository and one scratch layout: store, page, staging and the store's recovery directory."""

    def __init__(self, test, repository, prefix="knowledge-publish-"):
        self.repository, self.out, self.registry = repository, fixture.scratch(test, prefix), Registry()
        self.store, self.page, self.staging = fixture.store_path(self.out), fixture.page_path(self.out), fixture.staging_path(self.out)
        self.recovery = self.store.parent / publish.RECOVERY_DIR

    def build(self, render=fixture.page.render_page):
        return build.run(self.repository.root, "rebuild", fixture.SETTINGS, self.store, self.page, self.staging, register=self.registry.register,
                         render=render, read_back=lambda: self.registry.read_back())

    def functions(self):
        conn = store.open_readonly(self.store)
        try:
            return {row[0] for row in conn.execute("SELECT id FROM graph_node WHERE kind = 'function'").fetchall()}
        finally:
            conn.close()

    def page_functions(self):
        payload = json.loads(fixture.embedded_payload(self.page.read_text(encoding="utf-8")))
        return {node["id"] for node in payload["nodes"] if node["kind"] == "function"}

    def state(self):
        return sha256_of(self.store), sha256_of(self.page), self.registry.text

    def staging_names(self):
        return sorted(entry.name for entry in self.staging.iterdir())

    def recovery_files(self):
        return sorted(path for path in self.recovery.rglob("*") if path.is_file()) if self.recovery.exists() else []


class Publication(unittest.TestCase):
    def setUp(self):
        if fixture.git_executable() is None:
            self.skipTest("git is unavailable, so no scratch repository can be built")
        repository = fixture.sample_repository()
        self.addCleanup(repository.close)
        self.scratch = Scratch(self, repository)
        self.scratch.build()
        self.before = self.scratch.state()

    def failure(self, **arguments):
        self.scratch.repository.commit({"pkg/core.py": ADDED}, "third")
        with self.assertRaises(publish.PublicationFailed) as raised:
            self.scratch.build(**arguments)
        return raised.exception

    def assert_untouched(self):
        self.assertEqual(self.scratch.state(), self.before)
        self.assertNotIn("pkg/core.py::added", self.scratch.functions())
        self.assertEqual((self.scratch.staging_names(), self.scratch.recovery_files()), ([build.LOCK_NAME], []))
        self.assertEqual(store.verify(self.scratch.store), "ok")

    def test_a_successful_update_publishes_matching_artifacts(self):
        self.scratch.repository.commit({"pkg/core.py": ADDED}, "third")
        report = self.scratch.build()
        store_sha, page_sha, text = self.scratch.state()
        registration = json.loads(text)
        self.assertEqual((registration["store_sha256"], report["store"]["sha256"], registration["page_sha256"], report["page"]["sha256"]),
                         (store_sha, store_sha, page_sha, page_sha))
        self.assertEqual((registration["revisions"], registration["head"], registration["project"]), (4, self.scratch.repository.head(), report["project"]))
        self.assertIn("pkg/core.py::added", self.scratch.functions())
        conn = store.open_readonly(self.scratch.store)
        try:
            payload = store.load_payload(conn)
        finally:
            conn.close()
        self.assertEqual(json.loads(fixture.embedded_payload(self.scratch.page.read_text(encoding="utf-8"))), payload)
        self.assertEqual((report["page"]["bytes"], report["page"]["path"], report["store"]["bytes"]),
                         (self.scratch.page.stat().st_size, registration["page_path"], self.scratch.store.stat().st_size))
        self.assertEqual(sorted(report["phases"]), ["candidates", "extraction", "inputs", "publication"])
        self.assertEqual((self.scratch.staging_names(), report["failures_after_publication"]), ([build.LOCK_NAME], []))
        self.assertFalse(self.scratch.recovery.exists())

    def test_a_rendering_failure_touches_nothing(self):
        error = self.failure(render=failing_render)
        self.assertEqual((error.step, str(error), error.consistent, error.recovery),
                         ("page rendering", "page rendering failed: RuntimeError: injected rendering failure; no live artifact was touched", True, []))
        self.assert_untouched()

    def test_a_page_that_does_not_embed_its_payload_is_never_published(self):
        error = self.failure(render=garbage_render)
        self.assertEqual(error.step, "page verification")
        self.assertIn("lacks its data element", str(error))
        self.assert_untouched()

    def test_a_failed_candidate_digest_touches_nothing(self):
        original = publish.file_sha256

        def failing(path):
            if Path(path).name == build.CANDIDATE_NAME:
                raise OSError(5, "injected candidate hashing failure", str(path))
            return original(path)

        with patch.object(publish, "file_sha256", failing):
            error = self.failure()
        self.assertEqual((error.step, error.outcome, error.consistent), ("preparation", "no live artifact was touched", True))
        self.assert_untouched()

    def test_a_failed_recovery_copy_touches_nothing_and_leaves_no_copy(self):
        original = publish.shutil.copyfile

        def copyfile(source, target):
            if Path(source) == self.scratch.page:
                raise OSError(28, "injected copy failure", str(target))
            return original(source, target)

        with patch.object(publish.shutil, "copyfile", copyfile):
            error = self.failure()
        self.assertEqual((error.step, error.outcome, error.consistent), ("preparation", "no live artifact was touched", True))
        self.assertIn("injected copy failure", str(error))
        self.assert_untouched()
        self.assertFalse(self.scratch.recovery.exists())

    def test_a_page_replacement_failure_restores_the_store(self):
        original = publish.os.replace

        def replace(source, target):
            if Path(target) == self.scratch.page:
                raise PermissionError("injected page replacement failure")
            return original(source, target)

        with patch.object(publish.os, "replace", replace):
            error = self.failure()
        self.assertEqual((error.step, error.outcome, error.consistent, error.recovery),
                         ("page replacement", "the store is restored and checked; the registration was not written", True, []))
        self.assert_untouched()

    def test_a_refused_store_install_is_busy_and_names_its_files_by_their_shown_form(self):
        """A store rename refused with the file names the operating system reports, as a reader's open handle refuses it
        on Windows, denies as store busy with the earlier store, page and registration in place and names the candidate
        and the store tool-root-relative, never absolutely."""
        original = publish.os.replace

        def replace(source, target):
            if Path(target) == self.scratch.store:
                raise PermissionError(13, "Access is denied", str(source), None, str(target))
            return original(source, target)

        self.scratch.repository.commit({"pkg/core.py": ADDED}, "third")
        with patch.object(publish.os, "replace", replace), self.assertRaises(KaizenDenied) as raised:
            self.scratch.build()
        candidate = self.scratch.staging / build.CANDIDATE_NAME
        reason = raised.exception.fields["reason"]
        self.assertEqual((raised.exception.code, reason),
                         ("DENIED_GRAPH_STORE_BUSY", f"PermissionError: [Errno 13] Access is denied: {project.shown(candidate)} -> {project.shown(self.scratch.store)}"))
        self.assertFalse(str(project.TOOL_ROOT) in reason or project.TOOL_ROOT.as_posix() in reason, reason)
        self.assert_untouched()

    def test_a_registration_failure_before_writing_restores_the_store_and_the_page(self):
        self.scratch.registry.fail_before = True
        error = self.failure()
        self.assertEqual((error.step, error.outcome, error.consistent),
                         ("registration", "the page is restored and checked; the store is restored and checked; the earlier registration is in place", True))
        self.assert_untouched()

    def test_a_registration_written_before_its_call_raised_completes_the_publication(self):
        self.scratch.registry.fail_after = True
        self.scratch.repository.commit({"pkg/core.py": ADDED}, "third")
        report = self.scratch.build()
        store_sha, page_sha, text = self.scratch.state()
        self.assertEqual((json.loads(text)["store_sha256"], json.loads(text)["page_sha256"]), (store_sha, page_sha))
        self.assertIn("pkg/core.py::added", self.scratch.functions())
        self.assertEqual([(failure["step"], failure["reason"]) for failure in report["failures_after_publication"]],
                         [("registration", "RuntimeError: injected registration failure after writing")])
        self.assertFalse(self.scratch.recovery.exists())

    def test_an_unreadable_registration_after_a_failed_call_restores_and_reports_it_unknown(self):
        registry, calls = self.scratch.registry, []
        registry.fail_before = True
        earlier = registry.read_back

        def read_back():
            calls.append(1)
            if len(calls) > 1:
                raise OSError("injected read-back failure")
            return earlier()

        registry.read_back = read_back
        error = self.failure()
        self.assertEqual((error.step, error.consistent), ("registration", False))
        self.assertTrue(error.outcome.endswith("the registration's state is unknown: the read-back failed: OSError: injected read-back failure"), error.outcome)
        self.assertEqual((self.scratch.state()[:2], self.scratch.recovery_files()), (self.before[:2], []))

    def restore(self, current):
        return build.restore_page(self.scratch.store, self.scratch.page, self.scratch.staging, current, self.scratch.registry.register,
                                  lambda: self.scratch.registry.read_back(), fixture.page.render_page)

    def stored(self):
        conn = store.open_readonly(self.scratch.store)
        try:
            return json.loads(self.scratch.registry.text), store.load_payload(conn)
        finally:
            conn.close()

    def test_a_page_restore_publishes_the_page_alone(self):
        published = self.scratch.page.read_bytes()
        self.scratch.page.unlink()
        publication = self.restore(self.stored)
        self.assertEqual((publication["store"], publication["page"]["sha256"], publication["failures"], publication["staging_remaining"]), (None, self.before[1], [], []))
        self.assertEqual((self.scratch.state(), self.scratch.page.read_bytes()), (self.before, published))
        self.assertEqual((self.scratch.staging_names(), self.scratch.recovery_files()), ([build.LOCK_NAME], []))

    def test_a_page_restore_whose_registration_fails_puts_the_earlier_page_back(self):
        """The registration is one written before page digests were registered, so the restore's registration differs
        from it and the read-back after the failed call finds the earlier one."""
        registration = json.loads(self.scratch.registry.text)
        registration.pop("page_sha256")
        self.scratch.registry.text = json.dumps(registration, ensure_ascii=True, sort_keys=True)
        self.scratch.page.write_bytes(b"<html>an earlier page</html>")
        earlier = self.scratch.state()
        self.scratch.registry.fail_before = True
        with self.assertRaises(publish.PublicationFailed) as raised:
            self.restore(self.stored)
        error = raised.exception
        self.assertEqual((error.step, error.outcome, error.consistent), ("registration", "the page is restored and checked; the earlier registration is in place", True))
        self.assertEqual((self.scratch.state(), self.scratch.staging_names(), self.scratch.recovery_files()), (earlier, [build.LOCK_NAME], []))

    def test_a_page_restore_whose_registration_already_holds_its_text_writes_no_registration(self):
        self.scratch.page.write_bytes(b"<html>an earlier page</html>")
        self.scratch.registry.fail_before = True
        publication = self.restore(self.stored)
        self.assertEqual((publication["failures"], self.scratch.state(), self.scratch.recovery_files()), ([], self.before, []))

    def test_a_page_restore_with_nothing_left_to_restore_publishes_nothing(self):
        self.assertIsNone(self.restore(lambda: None))
        self.assertEqual((self.scratch.state(), self.scratch.staging_names(), self.scratch.recovery_files()), (self.before, [build.LOCK_NAME], []))

    def test_a_staging_cleanup_failure_after_success_is_reported_beside_the_published_build(self):
        self.scratch.repository.commit({"pkg/core.py": ADDED}, "third")
        with patch.object(build, "clean_staging", lambda staging, bridge_dir: ([], ["injected cleanup failure"])):
            report = self.scratch.build()
        self.assertEqual(report["status"], "OK")
        self.assertIn(("staging cleanup", "injected cleanup failure"), [(failure["step"], failure["reason"]) for failure in report["failures_after_publication"]])
        self.assertIn("pkg/core.py::added", self.scratch.functions())

    def test_a_staging_cleanup_failure_after_a_failure_keeps_the_outcome(self):
        with patch.object(build, "clean_staging", lambda staging, bridge_dir: ([], ["injected cleanup failure"])):
            error = self.failure(render=failing_render)
        self.assertEqual(error.outcome, "no live artifact was touched; staging cleanup: injected cleanup failure")

    def test_a_recovery_cleanup_failure_after_success_is_reported(self):
        self.scratch.repository.commit({"pkg/core.py": ADDED}, "third")
        with patch.object(publish.Recovery, "remove", lambda recovery: ["injected recovery cleanup failure"]):
            report = self.scratch.build()
        self.assertEqual([(failure["step"], failure["reason"]) for failure in report["failures_after_publication"]],
                         [("recovery cleanup", "injected recovery cleanup failure")])
        self.assertIn("pkg/core.py::added", self.scratch.functions())

    def test_clean_staging_reports_a_failed_removal_without_raising(self):
        staging = self.scratch.staging
        (staging / build.CANDIDATE_NAME).write_bytes(b"left over")
        original = Path.unlink

        def unlink(path, missing_ok=False):
            if path.name == build.CANDIDATE_NAME:
                raise PermissionError(13, "injected removal failure", str(path))
            return original(path, missing_ok=missing_ok)

        with patch.object(Path, "unlink", unlink):
            remaining, failures = build.clean_staging(staging, staging / build.TYPESCRIPT_DIR)
        self.assertEqual(remaining, [build.CANDIDATE_NAME])
        self.assertEqual(len(failures), 1)
        self.assertTrue(failures[0].startswith(f"{build.CANDIDATE_NAME} was not removed: PermissionError: [Errno 13] injected removal failure"), failures)

    def test_one_checkout_failure_leaves_another_untouched(self):
        other_repository = fixture.sample_repository()
        self.addCleanup(other_repository.close)
        other = Scratch(self, other_repository, "knowledge-other-")
        other.build()
        other_before = other.state()
        self.failure(render=failing_render)
        self.assert_untouched()
        self.assertEqual(other.state(), other_before)


class OwnerCases(unittest.TestCase):
    """The owner's two reproductions: a.py holds def old(): pass at the baseline and def newly_added(): pass in the
    working tree of the failed update."""

    def setUp(self):
        if fixture.git_executable() is None:
            self.skipTest("git is unavailable, so no scratch repository can be built")
        self.repository = fixture.Repository()
        self.addCleanup(self.repository.close)
        self.repository.commit({"a.py": "def old(): pass\n"}, "first")
        self.scratch = Scratch(self, self.repository)
        self.scratch.build()
        self.baseline = self.scratch.state()
        self.assertEqual((self.scratch.functions(), self.scratch.page_functions()), ({"a.py::old"}, {"a.py::old"}))
        self.repository.write({"a.py": "def newly_added(): pass\n"})

    def test_case_a_a_failed_check_of_the_installed_store_restores_the_earlier_build(self):
        original, calls = publish.file_sha256, []

        def failing(path):
            if Path(path) == self.scratch.store and not calls:
                calls.append(path)
                raise OSError(5, "injected hashing failure after install")
            return original(path)

        with patch.object(publish, "file_sha256", failing), self.assertRaises(publish.PublicationFailed) as raised:
            self.scratch.build()
        error = raised.exception
        self.assertEqual((error.step, error.outcome, error.consistent, error.recovery),
                         ("live store check", "the store is restored and checked; the registration was not written", True, []))
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.scratch.state(), self.baseline)
        self.assertEqual((self.scratch.functions(), self.scratch.page_functions()), ({"a.py::old"}, {"a.py::old"}))
        self.assertEqual((self.scratch.staging_names(), self.scratch.recovery_files()), ([build.LOCK_NAME], []))

    def test_case_b_a_failed_restoration_keeps_the_earlier_store_copy_through_cleanup_and_later_builds(self):
        original = publish.os.replace

        def replace(source, target):
            source, target = Path(source), Path(target)
            if target == self.scratch.page and source.name == build.PAGE_CANDIDATE_NAME:
                raise PermissionError(13, "injected page replacement failure")
            if target == self.scratch.store and self.scratch.recovery in source.parents:
                raise PermissionError(13, "injected store restoration failure")
            return original(source, target)

        with patch.object(publish.os, "replace", replace), self.assertRaises(publish.PublicationFailed) as raised:
            self.scratch.build()
        error = raised.exception
        copies = self.scratch.recovery_files()
        self.assertEqual((error.step, error.consistent, [path.name for path in copies]), ("page replacement", False, ["knowledge.db"]))
        self.assertEqual(error.recovery, [project.shown(copies[0])])
        self.assertIn(f"its earlier copy stays at {project.shown(copies[0])}", error.outcome)
        self.assertEqual(sha256_of(copies[0]), self.baseline[0])
        self.assertIn("a.py::newly_added", self.scratch.functions())
        self.assertEqual((self.scratch.page_functions(), self.scratch.state()[1:]), ({"a.py::old"}, self.baseline[1:]))
        self.assertEqual(self.scratch.staging_names(), [build.LOCK_NAME])
        report = self.scratch.build()
        self.assertEqual(report["failures_after_publication"], [])
        self.assertEqual((self.scratch.recovery_files(), sha256_of(copies[0])), (copies, self.baseline[0]))
        self.assertEqual(json.loads(self.scratch.registry.text)["store_sha256"], sha256_of(self.scratch.store))


class FirstPublication(unittest.TestCase):
    """A first publication that fails at any live step leaves no store, no page and no registration."""

    def setUp(self):
        if fixture.git_executable() is None:
            self.skipTest("git is unavailable, so no scratch repository can be built")
        self.repository = fixture.Repository()
        self.addCleanup(self.repository.close)
        self.repository.commit({"a.py": "def old(): pass\n"}, "first")

    def test_each_live_step_failure_leaves_nothing_behind(self):
        original_checked, original_replace = publish.checked, publish.os.replace

        def failing_check(label):
            def check(live, expected, name):
                if getattr(name, "canonical", name) == label:
                    raise ValueError(f"injected {label} check failure")
                return original_checked(live, expected, name)
            return patch.object(publish, "checked", check)

        def failing_page_replace(scratch):
            def replace(source, target):
                if Path(target) == scratch.page:
                    raise PermissionError(13, "injected page replacement failure")
                return original_replace(source, target)
            return patch.object(publish.os, "replace", replace)

        cases = (("live store check", lambda scratch: failing_check("store"), "the store is removed, as no earlier one existed; the registration was not written"),
                 ("page replacement", failing_page_replace, "the store is removed, as no earlier one existed; the registration was not written"),
                 ("live page check", lambda scratch: failing_check("page"),
                  "the page is removed, as no earlier one existed; the store is removed, as no earlier one existed; the registration was not written"),
                 ("registration", None, "the page is removed, as no earlier one existed; the store is removed, as no earlier one existed; no registration exists, as before"))
        for step, injection, outcome in cases:
            with self.subTest(step=step):
                scratch = Scratch(self, self.repository, "knowledge-first-")
                scratch.registry.fail_before = injection is None
                with injection(scratch) if injection else nullcontext(), self.assertRaises(publish.PublicationFailed) as raised:
                    scratch.build()
                self.assertEqual((raised.exception.step, raised.exception.outcome, raised.exception.consistent), (step, outcome, True))
                self.assertFalse(scratch.store.exists() or scratch.page.exists())
                self.assertIsNone(scratch.registry.text)
                self.assertEqual((scratch.staging_names(), scratch.recovery_files()), ([build.LOCK_NAME], []))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": ["kaizen_components.graph.knowledge.publish", "kaizen_components.graph.knowledge.build", "kaizen_components.graph.knowledge.page",
                 "kaizen_components.graph.knowledge.project"],
}


if __name__ == "__main__":
    unittest.main()
