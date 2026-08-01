"""D-02 enforcement: the vector-SQL boundary is a test, not a docstring, and it can fail.

D-02 admits ``table_write`` as the compound-mutation primitive on one testable condition -- every
statement it carries is a constant SQL template declared in ``kaizen_components/`` source with all
variable data bound as parameters -- and states in terms that "the test is mechanical". Until now the
condition was carried by ``vector_store.table_write``'s docstring plus a statement-by-statement
review recorded in a ledger, which is exactly the class of guarantee the mechanical test was written
to replace. The next caller to interpolate a value would not have been caught.

Three obligations are discharged here:

1. The boundary itself, over every discovered call site (``test_every_statement_...``).
2. The D-02 removal ledger: a static call-site assertion that ``shard_write_tx`` and the ``ShardConn``
   seam have zero references outside tests at each removal commit, which today means zero for the
   deleted ``shard_write_tx`` and a shrink-only ratchet for the seam still in service.
3. Non-vacuity, in both directions. Stage 6 migrates these call sites to typed ops and V-04 removes
   ``vector/table-write`` as a protocol op, so "the sweep found nothing" is a legitimate END state and
   an illegitimate INTERMEDIATE one. The surface's own definition tells them apart.

The sweep is proved able to fail by ``test_the_sweep_refuses_...``, which judges synthetic probes
rather than the repository, so the proof is permanent and needs no violating code in the tree.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from tests._harness import REPO_ROOT

from . import sql_surface as surface

PACKAGE_ROOT = Path(REPO_ROOT) / "kaizen_components"
TEST_ROOT = Path(REPO_ROOT) / "tests"

# Modules allowed to carry a ``table_write`` batch entry. A module joining the surface has to be
# added here, which is the point: D-02's boundary is about the NEXT caller, not the current ones.
DECLARED_ENTRY_MODULES = frozenset({
    "code_vectors/capacity.py",
    "code_vectors/generation.py",
    "code_vectors/maintenance.py",
    "code_vectors/profiles.py",
    "code_vectors/promotion.py",
    "evidence_store/chunk_and_query.py",
    "model_index.py",
})

# The D-02 removal ledger, at its END state. Both seams are deleted -- ``shard_write_tx`` by task 3.7
# and ``ShardConn`` by task 6.3 -- so both entries are empty and ``ledger_findings`` takes its
# definition-is-gone branch, which enforces a strict zero rather than the shrink-only ratchet.
#
# The ``ShardConn`` declaration used to be a HIGH-WATER MARK of the thirteen sites that held the seam
# when this ledger was written; it was lowered to the then-current census at each removal commit, and
# this is the commit where it becomes empty, exactly as the note it replaces specified. The thirteen
# sites are recoverable from this file's git history; keeping them listed here after the definition
# is gone would state that a removed seam still has declared consumers.
DECLARED_SEAM_CONSUMERS: dict[str, dict[tuple[str, str, str], int]] = {
    "shard_write_tx": {},
    "ShardConn": {},
}

# This subpackage DECLARES the retiring names above, so its own modules are the two files in the
# tree that legitimately spell them. Nothing else is exempt, and the declaration is pinned below so
# the exemption cannot be widened by moving a real reference in here.
_LEDGER_EXEMPT = frozenset(
    path.resolve() for path in Path(__file__).resolve().parent.glob("*.py")
)

_PARSED: list[surface.Package] = []


def engine_package() -> surface.Package:
    """``kaizen_components`` parsed once per process; four cases share the one parse."""

    if not _PARSED:
        _PARSED.append(surface.Package.at(PACKAGE_ROOT))
    return _PARSED[0]


class VectorSqlBoundaryTest(unittest.TestCase):
    """Composed into the core lane by ``tests/test_code_vectors_scope``."""

    def test_every_statement_reaching_table_write_is_a_module_source_literal(self) -> None:
        """D-02's testable condition, over every call site the sweep can reach."""

        findings = surface.boundary_findings(engine_package())
        self.assertEqual(findings, [], "SQL reaching table_write that is not a source literal")

    def test_the_sweep_is_not_reading_an_empty_surface(self) -> None:
        """Nothing found must never read as all clean: the surface's definition decides which."""

        self.assertEqual(
            surface.vacuity_findings(engine_package(), DECLARED_ENTRY_MODULES), [],
            "the table_write surface and what the sweep can see about it disagree",
        )

    def test_the_declared_entry_modules_still_exist(self) -> None:
        """A declaration is only a ratchet while it describes real files."""

        for module in sorted(DECLARED_ENTRY_MODULES):
            self.assertTrue((PACKAGE_ROOT / module).is_file(), module)

    def test_the_retiring_shard_seams_never_gain_a_consumer(self) -> None:
        """The static call-site assertion D-02's mandatory-test list requires, at both states."""

        self.assertEqual(
            surface.ledger_findings(engine_package(), DECLARED_SEAM_CONSUMERS), [],
            "the D-02 removal ledger and the source disagree",
        )
        self.assertEqual(sorted(surface.RETIRING_SEAMS), ["ShardConn", "shard_write_tx"])
        self.assertEqual(surface.RETIRING_SEAMS["ShardConn"],
                         ("ShardConn", "shard_conn", "shard_read"))

    def test_the_deleted_shard_write_tx_has_zero_references_in_either_tree(self) -> None:
        """Task 3.7 deleted it; nothing in the engine or the suite may still name it.

        Prose is excluded and live strings are not, because a retired symbol hides in
        ``getattr(obj, "name")`` and in embedded subprocess scripts -- the two forms CLAUDE F-09's
        own grep-based proof missed.
        """

        self.assertFalse(
            surface.defines(engine_package(), surface.CONSTRUCTOR_MODULE, "shard_write_tx"),
            "shard_write_tx is back; the removal ledger below no longer describes this tree",
        )
        for tree in (PACKAGE_ROOT, TEST_ROOT):
            self.assertEqual(
                surface.name_references(tree, "shard_write_tx", exempt=_LEDGER_EXEMPT), [],
                f"live references to the deleted shard_write_tx under {tree.name}",
            )

    def test_the_sweep_refuses_the_shapes_the_boundary_exists_to_stop(self) -> None:
        """The mutation proof, carried permanently: each probe MUST be refused, and for its reason.

        A boundary test that has never been seen to fail is a docstring with a green tick. Every
        probe here is a call site the manual review would have had to catch by eye.
        """

        probes = {
            "data interpolated straight into an f-string":
                'statement(f"DELETE FROM t WHERE id={row[0]}", ())',
            "a table name taken from a row":
                'table = row[1]\nstatement(f"DELETE FROM {table} WHERE id=?", (key,))',
            "a placeholder run built from DATA rather than a length":
                'statement("DELETE FROM t WHERE id IN (" + ",".join(str(v) for v in ids) + ")", ())',
            "str.format":
                'statement("DELETE FROM {} WHERE id=?".format(table), (key,))',
            "concatenation with a value":
                'statement("DELETE FROM " + table_name + " WHERE id=?", (key,))',
            "a raw batch dict whose sql is a variable":
                'table_write("evidence", [{"sql": built_sql, "params": []}])',
            "an f-string built inside a helper from a caller's data":
                ('def _kill(table):\n'
                 '    return {"sql": f"DELETE FROM {table}", "params": []}\n'
                 'def go(row):\n'
                 '    return _kill(row[2])\n'),
            "a loop variable taken from a query result":
                ('def go(rows):\n'
                 '    for name in rows:\n'
                 '        statement(f"DELETE FROM {name}", ())\n'),
        }
        for label, source in probes.items():
            with self.subTest(probe=label):
                refused = surface.refusals_for(source)
                self.assertTrue(refused, f"the sweep passed a violating call site: {label}")

    def test_the_sweep_admits_the_shapes_the_production_callers_actually_use(self) -> None:
        """The other half of the proof: a boundary that refuses everything enforces nothing."""

        probes = {
            "a bare literal": 'statement("DELETE FROM t WHERE id=?", (key,))',
            "an f-string over a literal loop":
                ('def go(keys):\n'
                 '    for scope in ("file", "line"):\n'
                 '        statement(f"DELETE FROM code_vector_{scope}_f32 WHERE id=?", (keys,))\n'),
            "an f-string over a module constant":
                ('TABLES = ("code_vector_file_f32", "code_vector_line_f32")\n'
                 'def go(key):\n'
                 '    for table in TABLES:\n'
                 '        statement(f"DELETE FROM {table} WHERE profile_key=?", (key,))\n'),
            "a placeholder run built from a chunk LENGTH (task 5.4's maintenance.py)":
                ('def go(chunk):\n'
                 '    placeholders = ",".join("?" for _ in chunk)\n'
                 '    return {"sql": f"DELETE FROM t WHERE id IN ({placeholders})",'
                 ' "params": chunk}\n'),
            "a helper parameter every caller passes a literal for":
                ('def _kill(table, chunk):\n'
                 '    return {"sql": f"DELETE FROM {table} WHERE id=?", "params": chunk}\n'
                 'def go(chunk):\n'
                 '    return [_kill("code_vector_file_f32", chunk),'
                 ' _kill("code_vector_line_f32", chunk)]\n'),
            "a module-level constant template":
                ('SQL = "UPDATE code_vector_build_control SET state=? WHERE control_id=1"\n'
                 'def go(state):\n'
                 '    return statement(SQL, (state,))\n'),
            "tuple unpacking over a literal table of tables":
                ('PAGES = (("float32", "code_vector_line_f32"), ("float64", "code_vector_line_f64"))\n'
                 'def go(key):\n'
                 '    for storage, table in PAGES:\n'
                 '        statement(f"DELETE FROM {table} WHERE profile_key=?", (key,))\n'),
        }
        for label, source in probes.items():
            with self.subTest(probe=label):
                self.assertEqual(surface.refusals_for(source), [],
                                 f"the sweep refused a legitimate call site: {label}")

    def test_the_consumer_census_reads_a_real_call_rather_than_nothing(self) -> None:
        """The ledger's own discovery is proved on a probe, so its silence cannot be vacuous."""

        package = surface.Package.from_sources({
            "probe.py": 'def go():\n    return vector_store.shard_conn("code-vectors")\n',
        })
        self.assertEqual(
            surface.consumer_sites(package, surface.RETIRING_SEAMS["ShardConn"]),
            {("probe.py", "go", "shard_conn"): 1},
        )
