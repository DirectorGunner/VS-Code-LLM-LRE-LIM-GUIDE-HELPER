"""Controlled vocabularies shared by the compact schema registry."""

from __future__ import annotations

from ..orchestration.modes import CONTROLLERS, SESSION_MODES


KAIZEN_ENUMS: dict[str, list[str]] = {
    "scope": ["project", "global", "skill", "session"],
    "lifecycle_status": [
        "active", "recorded", "resolved", "superseded", "draft", "noted",
    ],
    "priority": ["low", "normal", "high", "critical"],
    "learning_category": [
        "code-error",
        "test-failure",
        "build-packaging",
        "tooling",
        "performance",
        "data-integrity",
        "ux",
        "behavior",
        "process-workflow",
        "doc-drift",
        "environment",
        "security",
        "agent-conduct",
        "external",
    ],
    "verification_conclusion": [
        "VERIFIED_ACCEPTABLE",
        "ACCEPTABLE_WITH_CONCERNS",
        "NEEDS_HUMAN_DECISION",
        "STRUCTURAL_REWORK_RECOMMENDED",
        "VERIFICATION_FAILED",
        "PROOF_RECORDED",
        "EVIDENCE_RECORDED",
    ],
    "score_data_type": ["numeric", "categorical", "boolean"],
    "score_source": ["deterministic", "human", "model"],
    "eval_category": [
        "behavior",
        "should_trigger",
        "should_not_trigger",
        "routing",
        "grounding",
        "proof",
        "security",
        "freshness",
        "learning_regression",
    ],
    "extraction_method": ["native", "pdftext", "ocr", "llm", "manual"],
    # 'neural' is intentionally NOT implemented and stays a reserved, documented value. The peer-reviewed
    # evidence (Qu, Tu & Bao, "Is Semantic Chunking Worth the Computational Cost?", Findings of NAACL 2025;
    # arXiv 2410.13070) finds semantic/clustering chunking not consistently worth its cost over fixed-size
    # on real corpora, so 'recursive' (fixed-size) is the supported default.
    "chunker": ["token", "sentence", "recursive", "code", "semantic", "neural"],
    "authority_tier": ["normative", "official_docs", "implementation", "design_guidance"],
    "generative_status": ["queued", "running", "completed", "completed_no_output", "failed"],
    "generative_route": ["api", "mcp"],
    # orchestration session records (sessions, instructions, goals, approvals). controller/mode
    # reference orchestration.modes verbatim (single parse source) rather than relisting the values
    # here, so each value stays defined in exactly one place. auth_mode is the billing lane: Claude
    # lanes require 'subscription' and Codex accepts 'subscription' or 'api-key'.
    "session_controller": list(CONTROLLERS),
    "session_mode": list(SESSION_MODES),
    "session_auth_mode": ["none", "subscription", "api-key"],
    # UI permission mode (plan|ask|agent|full). The owner-selected permission ceiling for a
    # driven conversation, carried on kaizen_agent_sessions. DISTINCT from session_mode (orchestration
    # semantics); mode semantics live in code, mode_profiles stores only designated roots + snapshot meta.
    "permission_mode": ["plan", "ask", "agent", "full"],
    "approval_request_type": ["tool_approval", "clarifying_question", "plan_exit", "requestUserInput"],
    "approval_state": ["open", "approved", "denied", "canceled", "cleared_by_engine", "deferred"],
    "approval_decided_by": ["auto", "human"],
    # policy authority rules (typed DB rules the PolicyEngine layers UNDER the code INVARIANTS).
    # authority_rule_type is the allow/ask/deny lattice (deny > ask > allow, default ask). policy_verb is
    # the RequestedAction verb space plus 'any' (a rule matching every verb). authority_match_kind is the
    # pattern dialect: exact_command (normal-form command equality) or path_prefix (boundary-aware
    # canonical prefix; never allows an exec command). Validated for the 'authority_rule' kind below.
    "authority_rule_type": ["allow", "ask", "deny"],
    "policy_verb": ["tool", "file_read", "file_write", "net", "git", "exec", "spawn", "any"],
    "authority_match_kind": ["exact_command", "path_prefix"],
    # fleet node role (fleet.db nodes.role). ROLE roams (coordinator), SERVICE does not (hub);
    # model-server advertises compute. Validated for the 'fleet_node' kind below.
    "node_role": ["coordinator", "worker", "hub", "model-server"],
    # backend registry lanes (backend_endpoints.lanes). The capability set an endpoint may
    # serve; element-enforced in backend_registry._clean_lanes (the compact 'list' type cannot bound
    # elements). embed is model-bound (the failover data-integrity invariant is keyed off it).
    "backend_lane": ["embed", "text", "judge", "rerank"],
}


