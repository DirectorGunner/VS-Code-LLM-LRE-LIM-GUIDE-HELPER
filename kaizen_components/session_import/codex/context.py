"""Bounded named context fields and hash-only rendered instruction bodies."""

from dataclasses import replace
from typing import Any

from .payloads import _retained_part, content_part, omitted, safe_value


def _append(built: list, start: int, name: str, value: Any, hidden: bool = False) -> None:
    if value is None:
        return
    stored = content_part(start + len(built), "encrypted_content", value) if hidden else \
        _retained_part(start + len(built), name, value, _context_value(value))
    built.append(replace(stored, part_type=name))


def _context_value(value: Any) -> Any:
    return _mask_instructions(safe_value(value))


def _mask_instructions(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: omitted(item) if key == "instructions" else _mask_instructions(item)
                for key, item in value.items()}
    if isinstance(value, list):
        return [_mask_instructions(item) for item in value]
    return value


def context_parts(native_type: str, payload: dict[str, Any], start: int) -> list:
    built = []
    if native_type == "turn_context":
        for field in ("approval_policy", "approvals_reviewer", "comp_hash", "current_date", "cwd", "effort",
                      "file_system_sandbox_policy", "multi_agent_mode", "multi_agent_version", "permission_profile",
                      "personality", "realtime_active", "sandbox_policy", "summary", "timezone", "truncation_policy",
                      "workspace_roots", "root_turn_id"):
            _append(built, start, field, payload.get(field))
        _append(built, start, "user_instructions", payload.get("user_instructions"), True)
        collaboration = payload.get("collaboration_mode")
        if isinstance(collaboration, dict):
            _append(built, start, "collaboration_mode", collaboration.get("mode"))
            settings = collaboration.get("settings")
            if isinstance(settings, dict):
                for field in ("model", "reasoning_effort"):
                    _append(built, start, f"collaboration_{field}", settings.get(field))
                _append(built, start, "developer_instructions", settings.get("developer_instructions"), True)
    elif native_type == "world_state":
        state = payload.get("state")
        if not isinstance(state, dict):
            return built
        environments = state.get("environments")
        if isinstance(environments, dict):
            for field in ("current_date", "timezone", "filesystem", "environments", "subagents"):
                _append(built, start, field, environments.get(field))
        for field in ("apps_instructions", "plugins_instructions", "skills", "permissions", "collaboration_mode",
                      "environments_instructions", "git_attribution", "realtime", "model", "multi_agent_mode",
                      "orchestrator_skills", "persistent_mode", "personality"):
            _append(built, start, field, state.get(field))
        for field in ("context_window_guidance", "managed_developer_instructions", "multi_agent_usage_hint"):
            _append(built, start, field, state.get(field), True)
        agents = state.get("agents_md")
        if isinstance(agents, dict):
            _append(built, start, "agents_md_directory", agents.get("directory"))
            _append(built, start, "agents_md_text", agents.get("text"), True)
        skills = state.get("host_skills")
        if isinstance(skills, dict):
            _append(built, start, "host_skills_instructions", skills.get("includeInstructions"))
            _append(built, start, "host_skills_body", skills.get("body"), True)
    return built
