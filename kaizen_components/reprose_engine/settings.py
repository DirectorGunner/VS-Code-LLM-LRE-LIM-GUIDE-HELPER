"""Validate Reprose configuration and resolve explicit runner overrides from one read."""

from __future__ import annotations

import math
from argparse import Namespace
from collections.abc import Mapping
from dataclasses import dataclass, fields
from typing import Any

from .. import configuration_settings
from ..denials import KaizenDenied
from kaizen_components.message_display import Message, attach, capture, text


class SettingsError(ValueError):
    """Name the unusable field, retaining canonical evidence and explicit display ownership."""

    def __init__(self, field: str, requirement: str | Message) -> None:
        self.field = field
        self._requirement_message = requirement if isinstance(requirement, Message) else None
        self.requirement = requirement.canonical if isinstance(requirement, Message) else requirement
        action = text('reprose.settings.action', field=capture(field), requirement=capture(requirement))
        self.required_action = action.canonical
        super().__init__(str(self))
        if self._requirement_message is not None:
            self._set_action(action)

    def __str__(self) -> str:
        return text('reprose.settings.error', field=capture(self.field),
                    requirement=capture(self.requirement), action=capture(self.required_action)).canonical

    def _requirement_source(self) -> str | Message:
        owned = self._requirement_message
        return owned if owned is not None and owned.canonical == self.requirement else self.requirement

    @property
    def action_message(self) -> Message | None:
        owned = getattr(self, '_action_message', None)
        return owned if owned is not None and owned.canonical == self.required_action else None

    def _set_action(self, action: str | Message) -> None:
        """Refresh only explicit producer wording without changing the initial exception args."""
        self.required_action = action.canonical if isinstance(action, Message) else action
        self._action_message = action if isinstance(action, Message) else None
        attach(self, text('reprose.settings.error', field=capture(self.field),
                          requirement=capture(self._requirement_source()), action=capture(action)))


@dataclass(frozen=True, slots=True)
class ProviderSettings:
    enabled: bool
    runner_model: str
    runner_effort: str
    controller_model: str
    controller_effort: str
    max_workers_per_controller: int


@dataclass(frozen=True, slots=True)
class EngineSettings:
    max_total_workers: int
    call_timeout_seconds: float
    task_timeout_seconds: float
    max_repairs: int
    provider_failure_limit: int
    automatic_relaunch_limit: int
    refresh_ms: int
    history_limit: int
    heartbeat_seconds: float
    stale_seconds: float
    codex: ProviderSettings
    claude: ProviderSettings

    def provider(self, name: str) -> ProviderSettings:
        if name not in ("codex", "claude"):
            raise SettingsError("reprose_engine.provider", text('reprose.settings.requirement.provider'))
        return getattr(self, name)

    def require_provider(self, name: str) -> ProviderSettings:
        selected = self.provider(name)
        if not selected.enabled:
            raise SettingsError(f"reprose_engine.{name}.enabled", text('reprose.settings.requirement.enabled'))
        return selected


def _table(value: Any, field: str, expected: set[str]) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise SettingsError(field, text('reprose.settings.requirement.table', fields=capture(', '.join(sorted(expected)))))
    missing = expected.difference(value)
    if missing:
        raise SettingsError(f"{field}.{sorted(missing)[0]}", text('reprose.settings.requirement.declared'))
    unknown = set(value).difference(expected)
    if unknown:
        raise SettingsError(f"{field}.{sorted(unknown)[0]}", text('reprose.settings.requirement.unsupported'))
    return value


def _integer(value: Any, field: str, *, minimum: int = 1, maximum: int | None = None) -> int:
    if type(value) is not int or value < minimum or (maximum is not None and value > maximum):
        requirement = (text('reprose.settings.requirement.integer_minimum', minimum=capture(minimum))
                       if maximum is None else text('reprose.settings.requirement.integer_range',
                                                    minimum=capture(minimum), maximum=capture(maximum)))
        raise SettingsError(field, requirement)
    return value


def _seconds(value: Any, field: str) -> float:
    try:
        converted = float(value) if type(value) in (int, float) else math.nan
    except OverflowError:
        converted = math.nan
    if not math.isfinite(converted) or converted <= 0:
        raise SettingsError(field, text('reprose.settings.requirement.seconds'))
    return converted


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip() or any(ord(char) < 32 for char in value):
        raise SettingsError(field, text('reprose.settings.requirement.string'))
    return value


def _provider(value: Any, name: str) -> ProviderSettings:
    prefix = f"reprose_engine.{name}"
    table = _table(value, prefix, {item.name for item in fields(ProviderSettings)})
    enabled = table["enabled"]
    if type(enabled) is not bool:
        raise SettingsError(prefix + ".enabled", text('reprose.settings.requirement.boolean'))
    return ProviderSettings(
        enabled=enabled,
        runner_model=_text(table["runner_model"], prefix + ".runner_model"),
        runner_effort=_text(table["runner_effort"], prefix + ".runner_effort"),
        controller_model=_text(table["controller_model"], prefix + ".controller_model"),
        controller_effort=_text(table["controller_effort"], prefix + ".controller_effort"),
        max_workers_per_controller=_integer(
            table["max_workers_per_controller"], prefix + ".max_workers_per_controller"
        ),
    )


