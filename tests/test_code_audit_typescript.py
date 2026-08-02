"""Focused Q11 TypeScript and checked-JavaScript routing tests."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests._fixture_isolation import inherited_test_root

from kaizen_components.code_audit import typescript
from kaizen_components.code_line_audit_scan import audit_file


WORK_ROOT = inherited_test_root()


class TypeScriptIndependenceTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(dir=WORK_ROOT)
        self.addCleanup(temporary.cleanup)
        self.workspace = Path(temporary.name)

    def _record(self, relative: str, source: str):
        path = self.workspace / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
        return audit_file(
            path,
            devroot=self.workspace,
            checked_at="2026-07-29T00:00:00+00:00",
        )

    def test_nearest_repository_configuration_runs_once(self) -> None:
        (self.workspace / "extension").mkdir()
        config = self.workspace / "extension" / "tsconfig.json"
        config.write_text("{}\n", encoding="utf-8")
        records = (
            self._record("extension/one.ts", "export const one = 1;\n"),
            self._record("extension/two.ts", "export const two = 2;\n"),
        )
        completed = subprocess.CompletedProcess([], 0, "", "")
        with (
            patch.object(typescript, "_compiler", return_value=Path("tsc.cmd")),
            patch.object(typescript, "_run", return_value=completed) as run,
        ):
            findings = typescript.compiler_findings(records, workspace=self.workspace)
        self.assertEqual(findings, ())
        run.assert_called_once()
        command = run.call_args.args[0]
        self.assertEqual(command[1:3], ["--project", str(config)])
        self.assertIn("--noEmit", command)
        self.assertEqual(command[-2:], ["--incremental", "false"])

    def test_root_javascript_uses_explicit_checked_js_configuration(self) -> None:
        record = self._record("root.mjs", "export const value = missing;\n")
        completed = subprocess.CompletedProcess([], 0, "", "")
        with (
            patch.object(typescript, "_compiler", return_value=Path("tsc.cmd")),
            patch.object(typescript, "_run", return_value=completed) as run,
        ):
            findings = typescript.compiler_findings((record,), workspace=self.workspace)
        self.assertEqual(findings, ())
        command = run.call_args.args[0]
        self.assertIn("--allowJs", command)
        self.assertIn("--checkJs", command)
        self.assertIn(str(record.absolute_path), command)

    def test_compiler_error_is_a_source_located_must_finding(self) -> None:
        record = self._record("broken.ts", "export const value = missing;\n")
        output = f"{record.absolute_path}(1,22): error TS2304: Cannot find name 'missing'.\n"
        completed = subprocess.CompletedProcess([], 2, output, "")
        with (
            patch.object(typescript, "_compiler", return_value=Path("tsc.cmd")),
            patch.object(typescript, "_run", return_value=completed),
        ):
            findings = typescript.compiler_findings((record,), workspace=self.workspace)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].finding_type, "module-independence")
        self.assertEqual(findings[0].severity, "MUST")
        self.assertEqual(findings[0].line, 1)
        self.assertEqual(findings[0].observed, "TS2304")

    def test_declared_missing_external_module_is_an_allowed_explicit_import(self) -> None:
        package = self.workspace / "package"
        package.mkdir()
        config = package / "tsconfig.json"
        config.write_text("{}\n", encoding="utf-8")
        (package / "package.json").write_text(
            json.dumps({"dependencies": {"external-sdk": "1.0.0"}}),
            encoding="utf-8",
        )
        record = self._record("package/main.ts", "import { value } from 'external-sdk';\n")
        output = (
            f"{record.absolute_path}(1,23): error TS2307: "
            "Cannot find module 'external-sdk' or its corresponding type declarations.\n"
        )
        completed = subprocess.CompletedProcess([], 2, output, "")
        with (
            patch.object(typescript, "_compiler", return_value=Path("tsc.cmd")),
            patch.object(typescript, "_run", return_value=completed) as run,
        ):
            findings = typescript.compiler_findings((record,), workspace=self.workspace)
        self.assertEqual(findings, ())
        self.assertIn("--noImplicitAny", run.call_args.args[0])

    def test_undeclared_missing_external_module_remains_a_must_finding(self) -> None:
        package = self.workspace / "package"
        package.mkdir()
        (package / "tsconfig.json").write_text("{}\n", encoding="utf-8")
        record = self._record("package/main.ts", "import { value } from 'undeclared-sdk';\n")
        output = (
            f"{record.absolute_path}(1,23): error TS2307: "
            "Cannot find module 'undeclared-sdk' or its corresponding type declarations.\n"
        )
        completed = subprocess.CompletedProcess([], 2, output, "")
        with (
            patch.object(typescript, "_compiler", return_value=Path("tsc.cmd")),
            patch.object(typescript, "_run", return_value=completed),
        ):
            findings = typescript.compiler_findings((record,), workspace=self.workspace)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].observed, "TS2307")

    def test_node_checked_js_uses_available_type_root_and_ts_import_flag(self) -> None:
        node_types = self.workspace / "extension" / "node_modules" / "@types" / "node"
        node_types.mkdir(parents=True)
        record = self._record("root.mjs", "import test from 'node:test';\n")
        completed = subprocess.CompletedProcess([], 0, "", "")
        with (
            patch.object(typescript, "_compiler", return_value=Path("tsc.cmd")),
            patch.object(typescript, "_run", return_value=completed) as run,
        ):
            findings = typescript.compiler_findings((record,), workspace=self.workspace)
        self.assertEqual(findings, ())
        command = run.call_args.args[0]
        self.assertIn("--allowImportingTsExtensions", command)
        self.assertEqual(command[command.index("--types"):command.index("--types") + 4], [
            "--types", "node", "--typeRoots", str(node_types.parent),
        ])


if __name__ == "__main__":
    unittest.main()
