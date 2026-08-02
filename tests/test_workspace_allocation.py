"""Golden and filesystem tests for deterministic work/test allocation."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from tests._fixture_isolation import inherited_test_root

from kaizen_components.workspace_allocation import (
    allocate_run_directory,
    allocate_test_component,
    allocate_work_directory,
    cleanup_test_component,
    cleanup_test_context,
    format_run_id,
    parse_run_id,
    resolve_test_context,
    test_child_environment,
    TEST_OUTPUT_DIRECTORY_ENV,
    validate_subject,
)


REPO_ROOT = Path(__file__).resolve().parents[1]
NODE_CONTEXT = REPO_ROOT / "tests" / "extension" / "testContext.mjs"
VALID_RUN_IDS = (
    "00010101T000000000001Z",
    "20000229T000000000000Z",
    "20241231T235959999999Z",
    "20250101T000000000000Z",
    "99991231T235959999999Z",
)
INVALID_RUN_IDS = (
    "20230229T000000000000Z",
    "20241301T000000000000Z",
    "20240101T240000000000Z",
    "20240101t000000000000z",
    "20240101T00000000000Z",
    "00000229T000000000000Z",
)
VALID_SUBJECTS = ("audit", "workspace_test_isolation", "one_two_three_four")
INVALID_SUBJECTS = (
    "",
    "Two_words",
    "two-words",
    "two words",
    "two__words",
    "two_words_2",
    "café",
    "one_two_three_four_five",
    "a" * 33,
    "con",
    "nul",
)


class WorkspaceAllocationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.context = resolve_test_context(REPO_ROOT)
        cls.sandbox = allocate_test_component(cls.context, "fixtures", "allocation-")
        cls.repo = cls.sandbox / "repo"
        cls.work = cls.repo / "AI" / "work"
        cls.work.mkdir(parents=True)

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            cleanup_test_component(cls.context, cls.sandbox)
        finally:
            if cls.context.outer:
                cleanup_test_context(cls.context)

    def test_run_id_calendar_and_round_trip(self) -> None:
        for value in VALID_RUN_IDS:
            self.assertEqual(format_run_id(parse_run_id(value)), value)
        for value in INVALID_RUN_IDS:
            with self.assertRaises(ValueError, msg=value):
                parse_run_id(value)

    def test_subject_is_validation_only(self) -> None:
        for value in VALID_SUBJECTS:
            self.assertEqual(validate_subject(value), value)
        for value in INVALID_SUBJECTS:
            with self.assertRaises(ValueError, msg=value):
                validate_subject(value)

    def test_ordinary_allocation_uses_nested_subject(self) -> None:
        instant = datetime(2025, 1, 2, 3, 4, 5, 6, tzinfo=timezone.utc)
        allocation = allocate_work_directory(self.work, "workspace_test", now=instant)
        self.assertEqual(allocation.run_id, "20250102T030405000006Z")
        self.assertEqual(allocation.path, self.work / allocation.run_id / "workspace_test")
        self.assertTrue(allocation.path.is_dir())

    def test_atomic_collision_advances_one_microsecond_without_random_suffix(self) -> None:
        collision_work = self.sandbox / "collision" / "AI" / "work"
        collision_work.mkdir(parents=True)
        instant = datetime(2025, 6, 30, 23, 59, 59, 999_990, tzinfo=timezone.utc)
        first = format_run_id(instant)
        (collision_work / first).mkdir()
        with ThreadPoolExecutor(max_workers=8) as pool:
            allocated = list(pool.map(lambda _index: allocate_run_directory(collision_work, now=instant)[0], range(8)))
        expected = [
            format_run_id(instant.replace(microsecond=instant.microsecond + offset))
            for offset in range(1, 9)
        ]
        self.assertEqual(sorted(allocated), expected)

    def test_collision_cannot_cross_beyond_year_9999(self) -> None:
        boundary_work = self.sandbox / "calendar-boundary" / "AI" / "work"
        boundary_work.mkdir(parents=True)
        last = datetime(9999, 12, 31, 23, 59, 59, 999_999, tzinfo=timezone.utc)
        (boundary_work / format_run_id(last)).mkdir()
        with self.assertRaisesRegex(FileExistsError, "Gregorian"):
            allocate_run_directory(boundary_work, now=last)
        self.assertEqual(
            [path.name for path in boundary_work.iterdir()],
            ["99991231T235959999999Z"],
        )

    def test_complete_context_inherits_without_creation_or_ownership(self) -> None:
        inherited = resolve_test_context(
            REPO_ROOT,
            environment={
                "KAIZEN_TEST_RUN_ID": self.context.run_id,
                "KAIZEN_TEST_TEMP_ROOT": str(self.context.root),
            },
        )
        self.assertFalse(inherited.outer)
        self.assertEqual(inherited.root, self.context.root)
        child = test_child_environment(inherited, base={})
        self.assertEqual(child["KAIZEN_TEST_RUN_ID"], self.context.run_id)
        self.assertEqual(child["TEMP"], str(self.context.root))
        self.assertNotIn("KAIZEN_REPO_ROOT", child)
        for name in TEST_OUTPUT_DIRECTORY_ENV:
            routed = Path(child[name])
            self.assertTrue(routed.is_dir(), name)
            self.assertTrue(routed.is_relative_to(self.context.root), name)

    def test_partial_mismatched_and_escaped_contexts_fail_before_creation(self) -> None:
        with self.assertRaises(RuntimeError):
            resolve_test_context(REPO_ROOT, environment={"KAIZEN_TEST_RUN_ID": self.context.run_id})
        with self.assertRaises(RuntimeError):
            resolve_test_context(
                REPO_ROOT,
                environment={
                    "KAIZEN_TEST_RUN_ID": "20250101T000000000000Z",
                    "KAIZEN_TEST_TEMP_ROOT": str(self.context.root),
                },
            )
        escaped = self.sandbox / self.context.run_id
        with self.assertRaises(RuntimeError):
            resolve_test_context(
                REPO_ROOT,
                environment={
                    "KAIZEN_TEST_RUN_ID": self.context.run_id,
                    "KAIZEN_TEST_TEMP_ROOT": str(escaped),
                },
            )

    @unittest.skipUnless(os.name == "nt", "Windows system-drive refusal")
    def test_system_drive_context_is_denied_without_touching_it(self) -> None:
        drive = os.environ.get("SystemDrive", "C:").rstrip("\\/") + "\\"
        candidate = Path(drive) / self.context.run_id
        with self.assertRaisesRegex(RuntimeError, "system drive"):
            resolve_test_context(
                REPO_ROOT,
                environment={
                    "KAIZEN_TEST_RUN_ID": self.context.run_id,
                    "KAIZEN_TEST_TEMP_ROOT": str(candidate),
                },
            )

    def test_cleanup_failure_is_not_swallowed(self) -> None:
        cleanup_repo = self.sandbox / "cleanup" / "repo"
        cleanup_work = cleanup_repo / "AI" / "work"
        cleanup_work.mkdir(parents=True)
        doomed = resolve_test_context(cleanup_repo, environment={})
        shutil.rmtree(doomed.root)
        with self.assertRaisesRegex(RuntimeError, "disappeared"):
            cleanup_test_context(doomed)

    def test_explicit_writer_helper_is_inherited_and_fails_before_creation(self) -> None:
        self.assertEqual(inherited_test_root(), self.context.root)
        work_root = REPO_ROOT / "AI" / "work"
        before = {path.name for path in work_root.iterdir()}
        without_context = dict(os.environ)
        without_context.pop("KAIZEN_TEST_RUN_ID", None)
        without_context.pop("KAIZEN_TEST_TEMP_ROOT", None)
        with mock.patch.dict(os.environ, without_context, clear=True):
            with self.assertRaisesRegex(RuntimeError, "test writer requires inherited"):
                inherited_test_root()
        self.assertEqual({path.name for path in work_root.iterdir()}, before)

    def test_authored_tests_do_not_bind_writers_to_bare_ai_work(self) -> None:
        root_expression = (
            r"(?:REPOSITORY_ROOT|REPO_ROOT|Path\(REPO_ROOT\)|Path\.cwd\(\)|"
            r"Path\(__file__\)[^\n]*?parents\[[12]\]|SETUP\.parent)"
            r"[^\n]*?(?:/\s*[\"']AI[\"']\s*/\s*[\"']work[\"']|/\s*[\"']AI/work)"
        )
        writer_assignment = re.compile(
            r"(?:WORK_ROOT|AI_WORK|TEST_TEMP_ROOT|BENCH_WORK_ROOT|WORK_DIR|_LIVE_SCRATCH|"
            r"_SCRATCH_PARENT|scratch_parent|temp_root|work|self\.tmp)\s*=\s*" + root_expression,
        )
        direct_writer = re.compile(
            r"(?:TemporaryDirectory|mkdtemp|mkdir)[^\n]*" + root_expression,
        )
        allowed_infrastructure = {
            "release_validation.py",
            "test_release_validation.py",
            "test_test_runner.py",
            "test_workspace_allocation.py",
            "workspace_code_audit.py",
        }
        violations = []
        for source in sorted((REPO_ROOT / "tests").rglob("*.py")):
            if source.name in allowed_infrastructure:
                continue
            text = source.read_text(encoding="utf-8")
            for pattern in (writer_assignment, direct_writer):
                for match in pattern.finditer(text):
                    line_number = text.count("\n", 0, match.start()) + 1
                    violations.append(f"{source.relative_to(REPO_ROOT).as_posix()}:{line_number}")
        self.assertEqual(violations, [], "test writer targets bare AI/work:\n" + "\n".join(violations))

    def test_python_and_node_golden_vectors_agree(self) -> None:
        node = shutil.which("node")
        if node is None:
            self.skipTest("node executable is unavailable")
        script = """