# Filing surfaces present this sentence before the category definitions. Ideas are proposals for the
# `improve lab propose` path, never LEARNING records.
LEARNING_CATEGORY_DEFINITIONS_PREAMBLE = (
    "A LEARNING is the catch-all record for any observed or reported problem: a failure, a friction, "
    "a suspicion, or a user report is filed here first and confirmed or set aside afterwards; ideas "
    "belong in improve lab propose, never in this intake."
)

# One line per closed category, shared verbatim by CLI help and later filing surfaces.
LEARNING_CATEGORY_DEFINITIONS: dict[str, str] = {
    "code-error": "A source-code or runtime failure identified by an error or nonzero command result.",
    "test-failure": "A test, assertion, or verification check that fails or produces an incorrect result.",
    "build-packaging": "A failure in building, packaging, installing, publishing, or distributing the project.",
    "tooling": "A defect or friction in development, automation, maintenance, or repository tooling.",
    "performance": "A measured or reproducible latency, throughput, resource-use, or scaling problem.",
    "data-integrity": "Data that is missing, corrupted, inconsistent, stale, duplicated, or linked incorrectly.",
    "ux": "A user-interface or interaction problem that is confusing, inaccessible, or error-prone.",
    "behavior": "A behavior problem that fits no more specific category; this is the fallback category.",
    "process-workflow": "A problem in a human or agent procedure, handoff, sequence, or operating workflow.",
    "doc-drift": "Documentation that is missing, stale, inconsistent, or contrary to authoritative behavior.",
    "environment": "A problem caused by platform, dependency, configuration, or runtime-environment state.",
    "security": "A confidentiality, integrity, availability, trust-boundary, or unsafe-execution problem.",
    "agent-conduct": "An agent violated an instruction, approval boundary, evidence rule, or operating contract.",
    "external": "A problem caused by a service, dependency, provider, or system outside this repository.",
}


# fleet coord_events (kind x marker) matrix. The registry enum can only bound event_kind and
# marker independently, so this map is the authoritative set of allowed markers per kind and the
# FleetStore append path rejects a pair outside it (DENIED_COORD_KIND_MARKER, exit 2).
# 'node' and 'heartbeat' are produced by node registration and heartbeats;
# coordinator/lease/handoff/dispatch/
# divergence/conflict/resolution are produced by the coordination, handoff, and dispatch engines.
COORD_EVENT_KIND_MARKERS: dict[str, list[str]] = {
    "node": ["registered", "updated", "retired"],
    "heartbeat": ["point"],
    "coordinator": ["claimed", "granted", "released", "denied"],
    "lease": ["requested", "granted", "denied", "released", "revoked", "expired"],
    "handoff": ["started", "pushed", "released", "completed", "aborted"],
    "dispatch": ["requested", "accepted", "started", "completed", "failed", "canceled"],
    "divergence": ["detected", "resolved"],
    "conflict": ["detected", "resolved"],
    "resolution": ["recorded"],
    # Hub submissions: received on staged intake at main, approved/applied by main's user
    # decision (copy-over or model evaluation), failed on an integrity or apply error.
    "submission": ["received", "approved", "applied", "failed"],
}
