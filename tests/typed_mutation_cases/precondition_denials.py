"""Plan task 6.2's denial surface: preconditions are typed FIELDS, and the operator vocabulary holds.

Two things had to survive the migration off ``vector_store.assertion``, and neither is obvious from
reading the diff:

* **The precondition itself.** A compound read-check-write must still commit its check and its
  writes together (ARC-064). The check now travels as a typed field — an expected control state, an
  expected profile hash, an expected watermark, an expected free key — and the funnel builds the
  SELECT from its own constants. What matters is that a stale field still rolls the WHOLE
  transaction back, so the shard holds complete old state or complete new state and never a torn mix.
* **The words an operator sees.** ``code_vectors/profiles._guarded`` is the only thing keeping a
  transport code off an operator's screen: it remaps ``DENIED_VECTOR_PRECONDITION`` to the four Q12
  codes the operator vocabulary is written in. A naive port regresses that silently, because the raw
  denial is still a denial and the test that only asserts "it raised" stays green.

The third claim is P-01's: a request whose parameter schema is not exactly this engine's is DENIED,
never served on a default. A silent fallback is the compatibility path ARC-064 forbids.
"""

from __future__ import annotations

import unittest

from kaizen_components import vector_store
from kaizen_components.denials import KaizenDenied
from kaizen_components.vector_funnel import FUNNEL_PROTOCOL, MUTATION_SCHEMA_VERSION
from tests._fixture_isolation import assert_no_violations, clear_violations, temp_test_root
from tests.vector_atomicity_cases.support import (
    CORPUS_ID,
    EPOCH,
    LATER,
    InProcessFunnel,
    seed_build_control,
    seed_profile,
)

# The operator-facing vocabulary that must survive verbatim, with the lane that raises each.
OPERATOR_CODES = (
    "DENIED_Q12_VECTOR_STATE_CHANGED",
    "DENIED_Q12_VECTOR_COMMIT_FENCE",
    "DENIED_Q12_VECTOR_COVERAGE_INCOMPLETE",
    "DENIED_Q12_PROMOTION_STATE",
)


class TypedMutationPreconditionTest(unittest.TestCase):
    """A stale typed precondition rolls the whole transaction back and writes nothing."""

    def setUp(self) -> None:
        clear_violations()
        self.addCleanup(assert_no_violations)
        root = temp_test_root("kaizen-mutation-denials-")
        self.root = root.__enter__()
        self.addCleanup(root.__exit__, None, None, None)
        self.funnel = InProcessFunnel(self.root)
        self.addCleanup(self.funnel.close)

    def _seed_candidate_pair(self) -> None:
        for scope in ("file", "line"):
            seed_profile(self.funnel, scope, 1, "ready",
                         profile_sha256=("a" if scope == "file" else "b") * 64,
                         expected=1, committed=1)
            owner = "file_id" if scope == "file" else "line_id"
            self.funnel.execute(
                f"INSERT INTO code_vector_{scope}_f32 (profile_key,{owner},vector) "
                "VALUES (1,1,vector32(?))",
                ("[" + ",".join(["0.0"] * 4096) + "]",),
            )
        seed_build_control(self.funnel, "awaiting_promotion", key=1, revision=1)

    def test_a_stale_control_state_denies_and_leaves_the_promotion_untouched(self) -> None:
        self._seed_candidate_pair()
        with self.funnel.wired():
            with self.assertRaises(KaizenDenied) as raised:
                vector_store.promote(
                    CORPUS_ID, mode="activate", checked_at=LATER,
                    scopes=[{"scope": "file", "candidate_key": 1, "previous_key": None},
                            {"scope": "line", "candidate_key": 1, "previous_key": None}],
                    expect_control_state="smoke_testing",  # the state it is NOT in
                    candidate_state="ready", previous_state="active")
        self.assertEqual(raised.exception.code, "DENIED_VECTOR_PRECONDITION")
        self.assertEqual(raised.exception.fields["precondition"], "build_control_state")
        for scope in ("file", "line"):
            self.assertEqual(
                self.funnel.value(f"SELECT state FROM code_vector_{scope}_profiles"), "ready")
        self.assertEqual(
            self.funnel.value("SELECT state FROM code_vector_build_control"), "awaiting_promotion")

    def test_a_stale_candidate_state_rolls_back_the_scope_that_was_already_written(self) -> None:
        """The file scope is proven first; the line scope must not be able to leave it flipped."""

        self._seed_candidate_pair()
        self.funnel.execute(
            "UPDATE code_vector_line_profiles SET state='building' WHERE profile_key=1")
        with self.funnel.wired():
            with self.assertRaises(KaizenDenied) as raised:
                vector_store.promote(
                    CORPUS_ID, mode="activate", checked_at=LATER,
                    scopes=[{"scope": "file", "candidate_key": 1, "previous_key": None},
                            {"scope": "line", "candidate_key": 1, "previous_key": None}],
                    expect_control_state="awaiting_promotion",
                    candidate_state="ready", previous_state="active")
        self.assertEqual(raised.exception.fields["precondition"], "candidate_profile_state")
        self.assertEqual(
            self.funnel.value("SELECT state FROM code_vector_file_profiles"), "ready",
            "the proven scope was activated on its own, which is the torn pair 3.7 removed")

    def test_a_moved_build_fence_writes_no_vector_and_no_status_row(self) -> None:
        seed_profile(self.funnel, "file", 1, "building", profile_sha256="a" * 64,
                     expected=1, committed=0)
        seed_build_control(self.funnel, "building", key=1, revision=1)
        with self.funnel.wired():
            with self.assertRaises(KaizenDenied) as raised:
                vector_store.build_commit(
                    CORPUS_ID, scope="file", profile_key=1, revision=1,
                    lease_token="a-different-lease", checked_at=LATER, lease_expires_at=LATER,
                    rows=[{"id": 1, "vector": [1.0] + [0.0] * 4095}],
                    file_status={"source_sha256": "d" * 64, "token_count": 4,
                                 "context_limit": 32768})
        self.assertEqual(raised.exception.fields["precondition"], "build_fence")
        self.assertEqual(self.funnel.value("SELECT COUNT(*) FROM code_vector_file_f32"), 0)
        self.assertEqual(self.funnel.value("SELECT COUNT(*) FROM code_vector_file_status"), 0)


