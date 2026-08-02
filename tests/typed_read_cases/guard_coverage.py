"""Audit gap 4: nothing asserted that a dispatched READ handler still calls ``_require_read_schema``.

``malformed_fields.ops_enforcing_the_read_schema`` derives the typed-read op list from
``FunnelService.dispatch()`` instead of restating it, which closed the "an op is missing from the
list" hole that once hid ``vector/self-smoke``. It cannot close this one, and says so: the
derivation is keyed on the guard, so a handler that omits the guard never enters the enumeration and
its absence is invisible rather than detectable. The behavioural denials in that module have the same
shape -- they loop over the ops already known to be guarded.

The missing axis is the dispatch table itself. Enumerate every operation ``handle`` can route to,
classify each one, and require the classification to be an exact partition of the table:

1. a declared typed read must REACH ``_require_read_schema``;
2. every other dispatched op either reaches ``_require_mutation_schema`` -- the write-half guard
   whose own coverage ``tests/typed_mutation_cases/mutation_parity.py`` asserts -- or is named in
   ``UNTYPED_LEGACY_OPS`` with a written reason.

Absence is then detectable in both directions. A read handler that loses its guard fails claim 1 and
is NAMED, handler and all. A new dispatched op carrying no guard matches nothing and fails claim 2,
also named, so it cannot sit outside the proof the way ``vector/self-smoke`` did.

The table is enumerated at RUNTIME -- ``dispatch`` reads only class attributes, so an uninitialised
instance suffices and no shard, funnel, or database is opened -- while the guard is found with
``ast``, never ``grep``. ``vector_funnel.py`` discusses retired symbols in prose, so a textual sweep
goes red on a correct tree; that trap is recorded in ``read_surface.py`` and against task 3.4's proof
method, and ``test_a_docstring_naming_the_guard_is_not_a_call_to_it`` below pins the distinction.
"""

from __future__ import annotations

import ast
import unittest
from collections.abc import Mapping
from pathlib import Path

from kaizen_components.vector_funnel import FunnelService
from tests._harness import REPO_ROOT
from tests.typed_read_cases.malformed_fields import (
    COMMON_READ_OPS,
    EVIDENCE_READ_OPS,
    FILE_SCHEMA_OPS,
    TYPED_READ_OPS,
)

FUNNEL_SOURCES = tuple(
    Path(REPO_ROOT) / "kaizen_components" / name
    for name in (
        "vector_funnel_dispatch.py",
        "vector_funnel_mutations.py",
        "vector_funnel_files.py",
    )
)
READ_GUARD = "_require_read_schema"
MUTATION_GUARD = "_require_mutation_schema"

# Imported rather than restated, so "these ops serve a typed read" is declared once and the
# behavioural denials and this coverage claim cannot disagree about which ops they mean. Nine:
# the typed reads plus ``vector/snapshot``, a file operation on the same read schema version.
DECLARED_READ_OPS = (
    frozenset(TYPED_READ_OPS) | frozenset(EVIDENCE_READ_OPS) | frozenset(COMMON_READ_OPS)
    | FILE_SCHEMA_OPS
)

# Dispatched operations that reach NEITHER schema guard, each with the reason it is exempt from the
# read guard. Recorded, not endorsed: two of them are unversioned reads, and versioning them is a
# wire change for every existing client rather than a test fix. The point of writing the reason down
# is that a future exemption has to be written down too -- a silent one is how this gap returns.
UNTYPED_LEGACY_OPS: dict[str, str] = {
    "vector/status": "reads no caller argument at all -- the handler's parameter is ``_args`` and "
                     "the corpus type selects the statement -- so there is no parameter schema to "
                     "version",
    "vector/search": "predates ARC-064's typed read schema and is still on the wire; its scope and "
                     "storage resolve through this module's closed ``VECTOR_TABLES`` mapping and an "
                     "unknown pair is DENIED_VECTOR_SCOPE_UNKNOWN, so no identifier crosses the wire",
    "vector/id-page": "same family as ``vector/search`` -- added as the bounded replacement for an "
                      "unbounded id SELECT before the read schema existed; table and column come "
                      "from ``VECTOR_TABLES``, never from the caller",
    "vector/pragma": "reads one PRAGMA from the closed ``SHARD_PRAGMAS`` vocabulary; an unknown "
                     "name is DENIED_VECTOR_PRAGMA_UNKNOWN",
    "vector/upsert": "a mutation, not a read: it brackets its own BEGIN IMMEDIATE..COMMIT. The read "
                     "guard is not the guard it is missing",
}


