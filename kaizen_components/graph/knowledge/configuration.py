"""The ``[knowledge_graph]`` section of configuration.toml, read through the shared settings reader so an undeclared or
unusable value refuses by name: the retained commit window, the neighbourhood walk depth with its hard bound, the degree
above which a node counts as a hub and whether exploration skips hubs, the result row target with its hard bound, and
the filesystem source policy. Exclusions are scalar multiline TOML strings, converted to literal entry lists here."""
from typing import Any

from ... import configuration_settings
from ...paths import shown_path
from .project import denial
from kaizen_components.message_display import capture, text

SECTION = "knowledge_graph"
NUMBERS = ("history_commits", "walk_depth", "walk_depth_limit", "hub_degree", "rows", "rows_limit")
SWITCHES = ("skip_hubs",)
BOUNDS = (("walk_depth", "walk_depth_limit"), ("rows", "rows_limit"))


def key(name):
    return f"{SECTION}.{name}"


def source_policy(leaf=None, values=None):
    """Resolve the declared source selection from the same scalar configuration snapshot as the other graph settings."""
    values = configuration_settings.snapshot() if values is None else values
    prefix = key("source_policy")
    result: dict[str, Any] = {"respect_gitignore": configuration_settings.boolean(f"{prefix}.respect_gitignore", leaf=leaf, values=values)}
    for name in ("excluded_names", "excluded_paths"):
        setting = f"{prefix}.{name}"
        value = values.get(setting)
        entries = value.splitlines() if isinstance(value, str) else None
        valid = entries is not None and all(not entry or (
            entry == entry.strip() and "\\" not in entry and ":" not in entry and not any(ord(char) < 32 for char in entry)
            and all(part not in ("", ".", "..") for part in entry.split("/"))
            and (name == "excluded_paths" or "/" not in entry)) for entry in entries)
        if not valid or entries is None:
            expected = text('runtime.manage.graph.configuration.names') if name == "excluded_names" else text('runtime.manage.graph.configuration.paths')
            fields = {"setting": setting, "value": value, "source": shown_path(configuration_settings.source_of(setting)),
                      "required_action": text('runtime.manage.graph.configuration.policy', setting=capture(setting), expected=capture(expected))}
            if leaf:
                fields["leaf"] = leaf
            raise denial("DENIED_SETTING_UNUSABLE", fields, exit_code=2)
        result[name] = [entry for entry in entries if entry]
    return result


def settings(leaf=None):
    """Every declared value of the section as one dict keyed by its short name, from one read of the file."""
    values = configuration_settings.snapshot()
    numbers = configuration_settings.integers(*(key(name) for name in NUMBERS), leaf=leaf, values=values)
    resolved: dict[str, Any] = {name: numbers[key(name)] for name in NUMBERS}
    for name in SWITCHES:
        resolved[name] = configuration_settings.boolean(key(name), leaf=leaf, values=values)
    resolved["source_policy"] = source_policy(leaf, values)
    for target, limit in BOUNDS:
        if resolved[target] > resolved[limit]:
            raise denial("DENIED_SETTING_UNUSABLE", {
                "setting": key(target), "value": resolved[target], "limit": key(limit), "limit_value": resolved[limit],
                "source": shown_path(configuration_settings.source_of(key(target))),
                "required_action": text('runtime.manage.graph.configuration.bound', target=capture(key(target)), limit=capture(key(limit)), filename=capture(configuration_settings.FILENAME))}, exit_code=2)
    return resolved