class TypedMutationVocabularyTest(unittest.TestCase):
    """``_guarded`` is the only thing keeping a transport code off an operator's screen."""

    def test_the_guard_remaps_a_precondition_to_the_callers_own_denial(self) -> None:
        from kaizen_components.code_vectors.profiles import _guarded

        def moved() -> None:
            raise KaizenDenied("DENIED_VECTOR_PRECONDITION", {"precondition": "build_fence"})

        with self.assertRaises(KaizenDenied) as raised:
            _guarded(moved, code="DENIED_Q12_VECTOR_STATE_CHANGED",
                     details={"required_action": "rerun vector-update"})
        self.assertEqual(raised.exception.code, "DENIED_Q12_VECTOR_STATE_CHANGED")
        self.assertEqual(raised.exception.fields["required_action"], "rerun vector-update")
        self.assertIsInstance(raised.exception.__cause__, KaizenDenied)

    def test_the_guard_passes_every_other_denial_through_unchanged(self) -> None:
        """A remap that swallowed unrelated denials would hide a real fault behind a domain code."""

        from kaizen_components.code_vectors.profiles import _guarded

        def unavailable() -> None:
            raise KaizenDenied("DENIED_VECTOR_FUNNEL_UNAVAILABLE", {"corpus_id": CORPUS_ID})

        with self.assertRaises(KaizenDenied) as raised:
            _guarded(unavailable, code="DENIED_Q12_VECTOR_STATE_CHANGED", details={})
        self.assertEqual(raised.exception.code, "DENIED_VECTOR_FUNNEL_UNAVAILABLE")

    def test_every_operator_code_is_still_raised_somewhere_in_the_engine(self) -> None:
        """The vocabulary is what an operator has learned; a migration may not quietly retire it."""

        import ast
        from pathlib import Path

        from tests._harness import REPO_ROOT

        found: set[str] = set()
        for path in (Path(REPO_ROOT) / "kaizen_components" / "code_vectors").rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Constant) and node.value in OPERATOR_CODES:
                    found.add(str(node.value))
        self.assertEqual(sorted(found), sorted(OPERATOR_CODES))


