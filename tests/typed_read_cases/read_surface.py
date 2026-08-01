"""Plan task 6.1's own end state: no vector READ reaches an untyped funnel endpoint any more.

This is the assertion 6.1 exists to make, and it is deliberately narrower than the D-02 removal
ledger in ``tests/vector_sql_boundary_cases/boundary.py``. That ledger is a shrink-only ratchet over
the whole ``ShardConn`` seam and stays shrink-only until task 6.3 deletes the seam, because task 6.2
still owes the seam its two mutations. What 6.1 finishes is the READ half, and a shrink-only ratchet
cannot say "finished" — so the three claims below are hard:

1. ``vector_store.table_read`` — the endpoint carrying the free-form ``where`` ARC-064 forbids — has
   zero call sites in ``kaizen_components/``.
2. ``vector_store.shard_read`` has zero call sites in ``kaizen_components/``.
3. No function in ``kaizen_components/`` holds a ``shard_conn`` handle at all. When 6.1 landed this
   was "the one surviving consumer issues only UPDATE statements" — its two profile-count UPDATEs,
   the mutations 6.1 could not take. **Task 6.2 moved them onto ``vector/profile-counts``**, so the
   claim tightens from "reads only" to "nothing", which is what a finished seam looks like. The
   ratchet in ``boundary.py`` stays shrink-only until 6.3 deletes the seam itself.

Discovery is from source with ``ast``, not ``grep``: ``code_vectors/maintenance.py`` and
``vector_funnel.py`` still discuss ``ShardConn`` and ``vector/table-write`` in prose — deliberately, as
the retirement record explaining why the typed transaction replaced the old path — so a textual sweep is
red on a correct tree. The same trap recorded against task 3.4's proof method.
"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

from tests._harness import REPO_ROOT

PACKAGE = Path(REPO_ROOT) / "kaizen_components"
SEAM_MODULE = "vector_store.py"


def _call_sites(name: str) -> list[str]:
    """Every call of ``name`` in the engine package, excluding the module that defines it."""

    sites: list[str] = []
    for path in sorted(PACKAGE.rglob("*.py")):
        relative = path.relative_to(PACKAGE).as_posix()
        if relative == SEAM_MODULE:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            function = node.func
            label = function.attr if isinstance(function, ast.Attribute) else getattr(function, "id", "")
            if label == name:
                sites.append(f"{relative}:{node.lineno}")
    return sites


def _seam_statement_verbs() -> dict[str, list[str]]:
    """Every SQL literal passed to a ``.execute`` on a ``shard_conn`` handle, by owning function."""

    verbs: dict[str, list[str]] = {}
    for path in sorted(PACKAGE.rglob("*.py")):
        relative = path.relative_to(PACKAGE).as_posix()
        if relative == SEAM_MODULE:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for owner in ast.walk(tree):
            if not isinstance(owner, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            handles = {
                target.id
                for node in ast.walk(owner)
                if isinstance(node, ast.Assign)
                for target in node.targets
                if isinstance(target, ast.Name)
                and isinstance(node.value, ast.Call)
                and getattr(node.value.func, "attr", "") == "shard_conn"
            }
            if not handles:
                continue
            for node in ast.walk(owner):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and node.func.attr == "execute"
                        and isinstance(node.func.value, ast.Name)
                        and node.func.value.id in handles and node.args):
                    verbs.setdefault(f"{relative}:{owner.name}", []).append(
                        _leading_verb(node.args[0]))
    return verbs


def _leading_verb(node: ast.expr) -> str:
    """The SQL verb a statement expression starts with, or ``<dynamic>`` when it cannot be read."""

    while isinstance(node, ast.JoinedStr) and node.values:
        node = node.values[0]
    if isinstance(node, ast.BinOp):
        return _leading_verb(node.left)
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value.strip().split(" ", 1)[0].upper()
    return "<dynamic>"


class TypedReadSurfaceTest(unittest.TestCase):
    """The read half of the funnel is typed; only mutations remain on the old seam."""

    def test_the_free_form_table_read_has_no_engine_call_site(self) -> None:
        """``vector/table-read``'s ``where`` is interpolated into SQL; nothing may reach it."""

        self.assertEqual(_call_sites("table_read"), [])

    def test_the_shard_read_closure_seam_has_no_engine_call_site(self) -> None:
        self.assertEqual(_call_sites("shard_read"), [])

    def test_no_engine_function_holds_a_shard_conn_handle(self) -> None:
        """Task 6.2 moved the last consumer's UPDATEs onto ``vector/profile-counts``.

        Any name reappearing here is a statement back on ``vector/exec``, read or write alike.
        """

        self.assertEqual(sorted(_seam_statement_verbs()), [])

    def test_the_shard_conn_constructor_itself_has_no_engine_call_site(self) -> None:
        """The stronger half of the same claim: nothing even asks for a handle."""

        self.assertEqual(_call_sites("shard_conn"), [])

    def test_the_discovery_can_actually_see_a_statement(self) -> None:
        """Non-vacuity: a sweep that reads nothing would report a clean surface forever."""

        probe = ast.parse(
            "def go():\n"
            "    conn = vector_store.shard_conn('code-vectors')\n"
            "    conn.execute('SELECT 1 FROM code_vector_file_profiles')\n"
        )
        owner = probe.body[0]
        assert isinstance(owner, ast.FunctionDef)
        statements = [
            _leading_verb(node.args[0])
            for node in ast.walk(owner)
            if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "execute" and node.args
        ]
        self.assertEqual(statements, ["SELECT"])
