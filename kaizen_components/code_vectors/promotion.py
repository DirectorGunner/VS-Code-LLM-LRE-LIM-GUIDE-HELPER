"""Owner-gated code-vector profile-pair activation, smoke recovery, and rollback cleanup."""

from __future__ import annotations

from typing import Any

from kaizen_components.language_text import word
from .profiles import _guarded, _now, _sha
from . import status_projection
from .. import vector_store, vector_store_maintenance
from ..denials import KaizenDenied
from ..paths import shown_error


def promote_profiles(confirmation: str) -> dict[str, object]:
    """Activate a validated pair, smoke-test native vectors, and prune rollback payload."""

    if len(confirmation) != 64:
        raise KaizenDenied(
            "DENIED_CODE_VECTOR_PROMOTION_CONFIRMATION_REQUIRED",
            {"required_action": word('runtime.code_vectors.required_action.pass_exact_promotion_confirmation')},
            exit_code=2,
        )
    checked_at = _now()
    # Both scopes flip in ONE transaction. Activating them as separate autocommitting statements
    # left an interrupted promotion with one scope active and the other not, which is the
    # ``active_scope_pair`` violation of the integrity scan's profile-payload invariant (``integrity.py:314``).
    control = vector_store.build_state("code-vectors")["control"]
    if not control or control["state"] not in {"awaiting_promotion", "smoke_testing", "cleaning"}:
        raise KaizenDenied(
            "DENIED_CODE_VECTOR_PROMOTION_STATE",
            {"required_action": word('runtime.code_vectors.required_action.complete_validate_vector_update')},
            exit_code=2,
        )
    control_state = str(control["state"])
    recovering = control_state in {"smoke_testing", "cleaning"}
    file_key, chunk_key, revision = (
        int(control["file_profile_key"]), int(control["chunk_profile_key"]),
        int(control["fenced_inventory_revision"]),
    )
    candidate_state = "active" if recovering else "ready"
    previous_state = "rollback" if recovering else "active"

    # The candidate's own payload count, taken from the row the confirmation hash is built from, so
    # the smoke test below can tell an abstention apart from a gate that has stopped answering.
    payload_rows: dict[str, int] = {}
    payload_storage: dict[str, str] = {}

    def _hash(scope: str, key: int) -> str | None:
        rows = vector_store.profile_read(
            "code-vectors", scope=scope, profile_key=key, state=candidate_state)["profiles"]
        if not rows:
            return None
        payload_rows[scope] = int(rows[0]["payload_rows"])
        payload_storage[scope] = str(rows[0]["storage_type"])
        return str(rows[0]["profile_sha256"])

    expected = _sha({
        "file_profile_sha256": _hash("file", file_key),
        "chunk_profile_sha256": _hash("chunk", chunk_key),
        "inventory_revision": revision,
    })
    if confirmation != expected:
        raise KaizenDenied(
            "DENIED_CODE_VECTOR_PROMOTION_CONFIRMATION_MISMATCH",
            {
                "expected_confirmation_sha256": expected,
                "required_action": word('runtime.code_vectors.required_action.review_pass_current_exact'),
            },
            exit_code=2,
        )
    previous: dict[str, int | None] = {}
    scopes: list[dict[str, Any]] = []
    for scope, key in (("file", file_key), ("chunk", chunk_key)):
        old_rows = vector_store.profile_read(
            "code-vectors", scope=scope, state=previous_state)["profiles"]
        old = old_rows[0] if old_rows else None
        previous[scope] = int(old["profile_key"]) if old else None
        scopes.append({"scope": scope, "candidate_key": key, "previous_key": previous[scope]})
    # The control state, the candidate state, and the previous profile's presence or absence are all
    # typed preconditions of the one transaction that flips both scopes. The funnel demotes before it
    # promotes: a UNIQUE partial index admits one active profile per scope
    # (``shard_schema.py``'s ``uq_code_vector_*_profiles_active``).
    _guarded(
        lambda: vector_store_maintenance.promote(
            "code-vectors", mode="activate", checked_at=checked_at, scopes=scopes,
            expect_control_state=control_state, candidate_state=candidate_state,
            previous_state=previous_state, recovering=recovering),
        code="DENIED_CODE_VECTOR_PROMOTION_STATE",
        details={"required_action": word('runtime.code_vectors.required_action.complete_validate_vector_update')},
    )
    try:
        def smoke() -> bool:
            """A stored vector must be at zero cosine distance from itself, or the payload is wrong.

            The tolerance stays here rather than in the funnel: the typed op returns the measured
            number, and what counts as "zero" is the promotion decision's own business. A profile
            with no payload to sample returns ``None`` and neither passes nor fails on that alone:
            coverage is proven separately, by ``validate_built_profiles``.

            But ``None`` from a profile whose own row counts payload is a different answer, and
            reading the two the same way is what made this gate silently disableable: an op stubbed,
            blinded, or pointed at the wrong table returns exactly that, every sample abstains, and
            the promotion reports success on a pair nothing vouched for. A gate that cannot see is
            a failed gate, not a neutral one.
            """
            for scope, key in (("file", file_key), ("chunk", chunk_key)):
                storage = payload_storage[scope]
                sample = vector_store.self_smoke(
                    "code-vectors", scope=scope, profile_key=key, storage=storage,
                )
                if sample.get("storage") != storage:
                    return False
                distance = sample.get("self_distance")
                if distance is None:
                    if payload_rows.get(scope):
                        return False
                    continue
                if abs(float(distance)) > 1e-5:
                    return False
            return True
        if not smoke():
            raise RuntimeError("native cosine self-smoke failed")
    except Exception as error:
        failed_at = _now()
        vector_store_maintenance.promote(
            "code-vectors", mode="restore", checked_at=failed_at, scopes=scopes,
            failure_code="PROMOTION_SMOKE_FAILED")
        # After the restore transaction returns: a failed smoke is a state the operator
        # needs from a status read that must not start a funnel to learn it.
        status_projection.project(source="promotion", observed_at=failed_at)
        raise KaizenDenied(
            "DENIED_CODE_VECTOR_PROMOTION_SMOKE_FAILED",
            {
                "reason": shown_error(error),
                "previous_profile_restored": any(
                    value is not None for value in previous.values()
                ),
                "required_action": word('runtime.code_vectors.required_action.inspect_retained_failed_candidate'),
            },
            exit_code=2,
        ) from error

    cleaning_at = _now()
    vector_store.build_transition("code-vectors", to="cleaning", checked_at=cleaning_at)
    vector_store_maintenance.promote("code-vectors", mode="cleanup", checked_at=checked_at, scopes=scopes)
    # A completed promotion is the other moment a lane KNOWS the rebuild question's answer: the
    # active pair was just smoke-tested against native vectors and the previous payload is pruned.
    status_projection.project(source="promotion", observed_at=checked_at, rebuild_required=False)
    return {"status": "OK", "state": "active", "rollback_payload_pruned": True}
