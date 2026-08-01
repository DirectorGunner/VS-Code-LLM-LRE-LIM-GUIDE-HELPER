"""ARC-065 post-action attestation: the pure classifier behind Codex containment.

The daemon's PreToolUse gate records what it sanctioned; the PostToolUse hook reports what actually
ran. Everything here is a total function over those two facts, so each of the detections the Stage 8
proof obligation names -- "missing hook, timeout, path escape, unexpected path, and hash or policy
mismatch" -- is decidable without a vendor build, a filesystem race, or a live daemon.

Separated from ``adapter_lifecycle`` deliberately: the classifier is the reviewed artifact, and the
supervisor mixin that holds the bounded state is not the right place to reason about it. Target
EXTRACTION stays in ``adapter_lifecycle`` rather than moving here, because it runs through the M-CLAUDE
governor whose consumer set is a closed architectural lane (asserted by
``tests/test_orchestration_modes.py``); this module therefore receives already-extracted targets and
stays outside that lane.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any

from .. import policy

# The five detections. "hash or policy mismatch" is one clause with two distinct triggers, so it
# carries two codes and each is separately provable.
ATTEST_TIMEOUT = "attest-timeout"
ATTEST_PATH_ESCAPE = "attest-path-escape"
ATTEST_UNEXPECTED_PATH = "attest-unexpected-path"
ATTEST_HASH_MISMATCH = "attest-hash-mismatch"
ATTEST_POLICY_MISMATCH = "attest-policy-mismatch"

# Bounds. Each is a ceiling on RETAINED STATE, never on detection: crossing a bound is itself
# classified, so containment never silently discards the evidence a human needs to diagnose it.
ATTEST_PENDING_LIMIT = 32
ATTEST_HISTORY_LIMIT = 32
ATTEST_MAX_TARGETS = 32
ATTEST_DEADLINE_SECONDS = 30.0


def attestation_identity(payload: Mapping[str, Any]) -> str:
    """sha256 over the canonical ``{tool_name, tool_input, cwd}`` of one hook payload.

    This is the ACTION's identity, not any file's content. The pre-gate records the identity it
    sanctioned and the post-hook recomputes it from what actually ran, so a difference is exactly the
    decision-to-execution substitution window. A content digest cannot serve here: an idempotent write
    legitimately leaves content unchanged, so it distinguishes compliance from substitution nowhere."""
    material = json.dumps(
        {
            "tool_name": payload.get("tool_name"),
            "tool_input": payload.get("tool_input"),
            "cwd": payload.get("cwd"),
        },
        ensure_ascii=True, sort_keys=True, separators=(",", ":"), default=str,
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def attestation_write_roots(snapshot: Any) -> tuple[str, ...]:
    """The bounded write roots the turn boundary was built from (mirrors ``_boundary_for_mode``)."""
    roots = [snapshot.workspace_root] if getattr(snapshot, "workspace_root", None) else []
    roots.extend(getattr(snapshot, "designated_write_roots", ()) or ())
    canonical: list[str] = []
    for root in roots:
        value = policy.canonicalize_path(str(root))
        if value and value not in canonical:
            canonical.append(value)
    return tuple(canonical)


def _within_roots(target: str, roots: tuple[str, ...]) -> bool:
    """Containment over CANONICAL forms, through the engine's own ``prefix_match``.

    Reusing the predicate ``PolicyEngine`` already applies to ``designated_write_roots``
    (``policy_support.py:475``) keeps the attestation boundary identical to the decision boundary; a
    second containment rule here would be a second place for the two to drift apart."""
    canonical = policy.canonicalize_path(target) or target
    return any(
        policy.prefix_match(canonical, policy.canonicalize_path(root) or root)
        for root in roots if root
    )


def classify_attestation(sanctioned: Mapping[str, Any] | None, payload: Mapping[str, Any], *,
                         targets: tuple[str, ...], write_roots: tuple[str, ...],
                         now: float) -> tuple[str, ...]:
    """Classify one observed post-action against the pre-decision that sanctioned it.

    Total: every input yields a sorted tuple of detection codes, empty exactly when the executed action
    is the sanctioned one. An absent pre-decision is a policy mismatch, because a mutation nothing
    sanctioned is the strongest form of the fault this attestation exists to find."""
    if not isinstance(sanctioned, Mapping):
        return (ATTEST_POLICY_MISMATCH,)
    codes: set[str] = set()
    if now > float(sanctioned.get("deadline") or 0.0):
        codes.add(ATTEST_TIMEOUT)
    if attestation_identity(payload) != sanctioned.get("identity"):
        codes.add(ATTEST_HASH_MISMATCH)
    observed_mode = payload.get("permission_mode")
    if observed_mode is not None and observed_mode != sanctioned.get("permission_mode"):
        codes.add(ATTEST_POLICY_MISMATCH)
    if payload.get("payload_overflow"):
        codes.add(ATTEST_UNEXPECTED_PATH)
    if len(targets) > ATTEST_MAX_TARGETS:
        codes.add(ATTEST_UNEXPECTED_PATH)
    sanctioned_targets = set(sanctioned.get("targets") or ())
    for target in targets[:ATTEST_MAX_TARGETS]:
        if not _within_roots(target, write_roots):
            codes.add(ATTEST_PATH_ESCAPE)
        elif target not in sanctioned_targets:
            codes.add(ATTEST_UNEXPECTED_PATH)
    return tuple(sorted(codes))
