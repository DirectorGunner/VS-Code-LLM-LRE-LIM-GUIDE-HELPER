"""Tests for the ordered architecture-rule contract contextifier (core lane)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
_SPEC = importlib.util.spec_from_file_location(
    "contract_rules_contextifier",
    REPO_ROOT / "support_scripts" / "contract_rules_contextifier.py",
)
contextifier = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = contextifier
_SPEC.loader.exec_module(contextifier)


SOURCE = """<!doctype html>
<html><body>
<p>A citation to <a href="#ARC-001">ARC-001</a> is not a definition.</p>
<ul>
  <li id="ARC-001"><a href="#ARC-001">ARC-001</a> First <code>system</code> rule.</li>
  <li id="ARC-002"><a href="#ARC-002">ARC-002</a>
      Second system rule with normalized whitespace.</li>
  <li id="UIX-003"><a href="#UIX-003">UIX-003</a> Third UI rule.</li>
</ul>
<div id="checklist"><span id="UIX-099">UIX-099 citation only</span></div>
</body></html>
"""


class ContextifierTest(unittest.TestCase):
    def _source_path(self, root: str, text: str = SOURCE) -> Path:
        source = Path(root) / "ARCHITECTURE.html"
        source.write_text(text, encoding="utf-8")
        return source

    def test_context_preserves_requested_order_and_only_definitions(self):
        with tempfile.TemporaryDirectory() as root:
            catalog = contextifier.load_rule_catalog(self._source_path(root))
            output = contextifier.contextify(catalog, ["UIX-003", "ARC-001", "ARC-002"])
        self.assertEqual(
            output,
            "UIX-003 Third UI rule. ; ARC-001 First system rule. ; "
            "ARC-002 Second system rule with normalized whitespace.",
        )
        self.assertNotIn("citation", output)
        self.assertNotIn("\n", output)

    def test_cli_accepts_comma_delimited_and_separate_identifiers(self):
        with tempfile.TemporaryDirectory() as root:
            source = self._source_path(root)
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                exit_code = contextifier.main(
                    ["UIX-003,ARC-001", "ARC-002", "--source", str(source)]
                )
        self.assertEqual(exit_code, 0)
        self.assertEqual(
            stdout.getvalue(),
            "UIX-003 Third UI rule. ; ARC-001 First system rule. ; "
            "ARC-002 Second system rule with normalized whitespace.\n",
        )

    def test_json_output_carries_order_and_source_provenance(self):
        with tempfile.TemporaryDirectory() as root:
            source = self._source_path(root)
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                exit_code = contextifier.main(
                    ["ARC-002,ARC-001", "--source", str(source), "--json"]
                )
        payload = json.loads(stdout.getvalue())
        self.assertEqual(exit_code, 0)
        self.assertEqual(payload["status"], "OK")
        self.assertEqual(payload["identifiers"], ["ARC-002", "ARC-001"])
        self.assertEqual(payload["rule_count"], 2)
        self.assertRegex(payload["source_sha256"], r"\A[0-9a-f]{64}\Z")
        self.assertRegex(payload["context_sha256"], r"\A[0-9a-f]{64}\Z")
        self.assertTrue(payload["context"].startswith("ARC-002 "))

    def test_missing_identifier_fails_without_partial_stdout(self):
        with tempfile.TemporaryDirectory() as root:
            source = self._source_path(root)
            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                exit_code = contextifier.main(
                    ["ARC-001,UIX-099", "--source", str(source)]
                )
        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("rule identifier(s) not found: UIX-099", stderr.getvalue())

    def test_malformed_and_duplicate_inputs_are_usage_errors(self):
        for identifiers, expected in (
            (["arc-001"], "invalid rule identifier"),
            (["ARC-001,ARC-001"], "duplicate rule identifier"),
            (["ARC-001,"], "empty comma-delimited"),
        ):
            with self.subTest(identifiers=identifiers):
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr):
                    with self.assertRaises(SystemExit) as raised:
                        contextifier.main(identifiers)
                self.assertEqual(raised.exception.code, 2)
                self.assertIn(expected, stderr.getvalue())

    def test_duplicate_source_definition_fails_closed(self):
        duplicate = SOURCE.replace(
            "</ul>",
            '<li id="ARC-001"><a href="#ARC-001">ARC-001</a> Duplicate.</li></ul>',
        )
        with tempfile.TemporaryDirectory() as root:
            source = self._source_path(root, duplicate)
            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                exit_code = contextifier.main(["ARC-001", "--source", str(source)])
        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("duplicate rule definition(s): ARC-001", stderr.getvalue())

    def test_repository_contracts_have_one_definition_for_every_current_rule(self):
        arc_catalog = contextifier.load_rule_catalog(contextifier.DEFAULT_SOURCE)
        self.assertEqual(
            set(arc_catalog.rules),
            {f"ARC-{number:03d}" for number in range(1, 70)},
        )
        design_source = contextifier.REPO_ROOT / "docs" / "DESIGN_main.html"
        uix_catalog = contextifier.load_rule_catalog(design_source)
        self.assertEqual(
            set(uix_catalog.rules),
            {f"UIX-{number:03d}" for number in range(1, 93)},
        )


if __name__ == "__main__":
    unittest.main()
