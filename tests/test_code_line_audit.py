from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from tests._fixture_isolation import inherited_test_root

from tests.supervisor_deferral_cases.deferral_condition import (
    SupervisorHeldCollaboratorPart,
    SupervisorSurfaceArc043Part,
)

from kaizen_components.code_line_audit import AuditError, measure_code_file, parse_limits, project_code_file
from kaizen_components.code_line_audit_reports import full_report, violations_report
from kaizen_components.code_line_audit_scan import audit_file, discover_code_files


WORK_ROOT = inherited_test_root()


class CodeLineAuditTest(unittest.TestCase):
    def test_python_projection_keeps_comment_only_and_code_lines_disjoint(self) -> None:
        with tempfile.TemporaryDirectory(dir=WORK_ROOT) as raw:
            source = Path(raw) / "sample.py"
            source.write_text(
                '"""module docs\ncontinued\n"""\n\nvalue = 1  # mixed\n# comment only\n',
                encoding="utf-8",
            )
            lines = project_code_file(source)
            metrics = measure_code_file(source)

        self.assertEqual((metrics.total, metrics.comments_and_docstrings, metrics.code), (6, 4, 1))
        self.assertEqual(len(lines), 6)
        self.assertEqual([line.number for line in lines if line.comment_or_docstring], [1, 2, 3, 6])
        self.assertEqual([line.number for line in lines if line.code], [5])
        self.assertEqual([line.number for line in lines if line.blank], [4])
        self.assertFalse(lines[4].comment_or_docstring)
        self.assertTrue(lines[4].code)
        self.assertEqual(lines[4].sha256, hashlib.sha256(lines[4].text.encode("utf-8")).hexdigest())

    def test_delimited_projection_ignores_comment_markers_inside_strings(self) -> None:
        with tempfile.TemporaryDirectory(dir=WORK_ROOT) as raw:
            source = Path(raw) / "sample.js"
            source.write_text(
                'const url = "https://example.test"; // mixed\n/* block\ncomment */\nconst value = 1;\n',
                encoding="utf-8",
            )
            lines = project_code_file(source)
            metrics = measure_code_file(source)

        self.assertEqual((metrics.total, metrics.comments_and_docstrings, metrics.code), (4, 2, 2))
        self.assertEqual([line.number for line in lines if line.comment_or_docstring], [2, 3])
        self.assertEqual([line.number for line in lines if line.code], [1, 4])

    def test_python_expression_bodies_are_not_treated_as_statement_suites(self) -> None:
        with tempfile.TemporaryDirectory(dir=WORK_ROOT) as raw:
            source = Path(raw) / "lambda_body.py"
            source.write_text("identity = lambda value: value\n", encoding="utf-8")
            lines = project_code_file(source)

        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].code)
        self.assertFalse(lines[0].comment_or_docstring)

    def test_blank_docstring_lines_keep_both_semantic_flags_off(self) -> None:
        with tempfile.TemporaryDirectory(dir=WORK_ROOT) as raw:
            source = Path(raw) / "docs.py"
            source.write_text('"""first\n\nthird"""\n', encoding="utf-8")
            lines = project_code_file(source)

        self.assertTrue(lines[1].blank)
        self.assertFalse(lines[1].comment_or_docstring)
        self.assertFalse(lines[1].code)

    def test_python_syntax_error_still_receives_deterministic_metrics(self) -> None:
        with tempfile.TemporaryDirectory(dir=WORK_ROOT) as raw:
            source = Path(raw) / "broken.py"
            source.write_text("def unfinished(\n# explanation\nvalue = 1\n", encoding="utf-8")
            first = project_code_file(source)
            second = project_code_file(source)

        self.assertEqual(first, second)
        self.assertEqual([line.number for line in first if line.comment_or_docstring], [2])
        self.assertTrue(first[0].code)
        self.assertTrue(first[2].code)


