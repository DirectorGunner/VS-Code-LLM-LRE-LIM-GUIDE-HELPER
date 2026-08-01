"""Structural guard against reintroducing runtime source/class assembly."""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path

from tests._harness import REPO_ROOT

EXCLUDED_PARTS = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
    "_workspace",
    "AI",
    "build",
    "dist",
    "node_modules",
    "user",
}
POSITIONAL_MODULE = re.compile(r"^(?:part|fragment)_\d+$")
BANNED_MODULES = {"class_fragments", "_fragment_loader"}
BANNED_CALLS = {"assemble_functions", "assemble_class", "assemble_test_case", "FunctionType"}
DYNAMIC_LOAD_TESTS = {
    "tests/_validate_dco_target_support.py",
    "tests/test_aux.py",
    "tests/test_contract_contextifier.py",
    "tests/test_yt_transcript_migration.py",
}


def _python_files() -> list[Path]:
    root = Path(REPO_ROOT)
    return [
        path
        for path in sorted(root.rglob("*.py"))
        if not EXCLUDED_PARTS.intersection(path.relative_to(root).parts)
    ]


def _module_violation(module: str) -> bool:
    return any(
        part in BANNED_MODULES or POSITIONAL_MODULE.fullmatch(part)
        for part in module.split(".")
    )


def _call_name(call: ast.Call) -> str | None:
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return None


def _writes_sys_modules(node: ast.AST) -> bool:
    targets: list[ast.expr] = []
    if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
        targets = list(node.targets) if isinstance(node, ast.Assign) else [node.target]
    for target in targets:
        if not isinstance(target, ast.Subscript):
            continue
        value = target.value
        if (
            isinstance(value, ast.Attribute)
            and value.attr == "modules"
            and isinstance(value.value, ast.Name)
            and value.value.id == "sys"
        ):
            return True
    return False


def _violations(path: Path) -> list[str]:
    root = Path(REPO_ROOT)
    relative = path.relative_to(root).as_posix()
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=relative)
    found: list[str] = []
    if POSITIONAL_MODULE.fullmatch(path.stem):
        found.append(f"{relative}: positional module filename")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if _module_violation(alias.name):
                    found.append(f"{relative}:{node.lineno}: imports {alias.name}")
        elif isinstance(node, ast.ImportFrom) and node.module and _module_violation(node.module):
            found.append(f"{relative}:{node.lineno}: imports from {node.module}")
        elif isinstance(node, ast.Call):
            name = _call_name(node)
            if name in BANNED_CALLS:
                found.append(f"{relative}:{node.lineno}: calls {name}")
            if name == "type" and len(node.args) >= 3:
                found.append(f"{relative}:{node.lineno}: constructs a runtime class with type()")
            if (
                isinstance(node.func, ast.Attribute)
                and node.func.attr == "update"
                and isinstance(node.func.value, ast.Call)
                and isinstance(node.func.value.func, ast.Name)
                and node.func.value.func.id == "globals"
            ):
                found.append(f"{relative}:{node.lineno}: mutates globals() for assembly")
            if name in {"__import__", "import_module"} and node.args:
                imported = node.args[0]
                if isinstance(imported, ast.Constant) and isinstance(imported.value, str):
                    if _module_violation(imported.value):
                        found.append(f"{relative}:{node.lineno}: dynamically imports {imported.value}")
        if _writes_sys_modules(node):
            if relative not in DYNAMIC_LOAD_TESTS:
                found.append(f"{relative}:{node.lineno}: writes sys.modules")
            elif "spec_from_file_location" not in source or "module_from_spec" not in source:
                found.append(f"{relative}:{node.lineno}: sys.modules write is not a standard isolated loader")
    return found


class StaticAssemblyRetirementTest(unittest.TestCase):
    def test_runtime_assembly_mechanisms_and_positional_modules_are_absent(self) -> None:
        violations = [
            violation
            for path in _python_files()
            for violation in _violations(path)
        ]
        self.assertEqual(violations, [], "runtime assembly must remain retired")

    def test_only_standard_isolated_test_loaders_register_sys_modules(self) -> None:
        observed = {
            path.relative_to(Path(REPO_ROOT)).as_posix()
            for path in _python_files()
            if any(_writes_sys_modules(node) for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))))
        }
        self.assertEqual(observed, DYNAMIC_LOAD_TESTS)


if __name__ == "__main__":
    unittest.main()
