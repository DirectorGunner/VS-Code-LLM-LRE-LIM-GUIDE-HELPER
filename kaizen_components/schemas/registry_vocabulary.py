"""Controlled vocabularies shared by the compact schema registry."""

from __future__ import annotations

from ..orchestration.modes import CONTROLLERS, SESSION_MODES


KAIZEN_ENUMS: dict[str, list[str]] = {
    "scope": ["project", "global", "skill", "session"],
    "lifecycle_status": ["active", "recorded", "resolved", "superseded", "draft", "noted", "promoted"],
    "verification_conclusion": [
        "VERIFIED_ACCEPTABLE",
        "ACCEPTABLE_WITH_CONCERNS",
        "NEEDS_HUMAN_DECISION",
        "STRUCTURAL_REWORK_RECOMMENDED",
        "VERIFICATION_FAILED",
        "PROOF_RECORDED",
    ],
    "trace_kind": ["model_call", "tool_call", "evidence_read", "verifier", "subagent", "generative_run", "judge"],
    "trace_level": ["debug", "default", "warning", "error"],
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
    "gateway_event_type": ["comfyui_run"],
    # Authoritative agent-run ledger (T5-T8). agent_type/surface/host/sandbox_mode/approval_mode/os
    # describe the runtime ENVELOPE so a run is reproducible across VS Code local/remote/wsl/web/sandbox
    # and Claude/Codex approval+sandbox modes. event_kind x marker is the two-axis lifecycle model the
    # reducer folds (marker is the reducer axis; see the (kind x marker) matrix enforced in the T6 handler).
    "agent_type": ["codex", "claude", "other"],
    "surface": ["vscode-extension", "cli", "app-server", "cloud", "manual", "hook-observed", "capability_probe"],
    "host": ["local", "remote-ssh", "wsl", "dev-container", "windows-sandbox", "codespaces", "web", "cloud"],
    "sandbox_mode": ["read-only", "workspace-write", "full-access", "danger-full-access", "unknown"],
    "approval_mode": ["manual", "plan", "agent", "on-request", "on-failure", "full-access", "never"],
    "os": ["windows", "macos", "linux"],
    "agent_event_kind": [
        "turn", "subagent", "tool_call", "approval",
        "transport", "auth", "rate_limit", "context", "verification", "finalization",
        # v8 M-CLAUDE (M5b): point-in-time Claude governor kinds, moved out of
        # RESERVED_CLAUDE_EVENT_KINDS now that the hooked governor produces them. The governor is the
        # SOLE producer -- the OTLP receiver that was to be the second one is retired (it had no
        # production caller and no defining MUST), so no OTEL lane produces any kind in this registry.
        # subagent_start/subagent_stop are NOT enumerated -- the governor maps Claude's SubagentStart/
        # SubagentStop onto the EXISTING 'subagent' span (open/close_*), so no new subagent kind is needed.
        "hook_event", "permission_mode_changed", "compaction",
        # v8 H2.1 durable conversation events (both 'point'). chat_message carries one complete user or
        # assistant message (per-kind body validation in the T6 add path: role/text/source, redacted +
        # size-capped). profile is emitted once at session startup: the requested + effective profile and
        # profile_hash snapshot metadata.
        "chat_message", "profile", "model_io", "provider_io", "provider_activity",
    ],
    "agent_event_marker": [
        "open", "close_ok", "close_fail", "close_canceled", "resolved", "declined", "timed_out", "point",
    ],
    "agent_failure_category": ["transport", "auth", "rate_limit", "context"],
    # v8 M2 orchestration session records (C1-C5). controller/mode mirror
    # orchestration.modes (parsed there; duplicated here for Q8 payload validation). auth_mode is the
    # billing lane: 'subscription'/'api-key' are a RESERVED value space for the deferred M-CLAUDE Claude
    # lanes -- accepted now with no live producer, so the record layer proves it accepts the value space.
    # controller/mode reference orchestration.modes verbatim (single parse source) rather than
    # relisting the values here, so the reserved deferred mode value stays defined in exactly one place.
    "session_controller": list(CONTROLLERS),
    "session_mode": list(SESSION_MODES),
    "session_auth_mode": ["none", "subscription", "api-key"],
    # v8 H2.1 UI permission mode (plan|ask|agent|full). The owner-selected permission ceiling for a
    # driven conversation, carried on agent_sessions/agent_runs. DISTINCT from session_mode (orchestration
    # semantics); mode semantics live in code, mode_profiles stores only designated roots + snapshot meta.
    "permission_mode": ["plan", "ask", "agent", "full"],
    "approval_request_type": ["tool_approval", "clarifying_question", "plan_exit", "requestUserInput"],
    "approval_state": ["open", "approved", "denied", "canceled", "cleared_by_engine", "deferred"],
    "approval_decided_by": ["auto", "human"],
    # v8 M3 policy authority rules (typed DB rules the PolicyEngine layers UNDER the code INVARIANTS).
    # authority_rule_type is the allow/ask/deny lattice (deny > ask > allow, default ask). policy_verb is
    # the RequestedAction verb space plus 'any' (a rule matching every verb). authority_match_kind is the
    # pattern dialect: exact_command (normal-form command equality) or path_prefix (boundary-aware
    # canonical prefix; never allows an exec command). Validated for the 'authority_rule' kind below.
    "authority_rule_type": ["allow", "ask", "deny"],
    "policy_verb": ["tool", "file_read", "file_write", "net", "git", "exec", "spawn", "any"],
    "authority_match_kind": ["exact_command", "path_prefix"],
    # v8 M9 fleet node role (fleet.db nodes.role). ROLE roams (coordinator), SERVICE does not (hub);
    # model-server advertises compute (M13). Validated for the 'fleet_node' kind below.
    "node_role": ["coordinator", "worker", "hub", "model-server"],
    # v8 M13 backend registry lanes (B8 backend_endpoints.lanes). The capability set an endpoint may
    # serve; element-enforced in backend_registry._clean_lanes (the compact 'list' type cannot bound
    # elements). embed is model-bound (the failover data-integrity invariant is keyed off it).
    "backend_lane": ["embed", "text", "judge", "rerank"],
}


