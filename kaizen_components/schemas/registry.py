"""Centralized record vocabularies and the compact schema registry.

`KAIZEN_ENUMS` is the single source of truth for controlled-vocabulary values so
agents cannot invent status/label/enum values. `SCHEMAS` maps a record type to a
compact spec consumed by :mod:`kaizen_components.schemas.validator`.

Enums are applied only to fields whose allowed values are verified against the
real write paths (new trace/score fields, verification conclusions). `scope` and
`status` on existing lifecycle records stay free-form for now so wiring this gate
into existing writes cannot reject records the current code accepts.
"""

from __future__ import annotations

from typing import Any

from kaizen_components.language_text import word
from ..denials import KaizenDenied
from .registry_vocabulary import (
    COORD_EVENT_KIND_MARKERS,
    KAIZEN_ENUMS,
)


_RETIRED_RECORD_TYPES = frozenset({"agent_run", "agent_event"})

# An evaluation answers one closed question. Priority levels come from KAIZEN_ENUMS.
EVAL_VERDICTS: list[str] = ["yes", "no"]

SCHEMAS: dict[str, dict[str, Any]] = {
    "verification": {
        "required": ["summary"],
        "allow_extra": False,
        "fields": {
            "task_id": {"type": "str"},
            "proof_id": {"type": "str"},
            "conclusion": {"type": "str", "enum": KAIZEN_ENUMS["verification_conclusion"]},
            "summary": {"type": "str", "summary": True},
            "body": {"type": "str", "max_characters_key": "record_text.verification_body_character_limit"},
            "evidence": {"type": "list"},
            "findings": {"type": "list"},
            "remedies": {"type": "list"},
            "severity": {"type": "str", "max_words": 10},
            "scope_label": {"type": "str", "max_words": 10},
            "actionability": {"type": "str", "max_words": 10},
            "evidence_paths": {"type": "list"},
        },
    },
    "learning": {
        "required": ["title", "summary", "body"],
        "allow_extra": False,
        "fields": {
            "title": {"type": "str", "max_characters_key": "record_text.learning_title_character_limit"},
            "summary": {"type": "str", "summary": True},
            "body": {"type": "str", "max_characters_key": "record_text.learning_body_character_limit"},
            "scope": {"type": "str"},
            "status": {"type": "str"},
            "writer_role": {"type": "str"},
            "task_id": {"type": "str"},
            "category": {"type": "str", "enum": KAIZEN_ENUMS["learning_category"]},
            "priority": {"type": "str", "enum": KAIZEN_ENUMS["priority"]},
            "surfaced_by_command": {"type": "str"},
            "exit_code": {"type": "int"},
            "error_excerpt": {"type": "str"},
            "commit_sha": {"type": "str"},
            "commit_dirty": {"type": "int", "min": 0, "max": 1},
            "repro": {"type": "str"},
        },
    },
    "gotcha": {
        "required": ["title", "summary", "body"],
        "allow_extra": False,
        "fields": {
            "title": {"type": "str", "max_words": 40},
            "summary": {"type": "str", "summary": True},
            "body": {"type": "str", "max_characters_key": "record_text.gotcha_body_character_limit"},
            "status": {"type": "str"},
            "source_learned_id": {"type": "str"},
            "fix_plan_id": {"type": "str"},
        },
    },
    "source_lock": {
        "required": ["source_id", "authority_tier", "url_or_repository", "summary"],
        "allow_extra": False,
        "fields": {
            "source_id": {"type": "str", "max_words": 40},
            "authority_tier": {"type": "str", "enum": KAIZEN_ENUMS["authority_tier"]},
            "url_or_repository": {"type": "str"},
            "version_or_commit": {"type": "str"},
            "retrieved_at": {"type": "str"},
            "content_hash": {"type": "str"},
            "license": {"type": "str", "max_words": 10},
            "supersedes": {"type": "str"},
            "summary": {"type": "str", "summary": True},
            "body": {"type": "str", "max_characters_key": "record_text.source_lock_body_character_limit"},
        },
    },
    "improvement_proposal": {
        "required": ["contract", "title", "summary"],
        "allow_extra": False,
        "fields": {
            "contract": {"type": "str", "max_words": 20},
            "title": {"type": "str", "max_words": 40},
            "summary": {"type": "str", "summary": True},
            "body": {"type": "str", "max_characters_key": "record_text.improvement_proposal_body_character_limit"},
            "verdict": {"type": "str", "enum": EVAL_VERDICTS},
            "priority": {"type": "str", "enum": KAIZEN_ENUMS["priority"]},
            "judge_verdict": {"type": "str", "enum": EVAL_VERDICTS},
            "judge_priority": {"type": "str", "enum": KAIZEN_ENUMS["priority"]},
        },
    },
    "pii_scan": {
        "required": ["regex_hit_count", "model_hit_count", "summary"],
        "allow_extra": False,
        "fields": {
            "task_id": {"type": "str"},
            "trace_id": {"type": "str"},
            "source_ref": {"type": "str", "max_words": 10},
            "regex_hit_count": {"type": "int", "min": 0},
            "model_hit_count": {"type": "int", "min": 0},
            "hits": {"type": "list"},
            "model": {"type": "str", "max_words": 20},
            "provider": {"type": "str", "max_words": 20},
            "summary": {"type": "str", "summary": True},
        },
    },
    "generative_run": {
        "required": ["backend", "template", "workflow_hash", "status", "summary"],
        "allow_extra": False,
        "fields": {
            "task_id": {"type": "str"},
            "backend": {"type": "str", "max_words": 10},
            "template": {"type": "str", "max_words": 20},
            "endpoint": {"type": "str"},
            "workflow_hash": {"type": "str"},
            "workflow_artifact_id": {"type": "str"},
            "seed": {"type": "str", "max_words": 20},
            "models": {"type": "list"},
            "status": {"type": "str", "enum": KAIZEN_ENUMS["generative_status"]},
            "prompt_id": {"type": "str"},
            "output_artifact_ids": {"type": "list"},
            "output_dir": {"type": "str"},
            "latency_ms": {"type": "int", "min": 0},
            "summary": {"type": "str", "summary": True},
        },
    },
    "generative_run_route": {
        "required": ["run_id", "route"],
        "allow_extra": False,
        "fields": {
            "run_id": {"type": "str"},
            "route": {"type": "str", "enum": KAIZEN_ENUMS["generative_route"]},
            "runtime_profile": {"type": "str", "max_words": 40},
            "mcp_candidate": {"type": "str", "max_words": 10},
            "mcp_version": {"type": "str", "max_words": 10},
            "ab_pair_id": {"type": "str"},
            "payload": {"type": "dict"},
        },
    },
    "agent_session": {
        "required": ["controller", "mode", "auth_mode", "summary"],
        "allow_extra": False,
        "fields": {
            "task_id": {"type": "str"},
            "controller": {"type": "str", "enum": KAIZEN_ENUMS["session_controller"]},
            "mode": {"type": "str", "enum": KAIZEN_ENUMS["session_mode"]},
            "engine": {"type": "str", "max_words": 20},
            "auth_mode": {"type": "str", "enum": KAIZEN_ENUMS["session_auth_mode"]},
            "owning_node": {"type": "str", "max_words": 20},
            "node_epoch": {"type": "int", "min": 0},
            "vendor_session_root_id": {"type": "str", "max_words": 20},
            "vendor_thread_id": {"type": "str", "max_words": 20},
            "cwd": {"type": "str"},
            "git_branch": {"type": "str", "max_words": 20},
            "state": {"type": "str", "max_words": 20},
            # conversation-profile fields (all optional; NULL on legacy rows). requested_model /
            # requested_reasoning_effort are the owner-selected values; permission_mode is the UI
            # plan|ask|agent|full setting (distinct from mode, which keeps orchestration semantics).
            "requested_model": {"type": "str", "max_words": 20},
            "requested_reasoning_effort": {"type": "str", "max_words": 20},
            "permission_mode": {"type": "str", "enum": KAIZEN_ENUMS["permission_mode"]},
            "profile_hash": {"type": "str", "max_words": 10},
            # Profile and harness attribution: the immutable profile
            # id the session runs under, and the controlling harness identity when known.
            "profile_id": {"type": "str", "max_words": 10},
            "harness_id": {"type": "str", "max_words": 10},
            # Nullable in storage / optional on legacy session payloads. Canonical whitespace and the
            # 80-code-point limit are enforced by session_record_store (the compact schema supports
            # words, not Unicode-code-point bounds).
            "title": {"type": "str"},
            # The immutable PolicySnapshot JSON for daemon-restart continuation (policy.snapshot_to_json).
            "policy_snapshot": {"type": "str"},
            "summary": {"type": "str", "summary": True},
        },
    },
    "user_instruction": {
        "required": ["session_id", "instruction", "summary"],
        "allow_extra": False,
        "fields": {
            "session_id": {"type": "str"},
            "instruction": {"type": "str", "max_characters_key": "record_text.user_instruction_character_limit"},
            "summary": {"type": "str", "summary": True},
        },
    },
    "approval_request": {
        "required": ["session_id", "request_type", "state", "summary"],
        "allow_extra": False,
        "fields": {
            "session_id": {"type": "str"},
            "correlation_id": {"type": "str", "max_words": 20},
            "request_type": {"type": "str", "enum": KAIZEN_ENUMS["approval_request_type"]},
            "state": {"type": "str", "enum": KAIZEN_ENUMS["approval_state"]},
            "decided_by": {"type": "str", "enum": KAIZEN_ENUMS["approval_decided_by"]},
            "rule_id": {"type": "str", "max_words": 20},
            "summary": {"type": "str", "summary": True},
        },
    },
    "mode_profile": {
        "required": ["name", "profile_json", "summary"],
        "allow_extra": False,
        "fields": {
            # profile_json is a per-engine extensible mapping serialized to a JSON string; validated
            # per-engine at consume time (Claude's shape drops in with zero migration).
            "name": {"type": "str", "max_words": 40},
            "profile_json": {"type": "str"},
            "summary": {"type": "str", "summary": True},
        },
    },
    "authority_rule": {
        # DB-overridable policy rule (loaded by orchestration.policy). rule_type/verb/match_kind are
        # enum-bound; pattern is the free-form normal-form command or canonical path prefix; engine is an
        # optional scoping label (NULL = any engine). Rows layer UNDER the code INVARIANTS, an allow row
        # can never widen a hard-deny.
        "required": ["rule_type", "verb", "match_kind", "pattern", "summary"],
        "allow_extra": False,
        "fields": {
            "rule_type": {"type": "str", "enum": KAIZEN_ENUMS["authority_rule_type"]},
            "verb": {"type": "str", "enum": KAIZEN_ENUMS["policy_verb"]},
            "match_kind": {"type": "str", "enum": KAIZEN_ENUMS["authority_match_kind"]},
            "pattern": {"type": "str"},
            "engine": {"type": "str", "max_words": 20},
            "summary": {"type": "str", "summary": True},
        },
    },
    # `manage fleet register` payload. role is enum-bound to node_role; tailnet_name is a
    # MagicDNS name (never a raw IP). capabilities_json is an extensible mapping (has_gpu/model_endpoints/
    # is_pinned) validated per-field at consume time. os/arch are stamped from platform at write.
    "fleet_node": {
        "required": ["node_id", "role", "summary"],
        "allow_extra": False,
        "fields": {
            "node_id": {"type": "str", "max_words": 10},
            "role": {"type": "str", "enum": KAIZEN_ENUMS["node_role"]},
            "tailnet_name": {"type": "str", "max_words": 20},
            "os": {"type": "str", "max_words": 10},
            "arch": {"type": "str", "max_words": 10},
            "capabilities_json": {"type": "dict"},
            "summary": {"type": "str", "summary": True},
        },
    },
    # coord_events append payload (fleet.db coordination ledger). event_kind is enum-bound to the
    # COORD_EVENT_KIND_MARKERS key set; the (kind x marker) PAIR is validated in the FleetStore append
    # path because the registry enum cannot express pairs. payload is an extensible mapping.
    "coord_event": {
        "required": ["node_id", "event_kind", "marker", "summary"],
        "allow_extra": False,
        "fields": {
            "node_id": {"type": "str", "max_words": 10},
            "project_id": {"type": "str", "max_words": 10},
            "event_kind": {"type": "str", "enum": list(COORD_EVENT_KIND_MARKERS)},
            "marker": {"type": "str", "enum": sorted({
                marker for markers in COORD_EVENT_KIND_MARKERS.values() for marker in markers
            })},
            "scope_key": {"type": "str", "max_words": 40},
            "epoch": {"type": "int", "min": 0},
            "payload": {"type": "dict"},
            "summary": {"type": "str", "summary": True},
        },
    },
    # `manage fleet reconcile` payload (validated before reconcile.py acts). action is the
    # reconcile|sweep|status leg; hub_remote is an optional operator-provided git remote for the
    # reconcile git-fetch/publish leg (transport-checked inside mirror.fetch_with_fallback);
    # stale_after_s/skew_margin_s tune the orphan-sweep staleness window (clock-skew tolerance);
    # allow_publish is bool (owner-gated, the CLI records it False, never enables publication).
    # Drives lease/divergence/conflict/resolution coord_events already in COORD_EVENT_KIND_MARKERS
    # (no new kinds). summary is required like every fleet payload.
    "fleet_reconcile": {
        "required": ["action", "summary"],
        "allow_extra": False,
        "fields": {
            "action": {"type": "str", "enum": ["reconcile", "sweep", "status"]},
            "hub_remote": {"type": "str"},
            "stale_after_s": {"type": "int", "min": 1},
            "skew_margin_s": {"type": "int", "min": 0},
            "allow_publish": {"type": "bool"},
            "summary": {"type": "str", "summary": True},
        },
    },
    # backend registry endpoint payload, one remote model endpoint. base_url is
    # the OpenAI-compatible endpoint; lanes is the capability list (subset of backend_lane, element-enum
    # enforced by backend_registry._clean_lanes since the compact list type cannot bound elements); model
    # is the model identity the endpoint serves (the embed-lane failover invariant is keyed off it);
    # priority orders failover (lower tried first); node_id soft-links the advertising fleet node. Mirrors
    # fleet_node's shape (required base_url/lanes/model; optional priority/node_id/summary).
    "backend_endpoint": {
        "required": ["base_url", "lanes", "model", "summary"],
        "allow_extra": False,
        "fields": {
            "base_url": {"type": "str"},
            "lanes": {"type": "list"},
            "model": {"type": "str", "max_words": 20},
            "priority": {"type": "int", "min": 0},
            "node_id": {"type": "str", "max_words": 10},
            "summary": {"type": "str", "summary": True},
        },
    },
}


def list_schemas() -> list[str]:
    """Returns known record types, sorted."""
    return sorted(SCHEMAS)


def get_schema(record_type: str) -> dict[str, Any]:
    """Return the compact spec, explicitly denying retired generic execution records."""
    if record_type in _RETIRED_RECORD_TYPES:
        raise KaizenDenied(
            "DENIED_LEGACY_EXECUTION_STREAM_RETIRED",
            {
                "record_type": record_type,
                "message": word('runtime.schemas.answer.legacy_generic_execution_event'),
                "required_action": (
                    word('runtime.schemas.required_action.use_typed_session_turns')
                ),
            },
            exit_code=2,
        )
    spec = SCHEMAS.get(record_type)
    if spec is None:
        raise KaizenDenied(
            "DENIED_SCHEMA_UNKNOWN_TYPE",
            {
                "record_type": record_type,
                "known_types": list_schemas(),
                "required_action": word('runtime.schemas.required_action.pass_kind_known_record'),
            },
            exit_code=2,
        )
    return spec
