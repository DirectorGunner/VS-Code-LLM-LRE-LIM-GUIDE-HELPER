"""Resolve the selected repository's doctrine sources or the installation's private rule scope."""

from pathlib import Path
from typing import NoReturn

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine.machine_rule_sources import MACHINE_RULE_DIRECTORY, MACHINE_RULE_NAMESPACE
from kaizen_components.doctrine.source_configuration import SourceConfiguration, load_source_configuration
from kaizen_components.savmi.catalogue import word


def deny(reason, **details) -> NoReturn:
    raise KaizenDenied("DENIED_RULE_COMMAND", {"reason": word("rules.reason." + reason),
        **details, "required_action": word("rules.required_action")}, exit_code=2)


def command_context(options, noun):
    from kaizen_components.paths import DATA_ROOT, ENGINE_ROOT

    scope = options.get("--scope", "project")
    if scope not in ("project", "machine") or (scope == "machine" and noun != "rules"):
        deny("scope")
    if scope == "machine":
        if "--repository" in options:
            deny("machine_location")
        return ENGINE_ROOT, SourceConfiguration(namespace_id=MACHINE_RULE_NAMESPACE,
            source_roots=(MACHINE_RULE_DIRECTORY,), exclusions=(), scope="machine")
    root = Path(options.get("--repository", DATA_ROOT)).resolve()
    if not root.is_dir():
        deny("repository")
    return root, load_source_configuration(root)


def exact_fields(payload, required, optional=()):
    if type(payload) is not dict or not set(required) <= payload.keys() or set(payload) - set(required) - set(optional):
        deny("fields", required_fields=sorted(required), optional_fields=sorted(optional))


def destination(payload):
    if not isinstance(payload.get("path"), str) or type(payload.get("document")) is not dict:
        deny("destination")
    return {"path": payload["path"], "document": payload["document"]}
