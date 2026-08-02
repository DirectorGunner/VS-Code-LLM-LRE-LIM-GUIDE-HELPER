"""The promotion smoke gate, asserted through the real ``vector/self-smoke`` handler.

``promote_profiles`` activates a validated profile pair and then samples one stored vector per scope,
requiring it to sit at zero cosine distance from itself. That sample is the only thing standing
between a corrupt payload and a promotion that reports ``{"status": "OK", "state": "active"}``.

The gate was never asserted. Its one test-touching site mocked the CLIENT WRAPPER with a
``RuntimeError`` side effect, which proves the rollback path and nothing about the op; and the op
itself, stubbed to answer ``{"owner_id": None, "self_distance": None}`` for every profile, left the
whole core lane green. That stub is not a hypothetical — it is what a blinded, broken, or
wrong-table read op looks like from here, and the caller read it as "no opinion" and promoted.

So the cases below are behavioural: a healthy pair must promote, and a pair the gate cannot vouch
for must not, whether the reason is a payload the shard cannot decode or an op that has stopped
answering. Only the last case patches anything, because there the blinded handler IS the premise.
"""

from __future__ import annotations

import unittest
from unittest import mock

from kaizen_components import vector_store
from kaizen_components.denials import KaizenDenied
from kaizen_components.vector_funnel import FunnelService
from tests._fixture_isolation import (
    assert_no_violations,
    clear_violations,
    temp_test_root,
)
from tests.vector_atomicity_cases.support import (
    EPOCH,
    InProcessFunnel,
    seed_build_control,
    seed_payload,
    seed_profile,
)

GARBAGE_VECTOR = b"not a vector at all"


class _PromotionFixture(unittest.TestCase):
    """An active pair plus a validated candidate pair, exactly as ``vector-update`` leaves them."""

    payload = True

    def setUp(self) -> None:
        clear_violations()
        self.addCleanup(assert_no_violations)
        root = temp_test_root("kaizen-smoke-gate-")
        self.root = root.__enter__()
        self.addCleanup(root.__exit__, None, None, None)
        self.funnel = InProcessFunnel(self.root)
        self.addCleanup(self.funnel.close)
        from kaizen_components.code_vectors.profiles import _sha

        hashes = {("file", 1): "a" * 64, ("line", 1): "b" * 64,
                  ("file", 2): "c" * 64, ("line", 2): "d" * 64}
        count = 1 if self.payload else 0
        for scope in ("file", "line"):
            for key, state in ((1, "active"), (2, "ready")):
                seed_profile(self.funnel, scope, key, state, profile_sha256=hashes[(scope, key)],
                             expected=count, committed=count, activated=state == "active")
                if self.payload:
                    seed_payload(self.funnel, scope, key, key)
                if scope == "file":
                    self.funnel.execute(
                        "INSERT INTO code_vector_file_status "
                        "(profile_key,file_id,source_sha256,token_count,context_limit,state,"
                        "reason_code,last_checked) VALUES (?,?,?,4,32768,'ready',NULL,?)",
                        (key, key, "d" * 64, EPOCH),
                    )
        seed_build_control(self.funnel, "awaiting_promotion", key=2, revision=1)
        self.confirmation = _sha({"file_profile_sha256": hashes[("file", 2)],
                                  "line_profile_sha256": hashes[("line", 2)],
                                  "inventory_revision": 1})

    def promote(self) -> dict[str, object]:
        from kaizen_components.code_vectors.promotion import promote_profiles

        with self.funnel.wired():
            return promote_profiles(self.confirmation)

    def deny(self) -> KaizenDenied:
        with self.assertRaises(KaizenDenied) as raised:
            self.promote()
        return raised.exception

    def states(self, scope: str = "file") -> list[tuple[object, ...]]:
        return self.funnel.rows(
            f"SELECT profile_key,state FROM code_vector_{scope}_profiles ORDER BY profile_key")


