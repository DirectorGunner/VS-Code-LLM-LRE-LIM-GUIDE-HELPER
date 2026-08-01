"""The zero-call-site proof CODEX V-04 gates each endpoint removal on, per endpoint.

V-04's stop condition is stated per endpoint — "do not remove an endpoint until its entire call-site
inventory has a passing typed replacement" — so the claims below are made one endpoint at a time
rather than as one aggregate. Four endpoints leave in this task:

- ``vector/exec`` and its client seam ``ShardConn`` / ``_ShardCursor`` / ``shard_conn`` / ``shard_read``.
- ``vector/table-read``, whose ``where`` was interpolated straight into ``SELECT * FROM <table>`` and
  whose table name was CALLER-CHOSEN — ARC-064 bars both, so the operation goes rather than the clause.
- ``vector/table-write`` as a protocol operation; 6.2 already removed its client seam.
- ``SHARD_TABLES``, the whitelist that existed only to bound a caller-chosen table name.

**A grep-based proof is red on a correct tree**, which is the trap recorded against task 3.4's proof
method and confirmed again here: ``code_audit/command.py:165``, ``code_vectors/maintenance.py:76``,
``database_lifecycle/queries_and_integrity.py:242`` and two comments inside ``vector_funnel.py``
all name these symbols in PROSE. Discovery is therefore ``ast``-based, through
``tests/vector_sql_boundary_cases/sql_surface.name_references`` — task R4's helper, reused rather than
re-implemented, which already counts an attribute, a bare name and a live (non-docstring) string and
which carries its own mutation proof. The string form matters: a retired symbol hides in
``getattr(obj, "name")`` and in embedded subprocess scripts, and this repository has both.

The test tree is swept as well as the engine tree, because a test that still names a deleted seam is
a broken test, not a passing one. The modules whose whole job is to assert these names are ABSENT are
exempt, and the exemption is pinned twice: each exempt module must exist, and each must actually name
a retired symbol — an exemption that has stopped describing an absence proof would otherwise be a
hiding place for a live call site.
"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

from kaizen_components import vector_funnel, vector_store
from kaizen_components.vector_funnel import FUNNEL_PROTOCOL, FunnelService
from tests._harness import REPO_ROOT
from tests.vector_sql_boundary_cases import sql_surface

PACKAGE_ROOT = Path(REPO_ROOT) / "kaizen_components"
TEST_ROOT = Path(REPO_ROOT) / "tests"
SEAM_MODULE = "vector_store.py"
FUNNEL_MODULE = "vector_funnel.py"

# The client seam ``vector/exec`` was reached through. ARC-064 retains no compatibility path, and a
# defined-but-callerless seam is one.
RETIRED_CLIENT_SYMBOLS = ("ShardConn", "_ShardCursor", "shard_conn", "shard_read", "table_read")
# The operation strings. Kept separate from the symbols because they are only ever literals.
RETIRED_OPS = ("vector/exec", "vector/table-read", "vector/table-write")
# The handlers that served them, and the whitelist that existed only to bound a caller-chosen table.
RETIRED_HANDLERS = ("_exec", "_table_read", "_table_write")
RETIRED_FUNNEL_NAMES = ("SHARD_TABLES",)

# Modules whose purpose is to assert these seam names are gone. Anything else naming one is a live
# site. The list is deliberately minimal: a module that merely discusses the seam in prose needs no
# exemption, because prose is not a reference. Kept honest by the two tests at the foot of this file.
ABSENCE_PROOF_MODULES = (
    "funnel_protocol_cases/zero_call_site.py",
    "typed_read_cases/read_surface.py",
    "vector_sql_boundary_cases/boundary.py",
    "vector_sql_boundary_cases/sql_surface.py",
)
_EXEMPT = frozenset((TEST_ROOT / relative).resolve() for relative in ABSENCE_PROOF_MODULES)


def _defines(relative: str, symbol: str) -> bool:
    """Whether ``kaizen_components/<relative>`` still declares ``symbol`` at module level."""

    tree = ast.parse((PACKAGE_ROOT / relative).read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) \
                and node.name == symbol:
            return True
        if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == symbol for target in node.targets):
            return True
    return False


def _methods(class_name: str) -> set[str]:
    tree = ast.parse((PACKAGE_ROOT / FUNNEL_MODULE).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            return {child.name for child in node.body
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))}
    raise AssertionError(f"{FUNNEL_MODULE} declares no class named {class_name}")


class RetiredClientSeamTest(unittest.TestCase):
    """Endpoint 1 of 4: ``vector/exec``'s client seam is defined nowhere and named nowhere."""

    def test_vector_store_defines_none_of_the_retired_seam_names(self) -> None:
        for symbol in RETIRED_CLIENT_SYMBOLS:
            with self.subTest(symbol=symbol):
                self.assertFalse(_defines(SEAM_MODULE, symbol),
                                 f"vector_store still defines {symbol}")

    def test_the_retired_seam_names_are_absent_from_the_imported_module(self) -> None:
        """The source check alone would miss a re-export or an alias assigned elsewhere."""

        for symbol in RETIRED_CLIENT_SYMBOLS:
            with self.subTest(symbol=symbol):
                self.assertFalse(hasattr(vector_store, symbol),
                                 f"vector_store still exposes {symbol} at runtime")

    def test_no_engine_module_names_a_retired_seam(self) -> None:
        for symbol in RETIRED_CLIENT_SYMBOLS:
            with self.subTest(symbol=symbol):
                self.assertEqual(sql_surface.name_references(PACKAGE_ROOT, symbol), [])

    def test_no_test_module_names_a_retired_seam_outside_the_absence_proofs(self) -> None:
        """A test still calling a deleted seam is a broken test; it must not survive the removal."""

        for symbol in RETIRED_CLIENT_SYMBOLS:
            with self.subTest(symbol=symbol):
                self.assertEqual(
                    sql_surface.name_references(TEST_ROOT, symbol, exempt=_EXEMPT), [])