class ArcLimitParsingTest(unittest.TestCase):
    def _authority(self, body: str) -> Path:
        directory = tempfile.TemporaryDirectory(dir=WORK_ROOT)
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "ARCHITECTURE.html"
        path.write_text(f'<ol><li id="ARC-043">{body}</li></ol>', encoding="utf-8")
        return path

    def test_all_architecture_values_win(self) -> None:
        limits = parse_limits(self._authority(
            "A code file should stay below a 321 code-line target and MUST stay below 654 code lines. "
            "Every nonblank line SHOULD contain at most 111 Unicode code points and MUST contain at most "
            "222 Unicode code points."
        ))
        self.assertEqual(
            (limits.target_lines, limits.maximum_lines, limits.target_characters, limits.maximum_characters),
            (321, 654, 111, 222),
        )
        self.assertEqual(limits.source, "ARC-043")

    def test_missing_values_default_independently(self) -> None:
        limits = parse_limits(self._authority("A code file should stay below a 444 line target."))
        self.assertEqual(
            (limits.target_lines, limits.maximum_lines, limits.target_characters, limits.maximum_characters),
            (444, 800, 500, 800),
        )
        self.assertIn("line maximum", limits.source)

    def test_comment_docstring_limits_do_not_conflict_with_code_lines(self) -> None:
        limits = parse_limits(self._authority(
            "A code file SHOULD stay below a 500 code-line target and MUST stay below 800 code lines. "
            "Comment/docstring only lines SHOULD stay below a 1,000 line target and MUST stay below "
            "1,600 lines. Every nonblank line SHOULD contain at most 500 Unicode code points and MUST "
            "contain at most 800 Unicode code points."
        ))
        self.assertEqual(
            (limits.target_lines, limits.maximum_lines, limits.target_characters, limits.maximum_characters),
            (500, 800, 500, 800),
        )

    def test_conflicting_or_duplicate_authority_fails_closed(self) -> None:
        with self.assertRaises(AuditError):
            parse_limits(self._authority(
                "A code file should stay below a 300 line target and a 400 line target."
            ))
        directory = tempfile.TemporaryDirectory(dir=WORK_ROOT)
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "ARCHITECTURE.html"
        path.write_text(
            '<li id="ARC-043">500 line target</li><li id="ARC-043">500 line target</li>',
            encoding="utf-8",
        )
        with self.assertRaises(AuditError):
            parse_limits(path)


class CodeFileDiscoveryAndReportTest(unittest.TestCase):
    def test_always_excludes_private_dependency_build_cache_vcs_and_links(self) -> None:
        with tempfile.TemporaryDirectory(dir=WORK_ROOT) as raw:
            workspace = Path(raw)
            included = workspace / "src" / "main.py"
            included.parent.mkdir()
            included.write_text("value = 1\n", encoding="utf-8")
            for relative in (
                "AI/hidden.py", "user/private.py", "_workspace/staged.py", "node_modules/dep.js",
                "build/generated.cpp", ".pytest_cache/cache.py", ".git/hook.py",
            ):
                path = workspace / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("value = 1\n", encoding="utf-8")
            (workspace / "docs.html").write_text("<script>ignored()</script>\n", encoding="utf-8")
            (workspace / "notes.md").write_text("```py\nignored()\n```\n", encoding="utf-8")
            discovered = discover_code_files(workspace)

        self.assertEqual(discovered, (included,))

    def test_full_report_uses_exact_eight_column_order(self) -> None:
        with tempfile.TemporaryDirectory(dir=WORK_ROOT) as raw:
            devroot = Path(raw)
            source = devroot / "project" / "src" / "main.py"
            source.parent.mkdir(parents=True)
            source.write_text("# comment\nvalue = 1\n", encoding="utf-8")
            checked = "2026-07-27T00:00:00+00:00"
            record = audit_file(source, devroot=devroot, checked_at=checked)
            limits = parse_limits(self._authority_with_defaults(devroot))
            report = full_report((record,), limits, checked_at=checked)

        header = (
            "| path | filename | total_line_count | comment_docstring_line_count | code_line_count | "
            "content_sha256 | metrics_version | last_checked |"
        )
        self.assertIn(header, report)
        self.assertIn("| project/src | main.py | 2 | 1 | 1 |", report)

    def test_violation_report_distinguishes_should_findings_from_must_violations(self) -> None:
        with tempfile.TemporaryDirectory(dir=WORK_ROOT) as raw:
            devroot = Path(raw)
            source = devroot / "project" / "src" / "main.py"
            source.parent.mkdir(parents=True)
            source.write_text("value = '" + ("x" * 500) + "'\n", encoding="utf-8")
            checked = "2026-07-27T00:00:00+00:00"
            record = audit_file(source, devroot=devroot, checked_at=checked)
            limits = parse_limits(self._authority_with_defaults(devroot))
            report = violations_report(
                (record,),
                limits,
                checked_at=checked,
                excluded=(),
            )

        self.assertIn("| SHOULD finding |", report)
        self.assertNotIn("| Target |", report)
        self.assertNotIn("| MUST violation |", report)

    @staticmethod
    def _authority_with_defaults(root: Path) -> Path:
        path = root / "ARCHITECTURE.html"
        path.write_text('<li id="ARC-043">Code maintainability.</li>', encoding="utf-8")
        return path


class SupervisorSurfaceArc043Test(SupervisorSurfaceArc043Part, unittest.TestCase):
    """The ARC-043 leg of the conditional Supervisor-extraction deferral (task 9.5; CODEX Q-05).
    Cases in ``tests/supervisor_deferral_cases/deferral_condition.py``. Mounted here because this module
    already owns the ARC-043 measurement the deferral condition is expressed in, and a root ``test_*.py``
    would need an edit to the orchestrator-owned ``tests/lane_manifest.py``."""


class SupervisorHeldCollaboratorTest(SupervisorHeldCollaboratorPart, unittest.TestCase):
    """The change-coupling leg of the same deferral: F-27's five named collaborators each sit behind their
    own module and no mixin part has been pulled back onto the facade. Mounted here for the same reason."""


if __name__ == "__main__":
    unittest.main()