def _dispatched_handlers() -> dict[str, str]:
    """Every dispatched operation, mapped to the name of the method that serves it.

    Read from the live mapping ``handle`` dispatches on rather than from a source reading of it, so
    the enumeration cannot drift from the wire. An uninitialised instance is enough because
    ``dispatch`` touches only class attributes; nothing here opens a shard or a database.
    """
    table = FunnelService.dispatch(object.__new__(FunnelService))
    return {op: handler.__func__.__name__ for op, handler in table.items()}


def _service_methods() -> dict[str, ast.FunctionDef]:
    """Every method composing ``FunnelService``, by name, parsed from its bounded mixins."""
    methods: dict[str, ast.FunctionDef] = {}
    for source in FUNNEL_SOURCES:
        tree = ast.parse(source.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name.startswith("Funnel"):
                methods.update(
                    (child.name, child) for child in node.body
                    if isinstance(child, ast.FunctionDef)
                )
    if not methods:
        raise AssertionError("vector funnel implementation declares no service methods")
    return methods


def _callees(node: ast.AST) -> set[str]:
    """Every name CALLED anywhere inside ``node`` -- bare call and attribute call alike.

    Nested closures are included on purpose: a guard raised inside the ``apply`` a handler hands to
    ``_transaction`` is still a guard the request meets. A name that only appears in a docstring or a
    comment is not a call and does not appear here, which is the whole reason this is ``ast``.
    """
    return {call.func.attr if isinstance(call.func, ast.Attribute) else getattr(call.func, "id", "")
            for call in ast.walk(node) if isinstance(call, ast.Call)}


def _reaches_guard(handler: str, guard: str, methods: Mapping[str, ast.FunctionDef]) -> bool:
    """Whether ``FunnelService.<handler>`` calls ``guard``, directly or through ONE ``self`` helper.

    One level of delegation, resolved rather than assumed, because a check keyed on direct calls
    alone reports a false positive the moment a handler hoists its schema check into a helper -- the
    shape ``_require_corpus`` already has next door. A deeper chain fails, deliberately: the useful
    property of this check is that it can name the unguarded handler, and a resolver that follows
    delegation until it finds something loses exactly that.
    """
    body = methods.get(handler)
    if body is None:
        raise AssertionError(f"vector funnel implementation declares no handler named {handler}")
    calls = _callees(body)
    if guard in calls:
        return True
    return any(guard in _callees(methods[name]) for name in calls if name in methods)


def _probe_methods(source: str) -> dict[str, ast.FunctionDef]:
    """The methods of a synthetic one-class module, for the non-vacuity probes."""
    owner = ast.parse(source).body[0]
    assert isinstance(owner, ast.ClassDef)
    return {child.name: child for child in owner.body if isinstance(child, ast.FunctionDef)}


class ReadSchemaGuardCoverageTest(unittest.TestCase):
    """Every read the funnel dispatches reaches the read-schema guard, or is a named exemption."""

    def setUp(self) -> None:
        self.handlers = _dispatched_handlers()
        self.methods = _service_methods()

    def test_every_dispatched_op_resolves_to_a_declared_method(self) -> None:
        """Non-vacuity of the enumeration: an unresolvable handler must be loud, never skipped."""

        self.assertTrue(self.handlers, "FunnelService.dispatch() enumerated no operations")
        unresolved = sorted(op for op, name in self.handlers.items() if name not in self.methods)
        self.assertEqual(unresolved, [],
                         f"dispatched to something this analysis cannot read: {unresolved}")

    def test_every_declared_typed_read_op_is_still_dispatched(self) -> None:
        """A declared read that no longer reaches the wire would make its guard claim vacuous."""

        undispatched = sorted(DECLARED_READ_OPS - set(self.handlers))
        self.assertEqual(undispatched, [],
                         f"declared a typed read but absent from dispatch(): {undispatched}")

    def test_every_dispatched_typed_read_handler_reaches_the_read_schema_guard(self) -> None:
        """Audit gap 4. Keyed on the dispatch table, so an omitted guard is visible, not invisible.

        The message names the operation AND the handler: "sets differ" sends the reader back to the
        source to work out which of nine ops moved, which is the cost this assertion exists to avoid.
        """
        for op in sorted(DECLARED_READ_OPS):
            with self.subTest(op=op):
                self.assertIn(op, self.handlers, f"{op} is declared a typed read but not dispatched")
                handler = self.handlers[op]
                self.assertTrue(
                    _reaches_guard(handler, READ_GUARD, self.methods),
                    f"{op} is dispatched to FunnelService.{handler}, which never reaches "
                    f"{READ_GUARD}: it serves a read whose parameter schema it never checks",
                )

    def test_every_dispatched_op_is_a_typed_read_a_guarded_mutation_or_a_named_exemption(self) -> None:
        """The partition. A new op cannot sit outside the proof the way ``vector/self-smoke`` did.

        The mutation half is DERIVED from its own guard rather than restated: whether every mutation
        carries it is ``tests/typed_mutation_cases/mutation_parity.py``'s claim, not this module's.
        What is asserted here is that the three classes together are the WHOLE table, so an op that
        carries neither guard and has no written exemption fails, named with its handler.
        """
        guarded_mutations = {op for op, handler in self.handlers.items()
                             if _reaches_guard(handler, MUTATION_GUARD, self.methods)}
        unclassified = sorted(
            set(self.handlers) - DECLARED_READ_OPS - guarded_mutations - set(UNTYPED_LEGACY_OPS))
        self.assertEqual(
            unclassified, [],
            "dispatched with no schema guard and no written exemption: "
            + ", ".join(f"{op} -> FunnelService.{self.handlers[op]}" for op in unclassified),
        )

    def test_every_exemption_names_a_dispatched_op_and_states_a_reason(self) -> None:
        """An exemption is a claim about a live handler; a stale or blank one is a suppression."""

        for op, reason in sorted(UNTYPED_LEGACY_OPS.items()):
            with self.subTest(op=op):
                self.assertIn(op, self.handlers, f"{op} is exempted but no longer dispatched")
                self.assertTrue(reason.strip(), f"{op} is exempted with no stated reason")

    def test_no_exempted_op_quietly_enforces_the_read_schema(self) -> None:
        """The exemption list stays minimal: an op that DOES guard belongs in the declared reads."""

        for op in sorted(UNTYPED_LEGACY_OPS):
            with self.subTest(op=op):
                handler = self.handlers[op]
                self.assertFalse(
                    _reaches_guard(handler, READ_GUARD, self.methods),
                    f"{op} reaches {READ_GUARD} through FunnelService.{handler} but is listed as "
                    f"exempt from it; it belongs in the declared typed reads",
                )

    def test_the_analysis_reports_a_handler_that_omits_the_guard(self) -> None:
        """Non-vacuity: a check that cannot see a MISSING guard would report coverage forever.

        Three shapes, which are the three the real analysis has to separate: a direct call, a call
        one delegation deep, and a handler with neither.
        """
        methods = _probe_methods(
            "class FunnelService:\n"
            "    def _direct(self, args):\n"
            "        _require_read_schema(args)\n"
            "    def _delegated(self, args):\n"
            "        self._gate(args)\n"
            "    def _gate(self, args):\n"
            "        _require_read_schema(args)\n"
            "    def _unguarded(self, args):\n"
            "        return self.conn.execute('SELECT 1').fetchone()\n"
        )
        self.assertTrue(_reaches_guard("_direct", READ_GUARD, methods))
        self.assertTrue(_reaches_guard("_delegated", READ_GUARD, methods))
        self.assertFalse(_reaches_guard("_unguarded", READ_GUARD, methods))

    def test_a_docstring_naming_the_guard_is_not_a_call_to_it(self) -> None:
        """Why this is ``ast`` and not ``grep``: prose about a guard is not a guard.

        ``vector_funnel.py`` keeps retirement records in prose, so a handler could describe the
        guard in a docstring while calling nothing -- the exact shape a textual sweep scores green.
        """
        methods = _probe_methods(
            "class FunnelService:\n"
            "    def _prose(self, args):\n"
            "        '''Callers used to reach _require_read_schema(args) here.'''\n"
            "        return {}\n"
        )
        self.assertFalse(_reaches_guard("_prose", READ_GUARD, methods))