class RetiredFunnelEndpointTest(unittest.TestCase):
    """Endpoints 2-4: the operations, their handlers, and the caller-chosen-table whitelist."""

    def test_the_funnel_declares_no_handler_for_a_retired_operation(self) -> None:
        methods = _methods("FunnelService")
        for handler in RETIRED_HANDLERS:
            with self.subTest(handler=handler):
                self.assertNotIn(handler, methods)

    def test_the_live_dispatch_table_carries_no_retired_operation(self) -> None:
        """Asserted against the real mapping the daemon dispatches on, not a source reading."""

        service = object.__new__(FunnelService)
        dispatched = set(FunnelService.dispatch(service))
        for op in RETIRED_OPS:
            with self.subTest(op=op):
                self.assertNotIn(op, dispatched)

    def test_the_dispatch_table_is_not_empty(self) -> None:
        """Non-vacuity: an empty table would satisfy every claim above and serve nothing."""

        service = object.__new__(FunnelService)
        self.assertGreater(len(FunnelService.dispatch(service)), 20)

    def test_no_engine_module_names_a_retired_operation(self) -> None:
        for op in RETIRED_OPS:
            with self.subTest(op=op):
                self.assertEqual(sql_surface.name_references(PACKAGE_ROOT, op), [])

    def test_the_caller_chosen_table_whitelist_is_gone(self) -> None:
        """``SHARD_TABLES`` bounded a table name the CLIENT picked; with no such op it is dead."""

        for symbol in RETIRED_FUNNEL_NAMES:
            with self.subTest(symbol=symbol):
                self.assertFalse(_defines(FUNNEL_MODULE, symbol))
                self.assertFalse(hasattr(vector_funnel, symbol))
                self.assertEqual(sql_surface.name_references(PACKAGE_ROOT, symbol), [])


class ZeroCallSiteDiscoveryTest(unittest.TestCase):
    """The sweep's own honesty: silence must mean absence, never blindness."""

    def test_the_sweep_can_actually_see_a_live_reference(self) -> None:
        """A surviving typed op is named in both trees; if the sweep reads nothing, it is blind."""

        self.assertNotEqual(sql_surface.name_references(PACKAGE_ROOT, "iter_shard_id_pages"), [])
        self.assertNotEqual(sql_surface.name_references(PACKAGE_ROOT, "vector/id-page"), [])

    def test_the_sweep_sees_a_reference_hidden_in_a_string(self) -> None:
        """The form CLAUDE F-09's grep-based proof missed, and the form this repository still uses."""

        self.assertNotEqual(sql_surface.name_references(TEST_ROOT, "vector_store.request"), [])

    def test_every_exempt_module_exists(self) -> None:
        for relative in ABSENCE_PROOF_MODULES:
            with self.subTest(module=relative):
                self.assertTrue((TEST_ROOT / relative).is_file(), relative)

    def test_every_exempt_module_is_actually_an_absence_proof(self) -> None:
        """An exemption that stopped naming a retired symbol is a hiding place, not an exemption."""

        watched = RETIRED_CLIENT_SYMBOLS
        for relative in ABSENCE_PROOF_MODULES:
            with self.subTest(module=relative):
                text = (TEST_ROOT / relative).read_text(encoding="utf-8")
                self.assertTrue(any(name in text for name in watched),
                                f"{relative} is exempt but names no retired symbol")


class RemovalCoherenceTest(unittest.TestCase):
    """What replaced each endpoint is present, so the removal is a migration and not a subtraction."""

    def test_the_typed_replacements_for_every_removed_endpoint_are_dispatched(self) -> None:
        service = object.__new__(FunnelService)
        dispatched = set(FunnelService.dispatch(service))
        for op in ("vector/id-page", "vector/status-projection", "vector/build-state",
                   "vector/profile-read", "vector/file-status-page", "vector/integrity-facts",
                   "vector/build-commit", "vector/converge", "vector/profile-counts"):
            with self.subTest(op=op):
                self.assertIn(op, dispatched)

    def test_the_protocol_number_records_that_the_wire_contract_changed(self) -> None:
        self.assertGreater(FUNNEL_PROTOCOL, 1)
