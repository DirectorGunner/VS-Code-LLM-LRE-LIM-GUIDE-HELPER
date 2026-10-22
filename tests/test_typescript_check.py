"""The TypeScript check gives files under a configuration that matches none of them to the checked-script fallback."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from kaizen_components.verify.code_audit import typescript
from kaizen_components.verify.code_line_audit_scan import audit_file


class TypeScriptCheckTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=os.environ.get("KAIZEN_TEST_FIXTURE_ROOT"), prefix="typescript-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.calls = []

    def write(self, relative, text):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
        return path

    def compile(self, command, workspace):
        self.calls.append(command)
        if "--project" not in command:
            return subprocess.CompletedProcess(command, 0, "", "")
        config = command[command.index("--project") + 1]
        if Path(config).parent.name == "plugin":
            return subprocess.CompletedProcess(command, 2, f"error TS18003: No inputs were found in config file '{config}'.", "")
        app = self.root / "app" / "main.ts"
        return subprocess.CompletedProcess(command, 2, f"{app}(3,5): error TS2322: Type 'string' is not assignable to type 'number'.", "")

    def test_a_configuration_matching_none_hands_its_files_to_the_fallback(self):
        self.write("plugin/tsconfig.json", "{}\n")
        self.write("app/tsconfig.json", "{}\n")
        hook = self.write("plugin/hooks/register.js", "export const ready = true;\n")
        app = self.write("app/main.ts", "export const value = 1;\n\nconst wrong: number = 'x';\n")
        records = [audit_file(path, workspace=self.root, checked_at="2026-10-10T00:00:00Z") for path in (hook, app)]
        with patch.object(typescript, "_compiler", return_value=Path("tsc")), \
                patch.object(typescript, "_run", side_effect=self.compile):
            findings = typescript.compiler_findings(records, workspace=self.root)
        self.assertEqual([(item.path, item.line, item.observed) for item in findings], [("app/main.ts", 3, "TS2322")])
        fallback = [command for command in self.calls if "--project" not in command]
        self.assertEqual(len(fallback), 1)
        self.assertIn("--allowJs", fallback[0])
        self.assertIn("--checkJs", fallback[0])
        self.assertIn(str(hook), fallback[0])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.verify.code_audit.typescript"],
}


if __name__ == "__main__":
    unittest.main()