# T6 cross-field rule: validate_against_spec checks each field's enum independently, so it would accept
# a nonsense (event_kind, marker) pair like (transport, resolved). This map is the authoritative set of
# allowed markers per kind; the T6 handler rejects a pair outside it (DENIED_EVENT_KIND_MARKER, exit 2).
AGENT_EVENT_KIND_MARKERS: dict[str, list[str]] = {
    "subagent": ["open", "close_ok", "close_fail", "close_canceled"],
    "approval": ["open", "resolved", "declined", "timed_out"],
    # A turn interrupted mid-flight closes canceled, not failed, so its terminal marker must reach T6.
    "turn": ["open", "close_ok", "close_fail", "close_canceled"],
    "tool_call": ["open", "close_ok", "close_fail"],
    "transport": ["point"],
    "auth": ["point"],
    "rate_limit": ["point"],
    "context": ["point"],
    "verification": ["point"],
    "finalization": ["close_ok", "close_fail", "close_canceled"],
    # v8 M-CLAUDE (M5b) point-in-time governor kinds. All 'point': a PreToolUse/UserPromptSubmit
    # hook decision, a permission_mode flip (evasion detection, §9 row 18), and a PreCompact context
    # squeeze are instantaneous events, not spans. subagent_start/stop ride the existing 'subagent' span.
    "hook_event": ["point"],
    "permission_mode_changed": ["point"],
    "compaction": ["point"],
    # v8 H2.1 durable conversation events. Both instantaneous (point), not spans. chat_message's body is
    # further validated per-kind in the T6 add path (role in {user,assistant}, text str <=1 MiB, source in
    # {driven,observed}, optional turn_id), redacted before persistence; profile's body is non-secret JSON.
    "chat_message": ["point"],
    "profile": ["point"],
    "model_io": ["point"],
    "provider_io": ["point"],
    "provider_activity": ["point"],
}


# RESERVED Claude marker names still awaiting a producer (v8 §4 registry note). As of M-CLAUDE
# (M5b) the hooked governor lane LANDED: hook_event / permission_mode_changed / compaction are now LIVE
# (moved into KAIZEN_ENUMS['agent_event_kind'] + AGENT_EVENT_KIND_MARKERS above, all 'point'). The
# subagent-attribution names below stay RESERVED (not enumerated) BECAUSE the governor maps Claude's
# SubagentStart/SubagentStop onto the EXISTING 'subagent' span (open/close_*) rather than mint new kinds
# -- so nothing produces these literal names and registering them would only force an unused op-coverage
# handler. The M9 fleet coord_events kind x marker matrix must still NOT collide with any name here (a
# test asserts the intersection is empty), and the newly-registered live kinds must ALSO stay disjoint
# from COORD markers (asserted in test_hooked_governor.py).
RESERVED_CLAUDE_EVENT_KINDS: tuple[str, ...] = (
    "subagent_start",
    "subagent_stop",
)


# v8 M9 fleet coord_events (kind x marker) matrix. Mirrors AGENT_EVENT_KIND_MARKERS discipline: the
# registry enum can only bound event_kind and marker INDEPENDENTLY, so this map is the authoritative
# set of allowed markers per kind and the FleetStore append path rejects a pair outside it
# (DENIED_COORD_KIND_MARKER, exit 2) exactly like the T6 handler does for agent_events.
#
# These kinds MUST NOT collide with RESERVED_CLAUDE_EVENT_KINDS (a test asserts the intersection is
# empty; a collision would let the deferred M-CLAUDE subagent-attribution names and the fleet ledger
# fight over a name).
# Only 'node' and 'heartbeat' have LIVE producers in M9 (D1/D2); coordinator/lease/handoff/dispatch/
# divergence/conflict/resolution are registered now (deferral insurance) but produced at M10a+.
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
    # W6/CP-4 hub submissions: received on staged intake at main, approved/applied by main's user
    # decision (copy-over or model evaluation), failed on an integrity or apply error.
    "submission": ["received", "approved", "applied", "failed"],
}