def load_settings() -> EngineSettings:
    """Read the current canonical file; missing or invalid declarations never get defaults."""

    try:
        document = configuration_settings.document()
    except KaizenDenied as exc:
        error = SettingsError("reprose_engine", text('reprose.settings.requirement.configuration'))
        upstream_action = exc.fields.get("required_action")
        if upstream_action:
            error._set_action(str(upstream_action))
        raise error from exc
    values = _table(
        document.parsed.get("reprose_engine"),
        "reprose_engine",
        {item.name for item in fields(EngineSettings)},
    )
    resolved: dict[str, Any] = {}
    for name in ("max_total_workers", "provider_failure_limit"):
        resolved[name] = _integer(values[name], f"reprose_engine.{name}")
    for name in ("max_repairs", "automatic_relaunch_limit"):
        resolved[name] = _integer(values[name], f"reprose_engine.{name}", minimum=0)
    for name in ("call_timeout_seconds", "task_timeout_seconds", "heartbeat_seconds", "stale_seconds"):
        resolved[name] = _seconds(values[name], f"reprose_engine.{name}")
    # QTimer and the bounded completion reader impose these representation limits.
    resolved["refresh_ms"] = _integer(
        values["refresh_ms"], "reprose_engine.refresh_ms", minimum=100, maximum=2_147_483_647
    )
    resolved["history_limit"] = _integer(values["history_limit"], "reprose_engine.history_limit", maximum=1000)
    for name in ("codex", "claude"):
        resolved[name] = _provider(values[name], name)
    if resolved["stale_seconds"] <= resolved["heartbeat_seconds"]:
        raise SettingsError("reprose_engine.stale_seconds", text('reprose.settings.requirement.stale'))
    return EngineSettings(**resolved)


def require_provider(name: str) -> ProviderSettings:
    """Resolve and admit a provider against the current file, before any external call."""

    return load_settings().require_provider(name)


def resolve_workers(
    provider: str | None,
    workers: int | None,
    *,
    engine: EngineSettings | None = None,
) -> int:
    """Resolve one controller's worker count without bypassing declared capacity."""

    current = load_settings() if engine is None else engine
    maximum = current.max_total_workers
    if provider is not None:
        selected = current.require_provider(provider)
        maximum = min(maximum, selected.max_workers_per_controller)
        default = maximum
    else:
        default = min(
            maximum,
            max(current.codex.max_workers_per_controller, current.claude.max_workers_per_controller),
        )
    try:
        return _integer(
            default if workers is None else workers,
            "reprose_engine.max_total_workers" if provider is None else (
                f"reprose_engine.{provider}.max_workers_per_controller"
            ),
            maximum=maximum,
        )
    except SettingsError as exc:
        exc._set_action(text('reprose.settings.workers', flag=capture(text('flag.workers')),
                             requirement=capture(exc._requirement_source())))
        raise


def resolve_task_timeout(value: float | None, *, engine: EngineSettings | None = None) -> float:
    """Resolve a finite positive task timeout from one configuration read or override."""

    current = load_settings() if engine is None else engine
    return _seconds(
        current.task_timeout_seconds if value is None else value,
        "reprose_engine.task_timeout_seconds",
    )


def resolve_runner(provider: str, args: Namespace) -> Namespace:
    """Fill only unset overrides and validate all fields before changing the namespace."""

    engine = load_settings()
    selected = engine.require_provider(provider)
    defaults = {
        "runner_model": selected.runner_model,
        "runner_effort": selected.runner_effort,
        "call_timeout": engine.call_timeout_seconds,
        "max_repairs": engine.max_repairs,
        "failure_limit": engine.provider_failure_limit,
    }
    resolved = {
        name: fallback if getattr(args, name, None) is None else getattr(args, name)
        for name, fallback in defaults.items()
    }
    field_args = {
        f"reprose_engine.{provider}.runner_model": "runner_model",
        f"reprose_engine.{provider}.runner_effort": "runner_effort",
        "reprose_engine.call_timeout_seconds": "call_timeout",
        "reprose_engine.max_repairs": "max_repairs",
        "reprose_engine.provider_failure_limit": "failure_limit",
    }
    try:
        for name in ("runner_model", "runner_effort"):
            resolved[name] = _text(resolved[name], f"reprose_engine.{provider}.{name}")
        resolved["call_timeout"] = _seconds(resolved["call_timeout"], "reprose_engine.call_timeout_seconds")
        resolved["max_repairs"] = _integer(resolved["max_repairs"], "reprose_engine.max_repairs", minimum=0)
        resolved["failure_limit"] = _integer(resolved["failure_limit"], "reprose_engine.provider_failure_limit")
    except SettingsError as exc:
        option = field_args[exc.field].replace("_", "-")
        exc._set_action(text('reprose.settings.runner', option=capture(option),
                             requirement=capture(exc._requirement_source())))
        raise
    for name, value in resolved.items():
        setattr(args, name, value)
    return args


__all__ = [
    "EngineSettings", "ProviderSettings", "SettingsError", "load_settings", "require_provider", "resolve_runner",
    "resolve_task_timeout", "resolve_workers",
]