class PromotionSmokeGateTest(_PromotionFixture):
    """A gate that cannot see a fault must refuse, and one that sees a healthy pair must pass it."""

    def test_a_healthy_pair_passes_the_gate_and_is_promoted(self) -> None:
        result = self.promote()
        self.assertEqual(result["state"], "active")
        for scope in ("file", "line"):
            self.assertEqual(self.states(scope), [(1, "retired"), (2, "active")])

    def test_a_payload_the_shard_cannot_decode_is_refused_and_the_previous_pair_restored(self) -> None:
        """No mock anywhere: the corruption is real bytes in the candidate's payload table, and the
        refusal has to travel the whole way — statement error, ``ERROR_VECTOR_OP``, ``_ok`` raising,
        rollback, denial.
        """
        self.funnel.execute(
            "UPDATE code_vector_file_f32 SET vector=? WHERE profile_key=2", (GARBAGE_VECTOR,))
        denied = self.deny()
        self.assertEqual(denied.code, "DENIED_Q12_PROMOTION_SMOKE_FAILED")
        self.assertTrue(denied.fields["previous_profile_restored"])
        for scope in ("file", "line"):
            self.assertEqual(self.states(scope), [(1, "active"), (2, "failed")])
        self.assertEqual(
            self.funnel.value("SELECT state FROM code_vector_build_control"), "failed")

    def test_a_gate_that_answers_nothing_for_a_profile_that_has_payload_is_a_failure(self) -> None:
        """The auditor's mutation, pinned as a regression test.

        ``{"owner_id": None, "self_distance": None}`` is what the op returns when it has been
        blinded — stubbed, pointed at the wrong table, or reading a shard whose payload has gone.
        Read as "no opinion" it does not merely weaken the gate, it disables it silently and the
        promotion reports success. The profile's own payload count, which ``promote_profiles``
        already read, is what makes the difference between an abstention and a fault visible.
        """
        blinded = lambda _self, _args: {  # noqa: E731 - one expression, and the shape is the point
            "status": "OK", "owner_id": None, "self_distance": None}
        with mock.patch.object(FunnelService, "_self_smoke", blinded):
            denied = self.deny()
        self.assertEqual(denied.code, "DENIED_Q12_PROMOTION_SMOKE_FAILED")
        self.assertTrue(denied.fields["previous_profile_restored"])
        for scope in ("file", "line"):
            self.assertEqual(self.states(scope), [(1, "active"), (2, "failed")])

    def test_the_gate_reads_the_real_handler_rather_than_a_wrapper_that_can_be_mocked_away(self) -> None:
        """Every smoke sample must be an op the funnel served, so the proof above is about the op."""
        served: list[str] = []
        original = self.funnel.service.handle

        def counting(request: dict[str, object]) -> dict[str, object]:
            served.append(str(request.get("op")))
            return original(request)

        self.funnel.service.handle = counting  # type: ignore[method-assign]
        self.promote()
        self.assertEqual(served.count("vector/self-smoke"), 2, served)


class PromotionSmokeAbstentionTest(_PromotionFixture):
    """A profile with nothing to sample still abstains, so the guard is not a coverage check."""

    payload = False

    def test_a_candidate_with_no_payload_at_all_is_not_failed_by_the_smoke_gate(self) -> None:
        """Payload coverage is ``validate_built_profiles``' fence, not this one's. The guard fires
        only where the profile's own row says payload exists and the sample says otherwise, so a
        genuinely empty profile keeps the documented "neither passes nor fails" behaviour.
        """
        self.assertEqual(
            self.funnel.value("SELECT COUNT(*) FROM code_vector_file_f32 WHERE profile_key=2"), 0)
        result = self.promote()
        self.assertEqual(result["state"], "active")
        with self.funnel.wired():
            sample = vector_store.self_smoke(
                "code-vectors", scope="file", profile_key=2, storage="float32",
            )
        self.assertIsNone(sample["self_distance"])


class PromotionFloat64SmokeTest(_PromotionFixture):
    """The selected profile's storage type controls the native smoke table."""

    def setUp(self) -> None:
        clear_violations()
        self.addCleanup(assert_no_violations)
        root = temp_test_root("kaizen-smoke-f64-")
        self.root = root.__enter__()
        self.addCleanup(root.__exit__, None, None, None)
        self.funnel = InProcessFunnel(self.root)
        self.addCleanup(self.funnel.close)
        from kaizen_components.code_vectors.profiles import _sha

        hashes = {("file", 1): "a" * 64, ("line", 1): "b" * 64,
                  ("file", 2): "c" * 64, ("line", 2): "d" * 64}
        for scope in ("file", "line"):
            seed_profile(
                self.funnel, scope, 1, "active", profile_sha256=hashes[(scope, 1)],
                storage="float64", activated=True,
            )
            seed_payload(self.funnel, scope, 1, 1, storage="float64")
            seed_profile(
                self.funnel, scope, 2, "ready", profile_sha256=hashes[(scope, 2)],
                storage="float64",
            )
            seed_payload(self.funnel, scope, 2, 2, storage="float64")
            if scope == "file":
                for key in (1, 2):
                    self.funnel.execute(
                        "INSERT INTO code_vector_file_status "
                        "(profile_key,file_id,source_sha256,token_count,context_limit,state,"
                        "reason_code,last_checked) VALUES (?,?,?,4,32768,'ready',NULL,?)",
                        (key, key, "d" * 64, EPOCH),
                    )
        seed_build_control(self.funnel, "awaiting_promotion", key=2, revision=1)
        self.confirmation = _sha({
            "file_profile_sha256": hashes[("file", 2)],
            "line_profile_sha256": hashes[("line", 2)],
            "inventory_revision": 1,
        })

    def test_float64_candidate_smokes_and_promotes_from_f64_tables(self) -> None:
        result = self.promote()
        self.assertEqual(result["state"], "active")
        for scope in ("file", "line"):
            self.assertEqual(
                self.funnel.value(
                    f"SELECT COUNT(*) FROM code_vector_{scope}_f64 WHERE profile_key=2"
                ),
                1,
            )
            self.assertEqual(
                self.funnel.value(
                    f"SELECT COUNT(*) FROM code_vector_{scope}_f64 WHERE profile_key=1"
                ),
                0,
            )