class TypedMutationFieldTest(unittest.TestCase):
    """Field validation runs BEFORE the shard is touched, and the schema version is not optional."""

    def setUp(self) -> None:
        clear_violations()
        self.addCleanup(assert_no_violations)
        root = temp_test_root("kaizen-mutation-fields-")
        self.root = root.__enter__()
        self.addCleanup(root.__exit__, None, None, None)
        self.funnel = InProcessFunnel(self.root)
        self.addCleanup(self.funnel.close)

    def _raw(self, op: str, args: dict[str, object]) -> dict[str, object]:
        """One request straight at the service, so a missing or wrong ``schema`` is reachable."""
        return self.funnel.service.handle({"op": op, "args": args, "protocol": FUNNEL_PROTOCOL})

    def test_a_request_with_no_schema_is_denied_rather_than_served_on_a_default(self) -> None:
        answer = self._raw("vector/build-transition",
                           {"to": "interrupted", "checked_at": EPOCH, "error_code": "X"})
        self.assertEqual(answer["code"], "DENIED_VECTOR_MUTATION_SCHEMA")
        self.assertEqual(
            self.funnel.value("SELECT state FROM code_vector_build_control"), "idle")

    def test_a_request_from_an_older_schema_is_denied_with_the_required_action(self) -> None:
        answer = self._raw("vector/build-transition", {
            "schema": MUTATION_SCHEMA_VERSION - 1, "to": "interrupted",
            "checked_at": EPOCH, "error_code": "X"})
        self.assertEqual(answer["code"], "DENIED_VECTOR_MUTATION_SCHEMA")
        self.assertEqual(answer["expected_schema"], MUTATION_SCHEMA_VERSION)
        self.assertIn("upgrade the client", answer["required_action"])

    def test_a_truthy_boolean_never_authenticates_the_schema(self) -> None:
        """``True == 1`` in Python, so the version is type-checked as well as compared."""

        answer = self._raw("vector/build-transition", {
            "schema": True, "to": "interrupted", "checked_at": EPOCH, "error_code": "X"})
        self.assertEqual(answer["code"], "DENIED_VECTOR_MUTATION_SCHEMA")

    def test_an_out_of_vocabulary_field_is_denied_before_the_shard_is_touched(self) -> None:
        seed_build_control(self.funnel, "building", key=1, revision=1)
        for op, args, field in (
            ("vector/build-transition",
             {"to": "promoting", "checked_at": EPOCH, "error_code": "X"}, "to"),
            ("vector/build-commit",
             {"scope": "chunk", "profile_key": 1, "revision": 1, "lease_token": "lease",
              "checked_at": EPOCH, "lease_expires_at": LATER,
              "rows": [{"id": 1, "vector": [0.0]}]}, "scope"),
            ("vector/converge",
             {"checked_at": EPOCH,
              "deletes": [{"kind": "sqlite_master", "storage": "float32", "ids": [1]}]},
             "deletes[0].kind"),
        ):
            with self.subTest(op=op):
                answer = self._raw(op, {"schema": MUTATION_SCHEMA_VERSION, **args})
                self.assertEqual(answer["code"], "DENIED_VECTOR_MUTATION_FIELD")
                self.assertEqual(answer["field"], field)
        self.assertEqual(
            self.funnel.value("SELECT state FROM code_vector_build_control"), "building")

    def test_the_request_bound_refuses_an_oversized_id_set(self) -> None:
        """ARC-064 bounds the request, and the bound is the funnel's rather than the caller's."""

        from kaizen_components.vector_funnel import COMMIT_ROW_LIMIT, DELETE_ID_LIMIT

        answer = self._raw("vector/build-rollback", {
            "schema": MUTATION_SCHEMA_VERSION, "scope": "line", "profile_key": 1,
            "checked_at": EPOCH, "error_code": "INVENTORY_CHANGED",
            "ids": list(range(1, DELETE_ID_LIMIT + 2))})
        self.assertEqual(answer["code"], "DENIED_VECTOR_MUTATION_FIELD")
        self.assertEqual(answer["field"], "ids")

        answer = self._raw("vector/build-commit", {
            "schema": MUTATION_SCHEMA_VERSION, "scope": "line", "profile_key": 1, "revision": 1,
            "lease_token": "lease", "checked_at": EPOCH, "lease_expires_at": LATER,
            "rows": [{"id": index, "vector": [0.0]} for index in range(1, COMMIT_ROW_LIMIT + 2)]})
        self.assertEqual(answer["code"], "DENIED_VECTOR_MUTATION_FIELD")
        self.assertEqual(answer["field"], "rows")

    def test_a_lane_mutation_on_the_wrong_corpus_is_denied_rather_than_answered(self) -> None:
        """An empty answer here would be a claim about data the funnel never opened (ARC-063)."""

        answer = self._raw("vector/evidence-prune",
                           {"schema": MUTATION_SCHEMA_VERSION, "chunk_ids": ["c1"]})
        self.assertEqual(answer["code"], "DENIED_VECTOR_READ_CORPUS")
        self.assertEqual(answer["expected_corpus_type"], "evidence")
