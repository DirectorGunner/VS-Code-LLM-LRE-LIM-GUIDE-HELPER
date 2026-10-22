"""Python binding and family import checks parse source without executing the audited module."""

import ast
import tempfile
import textwrap
import unittest
from pathlib import Path

from kaizen_components.savmi.contract import FAMILIES
from kaizen_components.verify.code_audit.checks import _family_findings, _python_findings
from kaizen_components.verify.code_line_audit_scan import audit_file


class AuditBindingTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="lint-bindings-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def findings(self, source):
        path = self.root / "bindings.py"
        path.write_text(textwrap.dedent(source), encoding="utf-8")
        record = audit_file(path, workspace=self.root, checked_at="2026-09-27T00:00:00Z")
        return _python_findings(record, path.name)

    def observed(self, source):
        return {finding.observed for finding in self.findings(source)}

    def test_module_exception_alias_inside_with_is_bound(self):
        self.assertEqual(self.observed("""
            with open(__file__) as source:
                try:
                    source.read()
                except OSError as error:
                    print(error)
        """), set())

    def test_module_exception_group_alias_is_bound(self):
        self.assertEqual(self.observed("""
            try:
                pass
            except* ValueError as errors:
                print(errors)
        """), set())

    def test_module_pattern_captures_are_bound(self):
        cases = (
            ('{"value": value, **remaining}', "value, remaining"),
            ("[head, *tail]", "head, tail"),
            ("value as whole", "value, whole"),
        )
        for pattern, arguments in cases:
            with self.subTest(pattern=pattern):
                source = f"match {{}}:\n    case {pattern}:\n        print({arguments})\n"
                self.assertEqual(self.observed(source), set())

    def test_local_exception_alias_does_not_define_an_external_global(self):
        self.assertEqual(self.observed("""
            def handle():
                try:
                    pass
                except ValueError as error:
                    print(error)
            print(error)
        """), {"error"})
        self.assertEqual(self.observed("""
            def outer():
                global error
                def handle():
                    try:
                        pass
                    except ValueError as error:
                        print(error)
            print(error)
        """), {"error"})

    def test_local_pattern_capture_does_not_define_an_external_global(self):
        self.assertEqual(self.observed("""
            def handle(value):
                match value:
                    case {"key": captured}:
                        return captured
            print(captured)
        """), {"captured"})

    def test_class_exception_alias_does_not_define_a_method_global(self):
        self.assertEqual(self.observed("""
            class Handler:
                try:
                    pass
                except ValueError as error:
                    print(error)
                def read(self):
                    return error
        """), {"error"})

    def test_handler_keeps_genuinely_unresolved_names(self):
        self.assertEqual(self.observed("""
            try:
                pass
            except ValueError as error:
                print(error, missing)
        """), {"missing"})

    def test_wildcard_pattern_does_not_bind_an_underscore(self):
        self.assertEqual(self.observed("match {}:\n    case _:\n        print(_)\n"), {"_"})

    def test_deletion_does_not_define_a_name(self):
        self.assertEqual(self.observed("del missing\nprint(missing)\n"), {"missing"})
        self.assertEqual(self.observed("""
            def handle():
                try:
                    pass
                except ValueError as missing:
                    print(missing)
            del missing
            print(missing)
        """), {"missing"})

    def test_explicit_global_stores_and_imports_remain_bound(self):
        self.assertEqual(self.observed("""
            def initialize():
                global answer, math
                answer = 42
                import math
            initialize()
            print(answer, math.pi)
        """), set())

    def test_explicit_global_exception_alias_is_bound(self):
        self.assertEqual(self.observed("""
            def handle():
                global error
                try:
                    pass
                except ValueError as error:
                    print(error)
        """), set())

    def test_explicit_global_pattern_captures_are_bound(self):
        self.assertEqual(self.observed("""
            def handle(value):
                global captured, remaining
                match value:
                    case {"key": captured, **remaining}:
                        print(captured, remaining)
        """), set())

    def test_star_import_dynamic_execution_and_syntax_findings_remain(self):
        for source, expected in (
            ("from unavailable import *\n", {"star-import"}),
            ("exec('value = 1')\n", {"dynamic-globals"}),
            ("globals()['value'] = 1\n", {"dynamic-globals"}),
            ("if True print('invalid')\n", {"parse-failed"}),
        ):
            with self.subTest(expected=expected):
                self.assertEqual(self.observed(source), expected)

    def family_imports(self, relative, lines):
        path = self.root.joinpath(*relative.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
        record = audit_file(path, workspace=self.root, checked_at="2026-10-09T00:00:00Z")
        return {(finding.line, finding.observed) for finding in _python_findings(record, relative)
                if finding.finding_type == "family-independence"}

    def test_imports_between_family_folders_are_findings_at_any_depth(self):
        found = self.family_imports("kaizen_components/scope/fixture.py", (
            "import kaizen_components.adapt.plan_lifecycle",
            "from kaizen_components.adapt import task_lifecycle",
            "from kaizen_components import manage",
            "from ..verify import service",
            "from .. import improve",
            "def lazy():",
            "    from kaizen_components.adapt.plan_lifecycle import transition",
            "    return transition",
        ))
        self.assertEqual(found, {
            (1, "kaizen_components.adapt.plan_lifecycle"), (2, "kaizen_components.adapt"),
            (3, "kaizen_components.manage"), (4, "kaizen_components.verify"), (5, "kaizen_components.improve"),
            (7, "kaizen_components.adapt.plan_lifecycle"),
        })

    def test_the_shared_top_level_and_the_own_family_are_not_findings(self):
        own = ("from kaizen_components.scope import plan_authoring", "from kaizen_components import db, plan_state",
               "from . import task_creation", "from .languages import english", "import json")
        self.assertEqual(self.family_imports("kaizen_components/scope/fixture.py", own), set())
        self.assertEqual(self.family_imports("kaizen_components/scope/__init__.py", ("from . import fixture",)),
                         set())
        across = ("from kaizen_components.adapt import plan_lifecycle",)
        self.assertEqual(self.family_imports("kaizen_components/plan_records_fixture.py", across), set())
        self.assertEqual(self.family_imports("tests/records/test_fixture.py", across), set())

    def test_no_family_folder_imports_another(self):
        repository = Path(__file__).resolve().parents[1]
        found = []
        for family in FAMILIES:
            for path in sorted((repository / "kaizen_components" / family).rglob("*.py")):
                relative = path.relative_to(repository).as_posix()
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=relative)
                found += [(finding.path, finding.line, finding.observed)
                          for finding in _family_findings(tree, relative, "")]
        self.assertEqual(found, [])

    def test_monitor_close_fixture_has_no_unresolved_exception_alias(self):
        repository = Path(__file__).resolve().parents[1]
        path = repository / "tests" / "reprose" / "monitor_close_fixture.py"
        record = audit_file(path, workspace=repository, checked_at="2026-09-27T00:00:00Z")
        self.assertEqual(_python_findings(record, path.relative_to(repository).as_posix()), [])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.verify.code_audit.checks",
        "kaizen_components.verify.code_line_audit_scan",
    ],
    "effect": "filesystem",
}


if __name__ == "__main__":
    unittest.main()
