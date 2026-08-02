"""Plan task 6.2's end state: no vector MUTATION reaches an untyped funnel endpoint any more.

This is the write-half twin of ``tests/typed_read_cases/read_surface.py`` and is deliberately harder
than the D-02 removal ledger in ``tests/vector_sql_boundary_cases/boundary.py``. That ledger is a
shrink-only ratchet; what 6.2 finishes is a set, so the claims here are absolute:

1. ``vector_store`` no longer defines ``table_write``, ``statement`` or ``assertion`` — the client
   seam through which every batch of caller-supplied SQL used to travel. ARC-064 forbids retaining a
   compatibility path, and a defined-but-callerless seam is exactly that.
2. Nothing in ``kaizen_components/`` names any of the three, and nothing asks the funnel for
   ``vector/exec`` or ``vector/table-write`` by operation string.
3. Every typed mutation handler the funnel declares brackets its work in ONE
   ``BEGIN IMMEDIATE ... COMMIT`` through ``FunnelService._transaction`` — ARC-064's third sentence,
   asserted over the handler set rather than one handler at a time.
4. Every typed mutation carries the engine's mutation-parameter schema version, and it is stamped in
   exactly one place, so no call site can invent one (P-01: no silent fallback).

Plus behavioural parity for the three write paths the existing suites do not reach: the
profile-count refresh (which was the last unbatched compound shard write in the repository), the
audit's opportunistic invalidation, and the evidence-corpus prune.

Discovery is from source with ``ast``, never ``grep``: several module docstrings discuss
``table_write`` and ``shard_conn`` in prose, so a textual sweep is red on a correct tree — the trap
recorded against task 3.4's proof method.
"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

from tests._fixture_isolation import assert_no_violations, clear_violations, temp_test_root
from tests._harness import REPO_ROOT
from tests.vector_atomicity_cases.support import EPOCH, LATER, InProcessFunnel, seed_profile

PACKAGE = Path(REPO_ROOT) / "kaizen_components"
SEAM_MODULE = "vector_store.py"
FUNNEL_MODULE = "vector_funnel.py"
FUNNEL_MODULES = (
    FUNNEL_MODULE,
    "vector_funnel_contract.py",
    "vector_funnel_dispatch.py",
    "vector_funnel_files.py",
    "vector_funnel_mutations.py",
    "vector_funnel_read.py",
    "vector_funnel_write.py",
)

# The client seam ARC-064 forbids retaining.
RETIRED_CLIENT_NAMES = ("table_write", "statement", "assertion")
# The two SQL-bearing endpoints. 6.2 emptied ``vector/table-write`` of callers and 6.3 removed both
# endpoints outright, so both declarations are now empty and the funnel module is no longer exempt:
# it does not name them either.
SQL_BEARING_OPS: dict[str, tuple[str, ...]] = {
    "vector/table-write": (),
    "vector/exec": (),
}

# Every typed mutation operation 6.2 introduces, with the handler that serves it.
DECLARED_MUTATIONS = {
    "vector/build-commit": "_build_commit",
    "vector/build-rollback": "_build_rollback",
    "vector/build-prepare": "_build_prepare",
    "vector/build-transition": "_build_transition",
    "vector/build-expectations": "_build_expectations",
    "vector/file-status-write": "_file_status_write",
    "vector/calibration-sample": "_calibration_sample",
    "vector/profile-validate": "_profile_validate",
    "vector/profile-counts": "_profile_counts",
    "vector/promote": "_promote",
    "vector/maintenance-apply": "_maintenance_apply",
    "vector/converge": "_converge",
    "vector/evidence-prune": "_evidence_prune",
}


def _module(relative: str) -> ast.Module:
    return ast.parse((PACKAGE / relative).read_text(encoding="utf-8"))


def _functions(tree: ast.AST) -> set[str]:
    return {node.name for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}


def _seam_sites(name: str, *, skip: tuple[str, ...] = ()) -> list[str]:
    """Every reference to ``vector_store.<name>`` in the engine package.

    Attribute access and ``from ... import`` alike, plus the string form a ``getattr`` or a
    ``mock.patch`` target would use — the two shapes a grep-based proof misses and the two that
    would let a retired seam survive in the tree. Docstrings and comments are not references and are
    not counted; a bare local named ``statement`` is not one either, which is why the owning module
    has to be ``vector_store``.
    """
    sites: list[str] = []
    for path in sorted(PACKAGE.rglob("*.py")):
        relative = path.relative_to(PACKAGE).as_posix()
        if relative in skip:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Attribute) and node.attr == name
                    and getattr(node.value, "id", "") == "vector_store"):
                sites.append(f"{relative}:{node.lineno}")
            elif (isinstance(node, ast.ImportFrom) and (node.module or "").endswith("vector_store")
                  and any(alias.name == name for alias in node.names)):
                sites.append(f"{relative}:{node.lineno}")
            elif (isinstance(node, ast.Constant) and isinstance(node.value, str)
                  and node.value == f"vector_store.{name}"):
                sites.append(f"{relative}:{node.lineno}")
    return sites


def _op_sites(op: str, *, skip: tuple[str, ...] = ()) -> list[str]:
    """Every module naming a funnel operation string, by relative path."""
    sites: list[str] = []
    for path in sorted(PACKAGE.rglob("*.py")):
        relative = path.relative_to(PACKAGE).as_posix()
        if relative in skip:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and node.value == op:
                sites.append(relative)
    return sorted(set(sites))


def _handler_calls(name: str) -> set[str]:
    """The functions called directly in the body of ``FunnelService.<name>``."""
    for module in FUNNEL_MODULES:
        for node in ast.walk(_module(module)):
            if isinstance(node, ast.FunctionDef) and node.name == name:
                return {
                    call.func.attr if isinstance(call.func, ast.Attribute)
                    else getattr(call.func, "id", "")
                    for call in ast.walk(node) if isinstance(call, ast.Call)
                }
    raise AssertionError(f"vector funnel implementation declares no handler named {name}")


class TypedMutationSurfaceTest(unittest.TestCase):
    """The static half: the SQL-bearing write surface has no client and no caller."""

    def test_the_client_batch_seam_is_gone_from_vector_store(self) -> None:
        """ARC-064 retains no compatibility path; a callerless seam IS one."""

        defined = _functions(_module(SEAM_MODULE))
        for name in RETIRED_CLIENT_NAMES:
            with self.subTest(name=name):
                self.assertNotIn(name, defined)

    def test_no_engine_module_names_the_retired_batch_seam(self) -> None:
        for name in RETIRED_CLIENT_NAMES:
            with self.subTest(name=name):
                self.assertEqual(_seam_sites(name, skip=(SEAM_MODULE, *FUNNEL_MODULES)), [])

    def test_the_seam_discovery_can_actually_see_a_reference(self) -> None:
        """Non-vacuity: a sweep that reads nothing would report a clean surface forever."""

        self.assertNotEqual(_seam_sites("upsert", skip=(SEAM_MODULE, *FUNNEL_MODULES)), [])

    def test_no_engine_module_asks_for_an_operation_that_carries_sql(self) -> None:
        """The zero-call-site proof 6.3's removal was gated on, kept as the standing assertion.

        When 6.2 wrote it the funnel module was exempt because it still declared the handlers, and
        ``vector/exec`` had one declared namer — ``ShardConn.execute``. Task 6.3 removed the handlers
        and the seam, so the exemption is dropped and both declarations are empty: no module in the
        engine, the funnel included, names either operation.
        """
        for op, declared in SQL_BEARING_OPS.items():
            with self.subTest(op=op):
                self.assertEqual(_op_sites(op), sorted(declared))

    def test_every_declared_mutation_has_a_handler_and_every_handler_is_dispatched(self) -> None:
        """Non-vacuity in both directions: an undispatched handler proves nothing about the wire."""

        from kaizen_components.vector_funnel import FunnelService

        dispatched = {
            node.value
            for module in FUNNEL_MODULES
            for node in ast.walk(_module(module))
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
            and node.value.startswith("vector/")
        }
        for op, handler in DECLARED_MUTATIONS.items():
            with self.subTest(op=op):
                self.assertIn(op, dispatched, f"{op} is declared here but never dispatched")
                self.assertTrue(hasattr(FunnelService, handler))

    def test_every_typed_mutation_runs_as_one_funnel_owned_transaction(self) -> None:
        """ARC-064 sentence 3, over the whole handler set rather than one handler at a time."""

        for op, handler in DECLARED_MUTATIONS.items():
            with self.subTest(op=op):
                calls = _handler_calls(handler)
                self.assertIn("_transaction", calls,
                              f"{op} writes outside the shared BEGIN IMMEDIATE/COMMIT bracket")
                self.assertIn("_require_mutation_schema", calls,
                              f"{op} serves a request whose parameter schema it never checked")

    def test_the_mutation_schema_version_is_stamped_in_exactly_one_place(self) -> None:
        """P-01: one place decides what version a request claims, so no call site can invent one."""

        stamping = sorted({
            path.relative_to(PACKAGE).as_posix()
            for path in PACKAGE.rglob("*.py")
            if path.name not in FUNNEL_MODULES
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
            if isinstance(node, ast.Name) and node.id == "MUTATION_SCHEMA_VERSION"
        })
        self.assertEqual(stamping, [SEAM_MODULE])


class TypedMutationParityTest(unittest.TestCase):
    """The behavioural half, for the three write paths no other suite reaches."""

    def setUp(self) -> None:
        clear_violations()
        self.addCleanup(assert_no_violations)
        root = temp_test_root("kaizen-typed-mutations-")
        self.root = root.__enter__()
        self.addCleanup(root.__exit__, None, None, None)
        self.funnel = InProcessFunnel(self.root)
        self.addCleanup(self.funnel.close)

    def test_the_profile_count_refresh_lands_as_one_transaction(self) -> None:
        """The last unbatched compound shard write: two UPDATE shapes, one transaction now."""

        from kaizen_components.code_vectors import maintenance

        seed_profile(self.funnel, "file", 1, "active", profile_sha256="a" * 64,
                     expected=9, committed=9, activated=True)
        seed_profile(self.funnel, "line", 1, "building", profile_sha256="b" * 64,
                     expected=9, committed=9)
        effects = {
            "checked_at": LATER,
            "eligible_file_ids": [1, 2, 3],
            "nonblank_line_count": 12,
        }
        with self.funnel.wired():
            maintenance._refresh_profile_counts(effects)
        # The active file profile takes its control-derived expectation; the non-active line profile
        # takes only its re-derived committed count and keeps the expectation it was seeded with.
        self.assertEqual(
            self.funnel.rows("SELECT expected_vector_count,committed_vector_count,updated_at "
                             "FROM code_vector_file_profiles"),
            [(3, 0, LATER)],
        )
        self.assertEqual(
            self.funnel.rows("SELECT expected_vector_count,committed_vector_count,updated_at "
                             "FROM code_vector_line_profiles"),
            [(9, 0, LATER)],
        )

    def test_the_audit_invalidation_removes_payload_status_and_the_build_marker(self) -> None:
        from kaizen_components.code_vectors import maintenance

        seed_profile(self.funnel, "file", 1, "building", profile_sha256="a" * 64,
                     expected=2, committed=2)
        for file_id in (1, 2):
            self.funnel.execute(
                "INSERT INTO code_vector_file_f32 (profile_key,file_id,vector) "
                "VALUES (1,?,vector32(?))",
                (file_id, "[" + ",".join(["0.0"] * 4096) + "]"),
            )
            self.funnel.execute(
                "INSERT INTO code_vector_file_status (profile_key,file_id,source_sha256,"
                "token_count,context_limit,state,reason_code,last_checked) "
                "VALUES (1,?,?,4,32768,'ready',NULL,?)",
                (file_id, "d" * 64, EPOCH),
            )
        self.funnel.execute(
            "UPDATE code_vector_build_control SET state='building',file_profile_key=1,"
            "line_profile_key=1,fenced_inventory_revision=1,lease_token='lease',started_at=?,"
            "heartbeat_at=?,lease_expires_at=?,updated_at=? WHERE control_id=1",
            (EPOCH, EPOCH, LATER, EPOCH),
        )
        effects = {
            "removed_line_ids": [],
            "invalidated_file_ids": [1],
            "interrupt": True,
            "checked_at": LATER,
            "eligible_file_ids": [2],
            "nonblank_line_count": 0,
        }
        from kaizen_components import vector_registry
        from unittest import mock

        with mock.patch.object(vector_registry, "corpus_row", return_value={}), \
                mock.patch.object(vector_registry, "shard_file", return_value=self.funnel.path), \
                self.funnel.wired():
            self.assertIsNone(maintenance.apply_shard_maintenance(effects))
        self.assertEqual(
            self.funnel.rows("SELECT file_id FROM code_vector_file_f32 ORDER BY file_id"), [(2,)])
        self.assertEqual(
            self.funnel.rows("SELECT file_id FROM code_vector_file_status ORDER BY file_id"),
            [(2,)])
        self.assertEqual(
            self.funnel.value("SELECT state FROM code_vector_build_control"), "interrupted")

    def test_the_evidence_prune_drops_by_model_and_by_chunk_id(self) -> None:
        from kaizen_components import vector_store

        evidence = InProcessFunnel(self.root, name="evidence.db")
        self.addCleanup(evidence.close)
        evidence.service.corpus_type = "evidence"
        from kaizen_components.code_vectors.shard_schema import ensure_shard_schema

        ensure_shard_schema(evidence.service.conn, "evidence")
        for chunk_id, model in (("c1", "m1"), ("c2", "m1"), ("c3", "m2")):
            evidence.execute(
                "INSERT INTO chunk_embeddings "
                "(chunk_id,embedding_model,dim,embedding,created_at,is_test) "
                "VALUES (?,?,1,vector32('[0.0]'),?,0)",
                (chunk_id, model, EPOCH),
            )
        with evidence.wired():
            self.assertEqual(
                vector_store.evidence_prune("evidence", chunk_ids=["c1"]), 1)
            self.assertEqual(
                vector_store.evidence_prune("evidence", embedding_models=["m2"]), 1)
        self.assertEqual(
            evidence.rows("SELECT chunk_id FROM chunk_embeddings ORDER BY chunk_id"), [("c2",)])
