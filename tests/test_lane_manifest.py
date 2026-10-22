"""Complete lane selection, early refusal, the repository-root guard, the child's progress record (tests.unittest_progress) and the probe that reports it (tests.lane_probe), using source reads, in-memory inputs and temporary directories standing in for the repository root, the run root and the work folder."""
import io
import itertools
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tests import lane_manifest, lane_probe, run_tests, unittest_progress


class LaneSelectionChecks(unittest.TestCase):
    def test_declared_lanes_cover_every_source_module_once(self):
        self.assertEqual(lane_manifest.manifest_findings(), [])
        arguments = run_tests.parser().parse_args(["--lane", "core", "--lane", "platform"])
        self.assertEqual(run_tests.selection(arguments),
                         ["tests." + name for name in lane_manifest.discovered_modules()])

    def test_invalid_membership_refuses_before_allocating_a_run(self):
        cases = (
            ({"core": ("test_known",)}, "unregistered test module: test_missing"),
            ({"core": ("test_known", "test_known"), "platform": ("test_missing",)},
             "test module occurs 2 times in lanes: test_known"),
            ({"core": ("test_known", "test_missing", "test_absent")},
             "lane member without a test file: test_absent"),
        )
        for lanes, expected in cases:
            with self.subTest(expected=expected):
                findings = lane_manifest.manifest_findings(("test_known", "test_missing"), lanes)
                self.assertEqual(findings, [expected])
                with patch.object(run_tests, "manifest_findings", return_value=findings), \
                        patch.object(run_tests, "resolve_test_context") as allocate:
                    with self.assertRaises(SystemExit) as denied:
                        run_tests.main(["--lane", "core"])
                    self.assertIn(expected, str(denied.exception))
                    allocate.assert_not_called()

    def test_focused_selectors_do_not_expand_into_lanes(self):
        arguments = run_tests.parser().parse_args(["tests.test_lane_manifest"])
        with patch.object(run_tests, "manifest_findings", side_effect=AssertionError("unexpected full inventory")):
            self.assertEqual(run_tests.selection(arguments), ["tests.test_lane_manifest"])

    def test_a_run_that_adds_a_repository_root_entry_fails(self):
        for stray, expected in ((None, 0), ("stray", 1)):
            with self.subTest(stray=stray), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                commands = []

                def child(command, **kwargs):
                    commands.append(command)
                    if stray:
                        (root / stray).mkdir()
                    return subprocess.CompletedProcess(command, 0)

                errors = io.StringIO()
                with patch.object(run_tests, "REPO_ROOT", root), \
                        patch.object(run_tests, "resolve_test_context",
                                     return_value=SimpleNamespace(root=root / "run", outer=False)), \
                        patch.object(run_tests, "child_environment", return_value={}), \
                        patch.object(run_tests.subprocess, "run", side_effect=child), \
                        redirect_stdout(io.StringIO()), redirect_stderr(errors):
                    self.assertEqual(run_tests.main(["tests.test_lane_manifest"]), expected)
                self.assertEqual("stray" in errors.getvalue(), bool(stray))
                self.assertEqual([command[1:3] for command in commands], [["-m", "tests.unittest_progress"]])

    def test_the_child_records_its_progress_in_the_run_root(self):
        class Sample(unittest.TestCase):
            def test_passes(self):
                pass

            def test_fails(self):
                self.fail("expected failure")

            @unittest.skip("expected skip")
            def test_skips(self):
                pass

        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {unittest_progress.TEST_TEMP_ROOT_ENV: directory}):
                runner = unittest_progress.ProgressRunner(stream=io.StringIO())
            runner.run(unittest.defaultTestLoader.loadTestsFromTestCase(Sample))
            state = json.loads((Path(directory) / unittest_progress.PROGRESS_FILE).read_text(encoding="utf-8"))
        self.assertEqual(state, {"total": 3, "done": 3, "failures": 1, "errors": 0, "skipped": 1, "finished": True})

    def test_a_record_held_by_a_reader_never_fails_the_run(self):
        result = SimpleNamespace(testsRun=3, failures=[], errors=[], skipped=[])
        replace, calls = os.replace, []

        def held_twice(source, target):
            calls.append(target)
            if len(calls) <= 2:
                raise PermissionError("held open by a reader")
            replace(source, target)

        with tempfile.TemporaryDirectory() as directory:
            progress = unittest_progress.Progress(Path(directory) / unittest_progress.PROGRESS_FILE)
            progress.total = 3
            with patch.object(unittest_progress.os, "replace", side_effect=held_twice), \
                    patch.object(unittest_progress.time, "sleep") as sleep:
                progress.record(result)
                self.assertIsNone(progress.written)
                progress.record(result, finished=True)
            state = json.loads(progress.path.read_text(encoding="utf-8"))
        self.assertEqual(len(calls), 3)
        self.assertEqual(sleep.call_count, 1)
        self.assertEqual(state, {"total": 3, "done": 3, "failures": 0, "errors": 0, "skipped": 0, "finished": True})

    def test_the_finished_record_waits_for_a_marking_probe_at_most_two_seconds(self):
        result = SimpleNamespace(testsRun=1, failures=[], errors=[], skipped=[])
        with tempfile.TemporaryDirectory() as directory:
            progress = unittest_progress.Progress(Path(directory) / unittest_progress.PROGRESS_FILE)
            mark = Path(directory) / unittest_progress.WATCH_FILE
            mark.parent.mkdir(parents=True)
            mark.touch()
            sleeps = []

            def probe_reads(seconds):
                sleeps.append(seconds)
                mark.unlink()

            with patch.object(unittest_progress.time, "sleep", side_effect=probe_reads):
                progress.record(result, finished=True)
            self.assertEqual(sleeps, [0.02])
            mark.touch()
            # A clock stepping half a second per reading passes the two second hold after three sleeps.
            clock = itertools.count(0, 0.5)
            with patch.object(unittest_progress.time, "monotonic", side_effect=lambda: next(clock)), \
                    patch.object(unittest_progress.time, "sleep") as sleep:
                progress.record(result, finished=True)
            self.assertTrue(mark.exists())
        self.assertEqual(sleep.call_count, 3)

    def test_the_probe_prints_a_run_at_each_step_new_problem_and_finish(self):
        name = "202610071200_kaizen_test_run"
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            record = work / name / unittest_progress.PROGRESS_FILE
            record.parent.mkdir(parents=True)
            watches, lines, marked = {}, [], []
            for done, failures, finished in ((0, 0, False), (1, 0, False), (2, 0, False), (3, 1, False), (40, 1, True)):
                record.write_text(json.dumps({"total": 40, "done": done, "failures": failures, "errors": 0,
                                              "skipped": 0, "finished": finished}), encoding="utf-8")
                lines += lane_probe.poll(work, watches, float(done))
                marked.append((work / name / unittest_progress.WATCH_FILE).exists())
        self.assertEqual(lines, [f"{name} 0/40 0% failures=0 errors=0 skipped=0",
                                 f"{name} 2/40 5% failures=0 errors=0 skipped=0",
                                 f"{name} 3/40 7% failures=1 errors=0 skipped=0",
                                 f"{name} 40/40 100% failures=1 errors=0 skipped=0 finished"])
        self.assertEqual(marked, [True, True, True, True, False])
        self.assertTrue(watches[name].ended)

    def test_the_probe_ends_a_run_whose_root_goes_or_whose_record_stalls(self):
        removed_name, stalled_name = "202610071210_kaizen_test_run", "202610071220_kaizen_test_run"
        state = {"total": 50, "done": 5, "failures": 0, "errors": 0, "skipped": 0, "finished": False}
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            for name in (removed_name, stalled_name):
                record = work / name / unittest_progress.PROGRESS_FILE
                record.parent.mkdir(parents=True)
                record.write_text(json.dumps(state), encoding="utf-8")
            watches = {}
            first = lane_probe.poll(work, watches, 0.0)
            shutil.rmtree(work / removed_name)
            removed = lane_probe.poll(work, watches, 1.0)
            quiet = lane_probe.poll(work, watches, float(lane_probe.QUIET_SECONDS - 1))
            self.assertTrue((work / stalled_name / unittest_progress.WATCH_FILE).exists())
            stalled = lane_probe.poll(work, watches, float(lane_probe.QUIET_SECONDS))
            self.assertFalse((work / stalled_name / unittest_progress.WATCH_FILE).exists())
        line = " 5/50 10% failures=0 errors=0 skipped=0"
        self.assertEqual(first, [removed_name + line, stalled_name + line])
        self.assertEqual(removed, [removed_name + line + " ended"])
        self.assertEqual(quiet, [])
        self.assertEqual(stalled, [stalled_name + line + " stalled"])
        self.assertTrue(all(watch.ended for watch in watches.values()))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["tests.lane_manifest", "tests.run_tests", "tests.unittest_progress", "tests.lane_probe"],
}


if __name__ == "__main__":
    unittest.main()
