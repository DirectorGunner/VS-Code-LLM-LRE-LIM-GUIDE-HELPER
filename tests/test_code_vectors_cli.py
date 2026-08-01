"""Focused Q11/Q12 routing, alias, help, renamed-operation, and search model-path dispatch tests."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests._fixture_isolation import (
    assert_no_violations,
    clear_violations,
    guard_mkdir,
    guard_path,
    temp_test_root,
)
from tests._harness import kaizen
from kaizen_components.code_vectors import command
from kaizen_components.code_vectors import search as search_module
from kaizen_components.code_vectors.embedding import resolve_embedding_model_path
from kaizen_components.code_vectors.profiles import (
    DEFAULT_EMBEDDING_REVISION,
    DEFAULT_RERANKER_REVISION,
)
from kaizen_components.code_vectors.reranker import resolve_reranker_model_path
from kaizen_components.command_dispatch.parser import build_parser


VALID_CONFIGURATION = """schema_version = 1

[code_vectors]
embedding_runtime = "PyTorch"
embedding_model = "models/hub/models--Qwen--Qwen3-Embedding-8B"
reranker_runtime = "PyTorch"
reranker_model = "models/hub/models--Qwen--Qwen3-Reranker-8B"
"""


class CodeVectorRoutingTest(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self._temporary.cleanup)
        self.root = Path(self._temporary.name)

    def test_q12_code_vectors_alias_and_help_match(self) -> None:
        rc_code, by_code = kaizen(self.root, "Q12", "--action", "help")
        rc_alias, by_alias = kaizen(self.root, "code-vectors", "--action", "help")
        self.assertEqual(rc_code, 0, by_code)
        self.assertEqual(rc_alias, 0, by_alias)
        self.assertEqual(by_code, by_alias)
        self.assertEqual(by_code["operation"], "Q12")
        self.assertEqual(by_code["alias"], "code-vectors")
        # Exact, not a superset: the action set is Q12's published contract, so widening it is a
        # deliberate edit here. ``maintenance`` (plan task 5.4) is an ACTION rather than a new
        # operation code precisely because a code would need a row in the I.6 Command surface table
        # of a defining document, which is owner-permission-only.
        self.assertEqual(
            set(by_code["actions"]),
            {
                "help",
                "maintenance",
                "profile-inspect",
                "profile-promote",
                "reranker-activate",
                "search",
                "status",
                "vector-update",
            },
        )

    def test_q11_code_audit_alias_reaches_q11(self) -> None:
        rc, payload = kaizen(self.root, "code-audit", "--action", "help")
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload["operation"], "Q11")

    def test_removed_code_line_audit_is_actionable_tombstone(self) -> None:
        rc, payload = kaizen(self.root, "code-line-audit", "--action", "help")
        self.assertEqual(rc, 2, payload)
        self.assertEqual(payload["code"], "DENIED_OPERATION_RENAMED")
        self.assertEqual(payload["canonical_operation"], "Q11")
        self.assertEqual(payload["replacement"], "code-audit")
        self.assertIn("code-audit", payload["required_action"])


class CodeVectorSearchModelPathTest(unittest.TestCase):
    """Q12 search must never be handed a default-revision snapshot path.

    ``search()`` reads the *active* profile revision and resolves the snapshot from it
    (``search.py:426-427``, ``:461``), and both resolvers refuse a directory whose name is not that
    revision (``embedding.py:199-204``, ``reranker.py:229-234``). Handing search a default-revision
    path therefore denies with ``DENIED_Q12_MODEL_LOCATION`` whenever active differs from default,
    so the dispatch boundary must pass the operator's explicit path or nothing at all.
    """

    def setUp(self) -> None:
        clear_violations()
        self.addCleanup(assert_no_violations)
        self.root = self.enterContext(temp_test_root(prefix="kaizen-q12-search-"))
        self.devroot = guard_mkdir(self.root / "devroot", test_root=self.root)
        self.workspace = guard_mkdir(self.devroot / "workspace", test_root=self.root)
        guard_path(self.workspace / "configuration.toml", test_root=self.root).write_text(
            VALID_CONFIGURATION, encoding="utf-8"
        )

    def _snapshot(self, directory: str, revision: str) -> Path:
        return guard_mkdir(
            self.devroot / "models" / "hub" / directory / "snapshots" / revision,
            test_root=self.root,
            parents=True,
        )

    def _search_arguments(self, *extra: str) -> dict[str, object]:
        """Dispatch a real parsed Q12 search and return the keyword arguments handed to ``search()``."""

        args = build_parser().parse_args([
            "Q12",
            "--action", "search",
            "--query", "vector search",
            "--workspace-root", str(self.workspace),
            "--dev-root", str(self.devroot),
            *extra,
        ])
        recorded: dict[str, object] = {}

        def record(**keywords: object) -> dict[str, object]:
            recorded.update(keywords)
            return {"status": "OK", "mode": "reranked", "scope": "line", "file_results": [], "line_results": []}

        with patch.object(command, "validate_current_runtime"), patch.object(search_module, "search", record):
            payload = command.code_vectors(args)
        self.assertEqual(payload["operation"], "Q12")
        return recorded

    def test_search_receives_no_default_revision_model_paths(self) -> None:
        recorded = self._search_arguments()

        self.assertIsNone(
            recorded["model_path"],
            f"search must resolve the active embedding revision, not {DEFAULT_EMBEDDING_REVISION}",
        )
        self.assertIsNone(
            recorded["reranker_path"],
            f"search must resolve the active reranker revision, not {DEFAULT_RERANKER_REVISION}",
        )

    def test_search_receives_the_explicit_snapshot_paths_when_given(self) -> None:
        embedding = self._snapshot("models--Qwen--Qwen3-Embedding-8B", "e" * 40)
        reranker = self._snapshot("models--Qwen--Qwen3-Reranker-8B", "r" * 40)

        recorded = self._search_arguments(
            "--embedding-model-path", str(embedding),
            "--reranker-model-path", str(reranker),
        )

        self.assertEqual(recorded["model_path"], str(embedding))
        self.assertEqual(recorded["reranker_path"], str(reranker))

    def test_omitted_path_resolves_the_active_revision_snapshot(self) -> None:
        """The precondition the fix rests on: with no explicit path, the resolvers select the active revision."""

        active = "a" * 40
        self._snapshot("models--Qwen--Qwen3-Embedding-8B", DEFAULT_EMBEDDING_REVISION)
        self._snapshot("models--Qwen--Qwen3-Reranker-8B", DEFAULT_RERANKER_REVISION)
        embedding = self._snapshot("models--Qwen--Qwen3-Embedding-8B", active)
        reranker = self._snapshot("models--Qwen--Qwen3-Reranker-8B", active)

        self.assertEqual(resolve_embedding_model_path(self.devroot, active, None), embedding.resolve())
        self.assertEqual(resolve_reranker_model_path(self.devroot, active, None), reranker.resolve())


if __name__ == "__main__":
    unittest.main()
