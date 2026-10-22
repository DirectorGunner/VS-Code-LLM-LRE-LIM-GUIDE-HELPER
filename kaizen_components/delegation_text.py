"""Replaceable wording for delegation packet bodies and typed remedies."""

from kaizen_components.language_text import command, flag, word

TEXT = {
    "specification": "## Bound design specification",
    "conditional": "## Conditional specification sections",
    "members": "## Ordered member specifications",
    "member_condition": "before executing this member's work",
    "core": "core",
    "index": "index",
    "revision": "revision",
    "task_selection": "Selected tasks:",
}

MESSAGES = {
    "payload_object": 'runtime.adapt.delegation.payload_object',
    "reserved_fields": 'runtime.adapt.delegation.reserved_fields',
    "finite_metadata": 'runtime.adapt.delegation.finite_metadata',
    "task_selection": 'runtime.adapt.delegation.task_selection',
    "body_limit": 'runtime.adapt.delegation.body_limit',
    "changed_selection": 'runtime.adapt.delegation.changed_selection',
    "request_anchor": 'runtime.adapt.delegation.request_anchor',
    "request_hash": 'runtime.adapt.delegation.request_hash',
    "request_payload": 'runtime.adapt.delegation.request_payload',
    "request_object": 'runtime.adapt.delegation.request_object',
    "request_generated": 'runtime.adapt.delegation.request_generated',
    "packet_missing": 'runtime.adapt.delegation.packet_missing',
    "index_invalid": 'runtime.adapt.delegation.index_invalid',
    "binding_invalid": 'runtime.adapt.delegation.binding_invalid',
    "search_status": 'runtime.adapt.delegation.search_status',
    "plan_changed": 'runtime.adapt.delegation.plan_changed',
    "specification_required": 'runtime.adapt.delegation.specification_required',
    "task_integrity": 'runtime.adapt.delegation.task_integrity',
    "target_required": 'runtime.adapt.delegation.target_required',
    "subset_anchor": 'runtime.adapt.delegation.subset_anchor',
    "program_revision": 'runtime.adapt.delegation.program_revision',
    "program_order": 'runtime.adapt.delegation.program_order',
    "program_manifest": 'runtime.adapt.delegation.program_manifest',
    "task_plan": 'runtime.adapt.delegation.task_plan',
    "manifest_selection": 'runtime.adapt.delegation.manifest_selection'
}

_MESSAGE_ARGUMENTS = {'packet_missing': {'command_adapt_delegation_search': ('command', 'adapt', 'delegation', 'search')},
 'request_anchor': {'flag_id': ('flag', '--id')}}


def message(key: str) -> str:
    arguments = {}
    for name, (kind, *tokens) in _MESSAGE_ARGUMENTS.get(key, {}).items():
        arguments[name] = (flag if kind == "flag" else command)(*tokens)
    return word(MESSAGES[key], **arguments)