const { formatRunId, parseRunId, validateSubject } = await import(process.argv[1]);
const payload = JSON.parse(process.argv[2]);
const classify = (values, fn) => values.map((value) => { try { fn(value); return true; } catch { return false; } });
console.log(JSON.stringify({
  validRuns: classify(payload.validRuns, parseRunId),
  invalidRuns: classify(payload.invalidRuns, parseRunId),
  validSubjects: classify(payload.validSubjects, validateSubject),
  invalidSubjects: classify(payload.invalidSubjects, validateSubject),
  formatted: payload.epochMicros.map((value) => formatRunId(BigInt(value))),
  invalidEpochs: classify(payload.invalidEpochMicros, (value) => formatRunId(BigInt(value))),
}));
"""
        epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
        epochs = []
        for value in VALID_RUN_IDS[:3]:
            delta = parse_run_id(value) - epoch
            epochs.append(str((delta.days * 86_400 + delta.seconds) * 1_000_000 + delta.microseconds))
        payload = {
            "validRuns": VALID_RUN_IDS,
            "invalidRuns": INVALID_RUN_IDS,
            "validSubjects": VALID_SUBJECTS,
            "invalidSubjects": INVALID_SUBJECTS,
            "epochMicros": epochs,
            "invalidEpochMicros": ("-62167219200000000", "253402300800000000"),
        }
        proc = subprocess.run(
            [node, "--input-type=module", "--eval", script, NODE_CONTEXT.as_uri(), json.dumps(payload)],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(proc.stdout)
        self.assertEqual(result["validRuns"], [True] * len(VALID_RUN_IDS))
        self.assertEqual(result["invalidRuns"], [False] * len(INVALID_RUN_IDS))
        self.assertEqual(result["validSubjects"], [True] * len(VALID_SUBJECTS))
        self.assertEqual(result["invalidSubjects"], [False] * len(INVALID_SUBJECTS))
        self.assertEqual(result["formatted"], list(VALID_RUN_IDS[:3]))
        self.assertEqual(result["invalidEpochs"], [False, False])

    def test_authored_sources_have_no_runtime_writer_under_ai_work(self) -> None:
        forbidden_names = "kaizen-runtime|orchestration|comfyui"
        patterns = (
            re.compile(r"AI[\\/]" + r"work[\\/](?:" + forbidden_names + r")(?:[\\/]|\b)", re.IGNORECASE),
            re.compile(
                r"[\"']AI[\"']\s*[/,]\s*[\"']work[\"']\s*[/,]\s*[\"'](?:"
                + forbidden_names
                + r")[\"']",
                re.IGNORECASE,
            ),
            re.compile(
                r"(?:WORK_ROOT|work_root)\s*(?:/|,)\s*[\"'](?:" + forbidden_names + r")[\"']",
                re.IGNORECASE,
            ),
        )
        sources = [
            path for path in REPO_ROOT.rglob("*.py")
            if not ({".git", "node_modules", "AI"} & set(path.relative_to(REPO_ROOT).parts))
        ]
        sources.extend((REPO_ROOT / "extension" / "src").rglob("*.ts"))
        violations = []
        for source in sorted(set(sources)):
            text = source.read_text(encoding="utf-8")
            for line_number, line in enumerate(text.splitlines(), 1):
                if any(pattern.search(line) for pattern in patterns):
                    violations.append(f"{source.relative_to(REPO_ROOT).as_posix()}:{line_number}: {line.strip()}")
        self.assertEqual(violations, [], "runtime writers must use AI/runtime:\n" + "\n".join(violations))

    def test_owned_python_and_test_cleanup_never_suppresses_errors(self) -> None:
        patterns = (
            re.compile(r"ignore_errors\s*=\s*True"),
            re.compile(r"\bfs\.rm(?:Sync)?\([^)]*\bforce\s*:\s*true\b", re.DOTALL),
            re.compile(r"\.catch\(\(\)\s*=>\s*undefined\)"),
        )
        sources = list((REPO_ROOT / "tests").rglob("*.py"))
        sources.extend((REPO_ROOT / "support_scripts").rglob("*.py"))
        sources.extend((REPO_ROOT / "kaizen_components").rglob("*.py"))
        sources.extend((REPO_ROOT / "tests").rglob("*.ts"))
        sources.extend((REPO_ROOT / "tests").rglob("*.mjs"))
        violations = []
        for source in sorted(set(sources)):
            text = source.read_text(encoding="utf-8")
            for pattern in patterns:
                for match in pattern.finditer(text):
                    line_number = text.count("\n", 0, match.start()) + 1
                    violations.append(f"{source.relative_to(REPO_ROOT).as_posix()}:{line_number}")
        self.assertEqual(violations, [], "cleanup suppression is forbidden:\n" + "\n".join(violations))


if __name__ == "__main__":
    unittest.main()
