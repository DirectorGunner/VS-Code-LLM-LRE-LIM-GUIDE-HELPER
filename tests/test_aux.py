"""Regressions for references that break on a fresh clone.

skill_package_prompt_builder.py used to read external skill-drafting scripts at module
top level; on a clone without the skills junction that raised FileNotFoundError before
the script could run. The read is now guarded, so importing it must always succeed and
the helper must return a stub string for a missing file.

The same rename that relocated that script also left dead path references across the
repository's prose, which nothing caught. The doc-link contract closes that: cases in
``tests/doc_link_cases/link_contract.py``.
"""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

from tests._harness import REPO_ROOT
from tests._fixture_isolation import inherited_test_root
from tests.doc_link_cases.link_contract import DocLinkContractPart

PROMPT_BUILDER = REPO_ROOT / "docs" / "legacy_scripts" / "skill_package_prompt_builder.py"


class PromptBuilderImportTest(unittest.TestCase):
    def test_imports_and_canonical_checker_is_guarded(self):
        spec = importlib.util.spec_from_file_location("spb_under_test", PROMPT_BUILDER)
        self.assertIsNotNone(spec)
        self.assertIsNotNone(spec.loader)
        module = importlib.util.module_from_spec(spec)
        # Register before exec so @dataclass definitions can resolve their own module.
        sys.modules[spec.name] = module
        self.addCleanup(sys.modules.pop, spec.name, None)
        spec.loader.exec_module(module)  # must not raise (was the Blocker)

        stub = module._read_canonical_checker("definitely-missing-checker-xyz.py")
        self.assertIsInstance(stub, str)
        self.assertTrue(stub.startswith("#"), stub)

        with tempfile.TemporaryDirectory(prefix="prompt-builder-", dir=inherited_test_root()) as temp:
            checker = Path(temp) / ".agents" / "skills" / "skill-drafting" / "scripts" / "present.py"
            checker.parent.mkdir(parents=True)
            checker.write_text("print('present')\n", encoding="utf-8")
            module.REPO_ROOT = Path(temp)
            self.assertEqual(module._read_canonical_checker("present.py"), "print('present')\n")

        self.assertIsInstance(module.CANONICAL_CLAUDE_USAGE_CHECKER, str)
        self.assertIsInstance(module.CANONICAL_CODEX_USAGE_CHECKER, str)


class DocLinkContractTest(DocLinkContractPart, unittest.TestCase):
    """Repository-relative path references in tracked prose must resolve; see the cases module."""
