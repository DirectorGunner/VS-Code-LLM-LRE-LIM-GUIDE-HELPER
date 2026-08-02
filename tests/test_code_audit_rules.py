"""Focused deterministic Q11 rule-boundary tests."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests._fixture_isolation import inherited_test_root

from kaizen_components.code_audit.checks import evaluate_record
from kaizen_components.code_audit.classification import classify_file
from kaizen_components.code_audit.tokens import AuditTokenizer, TokenizerUnavailable
from kaizen_components.code_line_audit_scan import AuditLimits, audit_file


WORK_ROOT = inherited_test_root()
LIMITS = AuditLimits(500, 800, 500, 800, "test", "test", "0" * 64)


class AuditRuleBoundariesTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(dir=WORK_ROOT)
        self.addCleanup(temporary.cleanup)
        self.workspace = Path(temporary.name)
        self.checked_at = "2026-07-29T00:00:00+00:00"

    def _record(self, relative: str, text: str):
        path = self.workspace / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return audit_file(path, devroot=self.workspace, checked_at=self.checked_at)

    def _findings(self, relative: str, text: str, token_count: int = 1):
        record = self._record(relative, text)
        return evaluate_record(
            record,
            workspace=self.workspace,
            limits=LIMITS,
            token_count=token_count,
        )

    @staticmethod
    def _severities(findings, finding_type: str) -> list[str]:
        return [item.severity for item in findings if item.finding_type == finding_type]

    def test_code_line_boundaries_499_500_799_800(self) -> None:
        for count, expected in ((499, []), (500, ["SHOULD"]), (799, ["SHOULD"]), (800, ["MUST"])):
            with self.subTest(count=count):
                findings = self._findings(
                    f"case_{count}.py",
                    "".join(f"value_{index} = {index}\n" for index in range(count)),
                )
                self.assertEqual(self._severities(findings, "code-line-count"), expected)

    def test_comment_only_boundaries_999_1000_1599_1600(self) -> None:
        for count, expected in (
            (999, []),
            (1_000, ["SHOULD"]),
            (1_599, ["SHOULD"]),
            (1_600, ["MUST"]),
        ):
            with self.subTest(count=count):
                findings = self._findings("comments.py", "# comment\n" * count)
                self.assertEqual(
                    self._severities(findings, "comment-docstring-line-count"),
                    expected,
                )

    def test_mixed_lines_do_not_overlap_comment_only_metric(self) -> None:
        record = self._record("mixed.py", "value = 1  # mixed\n# only\n")
        self.assertEqual(record.code_line_count, 1)
        self.assertEqual(record.comment_docstring_line_count, 1)
        self.assertFalse(record.lines[0].comment_or_docstring)
        self.assertTrue(record.lines[0].code)

    def test_character_boundaries_500_501_800_801(self) -> None:
        for count, expected in ((500, []), (501, ["SHOULD"]), (800, ["SHOULD"]), (801, ["MUST"])):
            with self.subTest(count=count):
                findings = self._findings("characters.py", "x" * count + "\n")
                self.assertEqual(self._severities(findings, "line-character-count"), expected)

    def test_token_boundary_32768_and_32769(self) -> None:
        at_limit = self._findings("token_limit.py", "value = 1\n", token_count=32_768)
        over_limit = self._findings("token_over.py", "value = 1\n", token_count=32_769)
        self.assertEqual(self._severities(at_limit, "whole-file-token-count"), [])
        self.assertEqual(self._severities(over_limit, "whole-file-token-count"), ["MUST"])

    def test_tokenizer_missing_and_hash_mismatch_fail_closed(self) -> None:
        with self.assertRaisesRegex(TokenizerUnavailable, "unavailable"):
            AuditTokenizer(self.workspace).count_file(self._record("missing.py", "x = 1\n").absolute_path)
        tokenizer = self.workspace / "models" / "tokenizer.json"
        tokenizer.parent.mkdir(parents=True)
        tokenizer.write_bytes(b"abc")
        source = self._record("hash.py", "x = 1\n").absolute_path
        with (
            patch("kaizen_components.code_audit.tokens.TOKENIZER_RELATIVE_PATH", Path("models/tokenizer.json")),
            patch("kaizen_components.code_audit.tokens.TOKENIZER_BYTES", 3),
            patch("kaizen_components.code_audit.tokens.TOKENIZER_SHA256", "0" * 64),
            self.assertRaisesRegex(TokenizerUnavailable, "hash mismatch"),
        ):
            AuditTokenizer(self.workspace).count_file(source)

    def test_name_path_depth_and_positional_boundaries(self) -> None:
        findings = self._findings(
            "one/two/three/four/five/"
            + ("n" * 33)
            + "/fragment_01.py",
            "value = 1\n",
        )
        types = {item.finding_type: item.severity for item in findings}
        self.assertEqual(types["directory-name-length"], "SHOULD")
        self.assertEqual(types["repository-path-depth"], "SHOULD")
        self.assertEqual(types["positional-name"], "MUST")

    def test_part_is_positional_only_when_it_is_a_complete_token(self) -> None:
        findings = self._findings("Runtime Part/WorkerPart.py", "value = 1\n")
        positional = {
            (item.path, item.observed)
            for item in findings
            if item.finding_type == "positional-name"
        }
        self.assertEqual(
            positional,
            {
                ("Runtime Part", "Runtime Part"),
            },
        )
        for name in ("counterpart.py", "spareparts.py", "workerPart.py"):
            with self.subTest(name=name):
                self.assertEqual(self._severities(self._findings(name, "value = 1\n"), "positional-name"), [])

    def test_python_independence_is_static_and_deterministic(self) -> None:
        valid = self._findings(
            "valid.py",
            "import math\n\ndef length(value):\n    return math.floor(value) + len([value])\n",
        )
        invalid = self._findings(
            "invalid.py",
            "def value():\n    return injected\n\nglobals().update({'injected': 1})\n",
        )
        self.assertEqual(self._severities(valid, "module-independence"), [])
        self.assertGreaterEqual(len(self._severities(invalid, "module-independence")), 1)
        self.assertTrue(all(
            item.severity == "MUST"
            for item in invalid
            if item.finding_type == "module-independence"
        ))

    def test_role_classifier_includes_config_and_refuses_generated_or_governance(self) -> None:
        configuration = self._record("configuration.toml", "schema_version = 1\n").absolute_path
        lock = self._record("package-lock.json", "{}\n").absolute_path
        governance = self._record("AGENTS.md", "# Rules\n").absolute_path
        self.assertTrue(classify_file(configuration, self.workspace).is_code)
        self.assertEqual(classify_file(lock, self.workspace).role, "generated-artifact")
        self.assertEqual(
            classify_file(governance, self.workspace).role,
            "governance-or-documentation",
        )


if __name__ == "__main__":
    unittest.main()
